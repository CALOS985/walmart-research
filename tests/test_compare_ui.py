"""Compare a disposable account's saved listings in the real dashboard."""
from datetime import datetime, timezone, timedelta
from xml.etree import ElementTree
from zipfile import ZipFile

from playwright.sync_api import expect

from test_dashboard_menus_ui import dashboard
from test_server import page as sample


def seed(page):
    origin = page.url.split('/overview')[0]
    headers = {"Origin": origin, "X-CSRF-Token": page.request.get(origin+"/api/auth/me").json()["csrf"]}
    now = datetime.now(timezone.utc)
    for i in range(3):
        ids = ("102", "101", "103", "104", "105", "106") if i == 0 else ("101", "102", "103", "104", "105", "106")
        data = sample(ids=ids, maximum=1)
        for idx, row in enumerate(data["rows"]):
            row.update(name="Product "+row["item_id"]+" <b>test</b>", price=42.50 + i + idx, review_count=45+i*idx)
        stamp=(now-timedelta(days=2-i)).isoformat()
        result = page.request.post(origin+"/api/pages/import",headers=headers,data={"pages":[data],"collected_at":stamp})
        assert result.ok, result.text()


def test_compare_group_editor_history_and_export(dashboard):
    p = dashboard
    seed(p)
    p.locator('[data-view="compare"]').click()
    p.set_default_timeout(8000)
    expect(p.locator('#cmp-apply')).to_be_disabled()
    for i in range(101,106):
        p.locator(f'.cmp-options input[value="{i}"]').check()
    expect(p.locator('.cmp-options input[value="106"]')).to_be_disabled()
    p.locator('#cmp-search').fill("106")
    expect(p.locator('.cmp-options input')).to_have_count(1)
    p.locator('[data-remove="103"]').click()
    p.locator('.cmp-options input[value="106"]').check()
    p.locator('#cmp-apply').click()
    expect(p.locator('.cmp-grid thead th')).to_have_count(6)
    expect(p.locator('.cmp-grid .cmp-name').first).to_have_text("Product 101 <b>test</b>")
    expect(p.locator('.cmp-best').first).to_be_visible()
    p.locator('#cmp-mine').select_option("102")
    expect(p.locator('th.cmp-own')).to_contain_text("102")
    p.locator('[data-cmp=save]').click()
    expect(p.locator("#cmp-name")).to_have_attribute("placeholder","如 沙发核心竞品")
    p.locator('#cmp-name').fill("沙发研究")
    p.locator('#cmp-form [type=submit]').click()
    expect(p.locator('#cmp-saved option:checked')).to_have_text("沙发研究")
    p.reload()
    p.locator('#cmp-saved').select_option(label="沙发研究")
    expect(p.locator('th.cmp-own')).to_contain_text("102")
    p.locator('[data-metric=price]').click()
    slider = p.locator('#cmp-trend svg')
    slider.press('Home')
    expect(p.locator('.cmp-read')).to_contain_text("$42.50")
    slider.press('End')
    expect(p.locator('.cmp-read')).to_contain_text("$44.50")
    p.locator('[data-series="0"]').click()
    expect(p.locator('.cmp-read')).not_to_contain_text("101")
    with p.expect_download() as xlsx:
        p.locator('[data-cmp=export]').click()
    with ZipFile(xlsx.value.path()) as book:
        assert "xl/worksheets/sheet3.xml" in book.namelist()
        comparison = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
        assert float(comparison.find(".//{*}c[@r='B3']/{*}v").text) == 44.5
        history = ElementTree.fromstring(book.read("xl/worksheets/sheet2.xml"))
        assert len(history.findall(".//{*}row")) == 16
    p.locator('[data-cmp=ask]').click()
    expect(p.locator('#ai-market-check')).to_contain_text("自家 102")
    p.locator('#ai-market-use').click()
    expect(p.locator('.ai-chip')).to_have_count(1)
    assert "竞品对比" in p.locator('#agent-input').input_value()
    p.locator('#ai-close').click()
    p.locator('[data-cmp=edit]').click()
    p.locator('[data-remove="106"]').click()
    p.locator('#cmp-apply').click()
    expect(p.locator('.cmp-grid thead th')).to_have_count(5)
    p.locator('[data-cmp=save]').click()
    p.locator('#cmp-form [type=submit]').click()
    expect(p.locator('#cmp-form')).to_be_hidden()
    p.locator('[data-cmp=delete]').click()
    p.locator('#cmp-form [type=submit]').click()
    expect(p.locator('#cmp-saved option')).to_have_count(1)


def test_compare_empty_and_seed_mobile(dashboard):
    p=dashboard
    p.set_viewport_size({"width":360,"height":800})
    p.locator('[data-view="compare"]').click()
    expect(p.locator('.cmp-blank')).to_contain_text("暂无可对比")
    p.locator('[data-cmp=overview]').click()
    expect(p.locator('#keyword-query')).to_be_visible()
    seed(p)
    p.evaluate("""compareDesk.seed({ids:['101','102'], mine:'101',period:'7d'})""")
    p.locator('[data-view="compare"]').click()
    expect(p.locator('.cmp-grid th.cmp-own')).to_contain_text("101")
    expect(p.locator('#cmp-period')).to_have_value("7d")
    for width in (320,390,768,1024,1440):
        p.set_viewport_size({"width":width,"height":840})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"),width
    p.set_viewport_size({"width":320,"height":840})
    p.locator('[data-cmp=edit]').click()
    expect(p.locator('#cmp-search')).to_be_visible()
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
