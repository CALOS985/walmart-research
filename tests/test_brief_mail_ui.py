"""Opt in, edit and cancel, using an isolated account and a simulated mailer."""
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect
from service import auth, database as db, brief_mail, email_auth, research
from test_wfs_ui import running_server


def test_mail_weekday_and_opt_out(test_database_url, acknowledge_release, email_outbox, monkeypatch):
    monkeypatch.setattr(brief_mail, "dispatch", lambda *args: None)
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        uid, password = str(uuid4()), str(uuid4())
        with app.state.engine.begin() as c:
            c.execute(db.users.insert().values(id=uid, username="user", role="visitor", enabled=True,
                      created_at=auth.now(), password_hash=auth.hash_password(password), settings=research.DEFAULTS))
            email_auth.bind(c, uid, "example@qq.com")
        browser = pw.chromium.launch()
        p = browser.new_page(viewport={"width":390,"height":780})
        p.set_default_timeout(7000)
        p.goto(origin+"/briefing")
        p.locator("#username").fill("user")
        p.locator("#password").fill(password)
        p.get_by_role("button", name="登录",exact=True).click()
        acknowledge_release(p)
        expect(p).to_have_url(origin+"/briefing")
        p.locator("#bf-mail").click()
        expect(p.locator("#brief-sub")).to_contain_text("e***@qq.com")
        expect(p.locator("#bm-week")).to_be_hidden()
        p.locator("#bm-cycle").select_option("weekly")
        p.locator("#bm-day").select_option("4")
        p.locator("#bm-time").fill("09:15")
        assert p.locator("#brief-sub").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        p.locator("#bm-save").click()
        expect(p.locator("#modal")).to_be_hidden()
        p.reload()
        p.locator("#bf-mail").click()
        expect(p.locator("#bm-day")).to_have_value("4")
        expect(p.locator("#bm-cycle")).to_have_value("weekly")
        expect(p.locator("#bm-time")).to_have_value("09:15")
        p.locator("#bm-off").click()
        expect(p.locator("#modal")).to_be_hidden()
        assert not p.request.get(origin+"/api/brief-mail").json()["enabled"]
        assert not email_outbox
        browser.close()
