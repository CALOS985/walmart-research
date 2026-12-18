"""Browser tests for the channel editor. Network calls are disabled; credentials are fake."""
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


STATIC = Path(__file__).resolve().parents[1] / "static"


@pytest.fixture
def channels():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 810, "height": 890})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda route: route.abort())
        page.set_content('<main class="ai-desk"><div class="ai-rail"></div>'
                         '<div class="ai-stage"><div id="agent-content"></div></div></main>')
        for sheet in ("style", "workspace", "agent", "agent-channels"):
            page.add_style_tag(path=STATIC / f"{sheet}.css")
        page.add_script_tag(path=STATIC / "agent-channels.js")
        page.evaluate("""() => {
          window.esc = value => {
            const node = document.createElement("span");
            node.textContent = value ?? "";
            return node.innerHTML;
          };
          window.calls = [];
          window.settings = {
            channels: [], active_id: "", limit: 20, storage_ready: true,
            providers: [
              {id:"deepseek", label:"DeepSeek", base_url:"https://deepseek.example", protocol:"chat", models:["preset-a","preset-b"]},
              {id:"openai", label:"OpenAI", base_url:"https://openai.example", protocol:"chat", models:["preset-c"]},
              {id:"custom", label:"自定义渠道", base_url:"", protocol:"chat", custom:true, models:[]}
            ]
          };
          window.api = async (url, body) => {
            calls.push({url, body});
            if (window.fail) throw Error("错误 " + body.api_key);
            if (url.endsWith("/models")) return {models:["available-a", "available-b"]};
            if (url.endsWith("/test")) return {ok:true, message:"测试连接成功"};
            if (url !== "/api/agent/channels") throw Error("unexpected API");
            const next = structuredClone(settings);
            if (body.action === "save") {
              const {api_key, action, activate, ...row} = body;
              row.id ||= "saved";
              row.configured = true;
              row.revision = "2";
              next.channels = [...next.channels.filter(c => c.id !== row.id), row];
              if (activate) next.active_id = row.id;
            }
            if (body.action === "select") next.active_id = body.id;
            if (body.action === "delete") {
              next.channels = next.channels.filter(c => c.id !== body.id);
              if (next.active_id === body.id) next.active_id = "";
            }
            return next;
          };
          window.mount = () => agentChannels.mount(document.querySelector("#agent-content"), settings,
            updated => { window.settings = updated; });
          mount();
        }""")
        try:
            yield page
        finally:
            browser.close()
            assert not errors


def test_test_and_fetch_are_opt_in_and_save_never_echoes_key(channels):
    page = channels
    expect(page.locator("#ac-model")).to_have_value("preset-a")
    expect(page.locator("#ac-manual")).to_be_hidden()
    expect(page.locator('[data-preset="1"]')).to_have_css("border-top-width", "1px")
    page.locator("#ac-fetch").click()
    expect(page.locator(".ac-status")).to_contain_text("密钥")
    assert page.evaluate("calls") == []
    page.locator("#ac-key").fill("fake-browser-token")
    assert page.evaluate("calls") == []
    page.locator("#ac-fetch").click()
    page.locator("#ac-model").select_option("available-b")
    page.locator("#ac-test").click()
    expect(page.locator(".ac-status")).to_contain_text("测试连接成功")
    assert page.evaluate("settings.channels") == []
    page.locator("#ac-name").fill("<img src=x> 个人")
    page.locator("#ac-save").click()
    expect(page.locator(".ac-current")).to_contain_text("available-b")
    expect(page.locator(".ac-current img")).to_have_count(0)
    assert "fake-browser-token" not in page.content()
    assert page.evaluate("settings.active_id") == "saved"
    page.locator('[data-act="edit"]').click()
    expect(page.locator("#ac-key")).to_have_value("")
    expect(page.locator("#ac-manual")).to_have_value("available-b")
    page.locator("#ac-save").click()
    saved = page.evaluate("calls.at(-1).body")
    assert "api_key" not in saved and saved["revision"] == "2"
    assert saved["model"] == "available-b"


def test_custom_channel_on_mobile_requires_new_credentials_and_redacts_errors(channels):
    page = channels
    page.set_viewport_size({"width": 340, "height": 740})
    page.locator("#ac-key").fill("fake-original-key")
    page.locator("[data-preset]").filter(has_text="Responses 中转").click()
    expect(page.locator("#ac-key")).to_have_value("")
    expect(page.locator("#ac-protocol")).to_have_value("responses")
    page.locator("#ac-base").fill("http://example.net")
    page.locator("#ac-save").click()
    expect(page.locator(".ac-status")).to_contain_text("HTTPS")
    assert page.evaluate("calls") == []
    page.locator("#ac-base").fill("https://proxy.example/v1")
    page.locator("#ac-key").fill("fake-new-key")
    page.locator("#ac-manual").fill("my-model")
    page.evaluate("window.fail = true")
    page.locator("#ac-test").click()
    expect(page.locator(".ac-error")).to_contain_text("错误")
    assert "fake-new-key" not in page.locator(".ac-settings").inner_text()
    page.locator("#ac-protocol").select_option("anthropic")
    expect(page.locator("#ac-key")).to_have_value("")
    page.locator("#ac-key").fill("fake-third-key")
    page.evaluate("window.fail = false")
    page.locator("#ac-save").click()
    saved = page.evaluate("calls.at(-1).body")
    assert saved["protocol"] == "anthropic" and saved["model"] == "my-model"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_readonly_voc_select_delete_and_dirty_confirm(channels):
    page = channels
    page.evaluate("""() => {
      settings.channels.push({id:"voc", name:"个人 VOC", provider:"deepseek", model:"v", readonly:true, configured:true, protocol:"chat"});
      mount();
    }""")
    expect(page.locator('[data-act="delete"]')).to_have_count(0)
    expect(page.locator('[data-act="edit"]')).to_have_count(0)
    page.locator('[data-act="select"]').click()
    assert page.evaluate("settings.active_id") == "voc"
    page.locator("#ac-add").click()
    page.locator("#ac-key").fill("another-fake-key")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#ac-back").click()
    expect(page.locator("#ac-key")).to_have_value("another-fake-key")
    page.locator("#ac-save").click()
    expect(page.locator(".ac-row")).to_have_count(2)
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator('[data-act="delete"]').click()
    expect(page.locator(".ac-row")).to_have_count(2)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator('[data-act="delete"]').click()
    expect(page.locator(".ac-row")).to_have_count(1)
    assert page.evaluate("settings.channels[0].id") == "voc"
