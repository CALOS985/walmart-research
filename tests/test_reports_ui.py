"""Generate a report using an isolated dashboard and a fake AI channel."""
from unittest.mock import Mock
from zipfile import ZipFile

from playwright.sync_api import expect

from service import agent_channels
from test_dashboard_menus_ui import dashboard
from test_compare_ui import seed
from test_agent import SAVE
from test_saved_views_ui import send_to

BODY="""## 关键结论
**价格变化**值得验证。[1]

| 商品 | 价格 | 引用 |
| --- | --- | --- |
| 101 | $44.50 | [1] |

## 行动
- 复核商品变体。
<img src=x onerror=alert(1)>"""


def test_generate_read_search_and_export(dashboard,monkeypatch):
    p=dashboard
    p.set_default_timeout(7000)
    seed(p)
    monkeypatch.setenv("VOC_MODEL_SECRET","model-test-"*6)
    complete=Mock(return_value={"text":BODY})
    monkeypatch.setattr(agent_channels,"complete",complete)
    submit=send_to(p)
    submit("agent/channels",SAVE)
    p.locator("[data-view=reports]").click()
    p.locator("[data-create=market]").click()
    expect(p.locator("#rp-title")).to_have_attribute("placeholder","如 沙发 · 北美市场分析")
    p.locator("#rp-title").fill("小家电市场研究")
    expect(p.locator("#rp-generate")).to_be_disabled()
    p.locator("#rp-add").click()
    expect(p.locator("#rp-count")).to_have_text("1 / 5")
    assert not complete.called
    p.locator("#rp-generate").click()
    expect(p.locator(".rp-sheet h2")).to_have_text("小家电市场研究")
    assert complete.call_count==1
    expect(p.locator(".rp-prose img")).to_have_count(0)
    expect(p.locator(".rp-prose td").nth(1)).to_have_text("$44.50")
    p.locator(".rp-cite").first.click()
    expect(p.locator("#ai-origin")).to_be_visible()
    p.locator("#ai-origin").click()
    expect(p.locator("#ai-records table")).to_be_visible()
    p.keyboard.press("Escape")
    for ext,part in (("docx","word/document.xml"),("xlsx","xl/workbook.xml")):
        with p.expect_download() as capture:
            p.locator("[data-export="+ext+"]").click()
        assert capture.value.suggested_filename.endswith("."+ext)
        with ZipFile(capture.value.path()) as book:
            assert part in book.namelist()
    p.locator("#rp-rename").click()
    p.locator('#rp-edit input').fill("重点商品调研")
    p.locator('#rp-edit button[type=submit]').click()
    expect(p.locator(".rp-sheet h2")).to_have_text("重点商品调研")
    for width in [320,390,850,1440]:
        p.set_viewport_size({"width":width,"height":900})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.locator("#rp-back").click()
    p.locator("#rp-search").fill("找不到")
    expect(p.locator("#rp-reset")).to_be_visible()
    p.locator("#rp-reset").click()
    expect(p.locator(".rp-entry")).to_have_count(1)
    p.keyboard.press("Control+k")
    p.locator("#lk-query").fill("重点商品调研")
    p.locator("[data-lk-open]").first.click()
    expect(p.locator(".rp-sheet h2")).to_have_text("重点商品调研")
    p.locator("#rp-delete").click()
    p.locator("#rp-edit .danger").click()
    expect(p.locator(".rp-empty")).to_contain_text("还没有报告")


def test_archive_existing_answer_without_another_call(dashboard,monkeypatch):
    p=dashboard
    p.set_default_timeout(7000)
    monkeypatch.setenv("VOC_MODEL_SECRET","model-test-"*6)
    complete=Mock(return_value={"text":BODY})
    monkeypatch.setattr(agent_channels,"complete",complete)
    send_to(p)("agent/channels",SAVE)
    p.locator("[data-view=agent]").click()
    p.locator("#agent-auto").uncheck()
    p.locator("#agent-stream").uncheck()
    p.locator("#agent-input").fill("今天的风险")
    p.locator("#agent-send").click()
    p.locator("[data-report-turn]").click()
    p.locator("#rp-archive .primary").click()
    p.locator("#rp-saved .primary").click()
    expect(p.locator(".rp-sheet h2")).to_have_text("今天的风险")
    expect(p.locator(".rp-rail")).to_contain_text("未附看板数据")
    assert complete.call_count==1
