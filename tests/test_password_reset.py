"""Email recovery uses a verified binding, independently of open registration."""
import re
import smtplib
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from service import auth, database as db, email_auth, research as r
from service.app import create_app
from test_server import ORIGIN, PASSWORD, login, post, use_cookie

RESET = "/api/auth/password/reset"
SEND = RESET + "/code"
ADDRESS = "visitor@qq.com"
NEW_PASSWORD = "new-test-password-2026!"


def add_user(c, name, address=None, enabled=True):
    uid = str(uuid.uuid4())
    c.execute(db.users.insert().values(id=uid, username=name, role="user", enabled=enabled,
        password_hash=auth.hash_password(PASSWORD), created_at=auth.now(), settings=r.DEFAULTS))
    if address:
        email_auth.bind(c, uid, address)
    return uid


@pytest.fixture
def recovery(test_database_url, email_outbox, monkeypatch):
    messages = []
    monkeypatch.setattr(email_auth.SMTPConfig, "deliver_message",
        lambda self, recipient, subject, text: messages.append((recipient, subject, text)))
    app = create_app(test_database_url, ORIGIN, registration=False)
    with TestClient(app, base_url=ORIGIN) as client:
        engine = app.state.engine
        with engine.begin() as c:
            add_user(c, "visitor", ADDRESS)
        yield client, engine, messages


def request_code(client, messages):
    result = post(client, SEND, {"email": " Visitor@QQ.com "})
    assert result.status_code == 200 and result.json() == {"resend_after": 60}
    recipient, subject, text = messages[-1]
    assert recipient == ADDRESS and "密码" in subject
    return re.search(r"(?<![0-9])[0-9]{6}(?![0-9])", text).group()


def reset(client, code, password=NEW_PASSWORD, email=ADDRESS):
    return post(client, RESET, dict(email=email, code=code, password=password))


def test_reset_revokes_only_owner_sessions_and_requires_new_login(recovery):
    client, engine, messages = recovery
    assert client.get("/api/auth/config").json()["registration_enabled"] is False
    with engine.begin() as c:
        add_user(c, "other", "other@163.com")
    login(client, "other")
    other = client.cookies.get(auth.COOKIE)
    login(client, "visitor")
    ordinary = client.cookies.get(auth.COOKIE)
    client.cookies.clear()
    response = post(client, "/api/auth/login", dict(username=ADDRESS, password=PASSWORD, remember_device=True))
    assert response.status_code == 200
    remembered = client.cookies.get(auth.COOKIE)
    client.cookies.clear()

    code = request_code(client, messages)
    assert reset(client, code, "too-short").status_code == 400
    assert reset(client, code, email="other@163.com").status_code == 400
    assert reset(client, code, email="VISITOR@QQ.COM").json() == {"ok": True}
    assert client.get("/api/auth/me").status_code == 401
    assert reset(client, code, PASSWORD).status_code == 400
    assert len(messages) == 2 and messages[-1][0] == ADDRESS
    assert all(secret not in "".join(messages[-1]) for secret in (PASSWORD, NEW_PASSWORD, code))
    with engine.connect() as c:
        uid = c.execute(select(db.users.c.id).where(db.users.c.username == "visitor")).scalar_one()
        audit = select(db.audit.c.actor_id, db.audit.c.target_id).where(db.audit.c.action == "password_reset_email")
        assert c.execute(audit).all() == [(uid, uid)]
    for token in (ordinary, remembered):
        use_cookie(client, token)
        assert client.get("/api/auth/me").status_code == 401
    use_cookie(client, other)
    assert client.get("/api/auth/me").json()["user"]["username"] == "other"
    assert post(client, "/api/auth/login", dict(username="visitor", password=PASSWORD)).status_code == 401
    login(client, ADDRESS, NEW_PASSWORD)


def test_unknown_disabled_and_legacy_addresses_receive_identical_responses(recovery):
    client, engine, messages = recovery
    with engine.begin() as c:
        add_user(c, "legacy@163.com")
        add_user(c, "pending", "pending@gmail.com", enabled=False)
        uid = add_user(c, "unverified", "unverified@outlook.com")
        c.execute(update(db.account_emails).where(db.account_emails.c.user_id == uid).values(verified_at=""))
    errors = []
    for address in ("unknown@qq.com", "legacy@163.com", "pending@gmail.com", "unverified@outlook.com", ADDRESS):
        result = post(client, SEND, {"email": address})
        assert result.status_code == 200 and result.json() == {"resend_after": 60}
        assert post(client, SEND, {"email": address}).status_code == 429
        wrong = "000001" if messages and "000000" in messages[0][2] else "000000"
        result = reset(client, wrong, email=address)
        assert result.status_code == 400
        errors.append(result.json())
    assert all(error == errors[0] for error in errors)
    assert [recipient for recipient, _, _ in messages] == [ADDRESS]


def test_five_failures_invalidate_code_without_locking_login(recovery):
    client, engine, messages = recovery
    before = time.time()
    code = request_code(client, messages)
    with engine.connect() as c:
        expires = c.execute(select(db.email_codes.c.expires)).scalar_one()
    assert before + 600 <= expires <= time.time() + 600
    wrong = "000001" if code == "000000" else "000000"
    for _ in range(5):
        assert reset(client, wrong).status_code == 400
    assert reset(client, code).status_code == 400
    login(client, ADDRESS)


def test_binding_code_cannot_be_used_for_recovery(recovery):
    client, engine, _ = recovery
    with engine.begin() as c:
        uid = c.execute(select(db.users.c.id)).scalar_one()
        challenge = email_auth.challenge_key("bind", uid, ADDRESS)
        code, _ = email_auth.issue(c, email_auth.SMTPConfig.from_env(), challenge, ADDRESS, "testclient")
    assert reset(client, code).status_code == 400
    login(client, ADDRESS)


@pytest.mark.parametrize("change", ["expired", "password", "disabled", "rebound"])
def test_reset_rechecks_expiry_and_account_state(recovery, change):
    client, engine, messages = recovery
    code = request_code(client, messages)
    with engine.begin() as c:
        if change == "expired":
            c.execute(update(db.email_codes).values(expires=time.time() - 1))
        elif change == "password":
            c.execute(update(db.users).values(password_hash=auth.hash_password("changed-by-admin")))
        elif change == "disabled":
            c.execute(update(db.users).values(enabled=False))
        else:
            c.execute(update(db.account_emails).values(address="changed@163.com"))
            add_user(c, "replacement", ADDRESS)
    assert reset(client, code).status_code == 400
    assert len(messages) == 1


def test_new_code_invalidates_previous_one(recovery, monkeypatch):
    client, engine, messages = recovery
    numbers = iter([123, 456])
    monkeypatch.setattr(email_auth.secrets, "randbelow", lambda upper: next(numbers))
    first = request_code(client, messages)
    with engine.begin() as c:
        c.execute(update(db.limits).values(expires=time.time() - 1))
    second = request_code(client, messages)
    assert first == "000123" and second == "000456"
    assert reset(client, first).status_code == 400
    assert reset(client, second).status_code == 200


def test_concurrent_redemption_succeeds_only_once(recovery):
    client, _, messages = recovery
    code = request_code(client, messages)
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: reset(client, code).status_code, range(2)))
    assert sorted(results) == [200, 400]
    assert len(messages) == 2


@pytest.mark.parametrize("notification", [False, True])
def test_delivery_failure_leaves_no_active_code_or_partial_reset(recovery, monkeypatch, notification):
    client, engine, messages = recovery
    if notification:
        code = request_code(client, messages)

    def fail(*args):
        raise smtplib.SMTPException("test delivery failed")

    monkeypatch.setattr(email_auth.SMTPConfig, "deliver_message", fail)
    if notification:
        assert reset(client, code).status_code == 200
    else:
        response = post(client, SEND, {"email": ADDRESS})
        assert response.status_code == 200 and response.json() == {"resend_after": 60}
    with engine.connect() as c:
        assert c.execute(select(db.email_codes)).first() is None
    login(client, ADDRESS, NEW_PASSWORD if notification else PASSWORD)


def test_reset_requires_smtp_and_same_origin(test_database_url, monkeypatch):
    monkeypatch.delenv("AUTH_SMTP_HOST", raising=False)
    app = create_app(test_database_url, ORIGIN)
    with TestClient(app, base_url=ORIGIN) as client:
        body = dict(email=ADDRESS, code="123456", password=NEW_PASSWORD)
        for path in (SEND, RESET):
            assert client.post(path, json=body).status_code == 403
            assert post(client, path, body).status_code == 503
