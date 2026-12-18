"""Exercise keyword selection and batch scheduling on a disposable dashboard."""
from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard


def keyword_rows(page):
    page.locator('[data-view="keywords"]').click()
    page.locator("#keyword-text").fill("floor lamp\nsofa")
    page.locator("#keyword-add").click()
    rows = page.locator("#keyword-list tbody tr")
    expect(rows).to_have_count(3)
    rows.last.locator("[data-toggle]").click()
    expect(rows.last.locator("[data-toggle]")).to_have_text("恢复")
    return rows


def test_partial_selection_cancel_and_weekly_update(dashboard):
    page = dashboard
    rows = keyword_rows(page)
    select_all = page.locator("#keyword-select-all")
    boxes = rows.locator("input[data-keyword-select]")
    batch = page.locator("#batch-schedule")
    dialog = page.get_by_role("dialog", name="批量设置采集计划")
    expect(batch).to_be_disabled()
    expect(select_all).not_to_be_checked()
    boxes.first.check()
    boxes.last.check()
    expect(select_all).to_have_js_property("indeterminate", True)
    expect(batch).to_be_enabled()
    ids = {int(row.locator("[data-schedule]").get_attribute("data-schedule"))
           for row in (rows.first, rows.last)}
    page.locator("#keyword-text").fill("unfinished draft")
    requests = []
    page.on("request", lambda req: requests.append(req.post_data_json)
            if req.method == "POST" and req.url.endswith("/api/keywords/schedule") else None)
    batch.click()
    dialog.locator("#schedule-kind").select_option("daily")
    dialog.locator("#cancel-schedule").click()
    expect(dialog).to_be_hidden()
    expect(boxes.first).to_be_checked()
    expect(boxes.last).to_be_checked()
    expect(boxes.nth(1)).not_to_be_checked()
    assert not requests

    batch.click()
    dialog.locator("#schedule-kind").select_option("weekly")
    dialog.get_by_role("button", name="周末", exact=True).click()
    dialog.locator("#schedule-daily").fill("17:00")
    expect(dialog.locator("#plan-resume")).not_to_be_checked()
    expect(dialog.locator(".plan-slots time")).to_have_count(3)
    dialog.locator("#save-schedule").click()
    expect(dialog).to_be_hidden()
    assert len(requests) == 1 and set(requests[0]["keyword_ids"]) == ids
    summaries = ["周末 17:00", "手动采集", "周末 17:00"]
    expect(rows.locator(".plan-summary")).to_have_text(summaries)
    expect(rows.last.locator("[data-toggle]")).to_have_text("恢复")
    expect(rows.last.locator("td").nth(3)).to_have_text("—")
    expect(page.locator("#keyword-text")).to_have_value("unfinished draft")
    expect(rows.locator("input[data-keyword-select]:checked")).to_have_count(0)
    expect(select_all).to_have_js_property("indeterminate", False)
    expect(batch).to_be_disabled()
    page.reload()
    expect(page.locator('[data-view="keywords"]')).to_have_attribute("aria-current", "page")
    expect(rows.locator(".plan-summary")).to_have_text(summaries)


def test_shift_selection_survives_redraw_and_save_conflict(dashboard):
    page = dashboard
    rows = keyword_rows(page)
    boxes = rows.locator("input[data-keyword-select]")
    checked = rows.locator("input[data-keyword-select]:checked")
    boxes.first.click()
    boxes.last.click(modifiers=["Shift"])
    expect(checked).to_have_count(3)
    expect(page.locator("#keyword-select-all")).to_be_checked()
    boxes.nth(1).uncheck()
    rows.first.locator("[data-toggle]").click()
    expect(rows.first.locator("[data-toggle]")).to_have_text("恢复")
    expect(checked).to_have_count(2)
    expect(boxes.nth(1)).not_to_be_checked()
    page.locator("#batch-schedule").click()
    dialog = page.get_by_role("dialog", name="批量设置采集计划")
    save = dialog.locator("#save-schedule")
    expect(save).to_be_disabled()
    dialog.locator(".plan-targets summary").click()
    expect(dialog.locator(".plan-targets li")).to_have_count(2)
    dialog.locator("#schedule-kind").select_option("daily")
    dialog.locator("#schedule-daily").fill("14:05")
    message = "部分关键词已重新添加，未修改任何计划。请刷新列表后重新选择。"
    page.route("**/api/keywords/schedule",
               lambda route: route.fulfill(status=409, json={"detail": message}))
    save.click()
    expect(dialog.locator("#plan-preview")).to_have_text(message)
    expect(dialog.locator("#schedule-daily")).to_have_value("14:05")
    expect(save).to_be_enabled()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(checked).to_have_count(2)
    expect(rows.locator(".plan-summary")).to_have_text(["手动采集"] * 3)


def test_touch_select_all_clear_and_opt_in_resume(dashboard):
    page = dashboard
    page.set_viewport_size({"width": 375, "height": 735})
    rows = keyword_rows(page)
    select_all = page.locator("#keyword-select-all")
    checked = rows.locator("input[data-keyword-select]:checked")
    select_all.tap()
    expect(checked).to_have_count(3)
    expect(select_all).to_be_checked()
    rows.first.locator("input[data-keyword-select]").tap()
    expect(checked).to_have_count(2)
    expect(select_all).to_have_js_property("indeterminate", True)
    page.locator("#clear-keyword-selection").tap()
    expect(checked).to_have_count(0)
    expect(page.locator("#batch-schedule")).to_be_disabled()
    select_all.tap()
    page.locator("#batch-schedule").tap()
    dialog = page.get_by_role("dialog", name="批量设置采集计划")
    dialog.locator("#schedule-kind").select_option("daily")
    dialog.locator("#schedule-daily").fill("13:30")
    dialog.locator("#plan-resume").check()
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    dialog.locator("#save-schedule").tap()
    expect(rows.locator(".plan-summary")).to_have_text(["每天 13:30"] * 3)
    expect(rows.locator("[data-toggle]")).to_have_text(["暂停"] * 3)
    expect(checked).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
