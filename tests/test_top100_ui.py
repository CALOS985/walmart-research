import base64
import io
import json
import os
import struct
import uuid
import zipfile
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from service import auth, browser, database as db, research
from service.app import create_app
from test_worker import html


def sample_png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
            + chunk(b"IDAT",zlib.compress(bytes([0, 13, 78, 115]))) + chunk(b"IEND",b""))


def test_top100_extension_collects_and_exports(tmp_path, test_database_url, acknowledge_release):
    origin="https://wmtnb.com"
    app=create_app(test_database_url,origin)
    extension=tmp_path/"extension"
    with zipfile.ZipFile(io.BytesIO(browser.archive())) as z:
        z.extractall(extension)
    folder=extension/"walmart-server-collector"
    from service import top100
    png=sample_png()
    visits=[]
    def product(iid, detail=False):
        raw=dict(usItemId=iid,name="Floor Lamp "+iid,price=129.99,
                 imageInfo=dict(thumbnailUrl=f"https://i5.walmartimages.com/{iid}.png"),
                 averageRating=4.5,numberOfReviews=99)
        if iid == "101":
            raw["priceInfo"] = dict(currentPrice=dict(price=109.99, priceString="$10,999.00"))
        if detail:
            raw["orderLimit"] = {"101": 250, "103": 0}.get(iid)
            raw.update(brand="Arctic", badges=dict(groupsV2=[dict(members=[
                dict(memId="PURCHASE",content=[dict(type="TEXT",value="10K+ bought since yesterday")]),
                dict(memId="CART",content=[dict(type="TEXT",value="In 200+ people's carts")])
            ])]))
        return raw
    with TestClient(app,base_url=origin) as api:
        with app.state.engine.begin() as c:
            c.execute(db.users.insert().values(id=str(uuid.uuid4()),username="owner",role="admin",enabled=True,
                password_hash=auth.hash_password("top100-test-password!"),created_at=auth.now(),settings=research.DEFAULTS))
        with sync_playwright() as pw:
            context=pw.chromium.launch_persistent_context(str(tmp_path/"profile"),channel="chromium",headless=True,
                args=[f"--disable-extensions-except={folder}",f"--load-extension={folder}"],
                viewport=dict(width=1440,height=1000),accept_downloads=True)
            context.add_init_script("""
                window.batchEvents = [];
                const fetchPage = window.fetch;
                window.fetch = (path, options) => {
                    if (path === '/api/top100/batch' && options?.method === 'POST') {
                        const {action, entry_id} = JSON.parse(options.body);
                        if (action === 'prepare') window.batchEvents.push(['prepare', entry_id]);
                        if (action === 'saved' && window.deferSaved) {
                            document.documentElement.dataset.ackHeld = 'yes';
                            return new Promise(() => {});
                        }
                    }
                    return fetchPage(path, options);
                };
                window.showDirectoryPicker = async ({mode}) => {
                    if (mode !== 'readwrite') throw Error('Expected write permission');
                    if (window.testDirectory === 'Cancel') throw new DOMException('Cancelled', 'AbortError');
                    const root = await navigator.storage.getDirectory();
                    const name = window.testDirectory || 'TOP100 Exports';
                    const folder = await root.getDirectoryHandle(name, {create: true});
                    return {
                        name,
                        requestPermission: async () => 'granted',
                        async getFileHandle(filename, options) {
                            if (name === 'Read only' && options?.create) throw Error('目录写入失败');
                            const file = await folder.getFileHandle(filename, options);
                            return {getFile: () => file.getFile(), async createWritable() {
                                const writer = await file.createWritable();
                                return {
                                    write: bytes => writer.write(bytes),
                                    abort: () => writer.abort(),
                                    async close() {
                                        await writer.close();
                                        window.batchEvents.push(['saved', filename]);
                                    }
                                };
                            }};
                        }
                    };
                };
            """)
            image_requests=[]
            batch_paths = {"/shop/top-100-baby": "201", "/shop/deals/top-100-tech-deals": "202",
                           "/shop/deals/top-100-custom-deals": "203"}
            def route_handler(route):
                req=route.request
                url=urlsplit(req.url)
                if url.netloc=="wmtnb.com":
                    response=api.request(req.method,req.url,content=req.post_data_buffer,
                        headers=req.all_headers(),follow_redirects=False)
                    route.fulfill(status=response.status_code,headers=dict(response.headers),body=response.content)
                elif url.netloc=="i5.walmartimages.com":
                    image_requests.append(req.url)
                    route.fulfill(status=200,content_type="image/png",body=png)
                elif url.netloc=="www.walmart.com" and url.path=="/shop/deals/top100":
                    page=int(parse_qs(url.query).get("page",["1"])[0])
                    visits.append(page)
                    result=dict(itemStacks=[
                        dict(layoutEnum="GRID",meta=dict(subType="SPONSORED_BRANDS"),items=[product("999")]),
                        dict(layoutEnum="GRID",meta=dict(sponsoredLabel="Sponsored by Example Home"),items=[product("998")]),
                        dict(layoutEnum="GRID",items=[product("101" if page==1 else "102"),product("103")])
                    ],paginationV2=dict(maxPage=2,pageProperties=dict(page=page,sort="best_seller")))
                    route.fulfill(status=200,content_type="text/html",body=html(dict(props=dict(pageProps=dict(
                        initialData=dict(data=dict(searchResult=result))))), "<header>Sacramento, 95829</header>")
                    )
                elif url.netloc=="www.walmart.com" and url.path in batch_paths:
                    visits.append(url.path)
                    result=dict(itemStacks=[dict(layoutEnum="GRID",items=[product(batch_paths[url.path])])],
                                paginationV2=dict(maxPage=1,pageProperties=dict(page=1)))
                    route.fulfill(status=200,content_type="text/html",body=html(dict(props=dict(pageProps=dict(
                        initialData=dict(data=dict(searchResult=result)))))))
                elif url.netloc=="www.walmart.com" and url.path.startswith("/ip/"):
                    iid=url.path.rsplit("/",1)[-1]
                    visits.append(iid)
                    route.fulfill(status=200,content_type="text/html",body=html(dict(props=dict(pageProps=dict(
                        initialData=dict(data=dict(product=product(iid,True)))))), "<header>Sacramento, 95829</header><main>Product</main>"))
                else:
                    route.abort()
            context.route("**/*",route_handler)
            errors=[]
            try:
                viewer=context.new_page()
                viewer.on("pageerror",lambda error:errors.append(str(error)))
                viewer.goto(origin+"/login")
                viewer.locator("#username").fill("owner")
                viewer.locator("#password").fill("top100-test-password!")
                viewer.get_by_role("button",name="登录",exact=True).click()
                expect(viewer.locator("#release-assistant")).to_contain_text("已检测到采集助手 v2.3.15")
                acknowledge_release(viewer)
                expect(viewer.locator("#collector-message")).to_contain_text("已连接",timeout=20000)
                viewer.get_by_role("link", name="TOP100 榜单",exact=True).click()
                expect(viewer.locator("#top100-url")).to_have_value(top100.DEFAULT_URL)
                expect(viewer.locator("#top100-batch-start")).to_have_css("cursor","not-allowed")
                expect(viewer.locator("#top100-detail")).not_to_be_checked()
                viewer.locator("#top100-detail").check()
                viewer.locator("#top100-workers").select_option("3")
                viewer.locator("#top100-start").click()
                expect(viewer.locator("#top100-status")).to_have_text("已完成",timeout=65000)
                expect(viewer.locator("#top100-bar")).to_be_hidden()
                expect(viewer.locator("#top100-results tbody tr")).to_have_count(3)
                expect(viewer.locator("#top100-results tbody tr").first).to_contain_text("10K+")
                expect(viewer.locator("#top100-results tbody tr").first).to_contain_text("200+")
                expect(viewer.locator("#top100-results tbody tr").first).to_contain_text("$109.99")
                expect(viewer.locator("#top100-quality")).to_have_text("榜单完整 · 已采 2/2 页 · 实际排序 Best Seller · 邮编 95829")
                assert visits[:2]==[1,2] and set(visits[2:])=={"101","102","103"}
                expect(viewer.locator("#top100-results").get_by_text("待补采")).to_have_count(3)
                expect(viewer.locator("#top100-inventory")).to_have_text("补采库存参考（3）")
                viewer.locator("#top100-inventory").click()
                expect(viewer.locator("#top100-inventory-status")).to_contain_text("补齐 2 件",timeout=65000)
                expect(viewer.locator("#top100-result-count")).to_contain_text("库存参考 2/3 件有值")
                expect(viewer.locator("#top100-results").get_by_text("商品页未提供")).to_have_count(1)
                expect(viewer.locator("#top100-inventory")).to_have_text("补采库存参考（1）")
                assert not viewer.locator("#top100-results").get_by_text("Floor Lamp 999").count()
                viewer.locator("#top100-search").fill("103")
                expect(viewer.locator("#top100-results tbody tr")).to_have_count(1)
                viewer.locator("#top100-search").clear()
                for fmt in ("csv","json"):
                    with viewer.expect_download() as output:
                        viewer.locator(f'[data-top-export="{fmt}"]').click()
                    value=output.value.path().read_text(encoding="utf-8-sig")
                    assert "Floor Lamp 101" in value and "10K+" in value and "999" not in value
                with viewer.expect_download(timeout=30000) as workbook:
                    viewer.locator('[data-top-export="xlsx"]').click()
                assert workbook.value.suggested_filename.startswith("walmart-top100-")
                with zipfile.ZipFile(workbook.value.path()) as z:
                    assert z.testzip() is None
                    assert "Floor Lamp 101" in z.read("xl/worksheets/sheet1.xml").decode()
                    assert len([name for name in z.namelist() if name.startswith("xl/media/")])==3
                with viewer.expect_download(timeout=30000) as pictures:
                    viewer.locator('[data-top-export="images"]').click()
                with zipfile.ZipFile(pictures.value.path()) as z:
                    assert z.testzip() is None and set(z.namelist())=={"001_101.png","002_103.png","003_102.png"}
                out=Path(os.getenv("TOP100_SCREENSHOT_DIR",str(tmp_path)))
                out.mkdir(parents=True,exist_ok=True)
                viewer.screenshot(path=str(out/"top100-desktop.png"),full_page=True)
                viewer.set_viewport_size(dict(width=390,height=844))
                assert viewer.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
                viewer.screenshot(path=str(out/"top100-mobile.png"),full_page=True)
                viewer.reload()
                expect(viewer).to_have_url(origin + "/top100")
                expect(viewer.locator("#top100-results tbody tr")).to_have_count(3)
                expect(viewer.locator("#top100-preset option")).to_have_count(21)
                viewer.set_viewport_size(dict(width=1440,height=1000))
                preset_menu = viewer.locator("#top100-batch-presets summary")
                preset_menu.click()
                viewer.get_by_role("button", name="新增个人预设").click()
                personal = viewer.get_by_role("dialog", name="新增个人预设")
                personal.get_by_label("榜单名称").fill("我的数码榜")
                personal_url = "https://www.walmart.com/browse/electronics/123?sort=best_seller"
                personal.get_by_label("榜单 URL").fill(personal_url)
                personal.get_by_role("button", name="保存预设").click()
                expect(personal).to_be_hidden()
                viewer.locator("#top100-batch-choices").get_by_label("我的数码榜", exact=True).check()
                expect(viewer.locator(".top100-queue-title")).to_have_text("我的数码榜")
                viewer.get_by_role("button", name="移除 我的数码榜").click()
                viewer.reload()
                expect(viewer).to_have_url(origin + "/top100")
                expect(viewer.locator("#top100-preset option")).to_have_count(22)
                viewer.locator("#top100-preset").select_option(personal_url)
                expect(viewer.locator("#top100-url")).to_have_value(personal_url)
                preset_menu.click()
                viewer.get_by_role("button", name="编辑 我的数码榜").click()
                editor = viewer.get_by_role("dialog", name="编辑个人预设")
                editor.get_by_label("榜单名称").fill("数码精选")
                editor.get_by_role("button", name="保存预设").click()
                expect(editor).to_be_hidden()
                viewer.get_by_role("button", name="编辑 数码精选").click()
                viewer.once("dialog", lambda dialog: dialog.accept())
                editor.get_by_role("button", name="删除预设").click()
                expect(editor).to_be_hidden()
                expect(viewer.locator("#top100-preset option")).to_have_count(21)
                preset_menu.click()
                tech = next(preset["url"] for preset in top100.PRESETS if preset["name"] == "top-100-tech")
                viewer.locator("#top100-preset").select_option(tech)
                expect(viewer.locator("#top100-url")).to_have_value(tech)
                preset_menu.click()
                choices = viewer.locator("#top100-batch-choices")
                choices.get_by_label("top-100-baby",exact=True).check()
                choices.get_by_label("top-100-tech",exact=True).check()
                preset_menu.click()
                custom = "https://www.walmart.com/shop/deals/top-100-custom-deals?sort=best_seller"
                viewer.locator("#top100-url").fill(custom + "&page=6")
                viewer.locator("#top100-add").click()
                initial_queue = ["top-100-baby", "top-100-tech", "top-100-custom"]
                queue_names = viewer.locator(".top100-queue-title")
                expect(queue_names).to_have_text(initial_queue)
                preset_menu.click()
                select_all = viewer.get_by_role("button", name="全选", exact=True)
                deselect_all = viewer.get_by_role("button", name="取消全选", exact=True)
                expect(choices.locator("input:checked")).to_have_count(2)
                select_all.click()
                expect(choices.locator("input:checked")).to_have_count(20)
                expect(queue_names).to_have_text(initial_queue + [p["name"] for p in top100.PRESETS if p["name"] not in initial_queue])
                expect(select_all).to_be_disabled()
                deselect_all.click()
                expect(choices.locator("input:checked")).to_have_count(0)
                expect(queue_names).to_have_text(["top-100-custom"])
                expect(select_all).to_be_enabled()
                expect(deselect_all).to_be_disabled()
                preset_menu.click()
                viewer.get_by_role("button", name="移除 top-100-custom").click()
                preset_menu.click()
                choices.get_by_label("top-100-baby",exact=True).check()
                choices.get_by_label("top-100-tech",exact=True).check()
                preset_menu.click()
                viewer.locator("#top100-add").click()
                expect(queue_names).to_have_text(initial_queue)
                expect(viewer.locator("#top100-detail")).not_to_be_checked()
                expect(viewer.locator("#top100-batch-mode")).to_have_value("list")
                expect(viewer.locator("#top100-batch-start")).to_have_text("选择文件夹并启动")
                expect(viewer.locator("#top100-batch-start")).to_be_enabled()
                viewer.evaluate("window.testDirectory = 'Cancel'")
                viewer.locator("#top100-batch-start").click()
                expect(viewer.locator("#top100-batch-start")).to_be_enabled()
                assert viewer.evaluate("window.batchEvents.length") == 0
                viewer.evaluate("window.testDirectory = 'Read only'")
                viewer.locator("#top100-batch-start").click()
                expect(viewer.locator("#top100-folder-name")).to_have_text("Read only")
                expect(viewer.locator("#top100-batch-status")).to_contain_text("目录写入失败",timeout=45000)
                assert visits[-1] == "/shop/top-100-baby"
                assert viewer.evaluate("window.batchEvents.length") == 1
                viewer.evaluate("window.testDirectory = 'TOP100 Exports'")
                viewer.locator("#top100-folder").click()
                expect(viewer.locator("#top100-folder-name")).to_have_text("TOP100 Exports")
                viewer.evaluate("window.deferSaved = true")
                viewer.locator("#top100-batch-start").click()
                expect(viewer.locator("html")).to_have_attribute("data-ack-held", "yes", timeout=45000)
                original = viewer.evaluate("window.batchEvents.find(([event]) => event === 'saved')[1]")
                viewer.locator("#logout").click()
                viewer.wait_for_url("**/login")
                viewer.locator("#username").fill("owner")
                viewer.locator("#password").fill("top100-test-password!")
                viewer.get_by_role("button",name="登录",exact=True).click()
                expect(viewer.locator("#keyword-query")).to_be_visible(timeout=15000)
                viewer.get_by_role("link", name="TOP100 榜单",exact=True).click()
                expect(viewer.locator("#top100-batch-status")).to_contain_text("已恢复批量队列")
                expect(viewer.locator("#top100-batch-queue li").first).to_contain_text("已采集 · 待保存 Excel")
                expect(viewer.locator("#top100-batch-start")).to_have_text("选择文件夹并继续")
                expect(viewer.locator("#top100-batch-start")).to_be_enabled()
                viewer.locator("#top100-batch-start").click()
                expect(viewer.locator("#top100-folder-name")).to_have_text("TOP100 Exports")
                expect(viewer.locator("#top100-batch-status")).to_have_text("批量查询结束，已保存 3 / 3 份 Excel。",timeout=65000)
                assert visits[-3:] == list(batch_paths)
                events = viewer.evaluate("window.batchEvents")
                assert [event[0] for event in events] == ["prepare", "prepare", "saved", "prepare", "saved"]
                filenames = [original, events[2][1], events[4][1]]
                for filename, category, iid in zip(filenames, ("baby", "tech", "custom"), batch_paths.values()):
                    assert filename.startswith(f"walmart-top-100-{category}-") and filename.endswith(".xlsx")
                    workbook_data = viewer.evaluate("""async filename => {
                        const root = await navigator.storage.getDirectory();
                        const folder = await root.getDirectoryHandle('TOP100 Exports');
                        const file = await (await folder.getFileHandle(filename)).getFile();
                        const bytes = new Uint8Array(await file.arrayBuffer());
                        return btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(''));
                    }""", filename)
                    with zipfile.ZipFile(io.BytesIO(base64.b64decode(workbook_data))) as z:
                        assert z.testzip() is None and f"Floor Lamp {iid}" in z.read("xl/worksheets/sheet1.xml").decode()
                        assert any(name.startswith("xl/media/") for name in z.namelist())
                viewer.screenshot(path=str(out/"top100-batch-desktop.png"),full_page=True)
                viewer.set_viewport_size(dict(width=390,height=844))
                assert viewer.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
                preset_menu.click()
                expect(choices).to_be_visible()
                expect(select_all).to_be_disabled()
                expect(deselect_all).to_be_disabled()
                assert viewer.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
                preset_menu.click()
                viewer.screenshot(path=str(out/"top100-batch-mobile.png"),full_page=True)
                assert not errors,errors
            finally:
                context.close()
