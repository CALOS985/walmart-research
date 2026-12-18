import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update

from .database import audit, limits, sessions, users

COOKIE = "research_session"
SESSION_SECONDS = 12 * 3600
LOCAL_SESSION_SECONDS = 30 * 24 * 3600


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def username(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_@.+-]{3,80}", value):
        raise ValueError("账号须为 3–80 位字母、数字或 _ @ . + -。")
    return value.lower()


def new_username(value):
    name = username(value)
    if "@" in name:
        raise ValueError("请使用不含 @ 的用户名，邮箱请填写在邮箱栏。")
    return name


def validate_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError("密码长度须为 12–128 个字符。")


def hash_password(password):
    validate_password(password)
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return f"scrypt${salt}${digest}"


def verify(password, encoded):
    try:
        if not isinstance(password, str) or len(password) > 128:
            return False
        _, salt, digest = encoded.split("$")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(actual, digest)
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def public_user(u):
    return {k: u[k] for k in ("id", "username", "role", "enabled", "created_at", "last_login")}


def record(c, actor, target, action):
    c.execute(audit.insert().values(actor_id=actor, target_id=target, action=action, created_at=now()))


def throttle(c, key, maximum, seconds):
    # The row and increment are in the same SQL transaction, shared by all API processes.
    stmt = select(limits).where(limits.c.key == key).with_for_update()
    row = c.execute(stmt).mappings().first()
    if row is None:
        # Callers create a bucket with a dialect-specific atomic insert.
        dialect = c.dialect.name
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        c.execute(insert(limits).values(key=key, count=0, expires=time.time()+seconds).on_conflict_do_nothing())
        row = c.execute(stmt).mappings().one()
    count = row["count"] if row["expires"] > time.time() else 0
    if count >= maximum:
        raise HTTPException(429, "请求过于频繁，请稍后重试。")
    c.execute(update(limits).where(limits.c.key == key).values(count=count+1,
        expires=row["expires"] if count else time.time()+seconds))


def authenticate(c, request, mutate=False, admin=False):
    token = request.cookies.get(COOKIE, "")
    if len(token) > 100:
        raise HTTPException(401, "请先登录。")
    if mutate and c.dialect.name == "sqlite":
        c.exec_driver_sql("BEGIN IMMEDIATE")
    hashed = token_hash(token)
    row = c.execute(select(sessions).where(sessions.c.token_hash == hashed,
        sessions.c.expires > time.time())).mappings().first()
    if not row:
        raise HTTPException(401, "登录已失效，请重新登录。")
    # Fresh user row on every API operation: disabling an account also revokes existing sessions.
    u = c.execute(select(users).where(users.c.id == row["user_id"]).with_for_update() if mutate
                  else select(users).where(users.c.id == row["user_id"])).mappings().first()
    if not u or not u["enabled"]:
        raise HTTPException(403, "账号尚未开通或已停用，请联系管理员。")
    if mutate and c.dialect.name != "sqlite":
        # The session may have been revoked while this request waited for the user lock.
        current = c.execute(select(sessions.c.token_hash).where(sessions.c.token_hash == hashed,
            sessions.c.expires > time.time())).scalar()
        if not current:
            raise HTTPException(401, "登录已失效，请重新登录。")
    # Let an old browser tab reject responses after the shared login cookie changes accounts.
    request.state.account_id = u["id"]
    if admin and u["role"] != "admin":
        raise HTTPException(403, "需要管理员权限。")
    if mutate and not hmac.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf"]):
        raise HTTPException(403, "页面验证已过期，请刷新后重试。")
    return dict(u), dict(row)


def issue_session(c, u, *, seconds=SESSION_SECONDS):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    c.execute(delete(sessions).where(sessions.c.expires < time.time()))
    c.execute(sessions.insert().values(token_hash=token_hash(token), user_id=u["id"],
        csrf=csrf, expires=time.time()+seconds))
    c.execute(update(users).where(users.c.id == u["id"]).values(last_login=now()))
    return token, csrf
