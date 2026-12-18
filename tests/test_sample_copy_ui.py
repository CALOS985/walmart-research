"""Verify the public examples in the UI and the authenticated download."""
from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard


def test_sample_query_and_csv_template(dashboard):
    p = dashboard
    expected = "\ufeffkeyword\nsofa\nsectional sofa\n".encode("utf-8")
    p.locator('[data-view="keywords"]').click()
    with p.expect_download() as download:
        p.locator('a[href="/api/template"]').first.click()
    assert download.value.path().read_bytes() == expected
    response = p.request.get(p.url.rsplit("/", 1)[0] + "/api/template")
    assert response.ok and response.body() == expected
    p.locator('[data-view="agent"]').click()
    field = p.locator("#agent-input")
    expect(field).to_have_attribute("placeholder", "输入关键词或 Item ID，例如「分析沙发近 30 天的价格走势」")
    expect(field).to_have_value("")
