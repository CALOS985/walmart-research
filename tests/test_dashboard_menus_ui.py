"""Exercise the real dashboard with a disposable user and no live collection."""
import uuid

import pytest
from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from test_wfs_ui import running_server


@pytest.fixture
def dashboard(test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        user_id, password = str(uuid.uuid4()), str(uuid.uuid4())
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=user_id, username="tester", role="admin", enabled=True, created_at=auth.now(),
                password_hash=auth.hash_password(password), settings=research.DEFAULTS))
            research.ensure_keyword(conn, user_id, "table")
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, has_touch=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin + "/login")
        page.locator("#username").fill("tester")
        page.locator("#password").fill(password)
        page.get_by_role("button", name="登录", exact=True).click()
        acknowledge_release(page)
        expect(page.locator("#keyword-query")).to_be_visible()
        yield page
        browser.close()
        assert not errors, errors


def test_top100_dismiss_preserves_selection_and_focus(dashboard):
    page = dashboard
    page.locator('[data-view="top100"]').click()
    trigger = page.locator("#top100-batch-presets summary")
    menu = page.locator(".top100-batch-menu")
    choices = page.locator("#top100-batch-choices")
    trigger.click()
    choices.get_by_label("top100", exact=True).check()
    choices.get_by_label("top-100-tech", exact=True).check()
    expect(menu).to_be_visible()
    # A blank, non-focusable area must dismiss the floating menu.
    page.locator(".top100-batch").click(position={"x": 8, "y": 8})
    expect(menu).to_be_hidden(timeout=1200)
    expect(page.locator(".top100-queue-title")).to_have_text(["top100", "top-100-tech"])
    trigger.click()
    expect(choices.locator("input:checked")).to_have_count(2)
    expect(menu.get_by_role("status")).to_contain_text("已选 2")
    page.locator("#top100-select-all").click()
    expect(menu).to_be_visible()
    page.locator("#top100-deselect-all").click()
    expect(choices.locator("input:checked")).to_have_count(0)
    page.locator("#top100-new-preset").click()
    editor = page.get_by_role("dialog", name="新增个人预设")
    expect(editor.get_by_label("榜单名称")).to_be_focused()
    page.keyboard.press("Escape")
    expect(editor).to_be_hidden()
    expect(menu).to_be_visible()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()
    page.keyboard.press("Enter")
    menu.get_by_role("button", name="完成", exact=True).click()
    expect(trigger).to_be_focused()
    expect(menu).to_be_hidden()
    trigger.press("Space")
    page.keyboard.press("Shift+Tab")
    expect(menu).to_be_hidden()
    trigger.click()
    # When the panel opens upward it overlaps the left half of this field.
    url = page.locator("#top100-url")
    url.click(position={"x": url.bounding_box()["width"] - 20, "y": 12})
    expect(menu).to_be_hidden()
    expect(url).to_be_focused()


def test_top100_touch_small_viewport(dashboard):
    page = dashboard
    page.set_viewport_size({"width": 375, "height": 640})
    page.locator('[data-view="top100"]').tap()
    trigger = page.locator("#top100-batch-presets summary")
    menu = page.locator(".top100-batch-menu")
    trigger.evaluate("el => el.scrollIntoView({block:'end'})")
    trigger.tap()
    expect(menu).to_be_visible()
    expect(menu).to_be_in_viewport(ratio=0.99, timeout=1500)
    page.locator("#top100-batch-choices").get_by_text("top-100-tech", exact=True).tap()
    expect(menu).to_be_visible()
    trigger.tap()
    expect(menu).to_be_hidden()
    trigger.tap()
    page.locator(".top100-batch").tap(position={"x": 6, "y": 6})
    expect(menu).to_be_hidden()
    expect(page.locator(".top100-queue-title")).to_have_text("top-100-tech")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def test_export_dismiss_does_not_collapse_inline_sections(dashboard):
    page = dashboard
    page.locator('[data-view="ads"]').click()
    trigger = page.locator(".campaign-export summary")
    menu = page.locator(".campaign-export > div")
    fields = page.locator(".campaign-fields[open]").first
    expect(fields).to_be_visible()
    trigger.click()
    page.locator("#page-title").click()
    expect(menu).to_be_hidden(timeout=1200)
    trigger.click()
    page.keyboard.press("Tab")
    expect(menu.get_by_role("button", name="导出 CSV")).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(trigger).to_be_focused()
    trigger.click()
    page.locator('[data-view="wfs"]').click()
    page.locator('[data-view="ads"]').click()
    expect(menu).to_be_hidden()
    expect(fields).to_be_visible()


def test_schedule_fields_and_import_validation(dashboard):
    page = dashboard
    page.locator('[data-view="keywords"]').click()
    page.locator("[data-schedule]").first.click()
    kind = page.locator("#schedule-kind")
    day, hours = page.locator("#schedule-time"), page.locator("#schedule-hours")
    expect(kind).to_have_value("off")
    expect(day).to_be_hidden(timeout=1200)
    expect(hours).to_be_hidden()
    kind.select_option("daily")
    expect(day).to_be_visible()
    expect(hours).to_be_hidden()
    kind.select_option("interval")
    expect(day).to_be_hidden()
    expect(hours).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("#keyword-upload").click()
    page.locator("#upload-submit").click()
    alert = page.locator("#modal").get_by_role("alert")
    expect(alert).to_have_text("请先选择文件")
    expect(alert).to_be_in_viewport()
    page.locator('[data-import="pages"]').click()
    expect(alert).to_be_hidden()


def test_dashboard_layout_and_floating_controls(dashboard):
    """Catch CSS that exposes hidden fields or turns an inline disclosure into an undismissable menu."""
    page = dashboard
    views = {
        "overview": "#keyword-query", "product": "#item-input", "top100": "#top100-url",
        "voc": "#voc-history", "ads": ".campaign-toolbar", "wfs": "#wfs-example",
        "keywords": "#keyword-text", "jobs": "#refresh-jobs", "settings": "#setting-site_host",
        "help": "#view-content h3",
    }
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 840})
        for view, marker in views.items():
            link = page.locator(f'a[data-view="{view}"]')
            expect(link).to_have_attribute("href", "/" + view)
            link.click()
            expect(page.locator(marker).first).to_be_attached()
            expect(link).to_have_attribute("aria-current", "page")
            assert page.evaluate("location.pathname") == "/" + view
            assert link.get_attribute("aria-label") in page.title()
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (view, width)
            exposed = page.locator("[hidden]").evaluate_all("""els => els.filter(el =>
                el.offsetWidth && el.offsetHeight && getComputedStyle(el).visibility !== 'hidden'
            ).map(el => el.id || el.className || el.tagName)""")
            assert not exposed, (view, width, exposed)
            for details in page.locator("details:visible").all():
                floating = details.evaluate("""el => Array.from(el.children).some(child =>
                    child.tagName !== 'SUMMARY' && ['absolute','fixed'].includes(getComputedStyle(child).position)
                )""")
                if floating:
                    summary = details.locator(":scope > summary")
                    summary.click()
                    expect(details).to_have_js_property("open", True)
                    page.locator("#main").click(position={"x": 2, "y": 6})
                    expect(details).to_have_js_property("open", False)
