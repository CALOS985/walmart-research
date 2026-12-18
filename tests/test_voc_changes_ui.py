"""Check the actual VOC panel with two products and an account-local collection history."""
from playwright.sync_api import expect

from service import voc
from test_dashboard_menus_ui import dashboard
from test_voc_changes import payload, record


def test_voc_new_reviews_originals_compare_and_responsive_layout(dashboard, monkeypatch, tmp_path):
    page = dashboard
    page.set_default_timeout(6000)
    origin = page.evaluate("location.origin")
    token = page.request.get(origin + "/api/auth/me").json()["csrf"]
    headers = {"Origin": origin, "X-CSRF-Token": token}

    def save(stamp, rows, item="321"):
        monkeypatch.setattr(voc, "now", lambda: stamp)
        saved = page.request.post(origin+"/api/voc/import", headers=headers, data=payload(rows, item))
        assert saved.ok, saved.text()
        return saved.json()["id"]

    save("2026-12-01T12:00:00.000Z", [record(1)])
    peer = save("2026-12-14T12:00:00.000Z", [record(i, item="411",text="The door broke.") for i in range(100,110)], "411")
    save("2026-12-15T13:00:00.000Z", [record(i) for i in range(1, 12)] +
         [record(12,date="2026-11-30",text="Poor packaging.")])
    page.locator('[data-view="voc"]').click()
    toggle = page.locator("#voc-change-toggle")
    panel = page.locator("#voc-changes")
    expect(panel).to_be_hidden()
    toggle.click()
    expect(panel.locator('[data-window="fresh"]')).to_contain_text("11 条")
    expect(panel.locator('[data-window="published"]')).to_contain_text("10 条")
    expect(panel.locator("[data-issue='0']")).to_contain_text("10 / 11")
    panel.locator('[data-window="published"]').click()
    expect(panel.locator("[data-issue='0']")).to_contain_text("10 / 10")
    panel.locator("[data-issue='0']").click()
    expect(panel.locator("#voc-change-evidence h3")).to_contain_text("质量 / 耐用性")
    panel.locator("[data-change-page='1']").click()
    expect(panel.locator("[data-change-page='1']")).to_be_disabled()
    panel.locator("[data-change-review]").first.click()
    expect(page.locator("#modal-body")).to_contain_text("Broken handle")
    page.keyboard.press("Escape")
    panel.locator("#voc-change-compare").select_option(peer)
    expect(panel.locator("#voc-change-side")).to_be_visible()
    panel.locator("#voc-change-side").select_option("peer")
    expect(panel.locator("[data-change-review]").first).to_contain_text("The door broke")
    panel.scroll_into_view_if_needed()
    page.screenshot(path=str(tmp_path/"voc-changes.png"))
    for width in (390, 320):
        page.set_viewport_size(dict(width=width,height=840))
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    panel.locator("#voc-change-method").select_option("ai")
    expect(panel.locator("#voc-change-evidence")).to_contain_text("当前范围没有匹配原文")
    panel.locator("[data-change-close]").click()
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded","false")
    toggle.click()
    page.locator("#voc-scope").select_option("current")
    expect(panel).to_be_hidden()
