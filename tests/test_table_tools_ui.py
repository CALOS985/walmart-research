"""Exercise sticky columns, drag handles, layout persistence and cross-page actions."""
from zipfile import ZipFile
from playwright.sync_api import expect

from service import top100
from test_dashboard_menus_ui import dashboard
from test_saved_views_ui import send_to
from test_server import page as search_page


def listings(p):
    post = send_to(p)
    data = search_page(maximum=1, keyword="table", ids=tuple(str(i) for i in range(100, 132)))
    for i, row in enumerate(data["rows"]):
        row.update(name=f"Arched Console Table {i} with Power Outlet and Charging Station, Walnut Finish",
                   price=49+i, order_limit=4123+i, review_count=6254)
    post("pages/import", {"pages":[data]})
    p.reload()
    p.wait_for_selector("#product-table th .tt-grip")


def width(node):
    return round(node.bounding_box()["width"])


def test_resize_freeze_view_filter_and_mobile_cards(dashboard):
    p = dashboard
    listings(p)
    root = p.locator("#product-table")
    area = root.locator(".table-scroll")
    product = root.locator("th").nth(3)
    grip = product.get_by_role("separator")
    area.scroll_into_view_if_needed()
    before = width(product)
    pos = grip.bounding_box()
    x, y = pos["x"]+4, pos["y"]+8
    p.mouse.move(x, y)
    p.mouse.down()
    p.mouse.move(x+87, y, steps=8)
    p.mouse.up()
    assert width(product) == before+87
    p.reload()
    expect(grip).to_have_attribute("aria-valuenow", str(before+87))
    grip.press("ArrowLeft")
    assert width(product) == before+77
    grip.dblclick()
    assert width(product) == before
    expect(root.locator("[data-tt-reset]")).to_be_disabled()
    p.set_viewport_size(dict(width=854,height=740))
    area.scroll_into_view_if_needed()
    area.evaluate("el=>el.scrollTo(600,440)")
    p.wait_for_function("document.querySelector('#product-table .table-scroll').scrollTop>300")
    bounds, head = area.bounding_box(), product.bounding_box()
    assert abs(head["y"] - bounds["y"]) < 2
    assert abs(head["x"] - bounds["x"] - width(root.locator("th").first)) < 2
    last = root.locator("td.product-actions").first
    assert abs(last.bounding_box()["x"]+width(last)-bounds["x"]-bounds["width"]) < 20
    assert head["x"]+head["width"] < last.bounding_box()["x"]
    root.locator("[data-tt-freeze]").click()
    expect(last).to_have_css("position","static")
    p.reload()
    expect(root.locator("[data-tt-freeze]")).to_have_attribute("aria-pressed","false")
    root.locator("[data-tt-freeze]").click()
    p.locator("[data-sv-filters]").click()
    p.locator('#sv-editor [name="column"][value="7"]').uncheck()
    p.locator('#sv-editor [type=submit]').click()
    expect(root.locator("th").nth(6)).to_be_hidden()
    p.set_viewport_size(dict(width=390,height=780))
    expect(grip).to_be_hidden()
    expect(root.locator("tbody tr").first).to_have_css("display","grid")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.set_viewport_size(dict(width=1440,height=860))
    expect(grip).to_be_visible()
    grip.press("ArrowRight")
    root.locator("[data-tt-reset]").click()
    expect(root.locator("[data-tt-reset]")).to_be_disabled()
    expect(root.locator("th").nth(6)).to_be_hidden()


def test_top100_bulk_bar_and_tracking_controls(dashboard):
    p = dashboard
    post = send_to(p)
    client = "test-top100-tools"
    post("top100/jobs",dict(url=top100.DEFAULT_URL,detail_enabled=False))
    job=post("browser/next",dict(client_id=client,top100=True))
    work=job["reads"][0]
    items=[dict(itemId=str(i),title=f"Mini Floor Lamp {i}",priceText="$199.99") for i in range(101,125)]
    post("browser/top100-results",dict(client_id=client,run_id=job["run_id"],results=[
        dict(seq=work["seq"],status="ready",url=work["url"],
             data=dict(page=1,maxPage=1,actualSort="best_seller",actualZip="90060",items=items))]))
    p.locator('[data-view="top100"]').click()
    actions=p.locator("#top100-results .tt-selected")
    p.locator("[data-top-stock='101']").check()
    expect(actions).to_contain_text("已选 1 件")
    p.locator("#top100-next").click()
    p.locator("[data-top-stock='121']").check()
    expect(actions).to_contain_text("已选 2 件")
    p.locator("#top100-search").fill("121")
    expect(actions).to_contain_text("含 1 件已被筛选隐藏")
    actions.locator("[data-tt-action=clear]").click()
    expect(actions).to_be_hidden()
    expect(p.locator("#top100-stock-selected")).to_be_disabled()
    p.locator("#top100-search").clear()
    p.locator("#top100-stock-page").check()
    expect(actions.locator("[data-tt-action=compare]")).to_be_disabled()
    for size in (820,390,320):
        p.set_viewport_size(dict(width=size,height=740))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.set_viewport_size(dict(width=1240,height=850))
    p.locator("[data-view=keywords]").click()
    expect(p.locator("#keyword-list th").first.get_by_role("separator")).to_be_visible()
    expect(p.locator("#keyword-list td").last).to_have_css("position","sticky")
    p.locator("[data-view=jobs]").click()
    expect(p.locator("#view-content th").last.get_by_role("separator")).to_be_visible()


def test_product_batch_uses_all_selected_ids_without_refetch(dashboard):
    p=dashboard
    listings(p)
    bar=p.locator("#product-table .tt-selected")
    expect(bar).to_contain_text("已选 5 件")
    area=p.locator("#product-table .table-scroll")
    p.locator("[data-compare='117']").check()
    expect(bar).to_contain_text("已选 6 件")
    assert area.evaluate("el=>el.scrollTop") > 300
    expect(bar.locator("[data-tt-action=voc]")).to_be_disabled()
    p.locator("#table-next").click()
    expect(bar).to_contain_text("本页显示 0 件")
    assert area.evaluate("el=>el.scrollTop") == 0
    with p.expect_download() as download:
        bar.locator("[data-tt-action=export]").click()
    with ZipFile(download.value.path()) as file:
        body=file.read("xl/worksheets/sheet1.xml").decode()
        assert body.count("<row ")==7 and "Arched Console Table 17 " in body
        assert "Arched Console Table 6 " not in body
    p.locator("#table-prev").click()
    p.locator("[data-compare='117']").uncheck()
    expect(bar).to_contain_text("已选 5 件")
    with p.expect_response(lambda r: "/api/voc-compare?" in r.url) as req:
        bar.locator("[data-tt-action=voc]").click()
    assert "items=100%2C101%2C102%2C103%2C104" in req.value.url and req.value.ok
