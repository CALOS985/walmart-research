"""Subscription rules and a simulated scheduler. No external email is sent."""
from datetime import datetime, timedelta
from sqlalchemy import select, update
import pytest

from service import auth, briefing, brief_mail as m, database as db, email_auth
from test_server import env, create_user, login, post
from test_watch import capture, freeze_reporting_day, page

URL = "/api/brief-mail"
PREFS = dict(enabled=True, frequency="weekly", weekday=2, time="08:00")


@pytest.fixture
def mailbox(monkeypatch, email_outbox, env):
    client, engine = env
    smtp = email_auth.SMTPConfig.from_env()
    sent = []
    times = [datetime(2024,6,25,7,30,tzinfo=m.BJ)]
    monkeypatch.setattr(m, "clock", lambda: times[0])
    monkeypatch.setattr(email_auth.SMTPConfig,"deliver_message",lambda self,*args:sent.append(args))
    assert client.get(URL).status_code == 401
    csrf = login(client)
    assert post(client, URL, PREFS).status_code == 403
    assert not client.get(URL).json()["enabled"]
    assert post(client, URL, PREFS, csrf).status_code == 400
    with engine.begin() as c:
        uid = c.scalar(select(db.users.c.id))
        email_auth.bind(c, uid, "recipient@qq.com")
    def run(**kwargs):
        times[0] += timedelta(**kwargs)
        m.dispatch(engine,smtp,"https://example.test")
    return client,engine,csrf,sent,run


def test_verify_address_schedule_and_send_once(mailbox):
    client,engine,csrf,sent,run=mailbox
    for invalid in [dict(email="different@qq.com"),dict(time="24:00"),dict(weekday=True),dict(enabled=1),
                    dict(weekday=8),dict(frequency="test"),dict(frequency="daily",time="12:2")]:
        assert post(client,URL,{**PREFS,**invalid},csrf).status_code == 400
    out = post(client,URL,PREFS,csrf).json()
    assert out["next_at"]=="2024-06-25 08:00" and out["email"]=="r***@qq.com"
    assert "recipient@qq.com" not in str(out)
    create_user(client,csrf,"other")
    login(client,"other")
    assert not client.get(URL).json()["enabled"] and not client.get(URL).json()["email"]
    csrf = login(client)
    data = page(maximum=1)
    data["rows"][0].update(review_count=19)
    capture(client,csrf,-3,data)
    run(minutes=29)
    assert not sent
    run(minutes=1)
    run(minutes=2)
    assert len(sent)==1
    address, title, text=sent[0]
    assert address=="recipient@qq.com" and "周报" in title
    assert "2024-06-18 至 2024-06-24" in text and "低评高排" in text
    assert "https://example.test/briefing" in text
    assert client.get(URL).json()["next_at"]=="2024-07-02 08:00"
    post(client,URL,{"enabled":False},csrf)
    out=post(client,URL,dict(PREFS,frequency="daily",time="09:30"),csrf).json()
    assert out["next_at"]=="2024-06-26 09:30"
    run(hours=3)
    assert len(sent)==1
    post(client,URL,{"enabled":False},csrf)
    run(days=1)
    assert len(sent)==1 and not client.get(URL).json()["enabled"]


def test_skip_empty_stale_disabled_and_changed_address(mailbox):
    client,engine,csrf,sent,run=mailbox
    post(client,URL,dict(PREFS,frequency="daily"),csrf)
    run(minutes=40)
    assert client.get(URL).json()["status"]=="empty" and not sent
    run(days=4)
    assert client.get(URL).json()["next_at"]=="2024-06-30 08:00"
    with engine.begin() as c:
        c.execute(update(db.users).values(enabled=False))
    run(days=1)
    with engine.begin() as c:
        t = db.workspace_entries
        assert c.scalar(select(t.c.data).where(m.SCOPE))["attempt_day"]=="2024-06-25"
        c.execute(update(db.users).values(enabled=True))
        c.execute(update(db.account_emails).values(address="new@qq.com"))
    run(days=1)
    assert not sent and not client.get(URL).json()["enabled"]


def test_error_no_duplicate_or_sensitive_details(mailbox,monkeypatch):
    client,engine,csrf,sent,run=mailbox
    post(client,URL,PREFS,csrf)
    capture(client,csrf,-5,page(maximum=1))
    def fail(*args):
        sent.append(True)
        run()
        raise OSError("sensitive provider error")
    monkeypatch.setattr(email_auth.SMTPConfig,"deliver_message",fail)
    run(hours=1)
    run(hours=1)
    data=client.get(URL).json()
    assert len(sent)==1 and data["status"]=="failed" and "sensitive" not in str(data)
    with engine.begin() as c:
        uid = c.scalar(select(db.users.c.id))
        db.clear_research_data(c,uid)
    assert not client.get(URL).json()["enabled"]


def test_no_smtp(env,monkeypatch):
    client,_=env
    csrf=login(client)
    assert not client.get(URL).json()["available"]
    assert post(client,URL,PREFS,csrf).status_code==503
    assert not post(client,URL,{"enabled":False},csrf).json()["enabled"]
