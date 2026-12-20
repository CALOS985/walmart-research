"""Read the same local keyword history and chart in both interface languages."""
from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard
from test_server import page as search_page


def test_dashboard_language_keeps_research_data_and_current_route(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]
    sample = search_page(keyword="table", maximum=1, ids=("123",))
    sample["rows"][0]["name"] = "库存参考 · 价格 · Rank"
    response = page.request.post(origin + "/api/pages/import", headers={"Origin": origin, "X-CSRF-Token": csrf},
                                 data={"pages": [sample]})
    assert response.ok, response.text()
    page.reload()
    name = page.locator("#product-table .product-cell strong").first
    expect(name).to_have_text(sample["rows"][0]["name"])
    expect(page.locator("#page-title")).to_have_text("关键词总览")
    page.locator("#desk-language").click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#page-title")).to_have_text("Keyword overview")
    expect(page.locator(".overview-kpis")).to_contain_text("Average price")
    expect(page.locator("#keyword-select option:checked")).to_have_text("table")
    expect(name).to_have_text(sample["rows"][0]["name"])
    expect(page.locator("#watch-hub h2")).to_have_text("Watchlist")
    page.locator("#custom-period").click()
    expect(page.locator("#range-start")).to_have_accessible_name("Start date")
    page.get_by_role("button", name="Cancel", exact=True).click()
    page.get_by_role("button", name="Price", exact=True).click()
    expect(page.locator("#main-chart svg")).to_have_attribute("aria-label", "Price trend")
    expect(page.locator("#main-chart title").first).to_contain_text("$49.88")
    page.get_by_role("link", name="Product tracking", exact=True).click()
    expect(page.locator("#breadcrumb")).to_have_text("Product tracking")
    expect(page.locator("#desk-language")).to_have_attribute("href", "/product?lang=zh")
    page.locator("#desk-language").click()
    expect(page.locator("#page-title")).to_have_text("产品追踪")
    page.locator('[data-view="overview"]').click()
    expect(page.locator("#breadcrumb")).to_have_text("关键词总览")
    expect(name).to_have_text(sample["rows"][0]["name"])
    expect(page.locator("#main-chart title").first).to_contain_text("123")
