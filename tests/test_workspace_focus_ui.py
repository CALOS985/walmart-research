import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from test_wfs_ui import running_server


@pytest.fixture
def workspace(test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        uid, password = str(uuid.uuid4()), "focus-test-password!"
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=uid, username="tester", role="user", enabled=True, created_at=auth.now(),
                password_hash=auth.hash_password(password), settings=research.DEFAULTS,
            ))
            keyword, _ = research.ensure_keyword(conn, uid, "tumbler")
            rid, = research.enqueue(conn, uid, [keyword], research.DEFAULTS, source="import")
            run = research.save_search(conn, uid, rid, dict(
                kind="search", site_host=research.HOSTS[0], keyword="tumbler", sort="best_seller",
                page=1, max_page=1, zip_code="90060",
                rows=[dict(item_id="123456789", name="Travel tumbler", price=19)],
            ))
            research.finish(conn, uid, run, "completed")

        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.clock.install()
            page.goto(origin + "/login")
            page.locator("#username").fill("tester")
            page.locator("#password").fill(password)
            page.locator("#auth-submit").click()
            acknowledge_release(page)
            expect(page.locator("#main-chart")).to_be_visible()
            yield page
            assert not errors, errors
        finally:
            browser.close()


def test_product_draft_selection_and_view_scroll(workspace):
    page = workspace
    page.locator('[data-view="product"]').click()
    item = page.locator("#item-input")
    item.fill("123456789")
    item.press("Enter")
    product = page.get_by_role("heading", name="Travel tumbler")
    expect(product).to_be_visible()

    item.fill("draft-98765")
    item.evaluate("el => el.setSelectionRange(2, 7)")
    page.set_viewport_size({"width": 780, "height": 720})
    page.evaluate("() => new Promise(requestAnimationFrame)")
    page.clock.run_for(300)  # Include the dashboard resize debounce.
    assert item.input_value() == "draft-98765"
    expect(item).to_be_focused()
    assert item.evaluate("el => [el.selectionStart, el.selectionEnd]") == [2, 7]

    item.press("Enter")
    expect(page.locator("#toast")).to_contain_text("Item ID")
    with page.expect_request(lambda req: urlsplit(req.url).path == "/api/dashboard") as query:
        page.locator('[data-period="15d"]').click()
    assert parse_qs(urlsplit(query.value.url).query)["item_id"] == ["123456789"]
    expect(page.locator('[data-period="15d"]')).to_have_attribute("aria-pressed", "true")
    expect(product).to_be_visible()

    page.set_viewport_size({"width": 1280, "height": 720})
    page.evaluate("window.scrollTo(0, 600)")
    assert page.evaluate("window.scrollY") > 0
    page.locator('[data-view="ads"]').click()
    expect(page.locator(".campaign-toolbar")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0


def test_late_task_poll_keeps_dialog_closed_or_replaced(workspace):
    page = workspace
    page.locator('[data-view="jobs"]').click()
    details = page.get_by_role("dialog", name="采集任务详情")
    account = page.get_by_role("dialog", name="账号设置")
    for replace in (False, True):
        page.locator("[data-log]").click()
        expect(details).to_be_visible()
        # Hold one periodic refresh until the user closes or replaces the dialog.
        blocked = []
        page.route("**/api/runs/*", lambda route: blocked.append(route), times=1)
        with page.expect_request("**/api/runs/*", timeout=5000):
            page.clock.fast_forward(4100)
        if replace:
            page.locator("#modal-close").click()
            page.locator("#account-open").click()
            expect(account).to_be_visible()
        else:
            page.keyboard.press("Escape")
        expect(details).to_be_hidden()
        with page.expect_response("**/api/runs/*", timeout=5000) as response:
            blocked[0].continue_()
        assert response.value.json()["keyword"] == "tumbler"
        page.evaluate("() => new Promise(requestAnimationFrame)")
        assert not details.is_visible()
        if replace:
            expect(account).to_be_visible()
            page.keyboard.press("Escape")
        expect(page.locator("#modal")).to_be_hidden()
