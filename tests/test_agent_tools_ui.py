"""Offline browser checks for prompt templates and evidence charts."""
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


STATIC = Path(__file__).resolve().parents[1] / "static"


@pytest.fixture
def tools_page():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1060, "height": 790}, has_touch=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda route: route.abort())
        page.set_default_timeout(4000)
        page.set_content("""
            <main class="ai-desk" style="display:block;min-height:0;height:auto">
              <article id="charts" style="max-width:320px"></article>
            </main>
            <dialog id="modal"><div class="modal-head"><div><h2></h2><p></p></div>
              <button id="close">关闭</button></div><div id="modal-body"></div></dialog>""")
        for sheet in ("style", "workspace", "agent", "agent-tools"):
            page.add_style_tag(path=STATIC / f"{sheet}.css")
        page.add_script_tag(path=STATIC / "agent-tools.js")
        page.evaluate("""() => {
          window.esc = value => {
            const span = document.createElement("span");
            span.textContent = value ?? "";
            return span.innerHTML.replaceAll('"', "&quot;").replaceAll("'", "&#39;");
          };
          window.modal = (title,subtitle,body) => {
            const dialog = document.querySelector("dialog");
            dialog.querySelector("h2").textContent = title;
            dialog.querySelector("p").textContent = subtitle;
            dialog.querySelector("#modal-body").innerHTML = body;
            dialog.querySelector("button").onclick = () => dialog.close();
            dialog.showModal();
          };
          window.items = [];
          window.requests = [];
          window.api = async (path,payload) => {
            requests.push(path);
            if(path !== "/api/agent/templates") throw Error("unexpected request");
            if(window.offline) throw Error("读取失败");
            if(payload?.action === "save") {
              const {id = "row",title,text} = payload;
              items = [{id,title,text}, ...items.filter(x=>x.id!==id)];
            }
            if(payload?.action === "delete") items = items.filter(x=>x.id!==payload.id);
            return {items,limit:30};
          };
          window.library = draft => agentTools.templates({draft,onUse:text=>{window.used=text;}});
        }""")
        try:
            yield page
        finally:
            browser.close()
            assert not errors


def test_template_draft_crud_search_and_explicit_use(tools_page):
    page = tools_page
    draft = '竞品 <i>对比</i>'
    page.evaluate("library", draft)
    page.locator("#at-create").click()
    expect(page.locator("#at-text")).to_have_value(draft)
    page.locator(".at-editor [type=submit]").click()
    expect(page.locator(".at-status")).to_contain_text("请输入模板名称")
    page.locator("#at-name").fill('<img src=x>')
    page.locator(".at-editor [type=submit]").click()
    expect(page.locator(".at-preview h3")).to_have_text("<img src=x>")
    expect(page.locator(".at-preview img,.at-preview i")).to_have_count(0)
    page.locator('[data-do="edit"]').click()
    page.locator("#at-text").fill("周报分析 ABC")
    page.locator(".at-editor [type=submit]").click()
    page.locator("#at-search").fill("找不到")
    expect(page.locator("[data-row]")).to_have_count(0)
    page.locator("#at-search").fill("abc")
    expect(page.locator("[data-row]")).to_have_count(1)
    page.locator('[data-do="use"]').click()
    expect(page.locator("dialog")).not_to_be_visible()
    assert page.evaluate("used") == "周报分析 ABC"
    page.evaluate("library('')")
    page.locator('[data-category="mine"]').click()
    page.locator('[data-do="remove"]').click()
    page.locator('[data-do="cancel"]').click()
    assert page.evaluate("items.length") == 1
    page.locator('[data-do="remove"]').click()
    page.locator(".at-editor [type=submit]").click()
    assert page.evaluate("items.length") == 0
    assert set(page.evaluate("requests")) == {"/api/agent/templates"}


def test_presets_survive_offline_and_mobile(tools_page):
    page = tools_page
    page.set_viewport_size({"width": 350, "height": 720})
    page.evaluate("window.offline = true; library('')")
    expect(page.locator("#at-create")).to_be_disabled()
    expect(page.locator(".at-status")).to_contain_text("读取失败")
    page.locator("#at-search").fill("库存异常")
    expect(page.locator("[data-row]")).to_have_count(1)
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    page.locator('[data-do="use"]').click()
    assert "邮编" in page.evaluate("used")
    assert page.evaluate("requests") == ["/api/agent/templates"]


SOURCES = [
    {"label": "无数据来源"},
    {"label": '竞品 <img src=x>', "text": "private sample", "charts": [
        {"type": "line", "title": "展示排名", "unit": "名", "reverse": True,
         "labels": ["12-12", "12-13", "12-14", "12-15"], "values": [2, 4, None, 1]},
        {"type": "bar", "title": "变化", "unit": "件",
         "labels": ["123456", "234567", "345678"], "values": [-6, 0, 15]},
    ]},
    {"label": "第三份", "charts": [
        {"type": "line", "title": '价格"><img src=x>', "unit": "美元",
         "labels": ["2026-12-16 18:30"], "values": [16.5]},
    ]},
]


def test_charts_are_local_interactive_responsive_and_escape_labels(tools_page):
    page = tools_page
    page.set_viewport_size({"width": 320, "height": 760})
    page.evaluate("sources=>document.querySelector('#charts').innerHTML=agentTools.charts(sources)", SOURCES)
    first, second = page.locator(".at-source").all()
    expect(first.locator("summary").first).to_contain_text("[2]")
    expect(page.locator(".at-charts img")).to_have_count(0)
    assert "private sample" not in page.locator("#charts").inner_html()
    assert page.locator("#charts").evaluate("el=>el.scrollWidth<=el.clientWidth")
    expect(first.locator(".at-mark circle")).to_have_count(3)
    assert first.locator(".at-trace").get_attribute("d").count("M") == 2
    ys = first.locator(".at-mark circle").evaluate_all("els=>els.map(el=>+el.getAttribute('cy'))")
    assert ys[2] < ys[0] < ys[1]
    expect(second.locator(".at-plot")).to_have_count(0)
    first.locator(".at-plot").press("ArrowLeft")
    expect(first.locator(".at-readout")).to_contain_text("未采集")
    first.locator(".at-hit").first.hover()
    expect(first.locator(".at-readout")).to_contain_text("2 名")
    first.locator("[data-at-chart]").last.tap()
    expect(first.locator(".at-bar")).to_have_count(3)
    first.locator('[data-at-move="-1"]').tap()
    expect(first.locator(".at-readout")).to_contain_text("0 件")
    first.locator(".at-plot").press("Home")
    expect(first.locator(".at-readout")).to_contain_text("-6 件")
    first.locator(".at-data summary").click()
    expect(first.locator("tbody tr")).to_have_count(3)
    second.locator("summary").first.click()
    expect(second.locator(".at-mark circle")).to_have_count(1)
    expect(second.locator(".at-readout")).to_contain_text("16.5 美元")
    expect(page.locator(".at-charts img")).to_have_count(0)
    assert page.evaluate("requests") == []
