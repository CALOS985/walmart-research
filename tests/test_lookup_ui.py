"""Ctrl+K quick navigation with isolated browser accounts."""
from playwright.sync_api import expect

from test_compare_ui import seed
from test_dashboard_menus_ui import dashboard
from test_voc_compare_ui import seed as comments


def test_quick_navigate_favorite_recent_and_keyboard(dashboard):
    p=dashboard
    p.set_default_timeout(6000)
    seed(p)
    ids=comments(p)
    p.keyboard.press("Control+k")
    field=p.locator("#lk-query")
    expect(field).to_be_focused()
    field.fill("Product 103")
    expect(p.locator("[data-lk-open]")).to_have_count(1)
    expect(p.locator("#lk-results b")).to_have_count(0)
    p.locator("[data-lk-star]").click()
    expect(p.locator("[data-lk-star]")).to_have_attribute("aria-pressed","true")
    field.press("Enter")
    expect(p.locator(".detail-hero")).to_contain_text("Product 103")
    expect(p.locator("#item-input")).to_have_value("103")
    assert not p.evaluate("JSON.stringify([sessionStorage,localStorage]).includes('Product 103')")
    p.locator("#lookup-open").click()
    p.locator("[data-lk-tab=favorite]").click()
    expect(p.locator("#lk-results")).to_contain_text("Product 103")
    p.reload()
    expect(p.locator(".detail-hero")).to_contain_text("Product 103")
    p.keyboard.press("Control+k")
    p.locator("[data-lk-tab=favorite]").click()
    expect(p.locator("#lk-results")).to_contain_text("Product 103")
    p.locator("[data-lk-tab=recent]").click()
    expect(p.locator("#lk-results")).to_contain_text("Product 103")
    p.locator("[data-lk-tab=all]").click()
    field.fill("Example Home")
    expect(p.locator("#lk-results")).to_contain_text("Example Home")
    p.locator("[data-lk-open]").first.click()
    expect(p.locator("#voc-history")).to_have_value(ids[1])
    p.locator("#lookup-open").click()
    expect(p.locator("#lk-here")).to_contain_text("收藏当前评论")
    p.locator("#lk-here").click()
    expect(p.locator("#lk-here")).to_have_attribute("aria-pressed","true")
    p.locator("#lk-category").select_option("keyword")
    field.fill("floor lamp")
    expect(p.locator("[data-lk-open]")).to_have_count(1)
    field.press("Enter")
    expect(p.locator("#keyword-select option:checked")).to_have_text("floor lamp")
    p.keyboard.press("Control+k")
    p.locator("#lk-category").select_option("module")
    field.fill("VOC")
    expect(p.locator("[data-lk-open]")).to_have_count(2)
    field.press("ArrowDown")
    field.press("Enter")
    expect(p.locator("#page-title")).to_have_text("多竞品 VOC")
    p.keyboard.press("Control+k")
    field.fill("random-no-nonsense-458")
    expect(p.locator("#lk-results")).to_contain_text("没有匹配")
    p.keyboard.press("Escape")
    expect(p.locator("#lookup-panel")).to_have_count(0)
    p.locator("#lookup-open").click()
    p.mouse.click(6,6)
    expect(p.locator("#lookup-panel")).to_have_count(0)
    # Reopen within one frame, before the first dialog's close event fires.
    p.evaluate("""() => {
        for(let i=0;i<3;i++)document.dispatchEvent(new KeyboardEvent("keydown", {ctrlKey:true,key:"k"}));
    }""")
    expect(p.locator("#lookup-panel")).to_have_count(1)
    expect(field).to_be_focused()


def test_favorite_module_narrow_clear(dashboard):
    p=dashboard
    p.set_default_timeout(6000)
    p.locator('[data-view="settings"]').click()
    p.locator("#lookup-open").click()
    p.locator("#lk-here").click()
    expect(p.locator("#lk-here")).to_have_attribute("aria-pressed","true")
    p.locator("[data-lk-tab=favorite]").click()
    expect(p.locator("#lk-results")).to_contain_text("采集设置")
    for width in (320,375,390,600,768,1024,1366):
        p.set_viewport_size({"width":width,"height":750})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"),width
        assert p.locator("#lookup-panel").evaluate("el=>el.scrollWidth<=el.clientWidth+1"),width
    p.on("dialog",lambda d:d.accept())
    p.locator("#lk-clear").click()
    expect(p.locator("#lk-results")).to_contain_text("常用记录")
    p.locator("[data-lk-tab=recent]").click()
    p.locator("#lk-clear").click()
    expect(p.locator("#lk-results")).to_contain_text("暂无最近")
