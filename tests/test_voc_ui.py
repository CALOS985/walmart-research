import io
import uuid
import zipfile
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from service import auth, browser, database as db, research
from service.app import create_app
from service.voc_engine import ai
from test_worker import html


def test_voc_collector_and_review_evidence_ui(tmp_path, test_database_url, acknowledge_release, monkeypatch):
    origin = "https://wmtnb.com"
    monkeypatch.setenv("VOC_MODEL_SECRET", "test-only-browser-encryption-secret-32-chars")
    monkeypatch.setattr(ai, "test_model", lambda credentials: None)
    folder = tmp_path / "extension"
    with zipfile.ZipFile(io.BytesIO(browser.archive())) as archive:
        archive.extractall(folder)
    folder /= "walmart-server-collector"
    app = create_app(test_database_url, origin)
    product = {"usItemId":"1234", "name":"Floor lamp demo", "brand":"Demo"}
    row = {"reviewId":"1", "reviewTitle":"Good quality", "reviewText":"Good quality and easy to clean, but the fan is loud.",
           "rating":5, "reviewSubmissionTime":"2026-11-20", "itemId":"2345"}

    with TestClient(app, base_url=origin) as api, sync_playwright() as pw:
        with app.state.engine.begin() as c:
            c.execute(db.users.insert().values(id=str(uuid.uuid4()), username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("voc-test-password!"), created_at=auth.now(), settings=research.DEFAULTS))
        context = pw.chromium.launch_persistent_context(str(tmp_path / "profile"), channel="chromium", headless=True,
            viewport={"width":1440,"height":1000}, args=[f"--disable-extensions-except={folder}",f"--load-extension={folder}"])
        try:
            def route_handler(route):
                req = route.request
                address = urlsplit(req.url)
                if address.scheme == "file":
                    route.continue_()
                elif address.netloc == "wmtnb.com":
                    result = api.request(req.method, req.url, content=req.post_data_buffer, headers=req.all_headers(),
                                         follow_redirects=False)
                    route.fulfill(status=result.status_code, headers=dict(result.headers), body=result.content)
                elif address.netloc == research.DEFAULT_SITE_HOST:
                    data = {"product":product}
                    page, seo = "/ip/[...itemParams]", ""
                    if address.path.startswith("/reviews/"):
                        page = "/reviews/product/[id]"
                        seo = '<link rel="canonical" href="/reviews/product/9876">'
                        data["product"] = {"canonicalUrl":"/ip/Floor-lamp-demo/1234", "name":"Floor lamp demo"}
                        data["reviews"] = {"customerReviews":[row], "reviewsWithTextCount":1, "totalReviewCount":2,
                                           "pagination":{"pages":[{"num":1,"active":True}]}}
                    route.fulfill(status=200, content_type="text/html", body=seo + html({"page":page, "query":{"id":"1234"},
                        "props":{"pageProps":{"initialData":{"data":data}}}}))
                else:
                    route.abort()

            context.route("**/*", route_handler)
            viewer = context.new_page()
            errors = []
            viewer.on("pageerror", lambda error: errors.append(str(error)))
            viewer.goto(origin + "/login")
            viewer.locator("#username").fill("owner")
            viewer.locator("#password").fill("voc-test-password!")
            viewer.get_by_role("button", name="登录", exact=True).click()
            acknowledge_release(viewer)
            viewer.get_by_role("link", name="商品评论 VOC", exact=True).click()
            viewer.get_by_role("button", name="配置 AI 模型", exact=True).click()
            model = viewer.get_by_role("dialog", name="配置 AI 模型")
            expect(model.get_by_role("link")).to_have_count(6)
            expect(model.get_by_role("link", name="WorkBuddy ↗")).to_have_attribute("href", "https://www.workbuddy.cn/profile/keys")
            expect(model.get_by_role("link", name="API 大模型 Key 导航 ↗")).to_have_attribute("href", "https://sginb.com/")
            picker = model.get_by_role("combobox", name="模型", exact=True)
            custom = model.get_by_label("模型 ID", exact=True)
            expect(picker).to_have_value("deepseek-flash")
            expect(custom).to_be_hidden()
            model.get_by_label("模型厂商").select_option("tencent")
            expect(picker).to_have_value("hy4-flash")
            model.get_by_label("模型厂商").select_option("deepseek")
            picker.select_option("")
            custom.fill("https://api.deepseek.com/V1")
            model.get_by_label("API Key", exact=True).fill("fixture-ui-key-secret")
            model.get_by_role("button", name="仅保存", exact=True).click()
            expect(model.get_by_role("status")).to_contain_text("模型 ID 填入了接口网址")
            custom.fill("namespace/custom-model")
            model.get_by_role("button", name="仅保存", exact=True).click()
            expect(model.get_by_role("status")).to_have_text("模型已保存。")
            expect(custom).to_have_value("namespace/custom-model")
            expect(model.get_by_label("API Key", exact=True)).to_have_value("")
            picker.select_option("deepseek-flash")
            model.get_by_role("button", name="保存并测试", exact=True).click()
            expect(model.get_by_role("status")).to_contain_text("模型已保存。连接成功")
            expect(custom).to_be_hidden()
            model.get_by_role("button", name="测试已保存模型").click()
            expect(model.get_by_role("status")).to_contain_text("连接成功")
            model.screenshot(path=str(tmp_path / "voc-model-configuration.png"))
            viewer.keyboard.press("Escape")
            viewer.locator("#voc-item").fill("1234")
            viewer.get_by_role("button", name="开始采集", exact=True).click()
            expect(viewer.locator("#voc-badge")).to_have_text("已遍历评论分页", timeout=55000)
            expect(viewer.locator("#voc-result-title")).to_have_text("Floor lamp demo")
            expect(viewer.locator(".voc-ai")).to_contain_text("DeepSeek · deepseek-flash")
            expect(viewer.locator("#voc-sample")).to_contain_text("Walmart 多变体共用评论")
            viewer.locator("#voc-scope").select_option("current")
            expect(viewer.locator("#voc-sample")).to_contain_text("仅当前变体 0 / 1 条")
            viewer.locator("#voc-scope").select_option("other")
            expect(viewer.locator("#voc-sample")).to_contain_text("其他变体 1 / 1 条")
            viewer.get_by_role("button", name="查看 1 条抱怨").click()
            expect(viewer.locator("#voc-review-count")).to_have_text("1 条匹配评论 · 负面")
            assert "sentiment=negative" in viewer.get_by_role("link", name="CSV").get_attribute("href")
            viewer.get_by_role("button", name="分析概览", exact=True).click()
            viewer.locator('[data-voc-star="5"]').click()
            expect(viewer.locator("#voc-review-count")).to_contain_text("1 条")
            viewer.get_by_role("button", name="查看原文").click()
            expect(viewer.locator("#modal-body")).to_contain_text("Good quality and easy to clean")
            expect(viewer.locator("#modal-body")).to_contain_text("标签与证据")
            expect(viewer.locator("#modal")).to_contain_text("Item 2345")
            viewer.keyboard.press("Escape")
            viewer.get_by_role("button", name="商品资料", exact=True).click()
            expect(viewer.locator("#voc-product")).to_contain_text("Demo")
            viewer.get_by_role("button", name="分析概览", exact=True).click()
            with viewer.expect_download() as png:
                viewer.get_by_role("button", name="下载 PNG").click()
            assert png.value.path().read_bytes().startswith(b"\x89PNG")
            with viewer.expect_download() as download:
                viewer.get_by_role("link", name="离线报告").click()
            offline = tmp_path / "offline-voc.html"
            download.value.save_as(offline)
            report = context.new_page()
            report.on("pageerror", lambda error: errors.append(str(error)))
            requests = []
            report.on("request", lambda req: requests.append(req.url))
            report.goto(offline.as_uri())
            expect(report.get_by_text("离线报告", exact=True).first).to_be_visible()
            expect(report.get_by_role("heading", name="高星中的抱怨")).to_be_visible()
            expect(report.locator("#sample-badge")).to_have_text("导出筛选样本")
            expect(report.locator("#average")).to_have_text("5.00")
            expect(report.get_by_text("Python 本地工作台")).to_have_count(0)
            report.locator("[data-group='high_star_complaints']").first.click()
            expect(report.locator("#rating-filter")).to_have_value("good")
            expect(report.locator("#filtered-count")).to_contain_text("1 / 1 条")
            report.locator("#review-rows").get_by_role("button", name="查看原文").click()
            expect(report.get_by_role("dialog")).to_contain_text("Item 2345")
            expect(report.get_by_role("dialog")).to_contain_text("Good quality and easy to clean")
            report.keyboard.press("Escape")
            report.get_by_role("button", name="清除筛选").click()
            report.locator("#review-search").fill("unmatched text")
            expect(report.get_by_text("没有匹配的评论", exact=True)).to_be_visible()
            report.locator("#word-section > summary").click()
            with report.expect_download() as word_cloud:
                report.get_by_role("button", name="下载 PNG").click()
            assert word_cloud.value.path().read_bytes().startswith(b"\x89PNG")
            report.set_viewport_size({"width":390,"height":900})
            assert report.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
            assert all(urlsplit(url).scheme in {"file", "data"} for url in requests), requests
            report.close()
            viewer.get_by_role("button", name="导入评论文件").wait_for()
            viewer.locator("#voc-files").set_input_files({"name":"reviews.csv","mimeType":"text/csv",
                "buffer":b"reviewId,reviewText,rating\nnew,Good performance,5\n"})
            expect(viewer.locator("#voc-badge")).to_have_text("导入样本")
            viewer.set_viewport_size({"width":390,"height":900})
            assert viewer.evaluate("document.documentElement.scrollWidth <= innerWidth+2")
            viewer.screenshot(path=str(tmp_path/"voc-mobile.png"),full_page=True)
            assert not errors, errors
        finally:
            context.close()
