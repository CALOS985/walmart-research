import json
import os
import re
import socket
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from service import VERSION, auth, browser as browser_service, database as db, research as r
from service.app import create_app
from test_worker import search_html


def test_browser_registration_admin_approval_and_dashboard(tmp_path,test_database_url,acknowledge_release,email_outbox):
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    app=create_app(test_database_url,base)
    engine=app.state.engine
    db.initialize(engine)
    with engine.begin() as c:
        c.execute(db.users.insert().values(id=str(uuid.uuid4()),username="owner",role="admin",enabled=True,
            password_hash=auth.hash_password("ui-password-2026!"),created_at=auth.now(),
            settings={**r.DEFAULTS, "site_host": "business.walmart.com"}))
        c.execute(db.users.insert().values(id=str(uuid.uuid4()),username="legacy@163.com",role="user",enabled=True,
            password_hash=auth.hash_password("ui-password-2026!"),created_at=auth.now(),settings=r.DEFAULTS))
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error"))
    thread=threading.Thread(target=server.run,daemon=True);thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(.1)
    assert server.started
    errors=[]
    screenshots=Path(os.getenv("UI_SCREENSHOT_DIR",str(tmp_path)))
    screenshots.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            admin_context=browser.new_context(viewport=dict(width=1440,height=1050))
            visitor_context=browser.new_context(viewport=dict(width=1440,height=1050))
            admin=admin_context.new_page();visitor=visitor_context.new_page()
            for p in [admin,visitor]:
                p.on("pageerror",lambda err:errors.append(str(err)))
            visitor.goto(base)
            expect(visitor.locator(".auth-story")).not_to_contain_text("账号独立存储")
            visitor.screenshot(path=str(screenshots/"login.png"),full_page=True)
            expect(visitor.locator("#password")).to_have_attribute("type", "password")
            visitor.locator("#password-toggle").click()
            expect(visitor.locator("#password")).to_have_attribute("type", "text")
            visitor.get_by_role("button",name="还没有账号？申请注册 →").click()
            expect(visitor.locator("#password")).to_have_attribute("type", "password")
            expect(visitor.locator("#password-toggle")).to_have_attribute("aria-pressed", "false")
            visitor.locator("#username").fill("visitor")
            visitor.locator("#register-email").fill("not-an-email")
            visitor.get_by_role("button", name="发送验证码").click()
            expect(visitor.locator("#auth-message")).to_contain_text("邮箱格式不正确")
            visitor.locator("#register-email").fill("visitor@example.com")
            visitor.get_by_role("button", name="发送验证码").click()
            expect(visitor.locator("#auth-message")).to_contain_text("邮箱后缀暂不支持")
            visitor.locator("#register-email").fill("visitor@qq.com")
            visitor.get_by_role("button", name="发送验证码").click()
            expect(visitor.locator("#auth-message")).to_contain_text("验证码已发至")
            code = email_outbox[-1][1]
            visitor.locator("#password").fill("ui-password-2026!")
            visitor.locator("#confirm-password").fill("ui-password-2026!")
            visitor.locator("#register-code").fill("000000" if code != "000000" else "000001")
            visitor.get_by_role("button",name="注册并申请开通").click()
            expect(visitor.locator("#auth-message")).to_contain_text("验证码不正确或已失效")
            expect(visitor).to_have_url(base+"/login")
            visitor.locator("#register-code").fill(code)
            visitor.get_by_role("button",name="注册并申请开通").click()
            expect(visitor).to_have_url(base+"/register/pending")
            expect(visitor.get_by_role("heading", name="注册成功")).to_be_visible()
            expect(visitor.get_by_text("请等待管理员开通账号", exact=True)).to_be_visible()
            expect(visitor.locator("#auth-form")).to_have_count(0)
            visitor.reload()
            expect(visitor.get_by_role("link", name="返回登录")).to_have_attribute("href", "/login")
            visitor.set_viewport_size(dict(width=390,height=820))
            assert visitor.evaluate("document.documentElement.scrollWidth <= innerWidth")
            visitor.screenshot(path=str(screenshots/"register-pending.png"))
            visitor.set_viewport_size(dict(width=1440,height=1050))
            admin.goto(base+"/login")
            admin.locator("#username").fill("owner")
            admin.locator("#password").fill("ui-password-2026!")
            admin.get_by_role("button",name="登录",exact=True).click()
            acknowledge_release(admin)
            bind = admin.get_by_role("dialog", name="绑定邮箱")
            expect(bind).to_be_visible()
            bind.get_by_role("button", name="稍后绑定").click()
            admin.locator("#account-open").click()
            admin.get_by_role("button", name="绑定邮箱", exact=True).click()
            bind.get_by_label("邮箱", exact=True).fill("owner@outlook.com")
            bind.get_by_role("button", name="发送验证码").click()
            expect(bind.locator("#bind-email-feedback")).to_contain_text("验证码已发至")
            bind.get_by_label("邮箱验证码", exact=True).fill(email_outbox[-1][1])
            bind.get_by_role("button", name="验证并绑定").click()
            expect(bind).to_be_hidden()
            expect(admin.locator("#toast")).to_contain_text("邮箱已绑定")
            admin.locator("#keyword-query").wait_for()
            admin.locator('[data-view="settings"]').click()
            expect(admin.locator("#setting-site_host")).to_have_value("business.walmart.com")
            admin.locator('[data-view="voc"]').click()
            expect(admin.locator("#voc-host")).to_have_value("business.walmart.com")
            admin.get_by_role("link",name="管理后台").click()
            row=admin.get_by_role("row").filter(has_text="visitor")
            expect(admin.get_by_role("columnheader").nth(1)).to_have_text("邮箱")
            expect(row.get_by_role("cell", name="visitor@qq.com", exact=True)).to_be_visible()
            expect(admin.get_by_role("row").filter(has_text="legacy@163.com").get_by_role("cell", name="未绑定")).to_be_visible()
            row.get_by_role("button",name="开通",exact=True).click()
            admin.get_by_role("button",name="确认开通").click()
            row.get_by_text("已启用",exact=True).wait_for()
            admin.screenshot(path=str(screenshots/"admin-test.png"),full_page=True)
            visitor.get_by_role("link",name="返回登录",exact=True).click()
            visitor.locator("#username").fill("visitor@qq.com")
            visitor.locator("#password").fill("ui-password-2026!")
            visitor.get_by_role("button",name="登录",exact=True).click()
            notice = visitor.get_by_role("dialog", name=f"看板已更新至 v{browser_service.PUBLIC_NOTICE_VERSION}")
            expect(notice).to_be_visible()
            changes = browser_service.release_notice("https://wmtnb.com")["changes"]
            expect(notice.locator("#release-changes > li strong")).to_have_text(
                [change["title"] for change in changes[:5]])
            expect(notice).not_to_contain_text(changes[5]["title"])
            expect(notice.locator("#release-changes > li")).to_have_count(5)
            expect(notice).not_to_contain_text("快照保留当次商品标题和指标来源")
            expect(notice).to_contain_text("chrome://extensions")
            expect(notice).to_contain_text("edge://extensions")
            expect(visitor.locator("#release-assistant")).to_have_text("请在当前浏览器安装采集助手 v2.3.15。")
            with visitor.expect_download() as assistant:
                notice.get_by_role("link", name="下载采集助手 v2.3.15").click()
            with zipfile.ZipFile(assistant.value.path()) as archive:
                manifest = json.loads(archive.read("walmart-server-collector/manifest.json"))
                assert manifest["version"] == "2.3.15"
            acknowledge_release(visitor)
            visitor.reload()
            expect(visitor.get_by_role("button", name="更新说明")).to_be_visible()
            expect(notice).to_be_hidden()
            visitor.set_viewport_size(dict(width=390,height=820))
            visitor.get_by_role("button", name="更新说明").click()
            expect(notice).to_be_visible()
            assert notice.bounding_box()["width"] < 390
            visitor.keyboard.press("Escape")
            expect(notice).to_be_hidden()
            visitor.set_viewport_size(dict(width=1440,height=1050))
            visitor.locator("#keyword-query").wait_for()
            assert visitor.locator("#admin-link").is_hidden()
            assert visitor.get_by_text("开始你的第一次市场观察").is_visible()
            visitor.locator('[data-view="settings"]').click()
            expect(visitor.locator("#setting-site_host")).to_have_value("www.walmart.com")
            visitor.locator('[data-view="voc"]').click()
            expect(visitor.locator("#voc-host")).to_have_value("www.walmart.com")
            visitor.locator('[data-view="overview"]').click()
            # Missing companion must explain installation, without silently enqueueing a server scrape.
            visitor.locator("#keyword-query").fill("bed")
            visitor.get_by_role("button",name="采集此关键词",exact=True).click()
            expect(visitor.locator("#toast")).to_have_text("请先安装采集助手，再点击连接插件。")
            from sqlalchemy import func, select
            with engine.connect() as c:
                assert c.execute(select(func.count()).select_from(db.runs)).scalar()==0
            # XLSX/CSV import still uses the v1.1.3 vendor code and writes SQL through authenticated HTTP.
            visitor.get_by_role("link", name="关键词与定时任务").click()
            assert visitor.locator("#keyword-text").get_attribute("placeholder")=="bed\nsofa\nPhone case\nearphone"
            assert visitor.locator("#keyword-text").input_value()==""
            visitor.get_by_role("button",name="↥ 导入表格").click()
            visitor.locator("#upload-files").set_input_files(dict(name="keywords.csv",mimeType="text/csv",buffer=b"keyword\nfloor lamp\nFLOOR LAMP\n"))
            visitor.get_by_role("button",name="开始导入",exact=True).click()
            visitor.get_by_text("新增 1 个关键词，跳过 1 个重复项").wait_for()
            assert visitor.locator("#modal").is_hidden()
            visitor.get_by_role("link", name="关键词总览").click()
            visitor.locator("#keyword-query").wait_for()
            # Import saved Walmart pages without executing their scripts.
            visitor.get_by_role("button",name="↥ 导入数据").click()
            content='<meta property="og:url" content="https://www.walmart.com/search?q=floor+lamp&sort=best_seller">'+search_html(1,("101","102"),maximum=1)
            content=content.replace('"usItemId": "101",', '"usItemId": "101", "orderLimit": 0,')
            visitor.locator("#upload-files").set_input_files(dict(name="search.html",mimeType="text/html",buffer=content.encode()))
            visitor.get_by_role("button",name="开始导入",exact=True).click()
            visitor.locator(".data-table tbody tr").filter(has_text="Product 101").wait_for()
            assert visitor.get_by_role("columnheader",name="采集日期 北京时间").is_visible()
            assert visitor.locator(".capture-date time").count()==2
            visitor.screenshot(path=str(screenshots/"dashboard-test.png"),full_page=True)
            visitor.locator('[data-view="settings"]').click()
            visitor.get_by_role("button",name="保存设置",exact=True).click()
            visitor.get_by_text("设置已保存，将应用于新任务").wait_for()
            visitor.locator('[data-view="help"]').click()
            expect(visitor.get_by_role("heading",name="排名、地区和日期")).to_be_visible()
            expect(visitor.locator("#view-content")).not_to_contain_text("服务器版使用")
            expect(visitor.locator(".dashboard-version")).to_have_text(f"v{VERSION}")
            visitor.get_by_role("link", name="关键词总览").click()
            visitor.locator(".data-table tbody tr").filter(has_text="Product 101").wait_for()
            with visitor.expect_download() as download:
                visitor.get_by_role("link",name="↓ 导出 CSV").click()
            assert download.value.suggested_filename.endswith(".csv")
            visitor.locator('[data-metric="order_limit"]').click()
            expect(visitor.locator('[data-metric="order_limit"]')).to_have_attribute("aria-pressed", "true")
            trend = visitor.get_by_role("img", name="库存参考趋势图")
            expect(trend).to_be_visible()
            expect(trend.locator("circle title")).to_have_text(re.compile(r"\b0 件 · 邮编 90060"))
            visitor.locator('#focus-product').click()
            inventory = visitor.get_by_role("region", name="库存变化")
            expect(inventory.get_by_role("img", name="库存参考趋势图")).to_be_visible()
            expect(visitor.locator(".inventory-kpi .kpi-value")).to_have_text("0")
            visitor.screenshot(path=str(screenshots/"inventory-product-desktop.png"),full_page=True)
            visitor.set_viewport_size(dict(width=390,height=844))
            inventory.scroll_into_view_if_needed()
            expect(inventory.locator("svg")).to_have_attribute("viewBox", "0 0 278 205")
            assert visitor.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
            visitor.screenshot(path=str(screenshots/"inventory-product-mobile.png"),full_page=True)
            visitor.get_by_role("link", name="关键词总览",exact=True).click()
            # Mobile view uses the same SQL data and renders without horizontal page overflow.
            visitor.set_viewport_size(dict(width=390,height=844))
            visitor.wait_for_timeout(250)
            assert visitor.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
            visitor.screenshot(path=str(screenshots/"mobile-test.png"),full_page=True)
            visitor.set_viewport_size(dict(width=1440,height=1050))
            csrf = visitor.request.get(base+"/api/auth/me").json()["csrf"]
            headers = {"Origin": base, "X-CSRF-Token": csrf}
            latest_id = visitor.request.get(base+"/api/state").json()["runs"][0]["id"]
            backfill = visitor.request.post(base+"/api/inventory/refresh",
                data={"snapshot_id":latest_id, "item_ids":["102"]}, headers=headers).json()
            browser_client = {"client_id":"browser-ui-test-12345"}
            job = visitor.request.post(base+"/api/browser/next", data=browser_client, headers=headers).json()
            assert job["run_id"] == backfill["run_ids"][0]
            complete = visitor.request.post(base+"/api/browser/page", headers=headers, data={
                **browser_client, "run_id":job["run_id"], "seq":job["seq"], "url":job["url"],
                "page":{"kind":"product", "site_host":r.HOSTS[0], "zip_code":"95829",
                        "row":{"item_id":"102", "name":"Product 102", "order_limit":500}},
            }).json()
            assert complete["action"] == "finished"
            visitor.reload()
            item_row = visitor.get_by_role("row").filter(has_text="Product 102")
            expect(item_row.get_by_text("邮编 95829", exact=True)).to_be_visible()
            expect(item_row.get_by_role("cell", name=re.compile("^500.*95829"))).to_be_visible()
            expect(item_row.locator(".inventory-cell time")).to_have_text(re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"))
            refresh = visitor.request.post(base+"/api/inventory/refresh", headers=headers,
                data={"snapshot_id": latest_id, "item_ids": ["102"], "refresh_existing": True}).json()
            job = visitor.request.post(base+"/api/browser/next", data=browser_client, headers=headers).json()
            assert job["run_id"] == refresh["run_ids"][0]
            complete = visitor.request.post(base+"/api/browser/page", headers=headers, data={
                **browser_client, "run_id":job["run_id"], "seq":job["seq"], "url":job["url"],
                "page":{"kind":"product", "site_host":r.HOSTS[0], "zip_code":"90060",
                        "row":{"item_id":"102", "name":"Product 102", "order_limit":450}},
            }).json()
            assert complete["action"] == "finished"
            visitor.reload()
            expect(item_row.locator(".inventory-cell strong")).to_have_text("450")
            expect(item_row.locator(".inventory-delta")).to_have_text("较上次 -50 件 · 跨邮编")
            expect(visitor.locator("#inventory-refresh")).to_be_enabled()
            # New unknown ZIPs remain accessible without hiding the comparable snapshots.
            thumb = "https://i5.walmartimages.com/comparison-103.png"
            visitor.route(thumb, lambda route: route.fulfill(path=Path(__file__).parents[1]/"static"/"favicon.png"))
            imported_runs = {}
            for iid, postal, age in [("103", "90060", 40), ("104", None, 0)]:
                snapshot = dict(kind="search", site_host=r.HOSTS[0], keyword="floor lamp", sort="best_seller",
                    page=1, max_page=1, zip_code=postal, rows=[dict(item_id=iid, name="Product "+iid, price=42)])
                if iid == "103":
                    snapshot["rows"][0]["image"] = thumb
                    snapshot["rows"].append(dict(item_id="101", name="Product 101", price=123, order_limit=250))
                payload = {"pages": [snapshot]}
                if age:
                    payload["collected_at"] = (datetime.now(timezone.utc)-timedelta(days=age)).isoformat()
                result = visitor.request.post(base+"/api/pages/import", data=payload, headers=headers)
                assert result.ok, result.text()
                imported_runs[iid] = result.json()["run_ids"][0]
            visitor.reload()
            visitor.get_by_role("button",name="查看这次采集 →").click()
            visitor.locator(".data-table tbody tr").filter(has_text="Product 104").wait_for()
            assert visitor.get_by_label("采集时间（北京时间）").is_visible()
            with visitor.expect_download() as unknown_export:
                visitor.get_by_role("link",name="↓ 导出 CSV").click()
            assert "Product 104" in unknown_export.value.path().read_text(encoding="utf-8-sig")
            visitor.get_by_role("button",name="全部时间",exact=True).click()
            known_scope = f"{r.HOSTS[0]}|best_seller|90060"
            visitor.get_by_label("历史分组").select_option(known_scope)
            expect(visitor.locator("#saved-snapshot-count")).to_have_text("3次")
            expect(visitor.locator("#trend-snapshot-count")).to_have_text("3")
            visitor.locator('[data-metric="order_limit"]').click()
            history_chart = visitor.get_by_role("img", name="库存参考趋势图")
            expect(history_chart.locator("circle")).to_have_count(4)
            expect(history_chart.locator('path[d*=" L"]')).to_have_count(2)
            comparison = visitor.locator("#rank-comparison")
            expect(comparison.get_by_role("columnheader", name="商品主图")).to_be_visible()
            expect(comparison.get_by_text("暂无图片").first).to_be_visible()
            thumbnail = comparison.get_by_role("img", name="Product 103")
            expect(thumbnail).to_have_attribute("src", thumb)
            thumbnail.scroll_into_view_if_needed()
            visitor.wait_for_function("document.querySelector('#rank-comparison img')?.naturalWidth > 0")
            comparison.get_by_label("排名口径").select_option("organic_rank")
            comparison.get_by_label("变化筛选").select_option("new")
            expect(comparison.get_by_text("Product 103", exact=False)).to_have_count(0)
            comparison.get_by_label("变化筛选").select_option("out")
            expect(comparison.get_by_text("Product 103", exact=False)).to_be_visible()
            visitor.get_by_role("link", name="采集记录", exact=True).click()
            old_record = visitor.locator(f'[data-delete-run="{imported_runs["103"]}"]')
            old_record.click()
            confirm_delete = visitor.get_by_role("dialog", name="删除采集记录")
            expect(confirm_delete).to_contain_text("已保存的快照、排名和库存数据会保留")
            confirm_delete.get_by_role("button", name="取消", exact=True).click()
            expect(old_record).to_be_visible()
            old_record.click()
            confirm_delete.get_by_role("button", name="确认删除").click()
            expect(old_record).to_have_count(0)
            visitor.get_by_role("button", name="↻ 刷新", exact=True).click()
            expect(old_record).to_have_count(0)
            visitor.get_by_role("link", name="关键词总览", exact=True).click()
            expect(visitor.locator("#trend-snapshot-count")).to_have_text("3")
            visitor.locator("#logout").click()
            visitor.wait_for_url(base+"/login")
            visitor.locator("#username").fill("visitor")
            visitor.locator("#password").fill("ui-password-2026!")
            visitor.get_by_role("button",name="登录",exact=True).click()
            expect(visitor.get_by_label("历史分组")).to_have_value(known_scope)
            expect(visitor.get_by_role("button",name="全部时间",exact=True)).to_have_attribute("aria-pressed","true")
            expect(visitor.locator("#trend-snapshot-count")).to_have_text("3")
            csrf = visitor.request.get(base+"/api/auth/me").json()["csrf"]
            headers = {"Origin": base, "X-CSRF-Token": csrf}
            cross_postal = {"kind":"search", "site_host":r.HOSTS[0], "keyword":"floor lamp", "sort":"best_seller",
                "page":1, "max_page":1, "zip_code":"95829",
                "rows":[{"item_id":"101", "name":"Product 101", "price":49.88, "order_limit":505}]}
            result = visitor.request.post(base+"/api/pages/import", headers=headers, data={"pages":[cross_postal]})
            assert result.ok, result.text()
            visitor.reload()
            expect(visitor.get_by_label("历史分组")).to_have_value(known_scope)
            visitor.locator('[data-metric="rank"]').click()
            rank_chart = visitor.get_by_role("img", name="排名趋势图")
            expect(rank_chart.locator("circle title").filter(has_text="邮编 95829")).to_have_count(1)
            visitor.locator('[data-metric="order_limit"]').click()
            expect(visitor.locator('[data-legend="101"] .inventory-delta')).to_have_text("较上次 +505 件 · 跨邮编")
            expect(visitor.locator('.feature-product .inventory-delta')).to_have_text("较上次 +505 件 · 跨邮编")
            visitor.locator('#focus-product').click()
            expect(visitor.locator(".inventory-kpi .kpi-value")).to_have_text("505")
            expect(visitor.locator(".inventory-kpi .inventory-delta")).to_have_text("较上次 +505 件 · 跨邮编")
            row=admin.get_by_role("row").filter(has_text="visitor")
            row.get_by_role("button",name="停用",exact=True).click()
            admin.get_by_role("button",name="确认停用").click()
            visitor.reload()
            visitor.wait_for_url(base+"/login?next=**")
            assert parse_qs(urlsplit(visitor.url).query) == {"next": ["/product/101"]}
            row.get_by_role("button",name="清除数据",exact=True).click()
            clear = admin.get_by_role("dialog",name="清除用户数据")
            confirm_clear = clear.get_by_role("button",name="确认清除数据",exact=True)
            expect(confirm_clear).to_be_disabled()
            clear.get_by_label("输入用户名确认").fill("legacy")
            expect(confirm_clear).to_be_disabled()
            clear.get_by_label("输入用户名确认").fill("visitor")
            confirm_clear.click()
            expect(clear).to_be_hidden()
            expect(row.get_by_role("cell",name="0 / 0",exact=True)).to_be_visible()
            row.get_by_role("button",name="删除用户",exact=True).click()
            remove = admin.get_by_role("dialog",name="删除用户")
            remove.get_by_label("输入用户名确认").fill("visitor")
            remove.get_by_role("button",name="确认删除用户",exact=True).click()
            expect(row).to_have_count(0)
            admin.get_by_role("link", name="管理操作记录").click()
            admin.get_by_role("cell",name="停用使用权",exact=True).wait_for()
            expect(admin.get_by_role("cell",name="删除用户",exact=True)).to_be_visible()
            assert not errors,errors
            browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10)
