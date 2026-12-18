import json
import uuid
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from service import VERSION, auth, browser as browser_service, database as db, research
from service.app import create_app


def test_connection_matches_actual_versions_and_rechecks_config(test_database_url, acknowledge_release):
    origin = "https://wmtnb.com"
    app = create_app(test_database_url, origin)
    with TestClient(app, base_url=origin) as api:
        with app.state.engine.begin() as connection:
            connection.execute(db.users.insert().values(
                id=str(uuid.uuid4()), username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("collector-test-password!"), created_at=auth.now(),
                settings=research.DEFAULTS))
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context()
            context.add_init_script("""
                window.testAssistant = "2.3.4";
                const emulatedRuntime = {sendMessage(id, request, respond) {
                    queueMicrotask(() => respond(window.testAssistant
                        ? {ok:true,data:{version:window.testAssistant}}
                        : {ok:false,error:"采集助手未连接"}));
                }};
                Object.defineProperty(window.chrome ||= {}, "runtime", {value:emulatedRuntime,configurable:true});
            """)
            configured_server = "2.2.5"
            notice_version = browser_service.PUBLIC_NOTICE_VERSION
            release_server_version = VERSION
            queries = 0

            def route(route):
                request = route.request
                path = urlsplit(request.url).path
                if urlsplit(request.url).netloc != "wmtnb.com":
                    route.abort()
                    return
                result = api.request(request.method, request.url, content=request.post_data_buffer,
                                     headers=request.all_headers(), follow_redirects=False)
                if path == "/api/browser/config":
                    config = result.json()
                    config["server_version"] = configured_server
                    if configured_server == "2.2.5":
                        config.pop("minimum_versions")
                        config["version"] = "2.2.2"
                    route.fulfill(status=result.status_code, content_type="application/json",
                        headers={"X-Account-ID": result.headers["X-Account-ID"]}, body=json.dumps(config))
                    return
                if path == "/api/browser/release":
                    notice = result.json()
                    notice["server_version"] = release_server_version
                    notice["notice_version"] = notice_version
                    route.fulfill(status=result.status_code, content_type="application/json",
                        headers={"X-Account-ID": result.headers["X-Account-ID"]}, body=json.dumps(notice))
                    return
                route.fulfill(status=result.status_code, headers=dict(result.headers), body=result.content)

            context.route("**/*", route)
            viewer = context.new_page()

            def capture(request):
                nonlocal queries
                if urlsplit(request.url).path == "/api/browser/config":
                    queries += 1

            viewer.on("request", capture)
            viewer.goto(origin + "/login")
            viewer.locator("#username").fill("owner")
            viewer.locator("#password").fill("collector-test-password!")
            viewer.get_by_role("button", name="登录", exact=True).click()
            expect(viewer.locator("#release-assistant")).to_have_text("当前采集助手 v2.3.4，请下载并更新至 v2.3.15。")
            expect(viewer.locator("#release-changes > li")).to_have_count(5)
            acknowledge_release(viewer)

            release_server_version = "8.0.0"
            with viewer.expect_response(lambda response: urlsplit(response.url).path == "/api/browser/release") as rechecked:
                viewer.evaluate("""() => {
                    const now = Date.now;
                    Date.now = () => now() + 301000;
                    window.dispatchEvent(new Event('focus'));
                }""")
            assert rechecked.value.json()["server_version"] == release_server_version
            viewer.get_by_role("button", name="更新说明", exact=True).click()
            expect(viewer.get_by_role("dialog",name=f"看板已更新至 v{notice_version}")).to_be_visible()
            acknowledge_release(viewer)
            expect(viewer.locator("#release-notice")).to_be_hidden()

            status = viewer.locator("#collector-message")
            versions = viewer.locator("#collector-versions")
            connect = viewer.get_by_role("button", name="连接插件", exact=True)
            icon = connect.locator(".collector-connection-icon")
            expect(status).to_contain_text("版本不一致")
            expect(status).to_be_visible()
            expect(icon).to_have_text("×")
            expect(icon).to_have_css("color", "rgb(169, 48, 43)")
            expect(versions).to_contain_text("服务器 v2.2.5")
            expect(versions).to_contain_text("浏览器助手 v2.3.4")
            expect(viewer.get_by_role("button", name="刷新看板")).to_be_visible()
            expect(viewer.get_by_role("link", name="下载采集助手")).to_have_attribute("aria-disabled","true")
            assert queries == 1

            configured_server = VERSION
            with viewer.expect_request(lambda request: urlsplit(request.url).path == "/api/browser/next") as pending:
                connect.click()
            assert pending.value.post_data_json["top100"] is True
            expect(status).to_contain_text("采集助手 v2.3.4 已连接")
            expect(icon).to_have_text("✓")
            expect(icon).to_have_css("color", "rgb(27, 117, 72)")
            expect(versions).to_contain_text("服务器 v"+VERSION)
            expect(viewer.get_by_role("button", name="刷新看板")).to_be_hidden()
            assert queries == 2

            viewer.evaluate("window.testAssistant = null")
            connect.click()
            expect(status).to_have_text("采集助手未连接")
            expect(connect).to_have_attribute("data-connection", "disconnected")
            expect(icon).to_have_text("×")

            viewer.evaluate("window.testAssistant = '2.2.2'")
            with viewer.expect_request(lambda request: urlsplit(request.url).path == "/api/browser/next") as pending:
                connect.click()
            assert pending.value.post_data_json["top100"] is False
            expect(status).to_contain_text("采集助手 v2.2.2 已连接")
            expect(icon).to_have_text("✓")
            warning = viewer.evaluate("browserCollector.requireForQuery('top100').catch(e => e.message)")
            assert "TOP100 需要采集助手 v2.3.4" in warning and "当前为 v2.2.2" in warning

            viewer.evaluate("window.testAssistant = '2.3.15'")
            with viewer.expect_request(lambda request: urlsplit(request.url).path == "/api/browser/next") as pending:
                connect.click()
            assert pending.value.post_data_json["top100"] is True
            expect(status).to_contain_text("采集助手 v2.3.15 已连接")
            expect(viewer.get_by_text("采集助手已连接", exact=True)).to_be_visible()
            expect(versions).to_be_hidden()
            viewer.get_by_text("版本与安装说明", exact=True).click()
            expect(versions).to_be_visible()
            expect(versions).to_contain_text("服务器 v" + VERSION)
            notice_version = "9.0.0"
            viewer.evaluate("""() => {
                const now = Date.now;
                Date.now = () => now() + 301000;
                window.dispatchEvent(new Event('focus'));
            }""")
            expect(viewer.get_by_role("dialog",name=f"看板已更新至 v{notice_version}")).to_be_visible()
            expect(viewer.locator("#release-assistant")).to_contain_text("已检测到采集助手 v2.3.15")
            browser.close()
