"""Local navigation and editing tests. Only fixture rows are used for ranking and alerts."""
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard
from test_server import page as search_page


def seed(page):
    page.set_default_timeout(6000)
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]
    headers = {"Origin": origin, "X-CSRF-Token": csrf}
    earlier = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    for stamp, ids in ((earlier, ("123", "456")), (None, (*map(str, range(200, 210)), "123", "456"))):
        payload = {"pages": [search_page(keyword="table", maximum=1, ids=ids),
                             search_page(keyword="folding desk", maximum=1, ids=("123", "456"))],
                   "collected_at": stamp}
        saved = page.request.post(origin + "/api/pages/import", headers=headers, data=payload)
        assert saved.ok, saved.text()
    page.reload()
    expect(page.locator('#product-table [data-watch-item="123"]')).to_be_visible()
    return origin


def edit(page, group, note):
    editor = page.locator("#watch-editor")
    expect(editor).to_be_visible()
    editor.locator('[name="kind"]').select_option("mine")
    editor.locator('[name="group"]').fill(group)
    editor.locator('[name="note"]').fill(note)
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_hidden()


def test_watch_editor_filter_group_revocation_and_keyword_switch(dashboard):
    page = dashboard
    origin = seed(page)
    star = page.locator('#product-table [data-watch-item="123"]')
    star.click()
    edit(page, "重点家居", "本周复核价格")
    page.reload()
    hub = page.locator("#watch-hub")
    hub.locator('button[data-wd-tab="items"]').click()
    expect(hub).to_contain_text("Test product 123")
    expect(hub).to_contain_text("本周复核价格")
    group = hub.locator("#wd-group")
    group.select_option(label="重点家居")
    search = hub.locator("#wd-search")
    search.fill("999999")
    expect(hub).not_to_contain_text("Test product 123")
    search.fill("123")
    expect(hub).to_contain_text("Test product 123")
    star.click()
    expect(page.locator('#watch-editor [name="note"]')).to_have_value("本周复核价格")
    edit(page, "新品", "调价待核实")

    page.locator("#table-search").fill("123")
    page.locator('#product-table a[data-detail="123"]').scroll_into_view_if_needed()
    before = page.evaluate('scrollY')
    page.locator('#product-table a[data-detail="123"]').click()
    expect(page).to_have_url(origin + "/product/123")
    matrix = page.locator("#watch-matrix")
    expect(matrix.locator("[data-switch-key]")).to_have_count(2)
    expect(matrix).to_contain_text("folding desk")
    row = matrix.locator("tr").filter(has_text="folding desk")
    row.locator("[data-seen]").click()
    expect(page.locator("#modal-title")).to_have_text("最后出现的快照")
    expect(page.locator(".wd-proof")).to_contain_text("自然排名 1")
    page.keyboard.press("Escape")
    row.locator("[data-switch-key]").click()
    expect(page.locator("#keyword-select option:checked")).to_have_text("folding desk")
    expect(page.locator(".detail-hero")).to_contain_text("folding desk")
    expect(page).to_have_url(origin + "/product/123")
    assert "调价" not in page.url

    page.go_back()
    expect(page.locator("#table-search")).to_have_value("123")
    expect(page.locator("#keyword-select option:checked")).to_have_text("table")
    assert abs(page.evaluate("scrollY") - before) < 80
    assert page.evaluate("history.state") is None
    star.click()
    expect(page.locator('#watch-editor [name="group"]')).to_have_value("新品")
    remove = page.locator("#watch-remove")
    remove.click()
    expect(page.locator("#watch-editor")).to_be_visible()
    remove.click()
    expect(page.locator("#watch-editor")).to_be_hidden()
    assert page.request.get(origin + "/api/watch/items").json()["items"] == []
    expect(star).to_be_visible()
    # Removing a watch cannot remove observations.
    assert len(page.request.get(origin + "/api/watch/product?item_id=123").json()["rows"]) == 2


def test_watch_alert_evidence_and_mark_controls(dashboard):
    page = dashboard
    origin = seed(page)
    page.locator('#product-table [data-watch-item="123"]').click()
    edit(page, "重点", "复核排名")
    hub = page.locator("#watch-hub")
    row = hub.locator(".wd-event").filter(has_text="自然排名跌出前 10")
    hub.locator('[data-wd-tab="new"]').click()
    expect(row).to_have_count(1)
    expect(row).to_contain_text("#1 → #11")
    row.locator("[data-expand]").click()
    evidence = row.locator(".wd-evidence")
    expect(evidence).to_contain_text("90060")
    expect(evidence).to_contain_text("table")
    page.set_viewport_size({"width": 390, "height": 844})
    assert hub.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    for mark, tab in (("read", "read"), ("unread", "new"), ("snooze", "snoozed"), ("unread", "new")):
        row.locator('[data-mark="' + mark + '"]').click()
        expect(row).to_have_count(0)
        hub.locator('[data-wd-tab="' + tab + '"]').click()
        row.locator("[data-expand]").click()
        expect(evidence).to_be_visible()
    row.locator('[data-evidence="0"]').click()
    expect(page).to_have_url(origin + "/product/123")
    expect(page.locator("#keyword-select option:checked")).to_have_text("table")
