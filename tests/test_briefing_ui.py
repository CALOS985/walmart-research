"""Daily and weekly briefs in a local browser with account-owned fixtures."""
from datetime import datetime, timedelta, timezone
from zipfile import ZipFile

from playwright.sync_api import expect

from service import agent_channels
from test_dashboard_menus_ui import dashboard
from test_server import page as snapshot


def _populate(p, model=False):
    origin = p.evaluate("location.origin")
    headers = {"Origin": origin, "X-CSRF-Token": p.request.get(origin+"/api/auth/me").json()["csrf"]}

    def post(endpoint, payload):
        response = p.request.post(origin+"/api/"+endpoint, headers=headers, data=payload)
        assert response.ok, response.text()

    host = "www.walmart.com"
    post("watch", dict(action="save", site_host=host, item_id="101", kind="rival", group="重点",
                       name="=1+1 <img src=x>"))
    now = datetime.now(timezone.utc)
    for offset in (-1, 0):
        data = snapshot(ids=("101", "103", "104"), maximum=1, keyword="table", host=host)
        data["rows"][0].update(price=100 if offset else 80, order_limit=200 if offset else 100)
        data["rows"][1].update(review_count=2)
        post("pages/import", {"collected_at": (now+timedelta(days=offset)).isoformat(), "pages": [data]})
    if model:
        post("agent/channels", {"action": "save", "provider": "deepseek", "name": "模拟",
                                "model": "fake", "api_key": "local-only"})
    p.reload()
    p.locator('[data-view="briefing"]').click()
    expect(p.locator(".bf-event")).to_have_count(3)
    return origin


def test_brief_notification_filters_rules_history_export_and_source(dashboard):
    p = dashboard
    p.set_default_timeout(8000)
    p.locator('[data-view="briefing"]').click()
    expect(p.locator("#bf-ai")).to_be_disabled()
    expect(p.locator(".bf-empty")).to_contain_text("采集关键词")
    p.locator('[data-bf-link="overview"]').click()
    expect(p.locator("#keyword-query")).to_be_visible()
    origin = _populate(p)
    expect(p).to_have_url(origin + "/briefing")
    expect(p.locator("#brief-bell b")).to_have_text("3")
    expect(p.locator("#bf-today")).to_be_hidden()
    p.locator("#bf-mail").click()
    expect(p.locator("#brief-sub")).to_contain_text("尚未绑定邮箱")
    p.keyboard.press("Escape")
    expect(p.locator("#bf-content img")).to_have_count(0)
    expect(p.locator("#bf-content")).to_contain_text("<img src=x>")
    for width in (320, 390, 768, 1024, 1440):
        p.set_viewport_size({"width": width, "height": 850})
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert p.locator(".bf-desk").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    p.locator('[data-bf-stat="risk"]').click()
    expect(p.locator(".bf-event")).to_have_count(2)
    p.locator("#bf-query").fill("not-a-product")
    expect(p.locator("#bf-content")).to_contain_text("没有匹配")
    p.locator("#bf-reset").click()
    p.locator("#bf-type").select_option("price")
    expect(p.locator(".bf-event")).to_have_count(1)
    p.locator("#bf-read-all").click()
    expect(p.locator('[data-bf-stat="unread"] b')).to_have_text("2")
    expect(p.locator("#brief-bell b")).to_have_text("2")
    p.locator('[data-bf-tab="unread"]').click()
    expect(p.locator(".bf-event")).to_have_count(0)
    p.locator('[data-bf-stat="unread"]').click()
    expect(p.locator(".bf-event")).to_have_count(2)
    p.locator("[data-bf-mark]").first.click()
    expect(p.locator(".bf-event")).to_have_count(1)
    p.locator('[data-bf-tab="read"]').click()
    expect(p.locator(".bf-event")).to_have_count(2)
    p.locator("[data-bf-mark]").first.click()
    expect(p.locator(".bf-event")).to_have_count(1)
    p.locator('[data-bf-days="7"]').click()
    expect(p.locator("#bf-ai")).to_contain_text("周报")
    expect(p.locator('[data-bf-tab="read"] b')).to_have_text("1")
    end = p.locator("#bf-date").input_value()
    p.locator("#bf-prev").click()
    expect(p.locator("#bf-date")).not_to_have_value(end)
    expect(p.locator("#bf-content")).to_contain_text("采集关键词")
    p.locator("#bf-date").fill(end)
    expect(p.locator(".bf-event")).to_have_count(3)
    p.locator("#brief-bell").click()
    expect(p.locator('[data-bf-tab="unread"]')).to_have_attribute("aria-pressed", "true")
    expect(p.locator('[data-bf-days="1"]')).to_have_attribute("aria-pressed", "true")
    expect(p.locator(".bf-event")).to_have_count(2)
    p.locator("#bf-rules").click()
    p.set_viewport_size({"width": 340, "height": 720})
    editor = p.locator("#bf-editor")
    assert editor.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    editor.locator('[name="group"]').select_option("重点")
    editor.locator('[name="price_drop"]').fill("101")
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_visible()
    editor.locator('[name="price_drop"]').fill("21")
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_hidden()
    expect(p.locator(".bf-event")).to_have_count(1)
    p.reload()
    expect(p.locator(".bf-event")).to_have_count(1)
    p.locator("#bf-rules").click()
    expect(editor.locator('[name="price_drop"]')).to_have_value("21")
    p.locator("#bf-default").click()
    editor.locator('[type="submit"]').click()
    expect(p.locator(".bf-event")).to_have_count(3)
    with p.expect_download() as result:
        p.locator("#bf-export").click()
    with ZipFile(result.value.path()) as book:
        source = book.read("xl/worksheets/sheet2.xml")
        assert b"=1+1" in source and b"<f>" not in source
    p.locator('[data-bf-type="price"]').click()
    expect(p.locator(".bf-event")).to_have_count(1)
    p.locator("[data-bf-evidence]").click()
    expect(p.locator(".bf-evidence")).to_contain_text("$100.00")
    expect(p.locator(".bf-evidence")).to_contain_text("$80.00")
    expect(p.locator("[data-bf-log]")).to_have_count(2)
    p.locator("#bf-source").click()
    expect(p).to_have_url(origin+"/product/101")
    expect(p.locator("#keyword-select option:checked")).to_have_text("table")


def test_brief_ai_explicit_preview_and_backlink(dashboard, monkeypatch):
    p = dashboard
    calls = []
    monkeypatch.setenv("VOC_MODEL_SECRET", "local-test-briefing-"*3)

    def stream(cfg, messages, stopped):
        calls.append(messages)
        yield {"delta": "来源 [1]"}
        yield {"usage": {}}

    monkeypatch.setattr(agent_channels, "stream", stream)
    origin = _populate(p, True)
    p.locator('[data-bf-days="7"]').click()
    expect(p.locator("#bf-ai")).to_contain_text("周报")
    p.locator("#bf-ai").click()
    expect(p.locator("#ai-market-check")).to_contain_text("经营周报")
    p.locator("#ai-market-use").click()
    expect(p.locator("#agent-input")).to_have_value("请按影响程度整理本期经营简报，分别列出优先处理的风险、值得验证的机会和下一步行动。每项给出商品、日期和数据依据，指出待补采的信息。不要从库存变化推算销量。")
    assert not calls
    p.locator("#agent-send").click()
    expect(p.locator(".ai-response .ai-cite")).to_have_count(1)
    assert len(calls) == 1 and "经营周报" in calls[0][-1]["content"]
    p.locator("#ai-expand").click()
    p.locator(".ai-response .ai-cite").click()
    p.locator("#ai-origin").click()
    expect(p).to_have_url(origin + "/briefing")
    expect(p.locator("#bf-ai")).to_contain_text("周报")
