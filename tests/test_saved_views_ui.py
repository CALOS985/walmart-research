"""Per-account table rules are applied to the currently loaded rows."""
from playwright.sync_api import expect
from service import top100
from test_dashboard_menus_ui import dashboard
from test_server import page as search_page


def send_to(page):
    page.set_default_timeout(5500)
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]

    def send(path, data):
        response = page.request.post(origin + "/api/" + path, data=data,
                                     headers={"Origin": origin, "X-CSRF-Token": csrf})
        assert response.ok, response.text()
        return response.json()
    return send


def test_view_changes_columns_filter_sort_and_restores_rules_for_new_snapshot(dashboard):
    page = dashboard
    post = send_to(page)

    def seed(prices):
        sample = search_page(maximum=1, keyword="table", ids=("101", "102", "103", "104"))
        for item, price in zip(sample["rows"], prices):
            item.update(price=price)
        post("pages/import", {"pages": [sample]})
        page.reload()

    seed([80, 20, 60, 50])
    table = page.locator("#product-table")
    products = table.locator("tbody [data-detail]")
    expect(products).to_have_count(4)
    page.locator("#table-search").fill("Test")
    page.locator("[data-sv-filters]").click()
    form = page.locator("#sv-editor")
    form.locator('[name="rank"]').fill("2")
    form.locator('[name="max"]').fill("90")
    form.locator('[name="min"]').fill("100")
    form.locator('[name="sort"]').select_option("price")
    form.locator('[name="column"][value="7"]').uncheck()
    form.locator("[type=submit]").click()
    expect(form).to_be_visible()
    form.locator('[name="min"]').fill("0")
    form.locator("[type=submit]").click()
    expect(products).to_have_count(2)
    expect(products.nth(0)).to_have_attribute("data-detail", "103")
    expect(products.nth(1)).to_have_attribute("data-detail", "101")
    expect(table.locator("th:nth-child(7)")).to_be_hidden()
    page.locator("[data-sv-edit]").click()
    form.locator('[name="view_name"]').fill("桌子 · 自然前 2")
    form.locator("[type=submit]").click()
    expect(form).to_be_hidden()
    seed([99, 25, 60, 40])
    picker = page.locator("[data-sv-picker]")
    expect(picker.locator("option:checked")).to_have_text("桌子 · 自然前 2")
    expect(products).to_have_count(1)
    expect(products).to_have_attribute("data-detail", "103")
    expect(table.locator("th:nth-child(7)")).to_be_hidden()
    expect(page.locator("#table-search")).to_have_value("Test")
    page.locator("[data-sv-reset]").click()
    expect(products).to_have_count(4)
    expect(table.locator("th:nth-child(7)")).to_be_visible()
    expect(page.locator("#table-search")).to_have_value("")
    picker.select_option(label="桌子 · 自然前 2")
    page.locator("[data-sv-edit]").click()
    form.locator('[name="max"]').fill("110")
    form.locator('[name="view_name"]').fill("自然排名")
    form.locator("[type=submit]").click()
    expect(picker.locator("option:checked")).to_have_text("自然排名")
    expect(products).to_have_count(2)
    page.locator("[data-sv-edit]").click()
    form.locator("[data-sv-delete]").click()
    page.locator("[data-sv-confirm]").click()
    expect(picker.locator("option")).to_have_count(1)
    expect(products).to_have_count(4)


def test_view_top100_is_independent_and_reads_live_watch_groups(dashboard):
    page = dashboard
    post = send_to(page)
    client = "test-top100-savedviews"
    post("watch", dict(action="save", item_id="101", kind="rival", group="落地灯", site_host="www.walmart.com"))
    post("top100/jobs", dict(url=top100.DEFAULT_URL, detail_enabled=False))
    job = post("browser/next", dict(client_id=client, top100=True))
    work = job["reads"][0]
    rows = [dict(itemId=i, title="Floor "+i, priceText="$19.99") for i in ("101", "102", "103")]
    post("browser/top100-results", dict(client_id=client, run_id=job["run_id"], results=[
        dict(seq=work["seq"], status="ready", url=work["url"], data=dict(page=1, maxPage=1, items=rows))]))
    page.locator("[data-view=top100]").click()
    table = page.locator("#top100-results")
    expect(table.locator("tbody tr")).to_have_count(3)
    page.locator("#top100-scope").select_option("all")
    page.locator("#top100-search").fill("Floor")
    page.locator("[data-sv-edit]").click()
    form = page.locator("#sv-editor")
    form.locator('[name="view_name"]').fill("竞品")
    form.locator('[name="kind"]').select_option("rival")
    form.locator('[name="group"]').select_option("落地灯")
    form.locator('[name="column"][value="6"]').uncheck()
    form.locator("[type=submit]").click()
    expect(table.locator("tbody tr")).to_have_count(1)
    expect(table).to_contain_text("Floor 101")
    expect(table.locator("th:nth-child(6)")).to_be_hidden()
    page.locator("#top100-stock-all").click()
    expect(page.locator("#top100-stock-selected")).to_have_text("刷新选中（1）")
    page.locator("[data-sv-reset]").click()
    expect(table.locator("tbody tr")).to_have_count(3)
    expect(page.locator("#top100-stock-selected")).to_have_text("刷新选中（0）")
    page.locator("[data-sv-picker]").select_option(label="竞品")
    expect(table.locator("tbody tr")).to_have_count(1)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator(".sv-bar").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    page.locator("[data-view=overview]").click()
    expect(page.locator("[data-sv-picker] option")).to_have_count(1)
    page.locator("[data-view=top100]").click()
    expect(page.locator("#top100-search")).to_have_value("Floor")
    expect(page.locator("#top100-scope")).to_have_value("all")
    expect(table.locator("tbody tr")).to_have_count(1)
    table.locator("[data-watch-item='101']").click()
    page.locator("#watch-remove").click()
    page.locator("#watch-remove").click()
    expect(table).to_contain_text("没有匹配的商品")
