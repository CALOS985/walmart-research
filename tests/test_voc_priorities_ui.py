"""Follow account-owned reports from product context to the original reviews."""
import json
import uuid
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select, update

from service import auth, database as db, research, voc
from service.app import create_app

ORIGIN = "https://preview.test"


def test_voc_priorities_and_context(test_database_url, tmp_path, acknowledge_release):
    app = create_app(test_database_url, ORIGIN)
    engine = app.state.engine
    db.initialize(engine)
    uid, passwd = str(uuid.uuid4()), "test-only-voc-321"
    records = [
        {"id":"1", "item_id":"321", "rating":1, "text":"Poor quality. Broken lid.", "date":"2026-11-05"},
        {"id":"2", "item_id":"456", "rating":4, "text":"Good size but the lid leaks.", "date":"2026-11-08"},
        {"id":"3", "item_id":"321", "rating":3, "text":"Poor quality."},
        {"id":"4", "item_id":"321", "rating":2, "text":"The instruction booklet was difficult to read."},
        {"id":"5", "item_id":"321", "rating":1, "text":"The price was too expensive."},
    ]
    with engine.begin() as conn:
        conn.execute(db.users.insert().values(id=uid, username="owner", role="admin", enabled=True,
            password_hash=auth.hash_password(passwd), created_at=auth.now(), settings=research.DEFAULTS))
        for host, title in [("www.walmart.com", "Tumbler with handle"), ("business.walmart.com", "Different report")]:
            data = {"product":{"name":title},"reviews":records}
            report = voc.import_files(conn, uid, {"item_id":"321","host":host,
                "files":[{"name":"sample.json","content":json.dumps(data)}]})
            if host == "www.walmart.com":
                consumer = report["id"]
        table = db.voc_reviews
        where = (table.c.job_id == consumer, table.c.review_id == "2")
        row = conn.execute(select(table.c.data).where(*where)).scalar_one()
        analysis = {"method":"ai", "tags":[dict(label="质量 / 耐用性", dimension="功能价值",
            sentiment="negative", evidence="the lid leaks")]}
        conn.execute(update(table).where(*where).values(data={**row,"analysis":analysis}))

    def route_request(route):
        req = route.request
        if urlsplit(req.url).netloc != "preview.test":
            route.abort()
            return
        result = api.request(req.method, req.url, content=req.post_data_buffer,
                             headers=req.all_headers(), follow_redirects=False)
        route.fulfill(status=result.status_code, headers=dict(result.headers), body=result.content)

    with TestClient(app,base_url=ORIGIN) as api, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width":1280, "height":840})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", route_request)
        page.goto(ORIGIN+"/login")
        page.locator("#username").fill("owner")
        page.locator("#password").fill(passwd)
        page.get_by_role("button", name="登录", exact=True).click()
        acknowledge_release(page)

        def enter(item):
            page.evaluate("item => vocView.prefill(item, 'www.walmart.com')", item)
            page.locator('[data-view="voc"]').click()

        enter("321")
        expect(page.locator("#voc-history")).to_have_value(consumer)
        expect(page.locator("#voc-result-title")).to_have_text("Tumbler with handle")
        expect(page.locator(".voc-ai-data")).to_contain_text("1 / 5")
        expect(page.locator("#voc-setup")).to_be_hidden()
        expect(page.locator(".voc-excerpt")).to_have_count(2)
        page.screenshot(path=str(tmp_path/"voc-priorities.png"))
        page.locator("#voc-topic-method").select_option("ai")
        expect(page.locator(".voc-excerpt")).to_have_count(1)
        page.locator(".voc-excerpt").click()
        expect(page.locator("#modal-body")).to_contain_text("Good size but the lid leaks.")
        page.keyboard.press("Escape")
        page.locator("#voc-topic-toggle").click()
        expect(page.locator("#voc-topic-toggle")).to_have_text("撤销复核")
        page.locator("#voc-topic-all").click()
        expect(page.locator("#voc-review-count")).to_contain_text("1 条匹配评论")
        expect(page.locator("#voc-method")).to_have_value("ai")
        assert "method=ai" in page.locator('[data-export="csv"]').get_attribute("href")
        page.locator('[data-voc-tab="overview"]').click()
        page.locator("#voc-scope").select_option("current")
        expect(page.locator("#voc-topic-toggle")).to_have_text("标记已复核")
        page.locator("#voc-scope").select_option("all")
        expect(page.locator("#voc-topic-toggle")).to_have_text("撤销复核")
        page.set_viewport_size({"width":390,"height":860})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
        page.locator("#voc-topics [data-voc-topic]").nth(1).click()
        expect(page.locator(".voc-excerpt")).to_have_count(1)
        page.set_viewport_size({"width":1280,"height":900})
        page.locator('[data-view="product"]').click()
        enter("999")
        expect(page.locator("#voc-progress")).to_contain_text("当前商品暂无报告")
        expect(page.locator("#voc-item")).to_have_value("999")
        expect(page.locator("#voc-history")).to_have_value("")
        expect(page.locator("#voc-results")).to_be_hidden()
        expect(page.locator("#voc-setup")).to_be_visible()
        assert not errors
        browser.close()
