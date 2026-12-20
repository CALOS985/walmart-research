import base64
import random
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit

import uvicorn
from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from service.app import create_app


@contextmanager
def running_server(database_url):
    with socket.socket() as listener:
        # On some hosts bind(0) can choose ports Chromium blocks (e.g. 1723 or 6000).
        # Keep the selected socket bound until Uvicorn takes it, even in parallel runs.
        for attempt in range(32):
            port = random.randrange(49152, 65536)
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError:
                if attempt == 31:
                    raise
        origin = f"http://127.0.0.1:{port}"
        app = create_app(database_url, origin)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            yield app, origin
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def test_wfs_dashboard_and_workbook_round_trip(tmp_path, test_database_url, acknowledge_release):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=str(uuid.uuid4()), username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("wfs-test-password!"), created_at=auth.now(),
                settings=research.DEFAULTS,
            ))
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1030})
        writes, errors = [], []

        def capture_writes(request):
            url = urlsplit(request.url)
            if request.method != "GET" and "/auth/" not in url.path:
                writes.append(url.path)

        try:
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", capture_writes)
            page.goto(origin + "/login")
            page.locator("#username").fill("owner")
            page.locator("#password").fill("wfs-test-password!")
            page.get_by_role("button", name="登录", exact=True).click()
            acknowledge_release(page)
            nav = page.get_by_role("link", name="WFS 费用计算器")
            nav.click()
            expect(page.get_by_role("heading", name="WFS 费用计算器")).to_be_visible()
            expect(page.locator("#collect-all")).to_be_hidden()
            expect(page.locator(".browser-collector")).to_be_hidden()

            reference = page.evaluate("""() => [
              {weight:6,length:12,width:10,height:10},
              {weight:10,length:40,width:40,height:10},
              {weight:36,length:120,width:28,height:14},
              {weight:2,length:97,width:1,height:1},
              {weight:300,length:110,width:105,height:40}
            ].map(x => wfsFees.calculate({...x, unit:"in/lb"}))""")
            assert [(x["shippingWeight"], x["fulfillmentFee"], x["storage"][0]["fee"]) for x in reference[:3]] == [
                (9, 7.75, .52), (116, 63.55, 6.94), (36, 155, 20.42),
            ]
            assert reference[3]["oversize"] == 2 and reference[3]["shippingWeight"] == 91
            assert "105 in" in reference[4]["error"]

            page.get_by_role("button", name="填写示例").click()
            expect(page.locator("#wfs-total")).to_have_text("$12.25")
            expect(page.locator("#wfs-fees-breakdown")).to_contain_text("$7.75")
            expect(page.locator("#wfs-storage")).to_contain_text("$5.21")
            page.locator("#wfs-unit").select_option("cm/kg")
            expect(page.locator("#wfs-length")).to_have_value("30.48")
            expect(page.locator("#wfs-total")).to_have_text("$12.25")
            page.get_by_role("link", name="关键词总览").click()
            expect(page.locator(".browser-collector")).to_be_visible()
            nav.click()
            expect(page.locator("#wfs-total")).to_have_text("$12.25")
            page.screenshot(path=str(tmp_path / "wfs-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 950})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(tmp_path / "wfs-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1030})

            page.get_by_role("button", name="批量估算").click()
            with page.expect_download() as template:
                page.get_by_role("link", name="下载模板").click()
            original = base64.b64encode(template.value.path().read_bytes()).decode()
            payload = page.evaluate("""source => {
              const book = XLSX.read(source, {type:"base64"});
              const sheet = book.Sheets[book.SheetNames[0]];
              XLSX.utils.sheet_add_aoa(sheet, [["Hazmat"]], {origin:"M3"});
              XLSX.utils.sheet_add_aoa(sheet, [
                ["0001","in/lb",10,12,10,6,"Sporting Goods",29.99,"No","No","No","yes"],
                ["=SUM(1,2)","cm/kg",25.4,30.48,25.4,2.72155422,"Sporting Goods",29.99],
                [],
                ["<b>Invalid</b>","ft/lb",10,12,10,6],
                ["No category","in/lb",10,12,10,6,"Unmapped",8]
              ], {origin:"B4"});
              return XLSX.write(book, {bookType:"xlsx", type:"base64"});
            }""", original)
            page.locator("#wfs-file").set_input_files({
                "name": "estimate-input.xlsx",
                "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "buffer": base64.b64decode(payload),
            })
            expect(page.locator("#wfs-bulk-counts")).to_contain_text("3 件已估算")
            expect(page.locator("#wfs-bulk-rows")).to_contain_text("未识别类目")
            expect(page.locator("#wfs-bulk-rows")).to_contain_text("<b>Invalid</b>")
            expect(page.locator("#wfs-bulk-rows b")).to_have_count(0)
            page.locator("#wfs-bulk-filter").select_option("invalid")
            expect(page.locator("#wfs-bulk-rows tr")).to_have_count(1)
            page.locator("#wfs-bulk-filter").select_option("all")
            page.screenshot(path=str(tmp_path / "wfs-bulk.png"))
            page.set_viewport_size({"width": 390, "height": 950})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with page.expect_download() as exported:
                page.get_by_role("button", name="导出 Excel").click()
            values = page.evaluate("""source => {
              const book = XLSX.read(source, {type:"base64"});
              const sheet = book.Sheets[book.SheetNames[0]];
              return [XLSX.utils.sheet_to_json(sheet, {header:1}), sheet.B3.f || null];
            }""", base64.b64encode(exported.value.path().read_bytes()).decode())
            rows, formula = values
            assert len(rows) == 5 and formula is None
            assert rows[1][1] == "0001" and rows[1][16] == 12.75 and rows[1][20] == 5.21
            assert rows[2][1] == "=SUM(1,2)" and rows[2][16] == 12.25
            assert rows[3][0] == 7 and "cm/kg" in rows[3][21]
            assert rows[4][15] is None and rows[4][13] == 8.75
            page.locator("#wfs-file").set_input_files({
                "name": "wrong.xlsx", "mimeType": "application/octet-stream", "buffer": b"not a workbook",
            })
            expect(page.locator("#wfs-bulk-status")).to_contain_text("请选择有效的 .xlsx")
            expect(page.get_by_role("button", name="导出 Excel")).to_be_hidden()
            assert not errors and not writes, (errors, writes)
        finally:
            browser.close()
