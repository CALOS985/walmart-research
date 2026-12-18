"""Browser checks on an isolated dashboard, using imported reviews only."""
from datetime import timedelta
import json

from playwright.sync_api import expect

from service import voc
from test_dashboard_menus_ui import dashboard


def seed(page):
    origin = page.url.split("/overview")[0]
    headers = {"Origin":origin, "X-CSRF-Token":page.request.get(origin+"/api/auth/me").json()["csrf"]}
    names = ["Opal Mini Modern Floor Lamp", "Example Home 26 lb Modern Floor Lamp", "Auseo Compact Floor Lamp"]
    ids = []
    today = voc.label_date()
    for k, name in enumerate(names):
        item = str(k+101)
        rows = []
        for i in range(108):
            slot = i//18
            bad = (i % 18) < (slot + 2) if k == 0 else (i % 18) < (8-slot if k == 1 else 3)
            text = ["Broken handle at home. I wish this was durable.", "Very loud in the office.",
                    "It arrived damaged. The box was broken.", "Difficult to clean at home."][i%4]
            rows.append(dict(id=f"{item}-{i}", item_id=item, rating=2 if bad else 5,
                             date=(today-timedelta(days=89-slot*15)).isoformat(),
                             text=text if bad else "Nice for camping."))
        data = {"product":{"name":name,"item_id":item},"reviews":rows}
        res = page.request.post(origin+"/api/voc/import",headers=headers,
             data={"item_id":item,"files":[{"name":"review.json","content":json.dumps(data)}]})
        assert res.ok, res.text()
        ids.append(res.json()["id"])
    return ids


def test_choose_reports_trace_evidence_and_preview_ai(dashboard):
    p = dashboard
    ids = seed(p)
    p.set_default_timeout(8000)
    p.locator('[data-view="voc-compare"]').click()
    expect(p.locator("#vc-apply")).to_be_disabled()
    p.locator("#vc-search").fill("Example Home")
    expect(p.locator(".vc-options input")).to_have_count(1)
    p.locator(".vc-options input").check()
    p.locator("#vc-search").fill("")
    p.locator(f'.vc-options input[value="{ids[0]}"]').check()
    p.locator("#vc-apply").click()
    expect(p.locator(".vc-cards article")).to_have_count(2)
    expect(p.locator(".vc-point")).to_have_count(12)
    expect(p.locator("#vc-plan")).to_contain_text("Listing 优化")
    expect(p.locator(".vc-insight").first).to_be_visible()
    p.locator(".vc-issue").nth(1).click()
    expect(p.locator(".vc-issue").nth(1)).to_have_attribute("aria-pressed","true")
    p.locator("#vc-plan [data-detail=issue]").first.click()
    expect(p.locator(".vc-evidence article")).to_have_count(5)
    p.locator(".vc-evidence [data-page='2']").click()
    expect(p.locator(".vc-evidence")).to_contain_text("2 /")
    p.keyboard.press("Escape")
    p.locator(".vc-point").first.click()
    expect(p.locator(".vc-evidence")).to_contain_text("8 条原文")
    p.keyboard.press("Escape")
    p.locator("#vc-method").select_option("ai")
    expect(p.locator("#vc-results")).to_contain_text("暂无独立样本")
    p.locator("#vc-method").select_option("all")
    expect(p.locator("#vc-plan")).to_be_visible()
    p.locator("[data-vc=ask]").click()
    expect(p.locator("#ai-market-check")).to_contain_text("差评/有效评分")
    p.locator("#ai-market-use").click()
    expect(p.locator(".ai-chip")).to_have_count(1)
    p.locator("#ai-close").click()
    p.locator(".vc-cards [data-report]").first.click()
    expect(p.locator("#voc-history")).to_have_value(ids[1])
    p.locator("#voc-to-compare").click()
    expect(p.locator(".vc-options input:checked")).to_have_count(1)


def test_from_competitor_selection_and_narrow_layout(dashboard):
    p = dashboard
    p.set_default_timeout(8000)
    p.locator('[data-view="voc-compare"]').click()
    expect(p.locator(".vc-options")).to_contain_text("暂无可用报告")
    p.locator('[data-view="overview"]').click()
    expect(p.locator("#keyword-query")).to_be_visible()
    seed(p)
    p.evaluate("vocCompareDesk.seed({items:['101','102','103','104'],site_host:'www.walmart.com'})")
    p.locator('[data-view="voc-compare"]').click()
    expect(p.locator(".vc-cards article")).to_have_count(3)
    expect(p.locator(".vc-alert")).to_contain_text("104")
    for width in (320,375,768,1024,1440):
        p.set_viewport_size({"width":width,"height":840})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    p.locator("[data-vc=edit]").click()
    p.locator("#vc-clear").click()
    expect(p.locator(".vc-options input:checked")).to_have_count(0)
    p.locator("#vc-cancel").click()
    expect(p.locator(".vc-cards article")).to_have_count(3)


def test_open_comparison_from_actual_market_table(dashboard):
    from test_compare_ui import seed as listings
    p = dashboard
    p.set_default_timeout(7000)
    listings(p)
    seed(p)
    p.locator('[data-view="compare"]').click()
    for i in (101, 102, 103):
        p.locator(f'.cmp-options input[value="{i}"]').check()
    p.locator('#cmp-apply').click()
    p.locator('[data-cmp="voc-compare"]').click()
    expect(p.locator(".vc-cards article")).to_have_count(3)
    expect(p.locator(".vc-cards")).to_contain_text("Opal Mini")
    p.go_back()
    expect(p.locator('#page-title')).to_have_text("竞品对比")
    p.locator('[data-view="overview"]').click()
    p.locator('[data-briefing]').click()
    expect(p.locator('#bf-content')).to_be_visible()
    p.locator('#brief-bell').click()
    expect(p.locator('[data-bf-tab="unread"]')).to_have_attribute("aria-pressed","true")
