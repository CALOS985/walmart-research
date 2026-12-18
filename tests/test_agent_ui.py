"""The real SPA, SQL storage and channel editor, with no paid inference requests."""
from threading import Event

from playwright.sync_api import expect

from service import agent_channels
from test_dashboard_menus_ui import dashboard


def setup(page, monkeypatch):
    monkeypatch.setenv("VOC_MODEL_SECRET", "local-test-value"*3)
    monkeypatch.setattr(agent_channels, "_request", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("No external API traffic allowed")))
    page.set_default_timeout(6000)
    page.locator('[data-view="agent"]').click()
    expect(page.locator("#agent-input")).to_be_visible()
    assert page.url.endswith("/agent")
    expect(page.locator("#agent-send")).to_be_disabled()
    page.locator("#agent-input").fill("第一条测试")
    page.locator("#agent-settings").click()
    page.locator("#ac-key").fill("mock-model-key")
    page.locator("#ac-name").fill("调研测试")
    page.locator("#ac-save").click()
    expect(page.locator(".ac-current")).to_be_visible()
    assert "mock-model-key" not in page.content()
    page.locator("#agent-return").click()
    # Exercise the original direct, non-streaming flow. Streaming is covered separately.
    page.locator("#agent-auto").uncheck()
    page.locator("#agent-stream").uncheck()
    expect(page.locator("#agent-input")).to_have_value("第一条测试")
    expect(page.locator("#agent-send")).to_be_enabled()


def test_agent_roundtrip(dashboard, monkeypatch):
    p = dashboard
    recorded = []
    def reply(config, messages):
        recorded.append(messages)
        return {"text": "**结论** <img src=x onerror=alert()>", "usage": {"total_tokens": 42}}
    monkeypatch.setattr(agent_channels, "complete", reply)
    setup(p, monkeypatch)
    p.locator("#agent-attach").click()
    p.locator("#ai-picker select").select_option("watch")
    expect(p.locator(".ai-preview")).to_contain_text("今日关注")
    assert not recorded
    p.locator("#ai-attach").click()
    p.locator("#agent-input").press("Shift+Enter")
    assert not recorded
    p.locator("#agent-input").press("Enter")
    expect(p.locator(".ai-response")).to_contain_text("<img")
    expect(p.locator(".ai-response strong")).to_have_text("结论")
    expect(p.locator("#agent-content img")).to_have_count(0)
    assert "今日关注" in recorded[0][-1]["content"]
    p.locator("#agent-input").fill("再说一次")
    p.locator("#agent-send").click()
    # The in-flight placeholder uses the same styles as a saved answer.
    expect(p.locator(".ai-response strong")).to_have_text(["结论", "结论"])
    expect(p.locator("#agent-partial")).to_have_count(0)
    assert len(recorded) == 2
    assert "今日关注" in recorded[1][1]["content"]
    assert recorded[1][-1]["content"] == "再说一次"
    p.locator("#agent-rename").click()
    p.locator("#ai-edit input").fill("关键变化")
    p.locator("#ai-edit button[type=submit]").click()
    expect(p.locator("#agent-title")).to_have_text("关键变化")
    p.reload()
    expect(p.locator("[data-chat]")).to_have_count(1)
    p.locator("#agent-search").fill("不存在的标题")
    expect(p.locator("[data-chat]")).to_have_count(0)
    p.locator("#agent-search").fill("关键")
    p.locator("[data-chat]").click()
    expect(p.locator(".ai-response")).to_have_count(2)
    p.locator("#agent-delete").click()
    p.locator("#ai-edit button[type=submit]").click()
    expect(p.locator("[data-chat]")).to_have_count(0)
    p.go_back()
    expect(p.locator("#keyword-query")).to_be_visible()
    p.locator("#ask-agent").click()
    expect(p.locator("#ai-picker select")).to_have_value("keyword")
    p.keyboard.press("Escape")
    for width in [390, 760, 1024, 1440]:
        p.set_viewport_size({"width": width, "height": 820})
        expect(p.locator("#agent-input")).to_be_visible()
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.set_viewport_size({"width": 390, "height": 820})
    p.locator("#agent-menu").click()
    p.locator("#agent-settings").click()
    expect(p.locator(".ac-current")).to_be_visible()
    p.locator("#agent-return").click()
    expect(p.locator("#agent-input")).to_be_visible()


def test_agent_stop_and_retry(dashboard, monkeypatch):
    p = dashboard
    setup(p, monkeypatch)
    wait, release = Event(), Event()
    def reply(config, messages):
        wait.set()
        release.wait(timeout=10)
        return {"text": "过时的答复"}
    monkeypatch.setattr(agent_channels, "complete", reply)
    p.locator("#agent-send").click()
    try:
        assert wait.wait(timeout=5)
        expect(p.locator("#agent-send")).to_have_text("停止")
        p.locator("#agent-send").click()
        expect(p.locator("#agent-input")).to_have_value("第一条测试")
        expect(p.locator("#agent-send")).to_be_enabled()
    finally:
        release.set()
    monkeypatch.setattr(agent_channels, "complete", lambda *args: {"text":"新回答"})
    p.locator("#agent-send").click()
    expect(p.locator(".ai-response")).to_have_text("新回答")
    expect(p.locator("[data-chat]")).to_have_count(1)
