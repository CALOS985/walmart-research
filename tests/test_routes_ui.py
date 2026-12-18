"""Real browser navigation on an isolated account with local test data."""
import re
import uuid
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from test_dashboard_menus_ui import dashboard
from test_server import page as search_page
from test_wfs_ui import running_server


def test_history_refresh_and_modified_clicks(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    expect(page).to_have_url(origin + "/overview")
    page.evaluate("window.originalDocument = true")
    voc = page.locator('a[data-view="voc"]')
    settings = page.locator('a[data-view="settings"]')
    voc.click()
    expect(page.locator("#voc-history")).to_be_attached()
    expect(page).to_have_url(origin + "/voc")
    expect(page).to_have_title(re.compile("商品评论 VOC"))
    settings.click()
    expect(page.locator("#setting-site_host")).to_be_visible()
    expect(page).to_have_url(origin + "/settings")
    inventory = page.locator("#setting-fetch_inventory")
    unsaved = not inventory.is_checked()
    inventory.set_checked(unsaved)
    settings.click()
    assert inventory.is_checked() == unsaved
    page.go_back()
    expect(page).to_have_url(origin + "/voc")
    expect(page.locator("#voc-history")).to_be_attached()
    expect(voc).to_have_attribute("aria-current", "page")
    page.go_forward()
    expect(page).to_have_url(origin + "/settings")
    expect(settings).to_have_attribute("aria-current", "page")
    expect(page.locator("#setting-site_host")).to_be_visible()
    assert page.evaluate("window.originalDocument") is True

    page.reload()
    expect(page.locator("#setting-site_host")).to_be_visible()
    expect(page).to_have_title(re.compile("采集设置"))
    with page.context.expect_page(timeout=5000) as opened:
        voc.click(modifiers=["ControlOrMeta"])
    tab = opened.value
    expect(tab).to_have_url(origin + "/voc")
    expect(tab.locator("#voc-history")).to_be_attached()
    expect(page).to_have_url(origin + "/settings")
    tab.close()
    for legacy in ("/", "/dashboard.html"):
        page.goto(origin + legacy)
        expect(page).to_have_url(origin + "/overview")
        expect(page.locator("#keyword-query")).to_be_visible()


def test_product_links_queries_and_history(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]
    saved = page.request.post(origin + "/api/pages/import", headers={"Origin": origin, "X-CSRF-Token": csrf},
                              data={"pages": [search_page(keyword="table", maximum=1, ids=("123", "456"))]})
    assert saved.ok, saved.text()
    page.reload()
    expect(page.locator("a#focus-product")).to_have_attribute("href", "/product/123")
    row_link = page.locator('a[data-detail="123"]')
    expect(row_link).to_have_attribute("href", "/product/123")
    row_link.click()
    expect(page).to_have_url(origin + "/product/123")
    expect(page.get_by_role("heading", name="Test product 123")).to_be_visible()
    expect(page).to_have_title(re.compile("产品追踪"))
    entry = page.locator("#item-input")
    entry.fill("https://www.walmart.com/ip/sample/456?tracking=ignored")
    entry.press("Enter")
    expect(page).to_have_url(origin + "/product/456")
    expect(page.get_by_role("heading", name="Test product 456")).to_be_visible()
    # Exercise both clipboard outcomes without touching the machine clipboard.
    copy = page.locator("#copy-product-link")
    page.evaluate("""() => {
        Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async value => { window.copied = value }
        }})
    }""")
    copy.click()
    assert page.evaluate("window.copied") == origin + "/product/456"
    page.evaluate("""() => {
        navigator.clipboard.writeText = async () => { throw new DOMException('Denied', 'NotAllowedError') }
    }""")
    copy.click()
    fallback = page.locator("#share-product-url")
    expect(fallback).to_be_visible()
    expect(fallback).to_have_value(origin + "/product/456")
    expect(fallback).to_have_js_property("readOnly", True)
    page.go_back()
    expect(fallback).to_be_hidden()
    expect(page).to_have_url(origin + "/product/123")
    expect(entry).to_have_value("123")
    expect(page.get_by_role("heading", name="Test product 123")).to_be_visible()
    page.go_forward()
    expect(page).to_have_url(origin + "/product/456")
    expect(entry).to_have_value("456")
    page.reload()
    expect(entry).to_have_value("456")
    expect(page.get_by_role("heading", name="Test product 456")).to_be_visible()
    page.locator('a[data-view="product"]').click()
    expect(page).to_have_url(origin + "/product")
    expect(entry).to_have_value("")
    expect(copy).to_have_count(0)
    page.go_back()
    expect(page.get_by_role("heading", name="Test product 456")).to_be_visible()


def test_admin_routes_history_and_direct_reload(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    page.locator("#admin-link").click()
    expect(page).to_have_url(origin + "/admin")
    expect(page.locator("#user-filter")).to_be_visible()
    audit = page.locator("a#audit-tab")
    expect(audit).to_have_attribute("href", "/admin/logs")
    expect(page.locator("a#users-tab")).to_have_attribute("href", "/admin")
    audit.click()
    log = page.locator("#admin-content h2")
    expect(page).to_have_url(origin + "/admin/logs")
    expect(log).to_have_text("管理操作记录")
    expect(page).to_have_title(re.compile("管理操作记录"))
    expect(audit).to_have_attribute("aria-current", "page")
    page.go_back()
    expect(page).to_have_url(origin + "/admin")
    expect(page.locator("#user-filter")).to_be_visible()
    expect(page).to_have_title(re.compile("用户与使用权"))
    page.go_forward()
    expect(page).to_have_url(origin + "/admin/logs")
    expect(log).to_have_text("管理操作记录")
    page.reload()
    expect(log).to_have_text("管理操作记录")
    expect(audit).to_have_attribute("aria-current", "page")


def test_direct_link_after_login_and_invalid_return_target(test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        uid, password = str(uuid.uuid4()), str(uuid.uuid4())
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=uid, username="tester", role="user", enabled=True, created_at=auth.now(),
                password_hash=auth.hash_password(password), settings=research.DEFAULTS))
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()

            def login():
                page.locator("#username").fill("tester")
                page.locator("#password").fill(password)
                page.locator("#auth-submit").click()

            page.goto(origin + "/product/123")
            redirect = urlsplit(page.url)
            assert redirect.path == "/login"
            assert parse_qs(redirect.query) == {"next": ["/product/123"]}
            login()
            acknowledge_release(page)
            expect(page).to_have_url(origin + "/product/123")
            expect(page.locator("#item-input")).to_have_value("123")
            expect(page.get_by_role("heading", name="还没有这个产品的观测数据")).to_be_visible()
            expect(page.locator("#admin-link")).to_be_hidden()
            page.locator('a[data-view="product"]').click()
            expect(page).to_have_url(origin + "/product")
            expect(page.locator("#item-input")).to_have_value("")
            expect(page.get_by_role("heading", name="输入 Item ID 开始追踪")).to_be_visible()
            page.locator("#logout").click()
            expect(page).to_have_url(origin + "/login")
            page.goto(origin + "/login?next=%2Fapi%2Fstate")
            login()
            expect(page).to_have_url(origin + "/overview")
            expect(page.locator("#keyword-query")).to_be_visible()
        finally:
            browser.close()
