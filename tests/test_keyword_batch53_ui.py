"""Real login and batch endpoints. Stub only the browser extension's connection."""
from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard


def test_manual_keyword_batch_reopens_and_cancels_only_queued_jobs(dashboard):
    page = dashboard
    origin = page.evaluate("location.origin")
    csrf = page.request.get(origin + "/api/auth/me").json()["csrf"]
    added = page.request.post(origin + "/api/keywords",
                              headers={"Origin": origin, "X-CSRF-Token": csrf},
                              data={"keywords": [f"batch {i}" for i in range(5)]})
    assert added.ok
    page.reload()
    collect = page.locator("#collect-all")
    expect(collect).to_have_text("采集全部启用词（6）")
    simulated_extension = """() => {
        browserCollector.requireForQuery = async () => {};
        browserCollector.wake = () => {};
    }"""
    page.evaluate(simulated_extension)
    collect.click()
    progress = page.locator("#keyword-progress")
    expect(progress).to_be_visible()
    expect(progress).to_contain_text("排队 5")
    expect(progress).to_contain_text("待加入 1")
    progress.locator("[data-batch-op=pause]").click()
    expect(progress).to_contain_text("已暂停续排")
    page.reload()
    expect(progress).to_contain_text("已暂停续排")
    page.evaluate(simulated_extension)
    progress.locator("[data-batch-op=resume]").click()
    expect(progress.locator("[data-batch-op=pause]")).to_be_enabled()
    progress.locator("[data-batch-op=list]").click()
    expect(page).to_have_url(origin + "/jobs")
    expect(page.locator(".task-row")).to_have_count(5)
    progress.locator("[data-batch-op=cancel]").click()
    expect(page.locator("#batch-stop")).to_be_visible()
    page.locator("#batch-keep").click()
    expect(progress).to_contain_text("待加入 1")
    progress.locator("[data-batch-op=cancel]").click()
    page.locator("#batch-stop").click()
    expect(progress).to_contain_text("批次已取消")
    expect(progress).to_contain_text("取消 6")
    # Only the five admitted jobs have records. The pending sixth never ran.
    page.locator("#run-filter").select_option("active")
    expect(page.locator(".task-row")).to_have_count(0)
    page.locator("#run-filter").select_option("cancelled")
    expect(page.locator(".task-row")).to_have_count(5)
    expect(page.locator("[data-delete-run]")).to_have_count(5)
    page.locator("#refresh-jobs").click()
    expect(page.locator("#run-filter")).to_have_value("cancelled")
    page.reload()
    expect(progress).to_contain_text("批次已取消")
    expect(page.locator(".task-row")).to_have_count(5)
