"""Account-scoped assistant channels. Only test, models, complete and stream contact providers."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as LookupTimeout
from contextlib import contextmanager
from threading import BoundedSemaphore, Timer
from urllib.parse import urlsplit

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from . import database as db, voc_models


LIMIT = 20
MAX_RESPONSE = 2 * 1024 * 1024
MAX_TEXT = 48000
STREAM_HINT = "如渠道不支持流式输出，请关闭流式按钮后再试。"
ROUTES = {"chat": "/chat/completions", "responses": "/responses", "anthropic": "/messages"}
PROVIDERS = {
    key: dict(id=key, label=label, base_url=base, models=[model for model, _ in models],
              protocol="anthropic" if key == "claude" else "chat", custom=False)
    for key, (label, base, models) in voc_models.PROVIDERS.items() if base
}
for _id, _label, _base, _models in (
    ("qwen", "阿里百炼", "https://dashscope.aliyuncs.com/compatible-mode/v1", ["qwen-plus", "qwen-flash"]),
    ("glm", "智谱 GLM", "https://open.bigmodel.cn/api/paas/v4", ["glm-4.5-flash"]),
    ("siliconflow", "硅基流动", "https://api.siliconflow.cn/v1", ["Qwen/Qwen3-8B"]),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", ["openrouter/auto"]),
    ("custom", "自定义渠道", "", []),
):
    PROVIDERS[_id] = dict(id=_id, label=_label, base_url=_base, models=_models,
                          protocol="chat", custom=_id == "custom")


def _string(value):
    if not isinstance(value, str):
        raise ValueError("渠道参数格式有误，请检查后重试。")
    return value.strip()


def _base(value):
    """Accept a base URL or a pasted completion URL, never arbitrary request targets."""
    error = "请填写公网 HTTPS 域名地址，仅支持 443 端口，不含账号、参数或片段。"
    if len(value) > 512 or not re.fullmatch(r"https://[A-Za-z0-9:._~/-]+", value, re.I):
        raise ValueError(error)
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    if (len(host) > 253 or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".internal", ".localhost", ".home", ".lan"))
            or parsed.netloc.lower() not in (host, host + ":443")
            or "//" in parsed.path or any(part in (".", "..") for part in parsed.path.split("/"))):
        raise ValueError(error)
    path = parsed.path.rstrip("/")
    for suffix in (*ROUTES.values(), "/models"):
        if path.endswith(suffix):
            path = path[:-len(suffix)]
            if path.endswith((*ROUTES.values(), "/models")):
                raise ValueError("接口路径重复，请仅填写渠道根地址。")
            break
    return "https://" + host + path


def _model(value):
    return (isinstance(value, str) and "//" not in value
            and bool(re.fullmatch(r"[a-zA-Z0-9_@][a-zA-Z0-9_@.:+/-]{0,159}", value)))


def _read(c, uid):
    table = db.agent_channels
    return c.scalar(select(table.c.data).where(table.c.owner_id == uid))


def _find(data, channel_id):
    for row in data.get("channels", []):
        if row["id"] == channel_id:
            return row
    raise ValueError("未找到此渠道，请刷新渠道列表。")


def _personal(c, uid):
    profile = voc_models.profile(c, uid)
    if not profile:
        return None
    provider = profile["provider"]
    label, base, _ = voc_models.PROVIDERS[provider]
    # Never publish a server-configured gateway URL or fall back to its service credentials.
    return dict(id="voc", name="个人 VOC · " + label, provider=provider, base_url=base,
                protocol="anthropic" if provider == "claude" else "chat", model=profile["model"],
                readonly=True, revision=profile["revision"],
                configured=bool(voc_models.endpoint(provider)) and len(voc_models.secret()) >= 32)


def settings(c, uid):
    data = _read(c, uid) or {}
    ready = len(voc_models.secret()) >= 32
    rows = [
        dict(id=row["id"], name=row["name"], provider=row["provider"], model=row["model"],
             protocol=row["protocol"], base_url=row["base_url"], revision=row["revision"],
             readonly=False, configured=ready and bool(row["sealed_key"]))
        for row in data.get("channels", [])
    ]
    personal = _personal(c, uid)
    if personal:
        rows.append(personal)
    active = data.get("active_id", "")
    return dict(channels=rows, active_id=active if any(r["id"] == active for r in rows) else "",
                providers=list(PROVIDERS.values()), limit=LIMIT, storage_ready=ready)


def _revision(p, row):
    if p.get("revision") and p["revision"] != row["revision"]:
        raise ValueError("这个渠道已更新，请刷新后重试。")


def _draft(uid, p, old):
    def field(name, fallback=""):
        return _string(p.get(name, old.get(name, fallback)))

    provider = field("provider")
    preset = PROVIDERS.get(provider)
    if not preset:
        raise ValueError("请选择模型服务商。")
    protocol = field("protocol", preset["protocol"])
    allowed = ("chat", "responses") if provider == "openai" else (preset["protocol"],)
    if preset["custom"]:
        allowed = ROUTES
    if protocol not in allowed:
        raise ValueError("请选择服务商支持的协议。")
    base = _base(field("base_url", preset["base_url"]))
    if not preset["custom"] and base != preset["base_url"]:
        raise ValueError("官方渠道的地址不可修改，请选择自定义渠道。")
    model = field("model")
    if model and not _model(model):
        raise ValueError("请输入有效的模型 ID，不能填写接口网址。")
    name = field("name", preset["label"])
    if len(name) > 50 or (name and not name.isprintable()):
        raise ValueError("渠道名称不能超过 50 个字符，且不能包含控制字符。")
    key = _string(p.get("api_key", ""))
    if key:
        if not re.fullmatch(r"[!-~]{8,512}", key):
            raise ValueError("API Key 格式无效，请从服务商重新复制。")
    else:
        if not old or (provider, base, protocol) != (old["provider"], old["base_url"], old["protocol"]):
            raise ValueError("新增渠道或更换服务商、地址、协议时，请重新填写 API Key。")
        try:
            key = voc_models.cipher(uid, "agent-" + old["id"]).decrypt(old["sealed_key"].encode()).decode()
        except InvalidToken:
            raise ValueError("已保存的 API Key 无法读取，请重新填写。") from None
    if key in name or key in base or key in model:
        raise ValueError("请勿在渠道名称、接口地址或模型中填写 API Key。")
    return dict(id=old.get("id", ""), name=name, model=model, provider=provider, base_url=base,
                protocol=protocol, revision=old.get("revision", ""), api_key=key)


def prepare(c, uid, p):
    """Build transient credentials from explicit input. Never save or send here."""
    if not isinstance(p, dict):
        raise ValueError("请检查渠道参数。")
    cid = _string(p.get("id", ""))
    if cid == "voc":
        row = _personal(c, uid)
        if not row or not row["configured"]:
            raise ValueError("请先在商品评论 VOC 配置个人模型。")
        _revision(p, row)
        if p.get("api_key") or any(k in p and p[k] != row[k] for k in ("provider", "model", "protocol", "base_url")):
            raise ValueError("个人 VOC 渠道为只读，请在商品评论 VOC 中修改。")
        personal = voc_models.credentials(c, uid, row["revision"])
        return {**row, "base_url": _base(personal["base"]), "api_key": personal["key"]}
    old = _find(_read(c, uid) or {}, cid) if cid else {}
    if old:
        _revision(p, old)
    return _draft(uid, p, old)


def credentials(c, uid, channel_id=""):
    cid = _string(channel_id) or (_read(c, uid) or {}).get("active_id")
    if not cid:
        raise ValueError("请先添加或选择一个 AI 模型渠道。")
    return prepare(c, uid, {"id": cid})


def change(c, uid, p):
    if not isinstance(p, dict):
        raise ValueError("请检查渠道参数。")
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).one()
    table = db.agent_channels
    current = _read(c, uid)
    data = current or {}
    rows = list(data.get("channels", []))
    active = data.get("active_id", "")
    action = p.get("action")
    cid = _string(p.get("id", ""))
    if action == "select" and cid:
        _revision(p, credentials(c, uid, cid))
        active = cid
    elif cid == "voc":
        raise ValueError("个人 VOC 渠道只能在商品评论 VOC 中修改。")
    elif action == "delete":
        _revision(p, _find(data, cid))
        rows = [r for r in rows if r["id"] != cid]
        if active == cid:
            active = ""
    elif action == "save":
        if not cid and len(rows) >= LIMIT:
            raise ValueError("个人渠道已达 20 个，请先移除不再使用的渠道。")
        row = prepare(c, uid, p)
        if not row["name"] or not row["model"]:
            raise ValueError("请填写渠道名称并选择模型。")
        activate = p.get("activate", not cid)
        if not isinstance(activate, bool):
            raise ValueError("请选择是否启用渠道。")
        row["id"] = cid or str(uuid.uuid4())
        row["revision"] = str(uuid.uuid4())
        cipher = voc_models.cipher(uid, "agent-" + row["id"])
        row["sealed_key"] = cipher.encrypt(row.pop("api_key").encode()).decode("ascii")
        if cid:
            rows = [row if r["id"] == cid else r for r in rows]
        else:
            rows.append(row)
        if activate:
            active = row["id"]
    else:
        raise ValueError("请选择有效的渠道操作。")
    updated = dict(channels=rows, active_id=active)
    if current is None:
        c.execute(table.insert().values(owner_id=uid, data=updated))
    else:
        c.execute(table.update().where(table.c.owner_id == uid).values(data=updated))
    return settings(c, uid)


# Restrict IPv6 to ordinary global unicast. Exclude tunnel/special allocations
# which may be classified as global by older Python runtimes.
_BLOCKED = tuple(map(ipaddress.ip_network, (
    "168.63.129.16/32", "192.0.0.0/24", "192.88.99.0/24",
    "2001::/23", "2002::/16", "3fff::/20",
)))
_IPV6_UNICAST = ipaddress.ip_network("2000::/3")
_DNS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="agent-dns")
_DNS_SLOTS = BoundedSemaphore(8)


def _addresses(host):
    # getaddrinfo has no timeout parameter. Keep timed-out lookups in a small
    # pool until the OS resolver finishes, without accumulating a pending queue.
    if not _DNS_SLOTS.acquire(blocking=False):
        raise ValueError("渠道域名解析繁忙，请稍后重试。")
    try:
        lookup = _DNS.submit(socket.getaddrinfo, host, 443, type=socket.SOCK_STREAM)
    except RuntimeError:
        _DNS_SLOTS.release()
        raise ValueError("渠道域名解析暂不可用，请稍后重试。") from None
    lookup.add_done_callback(lambda _: _DNS_SLOTS.release())
    try:
        addresses = lookup.result(timeout=6)
    except (LookupTimeout, OSError):
        raise ValueError("渠道域名解析失败或超时，请检查接口地址。") from None
    targets = []
    for family, _, _, _, addr in addresses:
        ip = ipaddress.ip_address(addr[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or (ip.version == 6 and ip not in _IPV6_UNICAST)
                or any(ip in blocked for blocked in _BLOCKED)):
            raise ValueError("AI 渠道只能连接公网 HTTPS 服务。")
        if family in (socket.AF_INET, socket.AF_INET6):
            targets.append((family, str(ip)))
    if not targets:
        raise ValueError("无法解析渠道域名，请检查接口地址。")
    return sorted(targets, key=lambda pair: pair[0] != socket.AF_INET)


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Connect to the validated IP directly, retaining the domain for Host, SNI and TLS."""

    def connect(self):
        family, address = _addresses(self.host)[0]
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(min(self.timeout, 10))
            sock.connect((address, 443))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            self.sock.settimeout(self.timeout)
        except Exception:
            sock.close()
            raise


def _expire(sock):
    # An inactivity timeout alone cannot stop a response arriving one byte at a time.
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


@contextmanager
def _response(config, path, body, timeout, stopped=None):
    """One pinned connection per call. No redirects, retries or protocol fallbacks."""
    parsed = urlsplit(_base(config["base_url"]))
    key = config["api_key"]
    streaming = stopped is not None
    accept = "text/event-stream, application/json" if streaming else "application/json"
    headers = {"Accept": accept, "Content-Type": "application/json"}
    if config["protocol"] == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = "Bearer " + key
    try:
        payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    except UnicodeError:
        raise ValueError("对话包含无效字符，请修改后重试。") from None
    if payload and len(payload) > 1024 * 1024:
        raise ValueError("对话过长，请减少引用数据或新建对话。")
    conn = _PinnedHTTPS(parsed.hostname, 443, timeout=timeout, context=ssl.create_default_context())
    timer = None
    try:
        conn.connect()
        if streaming and stopped():
            # A stop can arrive during DNS resolution or the TLS handshake.
            # Do not send the prompt or initiate a billable request in that case.
            yield None
            return
        timer = Timer(timeout, _expire, args=(conn.sock,))
        timer.daemon = True
        timer.start()
        conn.request("POST" if payload else "GET", parsed.path + path, body=payload, headers=headers)
        with conn.getresponse() as response:
            code = response.status
            if 300 <= code < 400:
                raise ValueError("渠道返回重定向，请填写服务商的最终 HTTPS 地址。")
            if not 200 <= code < 300:
                hint = {
                    400: "请检查模型与协议是否匹配。",
                    401: "请检查 API Key。", 403: "请检查渠道权限。",
                    402: "请检查渠道额度。", 404: "请检查渠道地址或模型 ID。",
                    429: "请检查服务商额度或稍后再试。",
                }.get(code, "请检查渠道配置或稍后重试。")
                if streaming and code in (400, 404, 405, 406, 415, 422, 501):
                    hint += STREAM_HINT
                raise ValueError(f"模型服务返回 HTTP {code}，{hint}")
            if response.length is not None and response.length > MAX_RESPONSE:
                raise ValueError("渠道响应过大，请减少输出内容。")
            yield response
    except TimeoutError:
        raise ValueError("模型服务连接超时，请稍后重试。") from None
    except ssl.SSLError:
        raise ValueError("渠道 HTTPS 验证失败，请检查域名与证书。") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("模型服务连接失败，请检查地址或稍后重试。") from None
    finally:
        if timer:
            timer.cancel()
        conn.close()


def _parse_json(raw):
    try:
        result = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("渠道没有返回有效 JSON，请检查接口地址和协议。") from None
    if not isinstance(result, dict) or result.get("error"):
        raise ValueError("模型服务返回异常，请检查渠道配置。")
    return result


def _request(config, path, body=None, timeout=75):
    with _response(config, path, body, timeout) as response:
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("渠道响应过大，请减少输出内容。")
    return _parse_json(raw)


def models(config):
    result = _request(config, "/models", timeout=20)
    entries = result.get("data", result.get("models"))
    found = {}
    if isinstance(entries, list):
        for entry in entries:
            name = entry.get("id") if isinstance(entry, dict) else entry
            if _model(name) and config["api_key"] not in name:
                found[name] = None
                if len(found) == 1000:
                    break
    if not found:
        raise ValueError("未获取到模型列表，请选择推荐模型或手动填写模型 ID。")
    return {"models": list(found)}


def _usage(result):
    raw = result.get("usage")
    raw = raw if isinstance(raw, dict) else {}

    def count(value):
        return value if type(value) is int and 0 <= value <= 10**9 else 0

    inp = count(raw.get("input_tokens", raw.get("prompt_tokens")))
    out = count(raw.get("output_tokens", raw.get("completion_tokens")))
    return dict(input_tokens=inp, output_tokens=out, total_tokens=count(raw.get("total_tokens")) or inp + out)


def _text(parts):
    if isinstance(parts, str):
        return parts
    if not isinstance(parts, list):
        return ""
    return "\n".join(p["text"] for p in parts if isinstance(p, dict)
                     and p.get("type") in ("text", "output_text") and isinstance(p.get("text"), str))


def _body(config, messages, budget):
    model, protocol = config["model"], config["protocol"]
    if not _model(model):
        raise ValueError("请先选择模型。")
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    history = [m for m in messages if m["role"] != "system"]
    if protocol == "anthropic":
        body = dict(model=model, messages=history, max_tokens=budget)
        if system:
            body["system"] = system
    elif protocol == "responses":
        body = dict(model=model, input=history, store=False, max_output_tokens=budget)
        if system:
            body["instructions"] = system
    else:
        body = dict(model=model, messages=messages)
        if config["provider"] == "openai":
            body.update(max_completion_tokens=budget, store=False)
        else:
            body["max_tokens"] = budget
    return body


def _reply(config, result):
    protocol = config["protocol"]
    if protocol == "anthropic":
        text = _text(result.get("content"))
    elif protocol == "responses":
        output = result.get("output")
        text = _text(result.get("output_text"))
        if not text and isinstance(output, list):
            text = "\n".join(_text(item.get("content")) for item in output if isinstance(item, dict)
                             and item.get("type") == "message" and item.get("role", "assistant") == "assistant")
    else:
        try:
            text = _text(result["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            text = ""
    text = text.strip()
    if not text or config["api_key"] in text or re.search(r"[\ud800-\udfff\x00]", text):
        raise ValueError("模型未返回可用文本，请检查协议或更换文字对话模型。")
    if len(text) > MAX_TEXT:
        raise ValueError("模型输出过长，请要求模型精简回答。")
    return dict(text=text, usage=_usage(result))


def _complete(config, messages, budget, timeout):
    body = _body(config, messages, budget)
    return _reply(config, _request(config, ROUTES[config["protocol"]], body, timeout=timeout))


def complete(config, messages):
    return _complete(config, messages, 4096, 75)


def _events(response, stopped):
    """Read SSE one line at a time, including comments and multiline data in the byte cap."""
    total, event, data = 0, b"", []
    while True:
        raw = response.readline(MAX_RESPONSE - total + 1)
        total += len(raw)
        if total > MAX_RESPONSE:
            raise ValueError("渠道响应过大，请减少输出内容。")
        line = raw.rstrip(b"\r\n").removeprefix(b"\xef\xbb\xbf")
        if not line:
            if data:
                yield event, b"\n".join(data)
            if not raw:
                return
            event, data = b"", []
            continue
        if line.lstrip().startswith(b"{") and not event and not data:
            # Some gateways ignore stream=true and return one ordinary JSON body.
            rest = response.read(MAX_RESPONSE - total + 1)
            if total + len(rest) > MAX_RESPONSE:
                raise ValueError("渠道响应过大，请减少输出内容。")
            yield None, raw + rest
            return
        field, _, value = line.partition(b":")
        if field == b"event":
            event = value.strip()
        elif field == b"data":
            data.append(value.removeprefix(b" "))
        elif field == b"" and stopped():
            # Keep-alive comments can be the only traffic while a provider thinks.
            return
        elif field not in (b"", b"id", b"retry"):
            raise ValueError("渠道没有返回有效的流式数据。" + STREAM_HINT)


def _stream_part(protocol, event, obj, usage):
    """Return visible text and a terminal flag. Never forward tool calls or reasoning."""
    error = "模型未正常完成回答。" + STREAM_HINT
    kind = obj.get("type")
    if event and event != b"message":
        named = event.decode("ascii", errors="replace")
        if kind and kind != named:
            raise ValueError(error)
        kind = named
    if kind in ("error", "response.error", "response.failed", "response.incomplete", "response.cancelled"):
        raise ValueError(error)
    if isinstance(obj.get("usage"), dict):
        usage.update(obj["usage"])
    if protocol == "chat":
        choices = obj.get("choices")
        if not choices:
            return "", False
        if not isinstance(choices, list) or not isinstance(choices[0], dict):
            raise ValueError(error)
        choice = choices[0]
        if choice.get("finish_reason") not in (None, "stop"):
            raise ValueError(error)
        delta = choice.get("delta") or {}
        if not isinstance(delta, dict):
            raise ValueError(error)
        return _text(delta.get("content")), False
    if protocol == "responses":
        if kind == "response.completed":
            response = obj.get("response", {})
            if (not isinstance(response, dict) or response.get("error")
                    or response.get("status", "completed") != "completed"):
                raise ValueError(error)
            if isinstance(response.get("usage"), dict):
                usage.update(response["usage"])
            return "", True
        if kind == "response.output_text.delta" and isinstance(obj.get("delta"), str):
            return obj["delta"], False
    else:
        if kind == "message_stop":
            return "", True
        if kind == "message_start":
            message = obj.get("message")
            if isinstance(message, dict) and isinstance(message.get("usage"), dict):
                usage.update(message["usage"])
        if kind == "content_block_start":
            return _text([obj.get("content_block")]), False
        delta = obj.get("delta")
        if isinstance(delta, dict):
            if kind == "message_delta" and delta.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
                raise ValueError(error)
            if kind == "content_block_delta" and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                return delta["text"], False
    return "", False


def _safe_delta(text, key):
    # Hold only a possible key prefix at the end, so normal answers start immediately
    # and even an echoed key split across many events never reaches the browser.
    if key in text or re.search(r"[\ud800-\udfff\x00]", text):
        raise ValueError("模型返回的文本无法安全显示。")
    pos = text.find(key[0], max(0, len(text) - len(key) + 1))
    while pos >= 0:
        if key.startswith(text[pos:]):
            return text[:pos], text[pos:]
        pos = text.find(key[0], pos + 1)
    return text, ""


def _stream_json(config, obj):
    """A gateway may ignore stream=true. Reject explicitly unfinished JSON too."""
    protocol = config["protocol"]
    unfinished = False
    if protocol == "chat":
        choices = obj.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            unfinished = choices[0].get("finish_reason") not in (None, "stop")
    elif protocol == "responses":
        unfinished = obj.get("status", "completed") != "completed"
    elif protocol == "anthropic":
        unfinished = obj.get("stop_reason") not in (None, "end_turn", "stop_sequence")
    if unfinished:
        raise ValueError("模型未正常完成回答。" + STREAM_HINT)
    try:
        return _reply(config, obj)
    except ValueError as exc:
        raise ValueError(str(exc) + STREAM_HINT) from None


def stream(config, messages, stopped=lambda: False):
    """Stream only public text. Usage signals successful completion, never cancellation or EOF."""
    if stopped():
        return
    protocol = config["protocol"]
    body = _body(config, messages, 4096)
    body["stream"] = True
    if protocol == "chat" and config["provider"] in ("openai", "deepseek"):
        body["stream_options"] = {"include_usage": True}
    usage, held, length, visible = {}, "", 0, False
    with _response(config, ROUTES[protocol], body, 75, stopped=stopped) as response:
        if response is None:
            return
        events = _events(response, stopped)
        while True:
            if stopped():
                return
            frame = next(events, None)
            if stopped():
                return
            if frame is None:
                raise ValueError("流式输出意外中断，未收到完成事件。" + STREAM_HINT)
            event, raw = frame
            if raw.strip() == b"[DONE]" and protocol == "chat" and event in (b"", b"message"):
                break
            try:
                obj = _parse_json(raw)
            except ValueError:
                raise ValueError("渠道返回的流式数据异常。" + STREAM_HINT) from None
            if event is None:
                if length:
                    raise ValueError("流式响应格式发生变化。" + STREAM_HINT)
                result = _stream_json(config, obj)
                delta, done, usage = result["text"], True, result["usage"]
            else:
                delta, done = _stream_part(protocol, event, obj, usage)
            if delta:
                length += len(delta)
                if length > MAX_TEXT:
                    raise ValueError("模型输出过长，请要求模型精简回答。")
                visible = visible or bool(delta.strip())
                safe, held = _safe_delta(held + delta, config["api_key"])
                if safe:
                    yield {"delta": safe}
            if done:
                break
    if stopped():
        return
    if not visible:
        raise ValueError("模型未返回可用的文本。" + STREAM_HINT)
    if held:
        yield {"delta": held}
    if not stopped():
        yield {"usage": _usage({"usage": usage})}


def test(config):
    result = _complete(config, [{"role": "user", "content": "只回复 OK"}], 256, 30)
    return {"ok": True, "message": "连接成功", "usage": result["usage"]}
