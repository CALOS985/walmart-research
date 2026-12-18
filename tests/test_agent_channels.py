"""Only mock HTTPS endpoints and ephemeral SQL data are used here."""
import json
import socket
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, select

from service import agent_channels as agent, database as db, voc_models


KEY = "unit-test-api-key"
BASE = "https://gateway.example.com/v1"
SAVE = dict(action="save", provider="custom", name="研究", base_url=BASE,
            protocol="chat", model="sample-model", api_key=KEY)
MESSAGES = [{"role": "system", "content": "分析调研"}, {"role": "user", "content": "请回答"}]


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("VOC_MODEL_SECRET", "x" * 48)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: pytest.fail("unexpected DNS"))
    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: pytest.fail("unexpected connection"))


@pytest.fixture
def sql():
    engine = create_engine("sqlite://")
    with engine.begin() as c:
        db.metadata.create_all(c, tables=[db.users, db.voc_models, db.agent_channels])
        for uid in ("u", "v"):
            c.execute(db.users.insert().values(id=uid, username=uid, role="user", password_hash="unused",
                                               enabled=True, created_at="", settings={}))
        yield c
    engine.dispose()


def test_account_ownership_selection_and_revision(sql):
    changed = agent.change(sql, "u", SAVE)
    cid = changed["active_id"]
    item = changed["channels"][0]
    assert item["configured"] and item["id"] == cid
    assert "sealed_key" not in str(changed) and KEY not in str(changed)
    assert KEY not in str(sql.scalar(select(db.agent_channels.c.data)))
    assert agent.credentials(sql, "u")["api_key"] == KEY
    assert not agent.settings(sql, "v")["channels"]
    for op in ("select", "delete", "save"):
        with pytest.raises(ValueError):
            agent.change(sql, "v", dict(SAVE, action=op, id=cid))
    with pytest.raises(ValueError):
        agent.credentials(sql, "v", cid)
    next_id = agent.change(sql, "u", dict(SAVE, name="其他"))["active_id"]
    changed = agent.change(sql, "u", dict(action="save", id=cid, model="another-model"))
    assert changed["active_id"] == next_id
    with pytest.raises(ValueError, match="已更新"):
        agent.change(sql, "u", dict(action="delete", id=cid, revision=item["revision"]))
    agent.change(sql, "u", dict(action="select", id=cid))
    assert agent.credentials(sql, "u")["model"] == "another-model"
    assert not agent.change(sql, "u", dict(action="delete", id=cid))["active_id"]
    with pytest.raises(ValueError):
        agent.credentials(sql, "u")


def test_api_key_destination_binding_and_preview(sql):
    cid = agent.change(sql, "u", SAVE)["active_id"]
    for edit in ({"base_url": BASE + "/other"}, {"base_url": "https://elsewhere.example.com"},
                 {"protocol": "responses"}, {"provider": "openai", "base_url": "https://api.openai.com/v1"}):
        p = dict(action="save", id=cid, **edit)
        with pytest.raises(ValueError, match="API Key"):
            agent.prepare(sql, "u", p)
        with pytest.raises(ValueError, match="API Key"):
            agent.change(sql, "u", p)
        assert agent.prepare(sql, "u", dict(p, api_key="alternate"))["api_key"] == "alternate"
    assert agent.credentials(sql, "u")["api_key"] == KEY
    with pytest.raises(ValueError, match="官方"):
        agent.prepare(sql, "u", dict(SAVE, provider="openai"))
    assert agent.prepare(sql, "u", dict(SAVE, model=""))["model"] == ""
    with pytest.raises(ValueError):
        agent.change(sql, "u", dict(SAVE, model=""))


def test_limit_and_storage(sql, monkeypatch):
    for number in range(agent.LIMIT):
        agent.change(sql, "u", dict(SAVE, name=str(number)))
    with pytest.raises(ValueError, match="20"):
        agent.change(sql, "u", SAVE)
    monkeypatch.setenv("VOC_MODEL_SECRET", "y" * 48)
    with pytest.raises(ValueError, match="无法读取"):
        agent.credentials(sql, "u")
    monkeypatch.delenv("VOC_MODEL_SECRET")
    assert not agent.settings(sql, "u")["storage_ready"]
    with pytest.raises(ValueError, match="加密"):
        agent.change(sql, "v", SAVE)


def test_personal_voc_never_uses_server_defaults(sql, monkeypatch):
    monkeypatch.setattr(voc_models.ai, "public_config", lambda: pytest.fail("server config accessed"))
    with pytest.raises(ValueError):
        agent.credentials(sql, "u", "voc")
    cipher = voc_models.cipher("u", "deepseek")
    sql.execute(db.voc_models.insert().values(owner_id="u", provider="deepseek", model="sample-model",
                sealed_key=cipher.encrypt(KEY.encode()).decode(), revision="v1"))
    state = agent.settings(sql, "u")
    assert not state["active_id"] and state["channels"][0]["readonly"]
    assert not agent.settings(sql, "v")["channels"]
    agent.change(sql, "u", {"action": "select", "id": "voc"})
    assert agent.credentials(sql, "u")["api_key"] == KEY
    with pytest.raises(ValueError):
        agent.prepare(sql, "u", dict(id="voc", base_url=BASE))
    with pytest.raises(ValueError):
        agent.change(sql, "u", dict(action="delete", id="voc"))
    sql.execute(db.voc_models.delete())
    assert not agent.settings(sql, "u")["active_id"]
    with pytest.raises(ValueError):
        agent.credentials(sql, "u")


@pytest.mark.parametrize("url", [
    "http://gateway.example.com", "https://user:pwd@gateway.example.com", BASE + "?api_key=unsafe",
    "https://example.com:8443", "https://localhost", "https://127.0.0.1", "https://[::1]", BASE + "/../v1",
    BASE + "#frag", BASE + "/%2f%2f", "https://example.com\\@internal", "https://host.local", BASE + "/models/models",
])
def test_unsafe_url(url):
    with pytest.raises(ValueError):
        agent.prepare(None, "u", dict(SAVE, base_url=url))


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.1.2.3", "169.254.169.254", "100.100.100.200", "168.63.129.16", "224.0.0.1",
    "::1", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::a00:1", "2002:7f00:1::1",
])
def test_mixed_dns_answers_rejected(ip, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        (socket.AF_INET, 1, 6, "", ("8.8.8.8", 443)),
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, 443)),
    ])
    with pytest.raises(ValueError, match="公网"):
        agent._addresses("gateway.example.com")


def test_dns_pinning(monkeypatch):
    lookup = MagicMock(return_value=[(socket.AF_INET, 1, 6, "", ("8.8.8.8", 443))])
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    sock = MagicMock()
    monkeypatch.setattr(socket, "socket", MagicMock(return_value=sock))
    context = MagicMock()
    conn = agent._PinnedHTTPS("gateway.example.com", 443, context=context, timeout=10)
    conn.connect()
    lookup.assert_called_once()
    sock.connect.assert_called_once_with(("8.8.8.8", 443))
    context.wrap_socket.assert_called_once_with(sock, server_hostname="gateway.example.com")
    conn.close()


def test_dns_error_redaction(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", MagicMock(side_effect=socket.gaierror(KEY)))
    with pytest.raises(ValueError, match="解析") as error:
        agent._addresses("gateway.example.com")
    assert KEY not in str(error.value)


@pytest.mark.parametrize("provider,route,header", [
    ("openai", "/v1/chat/completions", "Authorization"),
    ("claude", "/v1/messages", "x-api-key"),
])
def test_provider_transport(monkeypatch, provider, route, header):
    config = agent.prepare(None, "u", dict(provider=provider, model="test", api_key=KEY))
    transport = MagicMock()
    monkeypatch.setattr(agent, "_PinnedHTTPS", transport)
    response = transport.return_value.getresponse.return_value.__enter__.return_value
    response.status, response.length = 200, None
    response.read.return_value = json.dumps({"content": [{"type": "text", "text": "OK"}],
                                              "choices": [{"message": {"content": "OK"}}]}).encode()
    assert agent.test(config)["ok"]
    request = transport.return_value.request.call_args
    assert request.args == ("POST", route)
    headers = request.kwargs["headers"]
    assert headers[header] == (KEY if provider == "claude" else "Bearer " + KEY)
    assert KEY.encode() not in request.kwargs["body"]
    if provider == "openai":
        assert not json.loads(request.kwargs["body"])["store"]
    else:
        assert headers["anthropic-version"] == "2023-06-01"
    transport.return_value.close.assert_called_once()


def test_redirects_size_bound_and_redaction(monkeypatch):
    transport = MagicMock()
    monkeypatch.setattr(agent, "_PinnedHTTPS", transport)
    response = transport.return_value.getresponse.return_value.__enter__.return_value
    response.length = None
    response.read.return_value = KEY.encode()
    for status in [302, 401, 500, 200]:
        response.status = status
        with pytest.raises(ValueError) as error:
            agent.models(SAVE)
        assert KEY not in str(error.value)
    assert transport.call_count == 4 and response.read.call_count == 1
    response.length = agent.MAX_RESPONSE + 1
    with pytest.raises(ValueError, match="过大"):
        agent.models(SAVE)
    response.length = None
    response.read.return_value = json.dumps({"data": [{"id": KEY}, {"id": "valid"}, {"id": "valid"}]}).encode()
    assert agent.models(SAVE) == {"models": ["valid"]}


@pytest.mark.parametrize("protocol,route,result", [
    ("chat", "/chat/completions", {"choices": [{"message": {"content": "OK"}}]}),
    ("anthropic", "/messages", {"content": [{"type": "thinking", "text": "private"}, {"type": "text", "text": "OK"}]}),
    ("responses", "/responses", {"output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}]}),
])
def test_protocols(monkeypatch, protocol, route, result):
    transport = MagicMock(return_value={**result, "usage": {"prompt_tokens": 2, "completion_tokens": 3, "other": KEY}})
    monkeypatch.setattr(agent, "_request", transport)
    config = dict(SAVE, protocol=protocol)
    reply = agent.complete(config, MESSAGES)
    assert reply == {"text": "OK", "usage": {"input_tokens": 2, "output_tokens": 3, "total_tokens": 5}}
    _, url, payload = transport.call_args.args
    assert url == route and KEY not in str(payload)
    if protocol == "responses":
        assert payload["input"] == MESSAGES[1:] and not payload["store"] and payload["instructions"] == "分析调研"
    elif protocol == "anthropic":
        assert payload["messages"] == MESSAGES[1:] and payload["system"] == "分析调研"
    else:
        assert payload["messages"] == MESSAGES
    assert agent.test(config)["ok"]
    assert "分析调研" not in str(transport.call_args.args[2])
    transport.return_value = {"choices": [{"message": {"content": KEY}}]}
    with pytest.raises(ValueError):
        agent.complete(config, MESSAGES)
