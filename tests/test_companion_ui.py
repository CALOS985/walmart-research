import io
import json
import re
import uuid
import zipfile

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import func, select

from service import auth, browser as collector, database as db, research as r, top100
from service.app import create_app
from test_worker import search_html
from test_page_parser import card


def test_real_extension_pause_resume_and_sql_sync(tmp_path, test_database_url, acknowledge_release):
    app = create_app(test_database_url, "https://wmtnb.com")
    extension = tmp_path/"extension"
    with zipfile.ZipFile(io.BytesIO(collector.archive())) as z:
        z.extractall(extension)
    extension = extension/"walmart-server-collector"
    errors, requests = [], []
    challenge = {"enabled":True}
    inventory_requests = []
    delayed = {}
    parallel_reads = []
    with TestClient(app, base_url="https://wmtnb.com") as api:
        engine = app.state.engine
        with engine.begin() as c:
            c.execute(db.users.insert().values(id=str(uuid.uuid4()),username="owner",role="admin",enabled=True,
                password_hash=auth.hash_password("browser-ui-password!"),created_at=auth.now(),settings=r.DEFAULTS))
        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(str(tmp_path/"profile"), channel="chromium", headless=True,
                args=[f"--disable-extensions-except={extension}",f"--load-extension={extension}"],
                viewport=dict(width=1440,height=1000),accept_downloads=True)
            def route(request):
                req = request.request
                if req.url.startswith("https://wmtnb.com/"):
                    response = api.request(req.method,req.url,content=req.post_data_buffer,
                        headers=req.all_headers(),follow_redirects=False)
                    request.fulfill(status=response.status_code,headers=dict(response.headers),body=response.content)
                elif req.url.startswith(f"https://{r.DEFAULT_SITE_HOST}/"):
                    from urllib.parse import parse_qs, urlsplit
                    path = urlsplit(req.url).path
                    if path == "/fixture-held.jpg":
                        delayed["asset"] = request
                        return
                    if path == "/shop/deals/top100":
                        request.fulfill(status=200, content_type="text/html",
                                        body="<body>Robot or human? Press &amp; Hold to verify you are human</body>")
                        return
                    if path.startswith("/ip/"):
                        iid = path.rsplit("/", 1)[-1]
                        inventory_item = iid in {"777", "778", "779"}
                        postal = "10001" if inventory_item else "90060"
                        if inventory_item:
                            inventory_requests.append((iid, postal))
                        data = {"props": {"pageProps": {"initialData": {"data": {
                            "product": {"usItemId": iid, "name": "Floor lamp " + iid, "orderLimit": 250,
                                        "postalAddress": {"postalCode": postal}}
                        }}}}}
                        body = ('<header>Pickup store: Los Angeles, 90060</header>'
                                f'<button aria-label="Shipping city, {postal}, Change shipping address">{postal}</button>'
                                '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(data) + "</script>")
                        if inventory_item and postal == "10001" and iid != "779":
                            delayed[iid] = (request, body)
                            return
                        if iid == "779" and postal == "10001":
                            assert len({req.frame.page, *(delayed[iid][0].request.frame.page for iid in ("777", "778"))}) == 3
                            parallel_reads.append("inventory")
                            for prior in ("777", "778"):
                                previous, previous_body = delayed.pop(prior)
                                previous.fulfill(status=200, content_type="text/html", body=previous_body)
                        request.fulfill(status=200,content_type="text/html",body=body)
                        return
                    if path != "/search":
                        request.fulfill(status=404,body="")
                        return
                    q = parse_qs(urlsplit(req.url).query)
                    n = int(q.get("page",[1])[0])
                    requests.append(req.url)
                    if challenge["enabled"]:
                        body = "<!doctype html><body>Robot or human? Press & Hold to verify you are human</body>"
                    else:
                        banner = '<section data-testid="sba-container"><p>Sponsored by Example Home</p>' + ''.join(card(str(9000+i)) for i in range(3)) + '</section>'
                        listing = card(str(100+n), 'Now <span>$</span><span>109</span><sup>99</sup><s>$125.99</s>')
                        body = search_html(n,(str(100+n),)) + '<main>' + banner + '<h1>Results for "floor lamp"</h1><div data-testid="item-stack">' + listing + '</div></main>'
                        if n == 1:
                            body += '<img src="/fixture-held.jpg">'
                    if n == 2:
                        delayed["search"] = (request, body)
                        return
                    if n == 3:
                        previous, previous_body = delayed.pop("search")
                        parallel_reads.append("search")
                        previous.fulfill(status=200, content_type="text/html", body=previous_body)
                        delayed.pop("asset").abort()
                    request.fulfill(status=200,content_type="text/html",body=body)
                else:
                    request.abort()
            context.route("**/*",route)
            try:
                website = context.new_page()
                website.on("pageerror",lambda err:errors.append(str(err)))
                website.goto("https://wmtnb.com/login")
                website.locator("#username").fill("owner")
                website.locator("#password").fill("browser-ui-password!")
                website.get_by_role("button",name="登录",exact=True).click()
                acknowledge_release(website)
                expect(website.locator("#collector-message")).to_contain_text("已连接",timeout=20000)
                with website.expect_download() as download:
                    website.get_by_role("link",name="下载采集助手").click()
                assert download.value.suggested_filename.endswith(".zip"), download.value.path().read_bytes()[:300]
                assert zipfile.ZipFile(download.value.path()).testzip() is None
                worker = context.service_workers[0]
                website.bring_to_front()
                portal_tab = worker.evaluate("async () => (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0]")
                portal_window = portal_tab["windowId"]
                website.get_by_role("link", name="采集设置", exact=True).click()
                stock_toggle = website.get_by_role("checkbox", name="采集关键词时读取库存参考")
                expect(stock_toggle).not_to_be_checked()
                stock_toggle.check()
                website.get_by_role("button", name="保存设置", exact=True).click()
                expect(website.locator("#toast")).to_have_text("设置已保存，将应用于新任务")
                website.get_by_role("link", name="关键词总览", exact=True).click()
                website.locator("#keyword-query").fill("floor lamp")
                website.get_by_role("button",name="采集此关键词",exact=True).click()
                expect(website.locator("#collector-resume")).to_be_visible(timeout=25000)
                tabs = worker.evaluate("async () => chrome.tabs.query({})")
                walmart_tab = next(t for t in tabs if t.get("url", "").startswith(f"https://{r.DEFAULT_SITE_HOST}/"))
                assert not walmart_tab["active"] and walmart_tab["windowId"] == portal_window
                assert worker.evaluate("async () => (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id") == portal_tab["id"]
                before = len(requests)
                website.wait_for_timeout(2500)
                assert len(requests) == before == 1  # Challenge detection does not trigger further navigation.
                website.locator("#collector-show").click()
                assert len(requests) == before  # Showing a verification tab preserves the current page.
                assert worker.evaluate("async () => (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id") == walmart_tab["id"]
                walmart = next(p for p in context.pages if p.url.startswith(f"https://{r.DEFAULT_SITE_HOST}/"))
                website.locator("#collector-resume").click()
                expect(website.locator("#collector-resume")).to_be_visible()
                expect(website.locator("#collector-message")).to_contain_text("要求验证")
                challenge["enabled"] = False
                walmart.reload(wait_until="domcontentloaded")
                website.bring_to_front()
                # The visitor can read another tab while collection continues in the background.
                reader = context.new_page()
                reader.goto("data:text/html,<title>Reading another page</title><p>Keep this tab active</p>")
                reader.bring_to_front()
                reading_tab = worker.evaluate("async () => (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id")
                for _ in range(100):
                    with engine.connect() as c:
                        complete = c.execute(select(db.runs.c.status)).scalar() == "completed"
                    if complete:
                        break
                    reader.wait_for_timeout(300)
                assert complete
                assert worker.evaluate("async () => (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id") == reading_tab
                assert reader.title() == "Reading another page"
                website.bring_to_front()
                website.locator(".data-table tbody tr").filter(has_text="Floor lamp 103").wait_for(timeout=35000)
                assert len(requests) == 4  # Original challenge + one resolved first page + pages 2 and 3.
                with engine.connect() as c:
                    assert c.execute(select(func.count()).select_from(db.pages)).scalar() == 3
                    assert c.execute(select(func.count()).select_from(db.observations)).scalar() == 3
                    assert c.execute(select(db.runs.c.status)).scalar() == "completed"
                    observations = c.execute(select(db.observations).order_by(db.observations.c.rank)).mappings().all()
                    assert [row["item_id"] for row in observations] == ["101", "102", "103"]
                    assert [row["rank"] for row in observations] == [1, 2, 3]
                    assert [row["price"] for row in observations] == [109.99] * 3
                    assert [row["order_limit"] for row in observations] == [250] * 3
                assert not errors, errors
                website.screenshot(path=str(tmp_path/"extension-dashboard.png"),full_page=True)

                csrf = website.evaluate("fetch('/api/auth/me').then(response=>response.json()).then(data=>data.csrf)")

                def command(endpoint, data):
                    return website.evaluate("""async ([endpoint, data, csrf]) => {
                        const response = await fetch('/api/' + endpoint, {
                            method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
                            body: JSON.stringify(data)
                        });
                        if (!response.ok) throw Error(await response.text());
                        return response.json();
                    }""", [endpoint, data, csrf])

                snapshot = command("pages/import", {"pages": [{
                    "kind": "search", "site_host": r.DEFAULT_SITE_HOST, "keyword": "mini floor lamp",
                    "sort": "best_seller", "page": 1, "max_page": 1, "zip_code": "90060",
                    "rows": [{"item_id": iid, "name": "Mini floor lamp " + iid} for iid in ("777", "778", "779")],
                }]})["run_ids"][0]
                top = command("top100/jobs", {"url": top100.DEFAULT_URL})
                website.evaluate("browserCollector.wake()")
                expect(website.locator("#collector-resume")).to_be_visible(timeout=25000)
                top_tab = next(p for p in context.pages if "/shop/deals/top100" in p.url)
                for item_page in context.pages:
                    if "/ip/" in item_page.url:
                        item_page.close()

                inventory = command("inventory/refresh", {"snapshot_id": snapshot})["run_ids"][0]
                with context.expect_page(timeout=25000):
                    website.evaluate("browserCollector.wake()")
                expect(website.locator("#collector-message")).to_contain_text("并行读取 3 个商品页")
                assert not top_tab.is_closed()
                # A different shipping ZIP should finish on the first pass, leaving only TOP100 paused.
                for _ in range(100):
                    with engine.connect() as c:
                        status = c.execute(select(db.runs.c.status).where(db.runs.c.id == inventory)).scalar_one()
                    if status == "completed":
                        break
                    website.wait_for_timeout(250)
                assert status == "completed"
                assert sorted(inventory_requests) == [(iid, "10001") for iid in ("777", "778", "779")]
                with engine.connect() as c:
                    rows = c.execute(select(db.observations).where(db.observations.c.run_id == snapshot)).mappings().all()
                    assert [row["order_limit"] for row in rows] == [250, 250, 250]
                    assert all(row["snapshot_meta"]["search_zip"] == "90060" for row in rows)
                    assert all(row["snapshot_meta"]["order_limit_zip"] == "10001" for row in rows)
                    assert c.execute(select(db.top100_runs.c.status).where(db.top100_runs.c.id == top["id"])).scalar_one() == "running"
                expect(website.locator("#collector-resume")).to_be_visible(timeout=20000)
                expect(website.locator("#collector-message")).to_contain_text("要求验证")
                assert not top_tab.is_closed()
                assert parallel_reads == ["search", "inventory"]
                assert not any("/ip/77" in opened.url for opened in context.pages)
            finally:
                context.close()
