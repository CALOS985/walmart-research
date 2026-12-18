"""Opt-in digest delivery from the web service that owns the existing SMTP config."""
import logging
import re
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, select, update

from . import auth, database as db, email_auth

BJ = timezone(timedelta(hours=8))
T = db.workspace_entries
SCOPE = and_(T.c.section == "brief_mail", T.c.scope == "briefing", T.c.id == "schedule")
OFF = "off"
LOG = logging.getLogger(__name__)


def clock():
    return datetime.now(BJ)


def next_slot(settings, now):
    hour, minute = map(int, settings["time"].split(":"))
    dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if settings["frequency"] == "weekly":
        dt += timedelta(days=(settings["weekday"] - dt.isoweekday()) % 7)
    if dt <= now or settings.get("attempt_day") == dt.date().isoformat():
        dt += timedelta(days=7 if settings["frequency"] == "weekly" else 1)
    return dt.strftime("%Y-%m-%d %H:%M")


def route(c, uid, mutate, p, smtp):
    where = and_(SCOPE, T.c.owner_id == uid)
    address = email_auth.address_for(c, uid)
    masked = address[0] + "***@" + address.split("@")[-1] if address else ""
    row = c.execute(select(T.c.name, T.c.data).where(where).with_for_update() if mutate else
                    select(T.c.name, T.c.data).where(where)).first()
    data = dict(row.data) if row else {"frequency": "daily", "weekday": 1, "time": "08:00"}
    due = row.name if row else OFF
    if mutate:
        if type(p.get("enabled")) is not bool or set(p) - {"enabled", "frequency", "time", "weekday"}:
            raise ValueError("请确认订阅设置，收件地址仅限本人已验证的邮箱。")
        if p["enabled"]:
            email_auth.require_smtp(smtp)
            if not address:
                raise ValueError("请先绑定并验证邮箱。")
            when, day = p.get("time"), p.get("weekday", 1)
            if (p.get("frequency") not in ("daily", "weekly") or type(day) is not int
                    or not 1 <= day <= 7 or not isinstance(when, str)
                    or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", when)):
                raise ValueError("请检查简报周期、星期和发送时间。")
            data.update(frequency=p["frequency"], time=when, weekday=day, recipient=auth.token_hash(address))
            due = next_slot(data, clock())
        else:
            data.pop("recipient", None)
            due = OFF
        values = dict(data=data, name=due, updated_at=auth.now())
        if row:
            c.execute(update(T).where(where).values(**values))
        elif due != OFF:
            c.execute(T.insert().values(owner_id=uid, section="brief_mail", scope="briefing", id="schedule", **values))
    return {"enabled": due != OFF, "available": bool(smtp), "email": masked, "next_at": due if due != OFF else "",
            **{k: data.get(k) for k in ("frequency", "weekday", "time", "last_at", "status")}}


def compose(report, public_url):
    period = "周报" if report["days"] == 7 else "日报"
    metrics = report["metrics"]
    subject = f"沃尔玛调研 · 经营{period} · {report['end_date']}"
    lines = [f"{report['start_date']} 至 {report['end_date']}（北京时间）",
             f"关键词 {metrics['keywords']} 个 · 快照 {metrics['samples']} 份 · 评论报告 {metrics['reports']} 份",
             f"风险 {metrics['risk']} 条 · 机会 {metrics['opportunity']} 条", ""]
    for e in report["events"][:10]:
        lines.append(f"【{e['title']}】Item {e['item_id']}  {e['detail']}"[:260])
    if not report["events"]:
        lines.append("所选时间内没有触发预警。没有可比记录时不推测变化。")
    lines += ["", "登录后按上述日期查看简报、核对来源或取消邮件订阅。", public_url + "/briefing"]
    return subject, "\n".join(lines)


def dispatch(engine, smtp, public_url, stop=None):
    if not smtp:
        return
    now = clock()
    today = now.date().isoformat()
    with engine.connect() as c:
        pending = c.execute(select(T.c.owner_id).where(
            SCOPE, T.c.name != OFF, T.c.name <= now.strftime("%Y-%m-%d %H:%M")
        ).order_by(T.c.name, T.c.owner_id).limit(12)).scalars().all()
    for uid in pending:
        if stop and stop.is_set():
            break
        try:
            _deliver(engine, uid, now, today, smtp, public_url)
        except Exception as exc:
            LOG.warning("Briefing delivery skipped (%s)", type(exc).__name__)


def _deliver(engine, uid, now, today, smtp, public_url):
    where = and_(SCOPE, T.c.owner_id == uid)
    with engine.begin() as c:
        row = c.execute(select(T.c.name, T.c.data).where(where).with_for_update()).first()
        if not row or row.name == OFF or row.name > now.strftime("%Y-%m-%d %H:%M"):
            return
        prefs = dict(row.data)
        recipient = email_auth.address_for(c, uid)
        eligible = bool(recipient and prefs.get("recipient") == auth.token_hash(recipient))
        user = db.users.c
        enabled = c.scalar(select(user.enabled).where(user.id == uid))
        # Schedule first. A second web process or restart must not resend a claimed digest.
        send = eligible and enabled and row.name[:10] == today and prefs.get("attempt_day") != today
        if send:
            prefs.update(attempt_day=today, last_at=now.strftime("%Y-%m-%d %H:%M"), status="sending")
        due = next_slot(prefs, now) if eligible else OFF
        claimed = c.execute(update(T).where(where, T.c.name == row.name).values(
            name=due, data=prefs, updated_at=auth.now())).rowcount
        if not send or not claimed:
            return
    state = "failed"
    try:
        from . import briefing
        days = 7 if prefs["frequency"] == "weekly" else 1
        with engine.connect() as c:
            report = briefing.summary(c, uid, days, (now.date() - timedelta(days=1)).isoformat())
        with engine.connect() as c:
            if (c.scalar(select(T.c.name).where(where)) != due or email_auth.address_for(c, uid) != recipient
                    or not c.scalar(select(user.enabled).where(user.id == uid))):
                state = "skipped"
                return
        if not report["events"] and not (report["metrics"]["samples"] or report["metrics"]["reports"]):
            state = "empty"
            return
        # Never keep a DB connection or an account lock while waiting for SMTP.
        smtp.deliver_message(recipient, *compose(report, public_url))
        state = "sent"
    finally:
        with engine.begin() as c:
            current = c.scalar(select(T.c.data).where(where).with_for_update())
            if current and current.get("last_at") == prefs["last_at"]:
                c.execute(update(T).where(where).values(data={**current, "status": state}, updated_at=auth.now()))


def start(engine, smtp, public_url):
    stop = threading.Event()

    def poll():
        while not stop.wait(30):
            try:
                dispatch(engine, smtp, public_url, stop)
            except Exception as exc:
                LOG.warning("Briefing schedule unavailable (%s)", type(exc).__name__)

    if smtp:
        threading.Thread(target=poll, name="brief-mail", daemon=True).start()
    return stop
