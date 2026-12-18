import io
import json
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from service import browser


ORIGIN = "https://wmtnb.com"


def installed_page(context, url):
    return next((tab for tab in context.pages if tab.url.startswith(url)), None) or context.wait_for_event(
        "page", predicate=lambda tab: tab.url.startswith(url), timeout=12000)


def launch(playwright, profile, extension):
    return playwright.chromium.launch_persistent_context(
        str(profile), channel="chromium", headless=True,
        args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"],
        viewport={"width": 1100, "height": 740},
    )


def open_extension_manager(context, extension_id):
    manager = context.new_page()
    manager.goto("chrome://extensions/")
    developer = manager.locator("extensions-toolbar #devMode")
    if developer.get_attribute("aria-pressed") != "true":
        developer.click()
    item = manager.locator(f'extensions-item[id="{extension_id}"]')
    expect(item.locator("#dev-reload-button")).to_be_enabled()
    return item


def test_install_and_update_show_confirmation_once(tmp_path):
    config = browser.configuration(ORIGIN)
    page_url = f"chrome-extension://{config['extension_id']}/installed.html"
    with ZipFile(io.BytesIO(browser.archive())) as package:
        package.extractall(tmp_path)
    extension = tmp_path / "walmart-server-collector"
    with sync_playwright() as playwright:
        with launch(playwright, tmp_path / "fresh", extension) as context:
            confirmation = installed_page(context, page_url)
            expect(confirmation.get_by_role("heading", name="采集助手安装成功")).to_be_visible()
            expect(confirmation.locator("#version")).to_have_text("v" + config["version"])
            assert confirmation.locator(".brand img").evaluate("(img) => img.complete && img.naturalWidth > 0")
            assert confirmation.evaluate("""async () => {
                const current = await chrome.tabs.getCurrent();
                const [active] = await chrome.tabs.query({active: true, currentWindow: true});
                return current.id === active.id;
            }""")
            confirmation.screenshot(path=str(tmp_path / "installation-success.png"))
            confirmation.set_viewport_size({"width": 360, "height": 650})
            assert confirmation.evaluate("document.documentElement.scrollWidth === innerWidth")
            confirmation.route(ORIGIN + "/", lambda route: route.fulfill(
                content_type="text/html; charset=utf-8", body="<title>沃尔玛调研看板</title>"))
            confirmation.get_by_role("link", name="打开沃尔玛调研看板").click()
            expect(confirmation).to_have_url(ORIGIN + "/")
            expect(confirmation).to_have_title("沃尔玛调研看板")
            item = open_extension_manager(context, config["extension_id"])
            item.locator("#dev-reload-button").click()
            confirmation.wait_for_timeout(1000)
            assert all(not tab.url.startswith(page_url) for tab in context.pages)

        manifest = extension / "manifest.json"
        current_manifest = manifest.read_text(encoding="utf-8")
        worker = extension / "background.js"
        current_worker = worker.read_text(encoding="utf-8")
        previous = json.loads(current_manifest)
        previous["version"] = "2.3.8"
        manifest.write_text(json.dumps(previous), encoding="utf-8")
        worker.write_text('"use strict";\n', encoding="utf-8")  # Older helpers did not show an install page.
        profile = tmp_path / "upgrade"
        with launch(playwright, profile, extension) as context:
            item = open_extension_manager(context, config["extension_id"])
            manifest.write_text(current_manifest, encoding="utf-8")
            worker.write_text(current_worker, encoding="utf-8")
            item.locator("#dev-reload-button").click()
            updated = installed_page(context, page_url)
            expect(updated.get_by_role("heading", name="采集助手更新成功")).to_be_visible()
            expect(updated.locator("#version")).to_have_text("v" + config["version"])
            updated.close()
        with launch(playwright, profile, extension) as context:
            context.new_page().wait_for_timeout(1000)
            assert all(not tab.url.startswith(page_url) for tab in context.pages)
