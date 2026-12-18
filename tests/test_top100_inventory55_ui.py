"""Exercise TOP100 inventory refresh with an isolated local browser and synthetic snapshots."""
import json
import os
from zipfile import ZipFile
from pathlib import Path

from playwright.sync_api import expect

from service import top100
from test_dashboard_menus_ui import dashboard
from test_top100 import CLIENT


def test_top100_stock_controls_cross_page_and_exports(dashboard, monkeypatch):
    page = dashboard
    page.set_default_timeout(5000)
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]
    headers = {"Origin": origin, "X-CSRF-Token": csrf}
    page.evaluate("""() => {
        browserCollector.requireForQuery = async () => {};
        browserCollector.wake = () => {};
    }""")

    def send(path, data):
        response = page.request.post(origin + "/api/" + path, headers=headers, data=data)
        assert response.ok, response.text()
        return response.json()

    stamp = ["2025-12-09T04:00:00.000Z"]
    monkeypatch.setattr(top100, "now", lambda: stamp[0])
    run = send("top100/jobs", {"url": top100.DEFAULT_URL, "workers": 1})
    path = "top100/jobs/" + run["id"]

    def submit(data):
        item, = send("browser/next", {"client_id": CLIENT, "top100": True})["reads"]
        if "itemId" in data:
            assert item["item_id"] == data["itemId"]
        return send("browser/top100-results", {"client_id": CLIENT, "run_id": run["id"],
            "results": [dict(seq=item["seq"], url=item["url"], status="ready", data=data)]})

    assert submit(dict(page=1, maxPage=1, actualZip="90060", actualSort="best_seller",
        items=[dict(itemId=str(101+i), title=f"Dining Table {101+i}", price=39) for i in range(24)]))["action"] == "finished"
    send(path, {"action": "inventory", "mode": "selected", "item_ids": ["101", "102"]})
    submit(dict(itemId="101", actualZip="90060", orderLimit=0))
    submit(dict(itemId="102", actualZip="90060", orderLimit=36))
    page.locator('[data-view="top100"]').click()
    expect(page.locator("#top100-stock-stale")).to_have_text("刷新过期（2）")
    page.locator("#top100-stock-age").fill("48")
    page.locator("#top100-stock-page").check()
    selected = page.locator("#top100-stock-selected")
    expect(selected).to_have_text("刷新选中（20）")
    page.locator("#top100-stock-all").click()
    expect(selected).to_have_text("刷新选中（24）")
    page.locator("#top100-stock-clear").click()
    page.locator('[data-top-stock="101"]').check()
    assert page.locator("#top100-stock-page").evaluate("el=>el.indeterminate")
    page.locator("#top100-next").click()
    page.locator('[data-top-stock="121"]').check()
    expect(selected).to_have_text("刷新选中（2）")
    page.locator("#top100-search").fill("101")
    expect(page.locator("#top100-stock-hidden")).to_contain_text("含 1 件")
    selected.click()
    expect(page.locator("#top100-stop")).to_be_visible()
    stamp[0] = "2025-12-13T04:05:00.000Z"
    submit(dict(itemId="101", actualZip="95829", orderLimit=48))
    assert submit(dict(itemId="121", actualZip="95829", orderLimit=17))["action"] == "finished"
    page.evaluate("window.dispatchEvent(new Event('top100-change'))")
    expect(page.locator("#top100-stock-stale")).to_be_enabled()
    expect(page.locator("#top100-results")).to_contain_text("+48")
    expect(page.locator("#top100-results")).to_contain_text("90060 → 95829")
    expect(page.locator("#top100-results")).to_contain_text("2025/12/13 12:05")
    page.locator("#top100-search").fill("102")
    page.locator("#top100-stock-stale").click()
    expect(page.locator("#top100-stop")).to_be_visible()
    assert submit(dict(itemId="102", actualZip="90060", orderLimit=20))["action"] == "finished"
    page.evaluate("window.dispatchEvent(new Event('top100-change'))")
    expect(page.locator("#top100-results")).to_contain_text("−16")
    page.locator("#top100-search").clear()
    with page.expect_download() as download:
        page.locator('[data-top-export="json"]').click()
    data = json.loads(download.value.path().read_text(encoding="utf-8"))
    assert data[0]["库存地区对比"] == "跨邮编" and data[0]["上次有效库存参考"] == 0
    assert data[0]["库存参考变化量"] == 48 and data[1]["库存参考变化量"] == -16
    with page.expect_download() as report:
        page.locator('[data-top-export="xlsx"]').click()
    with ZipFile(report.value.path()) as workbook:
        sheet = workbook.read("xl/worksheets/sheet1.xml").decode()
        assert "库存参考变化量" in sheet and "跨邮编" in sheet and "<v>-16</v>" in sheet
    with page.expect_download() as csv:
        page.locator('[data-top-export="csv"]').click()
    cells = csv.value.path().read_text(encoding="utf-8-sig")
    assert "库存参考变化量" in cells and '"-16"' in cells
    for width in (1440, 390, 320):
        page.set_viewport_size(dict(width=width, height=800))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        if os.environ.get("STOCK_SCREEN"):
            page.locator(".top100-table").evaluate("el => el.scrollIntoView()")
            page.screenshot(path=str(Path(os.environ["STOCK_SCREEN"]) / f"stock-{width}.png"))
