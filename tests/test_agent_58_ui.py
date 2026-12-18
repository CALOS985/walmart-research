"""Verify real streaming to the browser while the last part is still blocked."""
from threading import Event

from playwright.sync_api import expect

from service import agent_channels
from test_dashboard_menus_ui import dashboard
from test_server import page as sample


def start(p, monkeypatch):
    monkeypatch.setenv("VOC_MODEL_SECRET", "isolated-browser-fixture"*3)
    p.set_default_timeout(11000)
    origin = p.url.split('/overview')[0]
    headers = {"Origin": origin, "X-CSRF-Token":p.request.get(origin+"/api/auth/me").json()["csrf"]}
    assert p.request.post(origin+"/api/pages/import",headers=headers,data={"pages":[sample(maximum=1)]}).ok
    assert p.request.post(origin+"/api/agent/channels",headers=headers,data={
        "action":"save", "provider":"deepseek", "name":"离线回归", "model":"mock",
        "api_key":"only-a-test-value"}).ok
    p.reload()
    expect(p.locator("#main-chart")).to_be_visible(timeout=11000)
    p.locator("#agent-toggle").click()
    expect(p.locator("#agent-input")).to_be_visible()
    expect(p.locator("#agent-stream")).to_be_checked()
    expect(p.locator("#agent-auto")).to_be_checked()
    expect(p.locator("#agent-input")).to_have_attribute("placeholder","输入关键词或 Item ID，例如「分析沙发近 30 天的价格走势」")


def test_source_confirmation_and_streaming_from_drawer(dashboard, monkeypatch):
    p = dashboard
    gate, calls = Event(), []
    def stream(cfg, messages, stopped):
        calls.append(messages)
        yield {"delta":"核对排名 [1]"}
        gate.wait(15)
        yield {"delta":"。商品 [2] <img src=x>"}
        yield {"usage":{"total_tokens":125}}
    monkeypatch.setattr(agent_channels, "stream", stream)
    start(p, monkeypatch)
    question = "比较 floor lamp 中的商品 101 和 102 的价格"
    p.locator("#agent-input").fill(question)
    p.locator("#ai-close").click()
    assert p.url.endswith("/overview")
    p.locator("#agent-toggle").click()
    expect(p.locator("#agent-input")).to_have_value(question)
    p.locator("#agent-send").click()
    expect(p.locator(".ai-match").first).to_be_visible()
    assert not calls
    assert p.locator(".ai-match").count() >= 2
    for b in p.locator(".ai-match input").all():
        b.uncheck()
    expect(p.locator("#ai-match-confirm")).to_be_disabled()
    p.locator('.ai-match:has-text("关键词 ·") input').first.check()
    p.locator('.ai-match:has-text("商品 ·") input').first.check()
    try:
        p.locator("#ai-match-confirm").click()
        expect(p.locator("#agent-partial")).to_have_text("核对排名 [1]")
        expect(p.locator("#agent-send")).to_have_text("停止")
        assert len(calls) == 1 and "关键词 ·" in calls[0][-1]["content"]
    finally:
        gate.set()
    expect(p.locator(".ai-links .ai-cite")).to_have_count(2)
    expect(p.locator(".ai-response img")).to_have_count(0)
    expect(p.locator(".ai-response .ai-cite")).to_have_count(2)
    p.locator(".ai-links .ai-cite").filter(has_text="关键词").click()
    expect(p.locator(".ai-evidence")).to_contain_text("floor lamp")
    p.locator("#ai-origin").click()
    expect(p.locator("#ai-records tbody tr")).to_have_count(2)
    p.keyboard.press("Escape")
    expect(p.locator("#ai-drawer")).to_be_visible()
    expect(p.locator(".at-plot").first).to_be_visible()
    p.locator("#ai-expand").click()
    expect(p.locator("#ai-drawer")).to_have_count(0)
    expect(p.locator(".ai-links")).to_be_visible()
    assert p.url.endswith("/agent")
    p.reload()
    p.locator("[data-chat]").first.click()
    expect(p.locator(".ai-links .ai-cite")).to_have_count(2)
    assert len(calls) == 1


def test_prompt_library_and_mobile_drawer(dashboard, monkeypatch):
    p=dashboard
    start(p, monkeypatch)
    p.set_viewport_size({"width":390,"height":844})
    p.locator("#agent-input").fill("这条提示词暂不发送")
    p.locator("#agent-templates").click()
    p.locator("#at-create").click()
    p.locator("#at-name").fill("周报")
    p.locator('.at-editor button[type=submit]').click()
    expect(p.locator(".at-prompt h3")).to_have_text("周报")
    p.locator('[data-do=use]').click()
    expect(p.locator("#agent-input")).to_have_value("这条提示词暂不发送")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert p.evaluate("document.querySelector('.ai-chat').scrollWidth<=document.querySelector('.ai-chat').clientWidth+1")
    p.locator("#agent-attach").click()
    p.locator("#ai-attach").click()
    expect(p.locator(".ai-chip")).to_have_count(1)
    p.locator("#agent-attach").click()
    p.locator("#ai-picker select").select_option("watch")
    p.locator("#ai-attach").click()
    expect(p.locator(".ai-chip")).to_have_count(2)
    p.locator("[data-remove]").first.click()
    expect(p.locator(".ai-chip")).to_have_count(1)
    p.keyboard.press("Escape")
    expect(p.locator("#ai-drawer")).to_have_count(0)
    expect(p.locator("#main-chart")).to_be_visible()
    assert p.url.endswith("/overview")
