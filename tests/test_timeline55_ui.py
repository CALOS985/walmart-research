from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect
from test_dashboard_menus_ui import dashboard
from test_server import page as fixture


def test_product_timeline_scope_changes_and_notes(dashboard):
    p = dashboard
    p.set_default_timeout(6000)
    origin = p.evaluate("location.origin")
    headers = {"Origin":origin, "X-CSRF-Token":p.request.get(origin+"/api/auth/me").json()["csrf"]}
    t=datetime.now(timezone.utc)-timedelta(days=2)
    for i,(postal,price) in enumerate([("90060",90),("90060",75),("95829",50)]):
        one=fixture(ids=("123",),keyword="table",postal=postal,maximum=1)
        one["rows"][0]["price"]=price
        result=p.request.post(origin+"/api/pages/import",headers=headers,
            data=dict(pages=[one],collected_at=(t+timedelta(hours=i*12)).isoformat()))
        assert result.ok, result.text()
    p.goto(origin+"/product/123")
    hub=p.locator("#product-timeline")
    expect(hub.locator(".pt-observed")).to_have_count(1)
    expect(hub.locator(".pt-observed")).to_contain_text("$90.00 → $75.00")
    expect(hub.locator(".pt-region")).to_contain_text("90060 → 95829")
    hub.locator("#pt-add").click()
    form=p.locator("#pt-form")
    form.locator('[name="when"]').fill((t+timedelta(hours=14)).strftime("%Y-%m-%dT%H:%M"))
    form.locator('[name="kind"]').select_option("ads")
    form.locator("textarea").fill("预算调整 <b>19</b>")
    form.locator('[type="submit"]').click()
    expect(hub.locator(".pt-manual")).to_contain_text("预算调整 <b>19</b>")
    assert not hub.locator(".pt-manual b").count()
    pin=p.locator('svg[data-chart-key=price] .pt-manual').first
    expect(pin).to_be_visible()
    pin.focus()
    pin.press("Enter")
    expect(hub.locator(".pt-manual")).to_be_focused()
    p.reload()
    expect(hub.locator(".pt-manual")).to_contain_text("广告调整")
    p.set_viewport_size({"width":390,"height":844})
    assert hub.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    hub.locator("[data-pt-edit]").click()
    form.locator("textarea").fill("核对预算")
    form.locator('[type="submit"]').click()
    expect(hub.locator(".pt-manual")).to_contain_text("核对预算")
    hub.locator("[data-pt-edit]").click()
    p.locator("#pt-delete").click()
    expect(p.locator("#pt-delete")).to_have_text("确认删除这条记录")
    p.locator("#pt-delete").click()
    expect(hub.locator(".pt-manual")).to_have_count(0)
    expect(hub.locator(".pt-observed")).to_have_count(1)
