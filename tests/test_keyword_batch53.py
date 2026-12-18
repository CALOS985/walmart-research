"""Manual all-keyword batches use only the authenticated dashboard collector."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, update

from service import database as db, research as r, top100
from test_browser_collector import call, submit
from test_server import create_user, env, login, page, post


def add(client, csrf, n=6):
    response = post(client, "/api/keywords", {"keywords": [f"floor {i}" for i in range(n)]}, csrf)
    assert response.status_code == 200, response.text


def collect(client, csrf):
    response = post(client, "/api/collect", {"keyword_ids": None}, csrf)
    assert response.status_code == 200, response.text
    return response.json()


def control(client, csrf, batch, action, expected=200):
    response = post(client, "/api/collect/batch", {"batch_id": batch["id"], "action": action}, csrf)
    assert response.status_code == expected, response.text
    return response.json()


def snapshot(client):
    response = client.get("/api/state")
    assert response.status_code == 200
    batch = response.json()["batch"]
    if batch:
        assert sum(batch[key] for key in ("pending", "queued", "running", "waiting", "failed", "completed",
                                         "skipped", "cancelled")) == batch["total"]
    return batch


def complete_job(client, csrf, job):
    result = submit(client, csrf, job, page(keyword=job["keyword"], maximum=1))
    assert result.status_code == 200, result.text
    assert result.json()["action"] == "finished"


def test_batch_all_keywords_capacity_resume_and_deduplication(env):
    client, _ = env
    csrf = login(client)
    assert snapshot(client) is None
    add(client, csrf)
    with ThreadPoolExecutor(max_workers=2) as workers:
        both = list(workers.map(lambda _: collect(client, csrf), [0, 1]))
    assert sorted(len(x["run_ids"]) for x in both) == [0, 5]
    batch = snapshot(client)
    assert {x["batch"]["id"] for x in both} == {batch["id"]}
    assert batch["queued"] == 5 and batch["pending"] == 1
    assert client.get("/api/state?compact=1").json()["batch"] == batch

    first = call(client, csrf, "next").json()
    assert first["action"] == "read"
    assert call(client, csrf, "pause", run_id=first["run_id"], message="test").json()["action"] == "paused"
    assert snapshot(client)["waiting"] == 1 and snapshot(client)["running"] == 0
    assert call(client, csrf, "resume", run_id=first["run_id"]).status_code == 200
    complete_job(client, csrf, first)
    csrf = login(client)
    assert snapshot(client)["completed"] == 1
    assert call(client, csrf, "next", scheduled_only=True).json()["action"] == "idle"
    assert snapshot(client)["pending"] == 1
    for i in range(5):
        job = call(client, csrf, "next").json()
        assert snapshot(client)["pending"] == 0
        complete_job(client, csrf, job)
    assert snapshot(client)["status"] == "completed" and snapshot(client)["completed"] == 6
    assert call(client, csrf, "next").json()["action"] == "idle"
    runs = client.get("/api/state").json()["runs"]
    assert len(runs) == len({run["keyword_id"] for run in runs}) == 6


def test_batch_pause_resume_and_cancel_ignore_existing_jobs(env):
    client, _ = env
    csrf = login(client)
    add(client, csrf, 9)
    previous = post(client, "/api/search", {"keyword": "floor 0"}, csrf).json()["run_ids"][0]
    result = collect(client, csrf)
    batch = result["batch"]
    assert batch["skipped"] == 1 and batch["pending"] == batch["queued"] == 4
    assert control(client, csrf, batch, "pause")["batch"]["status"] == "paused"
    assert collect(client, csrf)["run_ids"] == []
    rid = result["run_ids"][0]
    assert post(client, f"/api/runs/{rid}", {"action": "cancel"}, csrf).status_code == 200
    assert call(client, csrf, "next").status_code == 200
    assert snapshot(client)["pending"] == 4
    resumed = control(client, csrf, batch, "resume")
    assert resumed["batch"]["pending"] == 3 and len(resumed["run_ids"]) == 1
    cancelled = control(client, csrf, batch, "cancel")["batch"]
    assert cancelled["status"] == "cancelled" and cancelled["cancelled"] == 8
    assert call(client, csrf, "next").json()["run_id"] == previous
    assert len(client.get("/api/state").json()["runs"]) == 6
    control(client, csrf, batch, "resume", expected=400)


def test_batch_retry_only_failed_and_protect_stale_controls(env):
    client, engine = env
    csrf = login(client)
    add(client, csrf, 4)
    result = collect(client, csrf)
    original = result["batch"]
    with engine.begin() as c:
        uid = c.scalar(select(db.users.c.id))
        for rid, status in zip(result["run_ids"], ("partial", "failed", "completed_with_warnings", "completed"), strict=True):
            r.finish(c, uid, r.load_run(c, uid, rid), status)
    assert snapshot(client)["failed"] == 2
    again = control(client, csrf, original, "retry")
    assert again["batch"]["completed"] == 2 and len(again["run_ids"]) == 2
    old = {client.get("/api/runs/" + rid).json()["keyword"] for rid in result["run_ids"][:2]}
    assert {client.get("/api/runs/" + rid).json()["keyword"] for rid in again["run_ids"]} == old
    assert len(client.get("/api/state").json()["runs"]) == 6
    control(client, csrf, original, "cancel", expected=400)


def test_batch_inactive_and_replaced_pending_keys_are_skipped(env):
    client, engine = env
    csrf = login(client)
    add(client, csrf, 7)
    batch = collect(client, csrf)["batch"]
    control(client, csrf, batch, "pause")
    with engine.begin() as c:
        keys = c.execute(select(db.keywords).order_by(db.keywords.c.id)).mappings().all()
        uid = keys[-1]["owner_id"]
        r.remove_keyword(c, uid, keys[-1]["id"])
        r.ensure_keyword(c, uid, "different keyword")
        c.execute(update(db.keywords).where(db.keywords.c.id == keys[-2]["id"]).values(enabled=False))
    complete_job(client, csrf, call(client, csrf, "next").json())
    updated = control(client, csrf, batch, "resume")
    assert updated["batch"]["skipped"] == 2 and updated["run_ids"] == []


def test_batch_user_isolation_and_account_controls(env):
    client, _ = env
    admin = login(client)
    visitor = create_user(client, admin, "visitor53")
    csrf = login(client, "visitor53")
    add(client, csrf)
    batch = collect(client, csrf)["batch"]
    admin = login(client)
    assert snapshot(client) is None
    add(client, admin)
    collect(client, admin)
    control(client, admin, batch, "cancel", expected=400)
    url = "/api/admin/users/" + visitor["id"]
    for enabled in (False, True):
        assert post(client, url, {"enabled": enabled}, admin).status_code == 200
    csrf = login(client, "visitor53")
    assert call(client, csrf, "next").json()["action"] == "idle"
    assert snapshot(client)["status"] == "cancelled"
    admin = login(client)
    assert post(client, url, {"action": "clear_data", "confirm_username": "visitor53"}, admin).status_code == 200
    assert snapshot(client)["queued"] == 5
    login(client, "visitor53")
    assert snapshot(client) is None


def test_due_schedule_gets_a_slot_and_survives_batch_cancellation(env):
    client, engine = env
    csrf = login(client)
    add(client, csrf, 6)
    batch = collect(client, csrf)["batch"]
    with engine.begin() as c:
        c.execute(update(db.keywords).where(db.keywords.c.keyword == "floor 5").values(
            schedule_kind="daily", schedule_value="09:00", next_run_at="2025-01-01T01:00:00.000Z"))
    complete_job(client, csrf, call(client, csrf, "next").json())
    assert call(client, csrf, "next").status_code == 200
    runs = client.get("/api/state").json()["runs"]
    assert [j["source"] for j in runs if j["keyword"] == "floor 5"] == ["scheduled"]
    control(client, csrf, batch, "cancel")
    scheduled = call(client, csrf, "next", scheduled_only=True).json()
    assert scheduled["keyword"] == "floor 5" and scheduled["action"] == "read"


def test_deferred_jobs_keep_original_options_and_skip_currently_running_keywords(env):
    client, _ = env
    csrf = login(client)
    add(client, csrf, 7)
    result = collect(client, csrf)
    first = call(client, csrf, "next").json()
    complete_job(client, csrf, first)
    assert post(client, "/api/settings", {"fetch_inventory": True}, csrf).status_code == 200
    other = post(client, "/api/search", {"keyword": "floor 5"}, csrf).json()["run_ids"][0]
    second = call(client, csrf, "next").json()
    complete_job(client, csrf, second)
    assert call(client, csrf, "next").status_code == 200
    state = client.get("/api/state").json()
    deferred, = [run for run in state["runs"] if run["id"] not in result["run_ids"] and run["id"] != other]
    assert deferred["keyword"] == "floor 6" and not deferred["options"]["fetch_inventory"]
    assert state["batch"]["skipped"] == 1 and not state["batch"]["pending"]


def test_light_state_keeps_old_waiting_and_separates_history_from_logs(env):
    client, engine = env
    csrf = login(client)
    add(client, csrf, 1)
    with engine.begin() as c:
        key = c.execute(select(db.keywords)).mappings().one()
        uid = key["owner_id"]
        for minute in range(35):
            rid, = r.enqueue(c, uid, [key], {}, source="import",
                             stamp=f"2026-01-01T00:{minute:02d}:00.000Z")
            info = c.scalar(select(db.runs.c.data).where(db.runs.c.id == rid))
            info.update(status="completed", logs=["private job details"])
            if minute == 0:
                first = rid
            if minute == 34:
                info.update(source="inventory", inventory_items=["101", "102"])
            c.execute(update(db.runs).where(db.runs.c.id == rid).values(status="completed", data=info))
        c.execute(update(db.runs).where(db.runs.c.id == first).values(status="running"))
    brief = client.get("/api/state?compact=recent").json()["runs"]
    assert len(brief) == 31 and brief[-1]["id"] == first
    assert brief[0]["inventory_count"] == 2
    assert all(not {"options", "logs", "inventory_items", "owner_id"}.intersection(row) for row in brief)
    assert len(client.get("/api/state?compact=history").json()["runs"]) == 35
    assert client.get("/api/state").json()["runs"][0]["logs"] == ["private job details"]


def test_batch_capacity_resets_at_beijing_midnight(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    stamp = ["2026-12-15T15:59:00.000Z"]
    monkeypatch.setattr(r, "now", lambda: stamp[0])
    monkeypatch.setattr(r, "DAILY_LIMIT", 2)
    add(client, csrf, 4)
    result = collect(client, csrf)
    assert len(result["run_ids"]) == 2 and result["batch"]["quota_blocked"]
    assert result["batch"]["quota_used"] == result["batch"]["quota_limit"] == 2
    first = call(client, csrf, "next").json()
    assert snapshot(client)["pending"] == 2
    stamp[0] = "2026-12-15T16:00:00.000Z"
    complete_job(client, csrf, first)
    assert snapshot(client)["quota_used"] == 0
    assert call(client, csrf, "next").json()["action"] == "read"
    assert snapshot(client)["pending"] == 0
    assert snapshot(client)["quota_used"] == 2
    assert not snapshot(client)["quota_blocked"]


def test_top100_quota_uses_same_day_boundary(env, monkeypatch):
    _, engine = env
    stamp = ["2026-12-15T15:59:00.000Z"]
    monkeypatch.setattr(top100, "now", lambda: stamp[0])
    monkeypatch.setattr(top100, "DAILY_LIMIT", 1)
    with engine.begin() as c:
        uid = c.scalar(select(db.users.c.id))
        payload = {"url": top100.DEFAULT_URL}
        top100.start(c, uid, payload)
        top100.control(c, uid, top100.active_id(c, uid), "stop")
        with pytest.raises(ValueError, match="榜单任务"):
            top100.start(c, uid, payload)
        stamp[0] = "2026-12-15T16:00:00.000Z"
        top100.start(c, uid, payload)
