import hashlib
import hmac
import logging
import os
import re
import secrets
import smtplib
import ssl
import time
from dataclasses import dataclass, field
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy import delete, select, update

from . import auth, database as db


DOMAINS = frozenset("gmail.com googlemail.com 163.com 126.com yeah.net qq.com foxmail.com "
                    "outlook.com hotmail.com live.com msn.com yahoo.com icloud.com me.com mac.com "
                    "proton.me protonmail.com".split())
CODE_SECONDS = 600
RESEND_SECONDS = 60
ADDRESS_PATTERN = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.ASCII)


def parse_address(value):
    address = value.strip().lower() if isinstance(value, str) else ""
    if (not address or len(address) > 254 or len(address.partition("@")[0]) > 64
            or not ADDRESS_PATTERN.fullmatch(address)):
        raise ValueError("邮箱格式不正确，请修改后重试。")
    return address


def allowed_address(value):
    address = parse_address(value)
    if address.rsplit("@", 1)[1] not in DOMAINS:
        raise ValueError("邮箱后缀暂不支持，请改用 Gmail、163、QQ、Outlook 等主流邮箱。")
    return address


@dataclass(frozen=True)
class SMTPConfig:
    host: str
    port: int
    security: str
    username: str
    password: str = field(repr=False)
    sender: str

    @classmethod
    def from_env(cls):
        host = os.getenv("AUTH_SMTP_HOST", "").strip()
        username = os.getenv("AUTH_SMTP_USERNAME", "").strip()
        password = os.getenv("AUTH_SMTP_PASSWORD", "")
        security = os.getenv("AUTH_SMTP_SECURITY", "ssl").lower()
        try:
            sender = parse_address(os.getenv("AUTH_SMTP_FROM", "") or username)
            port = int(os.getenv("AUTH_SMTP_PORT", "") or ("465" if security == "ssl" else "587"))
        except ValueError:
            return None
        if not all((host, username, password)) or security not in ("ssl", "starttls") or not 0 < port < 65536:
            return None
        return cls(host, port, security, username, password, sender)

    def send(self, recipient, code):
        self.deliver_message(recipient, "沃尔玛调研 · 邮箱验证码",
                             f"你的邮箱验证码为 {code}，10 分钟内有效。请在沃尔玛调研看板输入此验证码。")

    def deliver_message(self, recipient, subject, text):
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.sender
        message["To"] = recipient
        message.set_content(text)
        context = ssl.create_default_context()
        if self.security == "ssl":
            connection = smtplib.SMTP_SSL(self.host, self.port, timeout=8, context=context)
        else:
            connection = smtplib.SMTP(self.host, self.port, timeout=8)
        with connection as smtp:
            if self.security == "starttls":
                smtp.starttls(context=context)
            smtp.login(self.username, self.password)
            smtp.send_message(message)


def require_smtp(config):
    if config is None:
        raise HTTPException(503, "邮件服务尚未启用，请联系管理员或稍后重试。")


def address_for(c, uid):
    return c.execute(select(db.account_emails.c.address).where(db.account_emails.c.user_id == uid)).scalar()


def check_available(c, address, uid=None):
    if c.execute(select(db.account_emails.c.user_id).where(db.account_emails.c.address == address)).scalar():
        raise HTTPException(409, "此邮箱已关联账号，请更换邮箱或使用已有账号登录。")
    legacy_uid = c.execute(select(db.users.c.id).where(db.users.c.username == address)).scalar()
    if legacy_uid and legacy_uid != uid:
        raise HTTPException(409, "此邮箱已作为旧账号登录名，请登录该账号后绑定邮箱。")


def challenge_key(purpose, subject, address):
    return auth.token_hash(f"{purpose}:{subject}:{address}")


def digest(config, challenge, code):
    return hmac.new(config.password.encode(), f"email-code:{challenge}:{code}".encode(), hashlib.sha256).hexdigest()


def limit_send(c, address, ip):
    auth.throttle(c, "email-send-ip:" + auth.token_hash(ip), 30, 3600)
    address_key = auth.token_hash(address)
    auth.throttle(c, "email-send-address:" + address_key, 5, 3600)
    auth.throttle(c, "email-cooldown:" + address_key, 1, RESEND_SECONDS)


def issue(c, config, challenge, address, ip):
    limit_send(c, address, ip)
    return _store_code(c, config, challenge)


def _store_code(c, config, challenge):
    code = f"{secrets.randbelow(1000000):06d}"
    hashed = digest(config, challenge, code)
    now = time.time()
    codes = db.email_codes
    c.execute(delete(codes).where(codes.c.expires <= now))
    c.execute(delete(codes).where(codes.c.challenge == challenge))
    c.execute(codes.insert().values(challenge=challenge, digest=hashed, expires=now + CODE_SECONDS, attempts=0))
    return code, hashed


def _discard_code(engine, challenge, hashed):
    # A delayed SMTP failure must not remove a more recent code.
    codes = db.email_codes
    with engine.begin() as c:
        c.execute(delete(codes).where(codes.c.challenge == challenge, codes.c.digest == hashed))


def deliver(engine, config, challenge, address, code, hashed):
    try:
        config.send(address, code)
    except (smtplib.SMTPException, OSError):
        _discard_code(engine, challenge, hashed)
        raise HTTPException(502, "验证码邮件发送失败，请稍后重试或联系管理员。") from None


def consume(c, config, challenge, code):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return False
    table = db.email_codes
    where = table.c.challenge == challenge
    stmt = select(table).where(where, table.c.expires > time.time()).with_for_update()
    row = c.execute(stmt).mappings().first()
    if not row:
        return False
    valid = hmac.compare_digest(row["digest"], digest(config, challenge, code))
    if valid or row["attempts"] >= 4:
        c.execute(delete(table).where(where))
    else:
        c.execute(update(table).where(where).values(attempts=row["attempts"] + 1))
    return valid


def bind(c, uid, address):
    c.execute(db.account_emails.insert().values(user_id=uid, address=address, verified_at=auth.now()))


def reset_target(c, address):
    # A legacy email-shaped username is not proof of mailbox ownership.
    users, emails = db.users, db.account_emails
    row = c.execute(select(users.c.id, users.c.password_hash, emails.c.verified_at)
                    .join(emails, users.c.id == emails.c.user_id)
                    .where(emails.c.address == address, emails.c.verified_at != "", users.c.enabled.is_(True))
                    .with_for_update()).first()
    if not row:
        return None, None
    # Even a password change made elsewhere invalidates outstanding reset codes.
    subject = f"{row.id}:{row.verified_at}:{row.password_hash}"
    return row.id, challenge_key("password-reset", subject, address)


def send_reset_code(engine, config, address):
    # Both account lookup and SMTP happen after the same public response for every address.
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN IMMEDIATE")
        _, challenge = reset_target(c, address)
        if not challenge:
            return
        code, hashed = _store_code(c, config, challenge)
    try:
        config.deliver_message(address, "沃尔玛调研 · 重置密码验证码",
                               f"你的密码重置验证码为 {code}，10 分钟内有效，仅可使用一次。\n"
                               "请勿向任何人提供验证码。如果你没有申请重置密码，请忽略此邮件，原密码仍然有效。")
    except (smtplib.SMTPException, OSError, UnicodeError):
        _discard_code(engine, challenge, hashed)
        logging.getLogger(__name__).warning("密码重置验证码发送失败，请检查 SMTP 服务。")


def notify_password_reset(config, address):
    try:
        config.deliver_message(address, "沃尔玛调研 · 密码已重置",
                               "你的账号已通过邮箱验证重置密码，所有设备均已退出登录。\n"
                               "如果这不是你的操作，请立即联系管理员，并检查邮箱安全。")
    except (smtplib.SMTPException, OSError, UnicodeError):
        logging.getLogger(__name__).warning("密码重置成功通知发送失败，请检查 SMTP 服务。")
