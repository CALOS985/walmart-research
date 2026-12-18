import uuid

from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from test_wfs_ui import running_server


def test_dashboard_sidebar_symbols_and_compact_navigation(tmp_path, test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=str(uuid.uuid4()), username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("sidebar-test-password!"), created_at=auth.now(),
                settings=research.DEFAULTS,
            ))
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        try:
            page.goto(origin + "/login")
            page.locator("#username").fill("owner")
            page.locator("#password").fill("sidebar-test-password!")
            with page.expect_response(lambda response: response.url.endswith("/assets/sidebar-icons.svg")) as asset:
                page.get_by_role("button", name="登录", exact=True).click()
            assert asset.value.ok
            acknowledge_release(page)
            sidebar = page.locator(".dashboard-sidebar")
            icons = sidebar.locator("a[data-view] svg")
            expect(icons).to_have_count(16)
            expect(sidebar.get_by_role("link", name="报告中心")).to_have_attribute("href", "/reports")
            expect(sidebar.get_by_role("link", name="经营简报")).to_have_attribute("href", "/briefing")
            expect(sidebar.get_by_role("link", name="多竞品 VOC")).to_have_attribute("href", "/voc-compare")
            expect(sidebar.get_by_role("link", name="竞品对比")).to_have_attribute("href", "/compare")
            expect(sidebar.get_by_role("link", name="智能选品")).to_have_attribute("href", "/opportunities")
            expect(sidebar.get_by_role("link", name="关键词总览")).to_have_attribute("aria-current", "page")
            # An external <use> may keep its CSS size even if the symbol cannot load.
            page.wait_for_function("""() => [...document.querySelectorAll('.dashboard-sidebar .nav-icon')]
                .every(icon => icon.getBBox().width > 0 && icon.getBBox().height > 0)""")
            references = icons.evaluate_all("icons => icons.map(icon => icon.querySelector('use').getAttribute('href'))")
            assert len(set(references)) == 16
            assert icons.evaluate_all("icons => icons.every(icon => icon.getAttribute('aria-hidden') === 'true')")

            sidebar.get_by_role("link", name="广告情景测算").click()
            expect(page.get_by_role("heading", name="广告情景测算")).to_be_visible()
            expect(sidebar.locator('[aria-current="page"]')).to_have_count(1)
            expect(sidebar.get_by_role("link", name="广告情景测算")).to_have_attribute("aria-current", "page")
            expect(sidebar.get_by_role("link", name="广告情景测算").locator("svg")).to_have_css("color", "rgb(239, 185, 73)")
            page.screenshot(path=str(tmp_path / "sidebar-desktop.png"))

            page.set_viewport_size({"width": 390, "height": 620})
            settings = sidebar.get_by_role("link", name="采集设置")
            expect(settings.locator(".nav-label")).to_be_hidden()
            helper = sidebar.get_by_role("link", name="使用与统计口径")
            helper.focus()
            page.keyboard.press("Enter")
            expect(helper).to_have_attribute("aria-current", "page")
            expect(page.locator("#breadcrumb")).to_have_text("使用与统计口径")
            assert sidebar.evaluate("node => node.scrollTop > 0")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(tmp_path / "sidebar-mobile.png"))
        finally:
            browser.close()
