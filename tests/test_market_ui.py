"""Use the real routes and workbook writer against an isolated account with saved snapshots."""
from datetime import datetime, timezone, timedelta
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from playwright.sync_api import expect

from service import agent_channels
from test_dashboard_menus_ui import dashboard
from test_server import page as sample


def snapshots(p, configure=False):
    origin=p.url.split("/overview")[0]
    headers={"Origin":origin,"X-CSRF-Token":p.request.get(origin+"/api/auth/me").json()["csrf"]}
    def send(endpoint,payload):
        response=p.request.post(origin+"/api/"+endpoint,headers=headers,data=payload)
        assert response.ok,response.text()
    for i in range(5):
        ids=["101","102","103","104","105","106"]
        if i>1:
            ids.insert(6-i,"107")
        # Use the keyword already selected by the dashboard fixture.
        data=sample(ids=ids,maximum=1,keyword="table")
        for idx,row in enumerate(data["rows"]):
            row.update(name="=1+1" if row["item_id"]=="107" else "Test "+row["item_id"],brand="Alpha",sponsored=False,
                       review_count=i if row["item_id"]=="107" else 90+idx,price=15.5+idx)
        send("pages/import",{"pages":[data],"collected_at":(datetime.now(timezone.utc)-timedelta(days=4-i)).isoformat()})
    if configure:
        send("agent/channels",{"action":"save","provider":"deepseek","name":"模拟","model":"fake","api_key":"local-only"})
    p.set_default_timeout(12000)
    p.reload()
    expect(p.locator("#main-chart")).to_be_visible(timeout=10000)


def test_opportunity_filters_growth_and_xlsx(dashboard):
    p=dashboard
    p.locator('[data-view=opportunities]').click()
    expect(p.locator(".mk-empty")).to_contain_text("第一份完整快照")
    p.locator("[data-view-link=overview]").click()
    expect(p.locator("#keyword-query")).to_be_visible()
    snapshots(p)
    p.locator("#find-opportunities").click()
    assert p.url.endswith("/opportunities")
    p.locator('#mk-days').select_option("180")
    expect(p.locator(".mk-table tbody tr")).to_have_count(7)
    p.locator('[data-mk-tag="新品增长"]').click()
    expect(p.locator(".mk-table tbody tr")).to_have_count(1)
    expect(p.locator(".mk-product")).to_contain_text("107")
    p.locator(".mk-score-btn").click()
    expect(p.locator(".mk-factor")).to_have_count(5)
    expect(p.locator(".mk-detail")).to_contain_text("连续上升 2 次")
    p.keyboard.press("Escape")
    with p.expect_download() as file:
        p.locator("#mk-export").click()
    with ZipFile(file.value.path()) as book:
        assert "xl/worksheets/sheet4.xml" in book.namelist()
        table=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
        assert not table.findall(".//{*}f")
        assert table.find(".//{*}c[@r='B2']/{*}v").text=="=1+1"
        assert float(table.find(".//{*}c[@r='D2']/{*}v").text)>0
        assert len(table.findall(".//{*}row"))==2
    p.locator('[data-mk-tag=""]').click()
    p.locator('#mk-search').fill("not in dataset")
    p.locator('#mk-reset-filter').click()
    for width in (320,390,768,1440):
        p.set_viewport_size({"width":width,"height":850})
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if width<400:
            assert p.locator("#mk-content .table-scroll").evaluate("n=>n.scrollWidth<=n.clientWidth+1")
    for i in range(101,106):
        p.locator(f'[data-mk-id="{i}"]').check()
    expect(p.locator('[data-mk-id="106"]')).to_be_disabled()
    p.locator("#mk-compare").click()
    expect(p.locator(".cmp-grid thead th")).to_have_count(6)
    expect(p.locator("#cmp-period")).to_have_value("180d")
    p.go_back()
    expect(p.locator("#mk-count")).to_contain_text("已选 5/5")
    p.reload()
    expect(p.locator("#mk-count")).to_contain_text("已选 0/5")


def test_opportunity_ai_requires_preview_and_backlink(dashboard,monkeypatch):
    p=dashboard
    calls=[]
    monkeypatch.setenv("VOC_MODEL_SECRET","test-market-fixture-"*3)
    def stream(cfg,messages,stopped):
        calls.append(messages)
        yield {"delta":"查看结果 [1]"}
        yield {"usage":{}}
    monkeypatch.setattr(agent_channels,"stream",stream)
    snapshots(p, True)
    p.locator("#compare-picked").click()
    expect(p.locator(".cmp-grid")).to_be_visible()
    p.locator('[data-view=opportunities]').click()
    p.locator('[data-mk-id="107"]').check()
    p.locator("#mk-ai").click()
    expect(p.locator("#ai-market-check")).to_contain_text("商品 107")
    p.locator("#ai-market-use").click()
    assert not calls
    expect(p.locator("#agent-input")).to_have_value("基于选品评分的分项依据、样本量、首次出现和排名趋势，列出值得优先验证的商品与风险，说明下一步需要补采哪些数据。区分首次观测和实际新品，不推断销量。")
    p.locator("#agent-send").click()
    expect(p.locator(".ai-response .ai-cite")).to_have_count(1)
    assert len(calls)==1
    assert "商品 107" in calls[0][-1]["content"] and "商品 105" not in calls[0][-1]["content"]
    p.locator("#ai-expand").click()
    p.locator(".ai-response .ai-cite").click()
    p.locator("#ai-origin").click()
    expect(p.locator('[data-mk-id="107"]')).to_be_checked()
    assert p.url.endswith("/opportunities")
    assert not p.locator("#ai-drawer").count()
