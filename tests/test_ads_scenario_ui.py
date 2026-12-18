import json
import uuid
from csv import reader, writer
from io import StringIO
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, research
from test_dashboard_menus_ui import dashboard
from test_wfs_ui import running_server


def content_filter(folder):
    folder.mkdir()
    manifest = {
        "manifest_version": 3, "name": "Scenario content filter test", "version": "1.0.0",
        "permissions": ["declarativeNetRequest"],
        "host_permissions": ["http://127.0.0.1/*"],
        "content_scripts": [{"matches": ["http://127.0.0.1/*"], "css": ["filters.css"], "run_at": "document_start"}],
        "declarative_net_request": {"rule_resources": [{"id": "local-filters", "enabled": True, "path": "rules.json"}]},
    }
    # Match the EasyList cosmetic rule that hid the original calculator panels.
    (folder / "filters.css").write_text(".ads-panel { display: none !important; }", encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "rules.json").write_text(json.dumps([{
        "id": 1, "priority": 1, "action": {"type": "block"},
        "condition": {"urlFilter": "/assets/ads-scenario", "resourceTypes": ["script", "stylesheet"]},
    }]), encoding="utf-8")
    return folder


@pytest.mark.parametrize("filter_enabled", [False, True], ids=["default", "content-filter"])
def test_walmart_ads_scenario_and_backups(tmp_path, test_database_url, acknowledge_release, filter_enabled):
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        with app.state.engine.begin() as conn:
            conn.execute(db.users.insert().values(
                id=str(uuid.uuid4()), username="owner", role="admin", enabled=True,
                password_hash=auth.hash_password("ads-test-password!"), created_at=auth.now(),
                settings=research.DEFAULTS,
            ))
        viewport = {"width": 1440, "height": 1050}
        if filter_enabled:
            folder = content_filter(tmp_path / "content-filter")
            context = pw.chromium.launch_persistent_context(str(tmp_path / "profile"), channel="chromium",
                headless=True, viewport=viewport, args=[f"--disable-extensions-except={folder}", f"--load-extension={folder}"])
            browser = None
        else:
            browser = pw.chromium.launch()
            context = browser.new_context(viewport=viewport)
        page = context.new_page()
        writes, errors = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: writes.append(urlsplit(req.url).path)
                if req.method == "POST" and "/auth/" not in req.url else None)
        try:
            page.goto(origin + "/login")
            page.locator("#username").fill("owner")
            page.locator("#password").fill("ads-test-password!")
            page.get_by_role("button", name="登录", exact=True).click()
            acknowledge_release(page)
            nav = page.get_by_role("link", name="广告情景测算")
            nav.click()
            expect(page.get_by_role("heading", name="广告情景测算")).to_be_visible()
            expect(page.locator(".browser-collector")).to_be_hidden()
            expect(page.locator("#campaign-mine")).to_be_visible()
            expect(page.locator("#campaign-actual-clicks")).to_have_value("")
            page.get_by_role("button", name="试用示例").click()
            expect(page.locator("#campaign-demo")).to_be_visible()
            expect(page.locator("#campaign-metrics")).to_contain_text("$447.66")
            expect(page.locator("#campaign-funnel")).to_contain_text("$7,197.84 / 5×")
            expect(page.get_by_role("heading", name="流量与转化链路")).to_be_visible()
            expect(page.get_by_role("heading", name="每一笔销售的去向")).to_be_visible()
            expect(page.locator('[data-step="directOrders"] strong')).to_have_text("180")
            rates = page.locator(".campaign-flow-rates")
            cpa = rates.locator(".campaign-metric", has_text="CPA 每单广告成本").locator("strong")
            expect(cpa).to_have_text("$8.00")
            assert rates.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == 4
            expect(page.locator('[data-cost="purchaseCost"]')).to_contain_text("$1,728.00")
            expect(page.get_by_text("计费规则与统计口径", exact=True)).to_be_visible()
            if filter_enabled:
                page.evaluate("""() => {
                    const probe = document.createElement('div');
                    probe.className = 'ads-panel'; probe.id = 'filter-probe'; probe.textContent = 'Filter probe';
                    document.body.append(probe);
                }""")
                expect(page.locator("#filter-probe")).to_be_attached()
                expect(page.locator("#filter-probe")).to_be_hidden()
                with page.expect_event("requestfailed", predicate=lambda req: "filter-probe=1" in req.url) as blocked:
                    page.evaluate("""() => {
                        const script = document.createElement('script');
                        script.src = '/assets/ads-scenario-view.js?filter-probe=1';
                        document.head.append(script);
                    }""")
                assert blocked.value.failure == "net::ERR_BLOCKED_BY_CLIENT"
            page.screenshot(path=str(tmp_path / "ads-actual.png"))
            page.locator("#campaign-profit").screenshot(path=str(tmp_path / "sales-allocation.png"))
            page.get_by_text("其他归因与结算 · 选填", exact=True).click()
            direct_orders = page.locator("#campaign-actual-directOrders")
            direct_orders.fill("0")
            expect(cpa).to_have_text("—")
            direct_orders.fill("")
            expect(cpa).to_have_text("—")
            direct_orders.fill("180")
            expect(cpa).to_have_text("$8.00")
            product_price = page.locator("#campaign-cost-productPrice")
            product_price.fill("39.99")
            expect(page.locator("#campaign-metrics")).to_contain_text("$6,477.84")
            sales_source = page.locator("#campaign-actual-salesSource")
            sales_source.select_option("unit")
            expect(page.locator("#campaign-metrics")).to_contain_text("$8,637.84")
            expect(page.locator('[data-cost="commission"]')).to_contain_text("$1,230.89")
            page.locator("#campaign-actual-spend").fill("12000")
            expect(page.locator(".campaign-sales-limit")).to_be_visible()
            expect(page.locator(".campaign-allocation tfoot")).to_contain_text("亏损")
            page.locator("#campaign-actual-spend").fill("1440")
            sales_source.select_option("report")
            page.get_by_role("button", name="情景测算", exact=True).click()
            expect(page.locator("#campaign-metrics")).to_contain_text("$8,637.84")
            expect(cpa).to_have_text("$8.00")
            override = page.locator("#campaign-plan-price")
            override.fill("35")
            expect(page.locator("#campaign-metrics")).to_contain_text("$7,560.00")
            override.fill("")
            product_price.fill("29.99")
            expect(page.locator("#campaign-metrics")).to_contain_text("$6,477.84")
            expect(page.locator("#campaign-sensitivity-panel")).to_be_visible()
            page.get_by_role("button", name="记录比较基准").click()
            page.locator("#campaign-plan-cpc").fill("0.75")
            expect(page.locator("#campaign-metrics")).to_contain_text("$58.12")
            expect(cpa).to_have_text("$10.00")
            expect(page.locator("#campaign-metrics")).to_contain_text("较基准")
            page.get_by_text("投放设置与订单假设", exact=True).click()
            page.locator("#campaign-plan-targeting").select_option("manual")
            page.locator("#campaign-plan-bid").fill("0.20")
            expect(page.locator("#campaign-checks")).to_contain_text("$0.30")
            expect(page.locator("#campaign-metrics")).to_contain_text("$58.12")
            page.locator("#campaign-plan-window").select_option("30")
            expect(page.locator("#campaign-baseline-label")).to_contain_text("切回相同口径")
            page.locator("#campaign-plan-window").select_option("14")
            page.get_by_role("button", name="沿用实际数据").click()
            expect(page.locator("#campaign-plan-cpc")).to_have_value("0.6")
            expect(page.locator("#campaign-metrics")).to_contain_text("$447.66")
            page.screenshot(path=str(tmp_path / "ads-plan.png"))

            page.get_by_text("导出", exact=True).click()
            with page.expect_download() as csv:
                page.get_by_role("button", name="导出 CSV").click()
            csv_file = csv.value.path().read_bytes()
            assert csv_file.startswith(b"\xef\xbb\xbf")
            assert "示例数据" in csv_file.decode("utf-8-sig")
            page.get_by_role("button", name="返回我的测算").click()
            page.get_by_role("button", name="清空", exact=True).click()
            expect(page.locator("#campaign-plan-cpc")).to_have_value("")
            page.locator("#campaign-file").set_input_files({"name": "scenario.csv", "mimeType": "text/csv", "buffer": csv_file})
            expect(page.locator("#campaign-status")).to_contain_text("已恢复")
            expect(page.locator("#campaign-plan-cpc")).to_have_value("0.6")
            page.get_by_text("导出", exact=True).click()
            with page.expect_download() as exported:
                page.get_by_role("button", name="导出 JSON").click()
            backup = json.loads(exported.value.path().read_bytes())
            assert backup["demo"] and backup["summary"]["scope"] == "示例数据"
            assert backup["plan"]["cpc"] == .6 and backup["actual"]["directSales"] == 6477.84
            assert backup["baseline"]["profit"] == pytest.approx(447.6558)
            assert backup["cost"]["productPrice"] == 29.99 and backup["plan"]["price"] is None

            old_fields = {"cost.productPrice", "actual.directOrders", "actual.salesSource"}
            old_rows = [row for row in reader(StringIO(csv_file.decode("utf-8-sig"))) if row[-1] not in old_fields]
            for row in old_rows:
                if row[-1] == "plan.price":
                    row[3] = "34.25"
            out = StringIO()
            writer(out).writerows(old_rows)
            page.locator("#campaign-file").set_input_files({"name": "v2317.csv", "mimeType": "text/csv",
                                                       "buffer": out.getvalue().encode()})
            expect(page.locator("#campaign-status")).to_contain_text("已恢复")
            expect(product_price).to_have_value("34.25")
            expect(override).to_have_value("")
            page.get_by_role("button", name="实际核算", exact=True).click()
            expect(sales_source).to_have_value("report")
            expect(page.locator('[data-step="directOrders"] strong')).to_have_text("—")
            old_backup = json.loads(json.dumps(backup))
            for field in old_fields:
                group, key = field.split(".")
                del old_backup[group][key]
            old_backup["plan"]["price"] = 31.5
            page.locator("#campaign-file").set_input_files({"name": "v2317.json", "mimeType": "application/json",
                                                       "buffer": json.dumps(old_backup).encode()})
            expect(product_price).to_have_value("31.5")

            legacy = {"version": 2, "currency": "USD", "actual": {"spend": 99999},
                      "plan": {"daily": 75, "days": 20, "price": 19.99, "cvr": 7, "bid": .8, "cpcFactor": 50},
                      "cost": {"cogs": 4.25, "feeRate": 42, "returnRate": 7}}
            page.locator("#campaign-file").set_input_files({"name": "legacy.json", "mimeType": "application/json",
                                                       "buffer": json.dumps(legacy).encode()})
            expect(page.locator("#campaign-status")).to_contain_text("已带入旧版")
            expect(page.locator("#campaign-plan-daily")).to_have_value("75")
            expect(page.locator("#campaign-plan-cpc")).to_have_value("")
            expect(page.locator("#campaign-cost-cogs")).to_have_value("4.25")
            expect(page.locator("#campaign-cost-customRate")).to_have_value("")
            expect(page.locator("#campaign-actual-spend")).to_have_value("")
            page.get_by_role("button", name="试用示例").click()
            page.set_viewport_size({"width": 390, "height": 950})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert rates.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == 2
            expect(cpa).to_be_visible()
            page.screenshot(path=str(tmp_path / "ads-mobile.png"), full_page=True)

            result = page.evaluate("""() => {
              const state = adsScenario.demo();
              Object.assign(state.plan, {daily: 100, days: 30, utilization: 50, totalBudget: 750, price: 400});
              state.cost.category = "Compact Appliances";
              const plan = adsScenario.compute(state, "plan");
              state.actual.inStoreSales = 100000;
              state.actual.otherSales = 500000;
              const actual = adsScenario.compute(state, "actual");
              const costKeys = ['purchaseCost', 'inboundCost', 'dutyCost', 'fulfillmentCost', 'storageCost',
                'refund', 'commission', 'returnCost', 'fixed', 'spend', 'profit'];
              return {plan, actual, accounted: costKeys.reduce((sum, key) => sum + actual[key], 0)};
            }""")
            assert result["plan"]["spend"] == 375
            assert result["plan"]["commission"] == pytest.approx(44 * result["plan"]["units"] * .95)
            assert result["actual"]["sales"] == 6477.84
            assert result["accounted"] == pytest.approx(result["actual"]["sales"])
            page.reload()
            expect(nav).to_have_attribute("aria-current", "page")
            expect(page.locator("#campaign-plan-cpc")).to_have_value("0.6")
            assert not writes and not errors, (writes, errors)
        finally:
            context.close()
            if browser is not None:
                browser.close()


def test_cost_confirmation_and_example_isolation(dashboard):
    page = dashboard
    page.locator('[data-view="ads"]').click()
    profit = page.locator("#campaign-metrics strong").first
    cost = page.locator("#campaign-cost-cogs")
    cpc = page.locator(".campaign-profit-kpis .campaign-metric", has_text="保本 CPC").locator("strong")
    expect(page.locator("#campaign-demo")).to_be_hidden()
    expect(cost).to_have_value("")
    page.locator("#campaign-enter").click()
    expect(page.locator("#campaign-actual-spend")).to_be_focused()
    for key, value in {"spend": 50, "clicks": 100, "directUnits": 10, "directSales": 300}.items():
        page.locator("#campaign-actual-" + key).fill(str(value))
    expect(page.locator("#campaign-metrics")).to_contain_text("6×")
    page.locator("#campaign-jump").click()
    expect(cost).to_be_focused()
    page.locator("#campaign-cost-customRate").fill("15")
    expect(profit).to_have_text("—")
    expect(cpc).to_have_text("—")
    expect(page.locator("#campaign-summary")).to_have_text("8 项成本待确认")
    page.locator("#campaign-zero").click()
    expect(page.locator("#campaign-summary")).to_have_text("1 项成本待确认")
    expect(page.locator("#campaign-cost-inbound")).to_have_value("0")
    expect(cost).to_have_value("")
    expect(profit).to_have_text("—")
    cost.fill("0")
    expect(profit).to_have_text("$205.00")
    expect(cpc).to_have_text("$2.55")
    cost.fill("21")
    expect(profit).to_have_text("-$5.00")
    expect(cpc).to_have_text("$0.45")
    cost.fill("-1")
    expect(profit).to_have_text("—")
    expect(cpc).to_have_text("—")
    cost.fill("")
    expect(profit).to_have_text("—")
    expect(cpc).to_have_text("—")
    expect(page.locator('[data-cost="purchaseCost"] td').first).to_have_text("—")
    page.locator(".campaign-export summary").click()
    with page.expect_download() as exported:
        page.get_by_role("button", name="导出 CSV").click()
    rows = list(reader(StringIO(exported.value.path().read_text(encoding="utf-8-sig"))))
    assert any(row[-1] == "directRoas" and row[3] == "6" for row in rows)
    assert any(row[-1] == "status" and "采购成本" in row[3] for row in rows)
    assert not any(row[-1] in {"profit", "before", "margin", "breakEvenCpc", "breakEvenRoas", "breakEvenAcos"} for row in rows)
    assert any(row[-1] == "cost.cogs" and row[3] == "null" for row in rows)
    cost.fill("21")
    page.locator("#campaign-example").click()
    page.locator("#campaign-actual-clicks").fill("299")
    expect(page.locator("#campaign-demo")).to_be_visible()
    expect(cost).to_have_value("8")
    page.reload()
    expect(page.locator("#campaign-demo")).to_be_visible()
    expect(page.locator("#campaign-actual-clicks")).to_have_value("299")
    page.locator("#campaign-example").click()
    expect(cost).to_have_value("21")
    expect(page.locator("#campaign-actual-clicks")).to_have_value("100")
    expect(profit).to_have_text("-$5.00")
    page.locator("#campaign-example").click()
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#campaign-copy").click()
    expect(page.locator("#campaign-demo")).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#campaign-copy").click()
    expect(page.locator("#campaign-demo")).to_be_hidden()
    expect(page.locator("#campaign-review")).to_be_visible()
    expect(profit).to_have_text("—")
    page.locator("#campaign-confirm").click()
    expect(profit).to_have_text("$447.66")


def test_original_zero_defaults_need_confirmation(dashboard):
    missing = dashboard.evaluate("""() => Object.keys(adsScenario.costs).map(key => {
        const state = adsScenario.demo();
        state.cost[key] = null;
        return ["actual", "plan"].map(mode => {
          const result = adsScenario.compute(state, mode);
          const csv = adsScenarioFiles.toCsv({...state, mode});
          return {key, metrics: [result.profit, result.before, result.breakEvenCpc, result.breakEvenAcos, result.breakEvenRoas],
            roas: result.directRoas, csvHasName: csv.includes("待确认成本 · " + adsScenario.costs[key])};
        });
    })""")
    assert len(missing) == 8
    for pair in missing:
        for result in pair:
            assert result["metrics"] == [None] * 5 and result["roas"] > 0 and result["csvHasName"]
    result = dashboard.evaluate("""async () => {
        const state = adsScenario.demo();
        state.demo = false;
        state.cost.fixed = 0;
        state.baseline = {window:14, days:30, directSales:300, profit:205, mode:'actual', directRoas:6, spend:50};
        const csv = adsScenarioFiles.toCsv(state)
          .replace(adsScenario.schema, adsScenario.previousSchema)
          .split(String.fromCharCode(10)).filter(line => !/state[.](review|origins)/.test(line)).join(String.fromCharCode(10));
        state.schema = adsScenario.previousSchema;
        delete state.origins;
        delete state.review;
        return Promise.all([new File([csv], "old.csv"), new File([JSON.stringify(state)], "old.json")].map(async file => {
          const {data} = await adsScenarioFiles.importFile(file);
          const first = adsScenario.compute(data);
          const roundtrip = adsScenarioFiles.backup(data);
          data.review = "";
          const second = adsScenario.compute(data);
          data.cost.fixed = 0;
          const third = adsScenario.compute(data);
          return {first, second, third, roundtrip};
        }));
    }""")
    for item in result:
        assert item["first"]["missingCosts"] == ["fixed"]
        assert item["roundtrip"]["baseline"]["profit"] is None
        assert item["roundtrip"]["cost"]["fixed"] is None
        assert item["roundtrip"]["cost"]["cogs"] == 8
        assert item["roundtrip"]["review"] == "legacy"
        assert item["first"]["profit"] is None and item["second"]["profit"] is None
        assert item["third"]["profit"] == pytest.approx(507.6558)
