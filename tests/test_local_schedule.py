import io
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select, update

from service import auth, browser, database as db, research as r
from service.app import create_app
from service.worker import Worker
from test_server import env, login, post
from test_worker import search_html


def test_local_poll_creates_due_daily_job_once_and_leaves_manual_queue(env, monkeypatch):
    client, engine = env
    csrf = login(client)
    post(client, "/api/search", {"keyword": "manual item"}, csrf)
    assert post(client, "/api/settings", {"fetch_inventory": True}, csrf).status_code == 200
    with engine.begin() as conn:
        uid = conn.execute(select(db.users.c.id)).scalar_one()
        keyword, _ = r.ensure_keyword(conn, uid, "air fryer")
        kid = keyword["id"]
        conn.execute(update(db.keywords).where(db.keywords.c.id == kid).values(
            schedule_kind="daily", schedule_value="09:00", next_run_at="2025-01-01T01:00:00.000Z"))

    assert client.get("/api/browser/local-status").json() == {
        "account_id": uid, "ready": True, "next_run_at": "2025-01-01T01:00:00.000Z"}
    params = {"client_id": "test-local-browser-0001", "scheduled_only": True}
    first = post(client, "/api/browser/next", params, csrf).json()
    assert first["keyword"] == "air fryer" and first["action"] == "read"
    Worker(engine).schedules()
    second = post(client, "/api/browser/next", params, csrf).json()
    assert second["run_id"] == first["run_id"]
    after_sleep = browser.time.time() + 3600
    monkeypatch.setattr(browser, "time", SimpleNamespace(time=lambda: after_sleep))
    resumed = post(client, "/api/browser/next", {**params, "client_id": "test-local-new-browser"}, csrf).json()
    assert resumed["run_id"] == first["run_id"] and resumed["action"] == "read"
    runs = {job["source"]: job for job in client.get("/api/state").json()["runs"]}
    assert len(runs) == 2 and runs["manual"]["status"] == "queued" and runs["scheduled"]["status"] == "running"
    assert runs["manual"]["options"]["fetch_inventory"] is False and runs["scheduled"]["options"]["fetch_inventory"] is True
    with engine.connect() as conn:
        assert conn.execute(select(db.keywords.c.next_run_at).where(db.keywords.c.id == kid)).scalar_one() > auth.now()


def test_background_session_is_opt_in_and_logout_revokes_it(env):
    client, _ = env
    csrf = login(client)
    route = "/api/browser/local-session"
    extended = post(client, route, {"enabled": True}, csrf)
    assert extended.status_code == 200 and f"Max-Age={auth.LOCAL_SESSION_SECONDS}" in extended.headers["set-cookie"]
    reduced = post(client, route, {"enabled": False}, csrf)
    assert reduced.status_code == 200 and f"Max-Age={auth.SESSION_SECONDS}" in reduced.headers["set-cookie"]
    assert post(client, route, {"enabled": True}, csrf).status_code == 200
    assert post(client, "/api/auth/logout", {}, csrf).status_code == 200
    assert client.get("/api/browser/local-status").status_code == 401


def test_browser_alarm_runs_on_local_device_after_dashboard_closes(tmp_path, test_database_url, acknowledge_release):
    origin = "https://wmtnb.com"
    app = create_app(test_database_url, origin)
    extension = tmp_path / "extension"
    with zipfile.ZipFile(io.BytesIO(browser.archive())) as archive:
        archive.extractall(extension)
    folder = extension / "walmart-server-collector"
    uid = str(uuid.uuid4())

    with TestClient(app, base_url=origin) as api, sync_playwright() as pw:
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(id=uid, username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("schedule-test-password!"), created_at=auth.now(), settings=r.DEFAULTS))
            keyword, _ = r.ensure_keyword(conn, uid, "air fryer")
            kid = keyword["id"]
        context = pw.chromium.launch_persistent_context(str(tmp_path / "profile"), channel="chromium", headless=True,
            args=[f"--disable-extensions-except={folder}", f"--load-extension={folder}"])
        visits = []

        def route_handler(route):
            req = route.request
            url = urlsplit(req.url)
            if url.netloc == "wmtnb.com":
                response = api.request(req.method, req.url, content=req.post_data_buffer, headers=req.all_headers(),
                    follow_redirects=False)
                route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)
            elif url.netloc == r.HOSTS[0] and url.path == "/search":
                params = parse_qs(url.query)
                visits.append(params["q"][0])
                route.fulfill(status=200, content_type="text/html", body=search_html(1, ("444",), "air fryer", maximum=1))
            else:
                route.abort()

        context.route("**/*", route_handler)
        try:
            viewer = context.new_page()
            viewer.goto(origin + "/login")
            viewer.locator("#username").fill("owner")
            viewer.locator("#password").fill("schedule-test-password!")
            viewer.get_by_role("button", name="登录", exact=True).click()
            acknowledge_release(viewer)
            expect(viewer.locator("#keyword-query")).to_be_visible()
            viewer.get_by_role("link", name="关键词与定时任务").click()
            toggle = viewer.locator("#local-collection-toggle")
            expect(toggle).to_be_enabled(timeout=15000)
            stamp = (datetime.now(timezone.utc) + timedelta(seconds=7)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            with app.state.engine.begin() as conn:
                conn.execute(update(db.keywords).where(db.keywords.c.id == kid).values(
                    schedule_kind="daily", schedule_value="09:00", next_run_at=stamp))
            toggle.click()
            expect(toggle).to_have_text("关闭本机定时采集")
            with context.expect_page(timeout=65000) as created:
                viewer.close()
            runner = created.value
            runner.wait_for_url(origin + "/local-collector", timeout=15000)
            runner.wait_for_event("close", timeout=65000)
            assert visits == ["air fryer"]
            with app.state.engine.connect() as conn:
                job = conn.execute(select(db.runs.c.status, db.runs.c.data).where(db.runs.c.owner_id == uid)).one()
                assert job.status == "completed" and job.data["source"] == "scheduled" and job.data["page_count"] == 1
        finally:
            context.close()
