"""History filters on the authenticated dashboard, using only local snapshots."""
import csv
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard
from test_server import page as search_page


BEIJING = timezone(timedelta(hours=8))


def import_snapshots(page, timestamps, postal="90060"):
    origin = page.evaluate("location.origin")
    headers = {"Origin": origin, "X-CSRF-Token": page.request.get(origin + "/api/auth/me").json()["csrf"]}
    ids = []
    for value, stamp in enumerate(timestamps, start=1):
        listing = search_page(keyword="table", maximum=1, ids=("101",), postal=postal)
        listing["rows"][0].update(price=10 * value, order_limit=100 * value)
        response = page.request.post(origin + "/api/pages/import", headers=headers,
                                     data={"pages": [listing], "collected_at": stamp.isoformat()})
        assert response.ok, response.text()
        ids.append(response.json()["run_ids"][0])
    page.reload()
    expect(page.locator("#trend-snapshot-count")).to_have_text(str(len(ids)))
    return ids


def choose_dates(page, start, end):
    page.locator("#custom-period").click()
    page.locator("#range-start").fill(start.isoformat())
    page.locator("#range-end").fill(end.isoformat())
    page.locator("#range-apply").click()
    expect(page.locator("#history-calendar")).to_be_hidden()


def test_range_filters_table_charts_tracker_and_csv(dashboard):
    page = dashboard
    midnight = (datetime.now(BEIJING) - timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    stop = midnight + timedelta(days=2)
    ms = timedelta(milliseconds=1)
    import_snapshots(page, [midnight - ms, midnight, stop - ms, stop])
    start, end = midnight.date(), (stop - ms).date()
    choose_dates(page, start, end)
    expect(page.locator("#trend-snapshot-count")).to_have_text("2")
    expect(page.locator("#saved-snapshot-count")).to_have_text("4次")
    expect(page.locator("#main-chart circle.dot")).to_have_count(2)
    expect(page.locator("#product-table tbody")).to_contain_text("$30.00")
    with page.expect_download() as download:
        page.get_by_role("link", name="↓ 导出 CSV").click()
    with download.value.path().open(encoding="utf-8-sig", newline="") as exported:
        assert [float(row["price"]) for row in csv.DictReader(exported)] == [20, 30]

    page.reload()
    expect(page.locator("#trend-snapshot-count")).to_have_text("2")
    page.locator("#product-table [data-detail]").click()
    expect(page.locator("#item-input")).to_have_value("101")
    expect(page.locator("#product-inventory-chart circle.dot")).to_have_count(2)
    expect(page.locator('.product-charts [data-chart-key="rank"] circle.dot')).to_have_count(2)
    expect(page.locator(".inventory-kpi .kpi-value")).to_have_text("300")
    page.locator("#item-input").fill("12345678")
    choose_dates(page, start, start)
    expect(page.locator("#product-inventory-chart circle.dot")).to_have_count(1)
    expect(page.locator("#item-input")).to_have_value("12345678")
    expect(page.locator(".inventory-kpi .kpi-value")).to_have_text("200")
    page.locator('[data-view="overview"]').click()
    expect(page.locator("#trend-snapshot-count")).to_have_text("1")
    page.locator('[data-period="all"]').click()
    expect(page.locator("#trend-snapshot-count")).to_have_text("4")
    expect(page.locator('[data-period="all"]')).to_have_attribute("aria-pressed", "true")


def test_calendar_chooses_across_months_and_discards_unapplied_changes(dashboard):
    page = dashboard
    trigger = page.locator("#custom-period")
    panel = page.locator("#history-calendar")
    later = datetime.now(BEIJING).date().replace(day=1)
    earlier = later - timedelta(days=1)
    trigger.click()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    panel.locator("#range-prev").click()
    expect(panel.locator(f'[data-range-date="{earlier}"]')).to_be_visible()
    panel.locator("#range-next").click()
    panel.locator(f'[data-range-date="{later}"]').click()
    panel.locator("#range-prev").click()
    panel.locator(f'[data-range-date="{earlier}"]').click()
    expect(panel.locator("#range-start")).to_have_value(str(earlier))
    expect(panel.locator("#range-end")).to_have_value(str(later))
    with page.expect_response("**/api/dashboard/preferences") as saved:
        panel.locator("#range-apply").click()
    assert saved.value.ok
    assert saved.value.request.post_data_json["period"] == f"custom:{earlier}:{later}"
    page.reload()
    changes = []
    page.on("request", lambda req: changes.append(req.url) if req.url.endswith("/api/dashboard/preferences") else None)
    for dismiss in ("outside", "escape", "cancel"):
        trigger.click()
        expect(panel.locator("#range-start")).to_have_value(str(earlier))
        expect(panel.locator("#range-end")).to_have_value(str(later))
        panel.locator("#range-start").fill(str(later))
        if dismiss == "outside":
            page.locator("#page-title").click()
        elif dismiss == "escape":
            page.keyboard.press("Escape")
        else:
            panel.locator("#range-cancel").click()
        expect(panel).to_be_hidden()
        expect(trigger).to_have_attribute("aria-expanded", "false")
    assert not changes


def test_mobile_select_one_day_clear_stale_unknown_snapshot_and_handle_empty_range(dashboard):
    page = dashboard
    midnight = datetime.now(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    today = midnight.date()
    ids = import_snapshots(page, [midnight - timedelta(days=1), midnight], postal=None)
    picker = page.locator("#history-snapshot")
    picker.select_option(ids[0])
    expect(page.locator("#product-table tbody")).to_contain_text("$10.00")
    page.set_viewport_size({"width": 375, "height": 640})
    page.locator("#custom-period").tap()
    panel = page.locator("#history-calendar")
    expect(panel).to_be_visible()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    assert panel.evaluate("el => el.getBoundingClientRect().left >= -1 && el.getBoundingClientRect().right <= innerWidth + 1")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    day = panel.locator(f'[data-range-date="{today}"]')
    day.tap()
    day.tap()
    expect(panel.locator("#range-start")).to_have_value(str(today))
    expect(panel.locator("#range-end")).to_have_value(str(today))
    panel.locator("#range-apply").tap()
    expect(page.locator("#trend-snapshot-count")).to_have_text("1")
    expect(picker).to_have_value(ids[1])
    expect(page.locator("#product-table tbody")).to_contain_text("$20.00")
    blank = today - timedelta(days=5)
    choose_dates(page, blank, blank)
    expect(page.locator("#trend-snapshot-count")).to_have_text("0")
    expect(page.locator("#product-table [data-detail]")).to_have_count(0)
    expect(picker).to_be_hidden()
    page.locator('[data-period="7d"]').tap()
    expect(page.locator("#trend-snapshot-count")).to_have_text("2")


def test_shortcuts_keyboard_and_validation_before_applying(dashboard):
    page = dashboard
    today = datetime.now(BEIJING).date()
    trigger = page.locator("#custom-period")
    panel = page.locator("#history-calendar")
    start, end = panel.locator("#range-start"), panel.locator("#range-end")
    apply = panel.locator("#range-apply")
    page.set_viewport_size({"width": 1280, "height": 720})
    trigger.click()
    expect(apply).to_be_disabled()
    expect(panel.locator('[aria-current="date"]')).to_be_focused()
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("Enter")
    expect(start).to_have_value(str(today - timedelta(days=1)))
    expect(apply).to_be_disabled()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(end).to_have_value(str(today))
    expect(apply).to_be_enabled()
    end.fill(str(today + timedelta(days=1)))
    expect(apply).to_be_disabled()
    end.fill(str(today - timedelta(days=2)))
    expect(apply).to_be_disabled()
    previous = today.replace(day=1) - timedelta(days=1)
    panel.get_by_role("button", name="上月", exact=True).click()
    expect(start).to_have_value(str(previous.replace(day=1)))
    expect(end).to_have_value(str(previous))
    expect(apply).to_be_enabled()
    panel.get_by_role("button", name="本周", exact=True).click()
    expect(start).to_have_value(str(today - timedelta(days=today.weekday())))
    expect(end).to_have_value(str(today))
    trigger.click()
    expect(panel).to_be_hidden()
    expect(page.locator('[data-period="7d"]')).to_have_attribute("aria-pressed", "true")
