"""Browser checks for the schedule editor against a real temporary account."""
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard


def edit(page, kind):
    page.locator('[data-view="keywords"]').click()
    page.locator("[data-schedule]").click()
    page.locator("#schedule-kind").select_option(kind)
    return page.get_by_role("dialog", name="设置采集计划")


def test_weekday_presets_multiple_times_and_cancel(dashboard):
    p = dashboard
    modal = edit(p, "weekly")
    save = modal.locator("#save-schedule")
    expect(save).to_be_disabled()
    selected = modal.locator('[data-weekday][aria-pressed=true]')
    modal.get_by_role("button", name="工作日", exact=True).click()
    expect(selected).to_have_count(5)
    modal.get_by_role("button", name="周末", exact=True).click()
    expect(selected).to_have_text(["周六", "周日"])
    modal.get_by_role("button", name="全周", exact=True).click()
    expect(selected).to_have_count(7)
    modal.get_by_role("button", name="工作日", exact=True).click()
    for d in [2, 4]:
        modal.locator(f'[data-weekday="{d}"]').click()
    modal.locator("#schedule-daily").fill("17:00")
    modal.locator("#add-plan-time").click()
    second = modal.locator('[data-time-index="1"]')
    second.fill("17:00")
    expect(modal.locator("#plan-preview")).to_contain_text("重复")
    expect(save).to_be_disabled()
    second.fill("09:00")
    expect(modal.locator(".plan-slots time")).to_have_count(3)
    stamps = modal.locator(".plan-slots time").evaluate_all("els=>els.map(el=>el.dateTime)")
    for stamp in stamps:
        local = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8)))
        assert local.isoweekday() in [1, 3, 5] and local.hour in [9, 17]
    save.click()
    expect(p.locator(".plan-summary")).to_have_text("周一、周三、周五 09:00、17:00")
    p.reload()
    expect(p.locator('[data-view="keywords"]')).to_have_attribute("aria-current", "page")
    p.locator("[data-schedule]").click()
    expect(selected).to_have_text(["周一", "周三", "周五"])
    expect(second).to_have_value("17:00")
    modal.locator("#schedule-kind").select_option("monthly")
    modal.locator('[data-monthday="0"]').click()
    modal.get_by_role("button", name="取消", exact=True).click()
    expect(p.locator(".plan-summary")).to_have_text("周一、周三、周五 09:00、17:00")


def test_calendar_cross_month_on_phone(dashboard):
    p = dashboard
    p.set_viewport_size(dict(width=375, height=735))
    modal = edit(p, "dates")
    expect(modal.locator("#plan-prev")).to_be_disabled()
    expect(modal.locator("#save-schedule")).to_be_disabled()
    for _ in range(2):
        modal.locator("#plan-next").tap()
        modal.locator("#plan-days button").first.tap()
    expect(modal.locator("[data-remove-date]")).to_have_count(2)
    dates = modal.locator("[data-remove-date]").evaluate_all("els=>els.map(el=>el.dataset.removeDate)")
    expect(modal.locator(".plan-slots time")).to_have_count(2)
    modal.locator("#toggle-calendar").tap()
    expect(modal.locator("#plan-calendar")).to_be_hidden()
    modal.locator("[data-remove-date]").first.tap()
    expect(modal.locator(".plan-slots time")).to_have_count(1)
    expect(modal.locator("#save-schedule")).to_be_in_viewport(ratio=0.98)
    modal.locator("#save-schedule").tap()
    expect(p.locator(".plan-summary")).to_contain_text(dates[1])
    p.locator("[data-schedule]").tap()
    expect(modal.locator("[data-date][aria-pressed=true]")).to_have_attribute("data-date", dates[1])
    assert modal.evaluate("el=>el.scrollWidth <= el.clientWidth+1")
    modal.locator("#clear-dates").tap()
    expect(modal.locator("#save-schedule")).to_be_disabled()
    p.keyboard.press("Escape")
    expect(p.locator(".plan-summary")).to_contain_text(dates[1])


def test_month_end_paused_schedule_and_time_limit(dashboard):
    p = dashboard
    p.locator('[data-view="keywords"]').click()
    p.locator("[data-toggle]").click()
    expect(p.locator("[data-toggle]")).to_have_text("恢复")
    modal = edit(p, "monthly")
    modal.locator('[data-monthday="0"]').click()
    modal.locator('[data-monthday="31"]').click()
    for i in range(1, 4):
        modal.locator("#add-plan-time").click()
        modal.locator(f'[data-time-index="{i}"]').fill(f"{10+i}:00")
    expect(modal.locator("#add-plan-time")).to_be_disabled()
    modal.locator('[data-remove-time="3"]').click()
    expect(modal.locator("#add-plan-time")).to_be_enabled()
    expect(modal.locator("#plan-preview")).to_contain_text("若现在恢复")
    modal.locator("#save-schedule").click()
    expect(p.locator(".plan-summary")).to_contain_text("月末")
    expect(p.locator("[data-toggle]")).to_have_text("恢复")
    p.locator("[data-schedule]").click()
    expect(modal.locator('[data-monthday][aria-pressed=true]')).to_have_count(2)
    modal.locator("#plan-resume").check()
    modal.locator("#save-schedule").click()
    expect(p.locator("[data-toggle]")).to_have_text("暂停")
    expect(p.locator("#keyword-list tbody td").nth(3)).not_to_have_text("—")
