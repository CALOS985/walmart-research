"""User-owned VOC model settings. Credentials never enter dashboard data or exports."""
import base64
import hashlib
import hmac
import os
import re
import uuid
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select, update

from . import database as db
from .voc_engine import ai

TABLE = db.voc_models
PROVIDERS = {
    "deepseek": ("DeepSeek", "https://api.deepseek.com", (
        ("deepseek-flash", "DeepSeek Flash"), ("deepseek-v4-pro", "DeepSeek V4 Pro"),
    )),
    "minimax": ("MiniMax（中国站）", "https://api.minimax.cn/v1", (
        ("MiniMax-M4", "MiniMax M4"),
    )),
    "openai": ("OpenAI", "https://api.openai.com/v1", (
        ("gpt-5.4-mini", "GPT-5.4 mini"),
    )),
    "claude": ("Claude / Anthropic", "https://api.anthropic.com/v1", (
        ("claude-haiku-5-5", "Claude Haiku 5.5"), ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
    )),
    "tencent": ("腾讯云 Token Plan", "https://tokenhub.tencentmaas.com/plan/v3", (
        ("hy4-flash", "混元 Hy4 Flash"), ("hy4", "混元 Hy4"),
    )),
    "workbuddy": ("WorkBuddy（Chat Completions 网关）", "", ()),
}
LINKS = (
    ("WorkBuddy", "https://www.workbuddy.cn/profile/keys"),
    ("DeepSeek", "https://platform.deepseek.com/api_keys"),
    ("MiniMax", "https://platform.minimaxi.com/user-center/basic-information/interface-key"),
    ("OpenAI", "https://platform.openai.com/api-keys"),
    ("Claude", "https://platform.claude.com/settings/keys"),
    ("API 大模型 Key 导航", "https://sginb.com/"),
)


def endpoint(provider):
    fixed = PROVIDERS[provider][1]
    if fixed:
        return fixed
    base = os.getenv("VOC_AI_WORKBUDDY_BASE_URL", "").strip().rstrip("/").removesuffix("/chat/completions")
    try:
        url = urlsplit(base)
        if url.scheme == "https" and url.hostname and not (url.username or url.password or url.query or url.fragment):
            return base
    except ValueError:
        pass
    return ""


def secret():
    return os.getenv("VOC_MODEL_SECRET", "").strip()


def cipher(uid, provider):
    value = secret()
    if len(value) < 32:
        raise ValueError("模型密钥加密存储尚未启用，请联系管理员。")
    context = f"voc-model/v1/{uid}/{provider}".encode()
    return Fernet(base64.urlsafe_b64encode(hmac.new(value.encode(), context, hashlib.sha256).digest()))


def profile(c, uid):
    row = c.execute(select(TABLE).where(TABLE.c.owner_id == uid)).mappings().first()
    return dict(row) if row else None


def public(c, uid):
    row = profile(c, uid)
    if row:
        provider = row["provider"]
        return dict(configured=bool(endpoint(provider)) and len(secret()) >= 32, provider=provider,
                    label=PROVIDERS[provider][0], model=row["model"], source="personal", revision=row["revision"])
    return {**ai.public_config(), "source": "server", "label": "服务器默认接口"}


def settings(c, uid):
    return {"active": public(c, uid), "links": LINKS, "providers": [
        dict(id=provider, label=label, example=models[0][0] if models else "",
             models=[dict(id=model_id, label=name) for model_id, name in models],
             available=bool(endpoint(provider)), endpoint=endpoint(provider))
        for provider, (label, _, models) in PROVIDERS.items()
    ]}


def configure(c, uid, payload):
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).first()
    if payload.get("action") == "remove":
        c.execute(delete(TABLE).where(TABLE.c.owner_id == uid))
        return settings(c, uid)
    provider, model, key = (payload.get(name, "") for name in ("provider", "model", "api_key"))
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ValueError("请选择支持的模型厂商。")
    if not endpoint(provider):
        raise ValueError("WorkBuddy 网关尚未启用，请联系管理员或使用腾讯云 Token Plan。")
    model = model.strip() if isinstance(model, str) else ""
    if "://" in model or model.startswith("//"):
        raise ValueError("模型 ID 填入了接口网址。请选择推荐模型，或填写服务商提供的模型 ID。")
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,160}", model):
        raise ValueError("请输入服务商提供的模型 ID。")
    if not isinstance(key, str) or (key and not re.fullmatch(r"[!-~]{8,512}", key.strip())):
        raise ValueError("API Key 格式无效，请从厂商控制台重新复制。")
    row = profile(c, uid)
    encryption = cipher(uid, provider)
    if key:
        sealed = encryption.encrypt(key.strip().encode()).decode("ascii")
    elif row and row["provider"] == provider:
        sealed = row["sealed_key"]
    else:
        raise ValueError("首次配置或更换厂商时，请填写该厂商的 API Key。")
    values = dict(provider=provider, model=model, sealed_key=sealed, revision=str(uuid.uuid4()))
    if row:
        c.execute(update(TABLE).where(TABLE.c.owner_id == uid).values(**values))
    else:
        c.execute(TABLE.insert().values(owner_id=uid, **values))
    return settings(c, uid)


def credentials(c, uid, revision):
    row = profile(c, uid)
    if row is None:
        if revision:
            raise ValueError("个人模型配置已移除，请重新确认。")
        return None
    if row["revision"] != revision:
        raise ValueError("个人模型配置已更新，请重新打开分析确认。")
    provider = row["provider"]
    base = endpoint(provider)
    if not base:
        raise ValueError("当前模型网关不可用，请更新个人模型配置。")
    try:
        key = cipher(uid, provider).decrypt(row["sealed_key"].encode()).decode()
    except InvalidToken as exc:
        raise ValueError("已保存的 API Key 无法读取，请重新填写。") from exc
    return {"base": base, "model": row["model"], "key": key, "provider": provider, "revision": row["revision"]}
