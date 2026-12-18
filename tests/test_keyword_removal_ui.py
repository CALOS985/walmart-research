"""Removing a keyword from monitoring, using the disposable dashboard account."""
from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard
from test_server import page as search_page


def test_delete_scheduled_keyword_keeps_other_rows_and_draft(dashboard):
    page = dashboard
    nav = page.locator('[data-view="keywords"]')
    nav.click()
    keyword = 'floor lamp <mini> & "chill"'
    draft = page.locator("#keyword-text")
    draft.fill(keyword)
    page.locator("#keyword-add").click()
    rows = page.locator("#view-content tbody tr")
    row = rows.filter(has=page.get_by_text(keyword, exact=True))
    remove = row.locator("[data-delete-keyword]")
    expect(page.locator("[data-delete-keyword]")).to_have_text(["删除", "删除"])
    schedule = row.locator("[data-schedule]")
    kid = schedule.get_attribute("data-schedule")
    schedule.click()
    page.locator("#schedule-kind").select_option("daily")
    page.locator("#schedule-daily").fill("17:00")
    page.locator("#save-schedule").click()
    expect(row).to_contain_text("每天 17:00")
    draft.fill("bed\nsofa")

    requests = []
    page.on("request", lambda req: requests.append(req.post_data_json)
            if req.method == "POST" and req.url.endswith(f"/api/keywords/{kid}") else None)
    dialog = page.get_by_role("dialog", name="删除关键词")
    remove.click()
    expect(dialog).to_contain_text(keyword)
    dialog.get_by_role("button", name="取消", exact=True).click()
    expect(dialog).to_be_hidden()
    remove.click()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(row).to_contain_text("每天 17:00")
    assert not requests

    remove.click()
    dialog.get_by_role("button", name="确认删除", exact=True).click()
    expect(dialog).to_be_hidden()
    expect(row).to_have_count(0)
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("table")
    expect(draft).to_have_value("bed\nsofa")
    assert len(requests) == 1 and requests[0]["action"] == "delete"

    page.reload()
    expect(nav).to_have_attribute("aria-current", "page")
    expect(rows).to_have_count(1)
    expect(row).to_have_count(0)
    draft.fill(keyword)
    page.locator("#keyword-add").click()
    expect(row).to_contain_text("手动采集")
    expect(row).to_contain_text("监测中")


def test_delete_last_paused_keyword_on_touchscreen(dashboard):
    page = dashboard
    page.set_viewport_size({"width": 375, "height": 667})
    page.locator('[data-view="keywords"]').tap()
    page.locator("[data-toggle]").tap()
    expect(page.locator("[data-toggle]")).to_have_text("恢复")
    expect(page.locator("[data-delete-keyword]")).to_be_in_viewport(ratio=0.99)
    page.locator("[data-delete-keyword]").tap()
    dialog = page.get_by_role("dialog", name="删除关键词")
    expect(dialog).to_contain_text("table")
    confirm = dialog.get_by_role("button", name="确认删除", exact=True)
    expect(confirm).to_be_in_viewport(ratio=0.99)
    confirm.tap()
    expect(dialog).to_be_hidden()
    expect(page.locator("[data-delete-keyword]")).to_have_count(0)
    expect(page.locator("#keyword-text")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def test_removal_keeps_snapshots_in_history_and_rejects_unfinished_tasks(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    headers = {"Origin": origin, "X-CSRF-Token": page.request.get(origin+"/api/auth/me").json()["csrf"]}
    uploaded = page.request.post(origin+"/api/pages/import", headers=headers,
                                 data={"pages": [search_page(keyword="table", maximum=1)]})
    assert uploaded.ok
    pending = page.request.post(origin+"/api/search", headers=headers, data={"keyword": "table"})
    assert pending.ok
    page.reload()
    nav = page.locator('[data-view="keywords"]')
    nav.click()
    remove = page.locator("[data-delete-keyword]")
    remove.click()
    dialog = page.get_by_role("dialog", name="删除关键词")
    confirm = dialog.get_by_role("button", name="确认删除", exact=True)
    confirm.click()
    expect(dialog.get_by_role("alert")).to_contain_text("采集记录")
    expect(confirm).to_be_enabled()
    expect(remove).to_have_count(1)
    rid = pending.json()["run_ids"][0]
    assert page.request.post(origin+"/api/runs/"+rid, headers=headers, data={"action":"cancel"}).ok
    confirm.click()
    expect(dialog).to_be_hidden()
    expect(remove).to_have_count(0)
    expect(page.locator("#collect-enabled")).to_be_disabled()
    page.reload()
    expect(nav).to_have_attribute("aria-current", "page")
    page.locator('[data-view="overview"]').click()
    expect(page.locator('#keyword-select option:checked')).to_have_text("table（仅历史）")
    expect(page.locator('#product-table tbody tr')).to_have_count(2)
    nav.click()
    expect(page.locator("#keyword-list")).to_contain_text("0 个关键词")
