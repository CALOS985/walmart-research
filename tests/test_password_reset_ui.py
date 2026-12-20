"""Exercise recovery in Chromium using local assets and a simulated mail server."""
import os
import re
from pathlib import Path
from queue import Queue
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright

from service import auth, database as db, email_auth, research
from test_wfs_ui import running_server


STATIC = Path(__file__).resolve().parents[1] / "static"
LOGIN = "https://dashboard.test/login?next=%2Fsorftime%2F"
EMAIL = "demo@example.com"
PASSWORD = "new-password-for-test"


@pytest.fixture
def login_page():
    settings = {"registration_enabled": False, "email_verification_enabled": True}
    posts = []
    errors = []

    def respond(route):
        request = route.request
        path = urlsplit(request.url).path
        if path == "/login":
            return route.fulfill(path=STATIC / "login.html")
        if path == "/register/pending":
            return route.fulfill(path=STATIC / "registration-pending.html")
        if path.startswith("/assets/"):
            return route.fulfill(path=STATIC / Path(path).name)
        if path == "/api/auth/config":
            return route.fulfill(json=settings)
        if path == "/sorftime/":
            return route.fulfill(body="Sorftime")
        if request.method == "POST":
            payload = request.post_data_json
            posts.append((path, payload))
            if path.endswith("/code"):
                return route.fulfill(json={"resend_after": 60})
            if path == "/api/auth/password/reset" and payload["code"] != "123456":
                return route.fulfill(status=400, json={"detail": "验证码不正确或已失效。"})
            return route.fulfill(json={"ok": True})
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route("**/*", respond)
        yield page, settings, posts
        browser.close()
    assert not errors


def preview(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if directory := os.getenv("UI_SCREENSHOT_DIR"):
        page.screenshot(path=Path(directory) / f"password-reset-{name}.png", full_page=True)


def test_password_recovery_then_manual_login(login_page):
    page, _, posts = login_page
    page.goto(LOGIN)
    expect(page.locator("#switch-mode")).to_be_hidden()
    page.locator("#username").fill(EMAIL)
    page.locator("#password").fill("old-password-here")
    page.locator("#remember-device").check()
    page.locator("#forgot-password").click()
    expect(page.locator("#reset-email")).to_have_value(EMAIL)
    expect(page.locator("#password")).to_have_value("")
    expect(page.locator("#auth-title")).to_have_text("重置密码")
    expect(page.locator(".auth-foot")).to_contain_text("尚未绑定邮箱")
    preview(page, "desktop")
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#reset-email").fill("not-an-email")
    page.locator("#reset-send").click()
    message = page.locator("#auth-message")
    expect(message).to_contain_text("邮箱格式不正确")
    assert not posts
    page.locator("#reset-email").fill(EMAIL)
    page.locator("#reset-send").click()
    expect(message).to_have_text("如果该邮箱已绑定且账号已启用，验证码将发送至该邮箱，10 分钟内有效。")
    expect(page.locator("#reset-send")).to_be_disabled()
    expect(page.locator("#reset-send")).to_contain_text("秒后重发")
    expect(page.locator("#reset-code")).to_be_focused()
    preview(page, "mobile")
    page.locator("#reset-code").fill("abc")
    page.locator("#password").fill(PASSWORD)
    page.locator("#confirm-password").fill("different-password")
    page.locator("#auth-submit").click()
    expect(message).to_contain_text("6 位验证码")
    page.locator("#reset-code").fill("999999")
    page.locator("#auth-submit").click()
    expect(message).to_contain_text("两次密码不同")
    assert posts == [("/api/auth/password/reset/code", {"email": EMAIL})]
    page.locator("#confirm-password").fill(PASSWORD)
    for name in ("password", "confirm-password"):
        page.locator(f"#{name}-toggle").click()
        expect(page.locator(f"#{name}")).to_have_attribute("type", "text")
    page.locator("#auth-submit").click()
    expect(message).to_contain_text("验证码不正确或已失效")
    page.locator("#reset-code").fill("123456")
    page.locator("#auth-submit").click()
    expect(message).to_contain_text("密码已重置，请使用新密码登录")
    expect(page).to_have_url(LOGIN)
    assert len(posts) == 3
    assert posts[-1] == ("/api/auth/password/reset", {"email": EMAIL, "code": "123456", "password": PASSWORD})
    expect(page.locator("#username")).to_have_value(EMAIL)
    expect(page.locator("#remember-device")).not_to_be_checked()
    expect(page.locator("#switch-mode")).to_be_hidden()
    for name in ("password", "confirm-password", "reset-code", "reset-email"):
        expect(page.locator(f"#{name}")).to_have_value("")
    expect(page.locator("#password")).to_have_attribute("type", "password")
    page.set_viewport_size({"width": 1440, "height": 900})
    preview(page, "success")
    page.locator("#password").fill(PASSWORD)
    page.locator("#auth-submit").click()
    expect(page).to_have_url("https://dashboard.test/sorftime/")
    assert posts[-1] == ("/api/auth/login", {"username": EMAIL, "password": PASSWORD, "remember_device": False})


def test_unavailable_smtp_and_registration_switch(login_page):
    page, settings, posts = login_page
    settings.update(email_verification_enabled=False, registration_enabled=True)
    page.goto(LOGIN)
    page.locator("#username").fill("user")
    page.locator("#forgot-password").click()
    expect(page.locator("#auth-message")).to_contain_text("请联系管理员")
    expect(page.locator("#reset-send")).to_be_disabled()
    expect(page.locator("#auth-submit")).to_be_disabled()
    expect(page.locator("#reset-email")).to_have_value("")
    page.locator("#switch-mode").click()
    expect(page.locator("#username")).to_have_value("user")
    expect(page.locator("#auth-submit")).to_be_enabled()
    page.locator("#switch-mode").click()
    expect(page.locator("#register-email")).to_be_visible()
    expect(page.locator("#forgot-password")).to_be_hidden()
    expect(page.locator("#reset-email")).to_be_hidden()
    expect(page.locator("#register-send")).to_be_disabled()
    page.locator("#switch-mode").click()
    expect(page.locator("#forgot-password")).to_be_visible()
    assert not posts


def test_reset_against_local_server(test_database_url, email_outbox, monkeypatch):
    messages = Queue()
    monkeypatch.setenv("REGISTRATION_ENABLED", "false")
    monkeypatch.setattr(email_auth.SMTPConfig, "deliver_message",
                        lambda self, recipient, subject, text: messages.put((recipient, text)))
    with running_server(test_database_url) as (app, origin), sync_playwright() as pw:
        uid = str(uuid4())
        with app.state.engine.begin() as c:
            c.execute(db.users.insert().values(id=uid, username="tester", role="user", enabled=True,
                      password_hash=auth.hash_password(str(uuid4())), created_at=auth.now(), settings=research.DEFAULTS))
            email_auth.bind(c, uid, "tester@qq.com")
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(origin + "/login?next=%2Foverview")
        page.locator("#forgot-password").click()
        page.locator("#reset-email").fill("tester@qq.com")
        page.locator("#reset-send").click()
        expect(page.locator("#auth-message")).to_contain_text("如果该邮箱已绑定")
        recipient, text = messages.get(timeout=5)
        assert recipient == "tester@qq.com"
        page.locator("#reset-code").fill(re.search(r"[0-9]{6}", text).group())
        page.locator("#password").fill(PASSWORD)
        page.locator("#confirm-password").fill(PASSWORD)
        page.locator("#auth-submit").click()
        expect(page.locator("#auth-message")).to_contain_text("密码已重置")
        assert page.request.get(origin + "/api/auth/me").status == 401
        page.locator("#password").fill(PASSWORD)
        page.locator("#auth-submit").click()
        expect(page).to_have_url(origin + "/overview")
        assert page.request.get(origin + "/api/auth/me").json()["user"]["id"] == uid
        browser.close()

def test_english_registration_link_requires_approval(login_page):
    page, settings, posts = login_page
    settings["registration_enabled"] = True
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(LOGIN + "&lang=en#register")
    expect(page.locator("#auth-title")).to_have_text("Request an account")
    expect(page.locator("#auth-hint")).to_contain_text("approve")
    preview(page, "english-register")
    page.locator("#username").fill("sofa_research")
    page.locator("#register-email").fill(EMAIL)
    page.get_by_role("button", name="Send code").click()
    expect(page.locator("#auth-message")).to_contain_text("10 minutes")
    page.locator("#register-code").fill("123456")
    page.locator("#password").fill(PASSWORD)
    page.locator("#confirm-password").fill(PASSWORD)
    page.locator("#auth-submit").click()
    expect(page.locator(".registration-status")).to_contain_text("awaiting administrator approval")
    assert [url for url, _ in posts] == ["/api/auth/register/code", "/api/auth/register"]
    page.locator("#auth-language").click()
    expect(page.locator(".registration-status")).to_have_text("请等待管理员开通账号")


def test_registration_link_respects_closed_registration(login_page):
    page, settings, posts = login_page
    page.goto(LOGIN + "#register")
    expect(page.locator("#auth-submit")).to_be_enabled()
    expect(page.locator("#auth-title")).to_have_text("登录调研工作台")
    expect(page.locator("#register-email-fields")).to_be_hidden()
    expect(page.locator("#switch-mode")).to_be_hidden()
    assert not posts
