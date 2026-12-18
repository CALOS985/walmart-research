"""Exercise the provider parser over byte streams, without opening sockets."""
import io
import json
from unittest.mock import MagicMock

import pytest

from service import agent_channels as agent


KEY = "sk-unit-test-only-key"
CONFIG = dict(provider="openai", protocol="chat", base_url="https://service.example.com/v1",
              model="chat-model", api_key=KEY)
MESSAGES = [{"role": "system", "content": "研究助理"}, {"role": "user", "content": "分析趋势"}]
USAGE = {"usage": {"input_tokens": 2, "output_tokens": 3, "total_tokens": 5}}
DONE = b"data: [DONE]\r\n\r\n"


class Response(io.BytesIO):
    status = 200
    length = None

    def __init__(self, raw):
        super().__init__(raw)
        self.content = raw


@pytest.fixture
def wire(monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr(agent, "_PinnedHTTPS", MagicMock(return_value=conn))
    monkeypatch.setattr(agent.ssl, "create_default_context", MagicMock())
    monkeypatch.setattr(agent, "Timer", MagicMock())

    def prepare(raw, status=200):
        response = Response(raw)
        response.status = status
        conn.getresponse.return_value = response
        return conn, response

    return prepare


def packet(payload, event=None):
    prefix = "event: " + event + "\n" if event else ""
    return (prefix + "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode()


def chat(text, **kw):
    return packet(dict(choices=[{"index": 0, "delta": {"content": text}}], **kw))


def test_chat_first_chunk_precedes_end_and_total_follows_completion(wire):
    initial = (b"\xef\xbb\xbf: keep-alive\r\n\r\nid:10\r\nretry:3000\r\n"
               b'data: {"choices":\r\ndata:[{"delta":{"content":"hello"}}]}\r\n\r\n')
    rest = (packet({"choices": [{"delta": {"reasoning_content": KEY}}]}) + chat("，世界")
            + packet({"choices": [{"delta": {}, "finish_reason": "stop"}]})
            + packet({"choices": [], "usage": {"prompt_tokens": 2, "completion_tokens": 3}}) + DONE)
    conn, response = wire(initial + rest)
    stream = agent.stream(CONFIG, MESSAGES)
    assert next(stream) == {"delta": "hello"}
    assert response.tell() == len(initial)
    assert next(stream) == {"delta": "，世界"}
    assert next(stream) == USAGE
    assert response.closed and not list(stream)
    assert conn.request.call_count == 1
    request = conn.request.call_args
    assert request.args == ("POST", "/v1/chat/completions")
    assert "text/event-stream" in request.kwargs["headers"]["Accept"]
    body = json.loads(request.kwargs["body"])
    assert body["messages"] == MESSAGES and body["stream"] and not body["store"]
    assert body["stream_options"]["include_usage"] and KEY not in str(body)
    conn.close.assert_called_once()
    agent.Timer.return_value.cancel.assert_called_once()


def test_responses_events_ignore_reasoning_and_duplicate_text(wire):
    raw = packet({"type": "response.created", "response": {}})
    raw += packet({"type": "response.reasoning_text.delta", "delta": KEY})
    raw += packet({"type": "response.output_text.delta", "delta": "第一段"})
    raw += packet({"delta": " 第二段"}, "response.output_text.delta")
    raw += packet({"type": "response.output_text.done", "text": "第一段 第二段"})
    raw += packet({"type": "response.completed", "response": {"status": "completed", **USAGE}}, "response.completed")
    conn, _ = wire(raw)
    assert list(agent.stream(dict(CONFIG, protocol="responses"), MESSAGES)) == [
        {"delta": "第一段"}, {"delta": " 第二段"}, USAGE]
    body = json.loads(conn.request.call_args.kwargs["body"])
    assert body["instructions"] == "研究助理" and body["input"] == MESSAGES[1:]
    assert body["stream"] and not body["store"] and "stream_options" not in body
    assert conn.request.call_args.args[1] == "/v1/responses"


def test_anthropic_event_names_separate_usage_and_private_blocks(wire):
    raw = packet({"message": {"usage": {"input_tokens": 2, "output_tokens": 0}}}, "message_start")
    raw += packet({"type": "ping"}, "ping")
    raw += packet({"content_block": {"type": "text", "text": "趋势"}}, "content_block_start")
    raw += packet({"delta": {"type": "thinking_delta", "thinking": KEY}}, "content_block_delta")
    raw += packet({"delta": {"type": "text_delta", "text": "下降"}}, "content_block_delta")
    raw += packet({"delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 3}}, "message_delta")
    raw += packet({"type": "message_stop"}, "message_stop")
    conn, _ = wire(raw)
    cfg = dict(CONFIG, protocol="anthropic", provider="claude")
    assert list(agent.stream(cfg, MESSAGES)) == [{"delta": "趋势"}, {"delta": "下降"}, USAGE]
    request = conn.request.call_args
    assert request.args[1] == "/v1/messages" and request.kwargs["headers"]["x-api-key"] == KEY
    body = json.loads(request.kwargs["body"])
    assert body["system"] == "研究助理" and body["messages"] == MESSAGES[1:] and body["stream"]


@pytest.mark.parametrize("protocol,body", [
    ("chat", {"choices": [{"message": {"content": "你好"}}]}),
    ("responses", {"output_text": "你好"}),
    ("anthropic", {"content": [{"type": "text", "text": "你好"}]}),
])
def test_json_gateway_reuses_original_response_without_retry(wire, protocol, body):
    conn, _ = wire(json.dumps({**body, **USAGE}, indent=2).encode())
    assert list(agent.stream(dict(CONFIG, protocol=protocol), MESSAGES)) == [{"delta": "你好"}, USAGE]
    assert conn.request.call_count == 1


@pytest.mark.parametrize("protocol,raw", [
    ("chat", chat("未完成")),
    ("chat", chat("未完成") + packet({"choices": [{"finish_reason": "length"}]}) + DONE),
    ("chat", chat("未完成") + packet({"error": {"message": KEY}}) + DONE),
    ("chat", chat("未完成") + packet({"message": KEY}, "error") + DONE),
    ("chat", b"data: {bad json}\n\n" + DONE),
    ("chat", b"data: \xff\n\n" + DONE),
    ("chat", DONE),
    ("chat", b"<html>bad gateway</html>"),
    ("chat", chat("\x00") + DONE),
    ("chat", b'{"choices":[{"message":{"content":"ok"},"finish_reason":"length"}]}'),
    ("responses", b'{"status":"incomplete","output_text":"partial"}'),
    ("anthropic", b'{"content":[{"type":"text","text":"partial"}],"stop_reason":"max_tokens"}'),
    ("responses", packet({"type": "response.output_text.delta", "delta": "未完成"}) + DONE),
    ("responses", packet({"type": "response.failed", "response": {"error": KEY}})),
    ("responses", packet({"type": "response.completed", "response": {"status": "incomplete"}})),
    ("anthropic", packet({"delta": {"type": "text_delta", "text": "未完成"}}, "content_block_delta")),
    ("anthropic", packet({"type": "error", "error": {"message": KEY}})),
])
def test_broken_stream_never_emits_success_or_private_provider_errors(wire, protocol, raw):
    conn, response = wire(raw)
    delivered = []
    with pytest.raises(ValueError) as error:
        for event in agent.stream(dict(CONFIG, protocol=protocol), MESSAGES):
            delivered.append(event)
    assert not any("usage" in event for event in delivered)
    assert KEY not in str(error.value) + str(delivered)
    assert response.closed and conn.request.call_count == 1


@pytest.mark.parametrize("pieces", [[KEY], [KEY[:3], KEY[3:9], KEY[9:]], list(KEY)])
def test_key_prefix_is_withheld_even_if_split_over_many_events(wire, pieces):
    wire(chat("安全文本") + b"".join(chat(piece) for piece in pieces) + DONE)
    delivered = []
    with pytest.raises(ValueError) as error:
        for event in agent.stream(CONFIG, MESSAGES):
            delivered.append(event)
    assert delivered == [{"delta": "安全文本"}]
    assert KEY not in str(error.value)


def test_non_secret_prefix_released_only_when_safe(wire):
    wire(chat("words") + chat("ketch") + chat("s") + DONE)
    events = list(agent.stream(CONFIG, MESSAGES))
    assert "".join(item.get("delta", "") for item in events) == "wordsketchs"
    assert "usage" in events[-1]


def test_stop_before_request_and_during_generation(wire):
    conn, response = wire(chat("第一块") + chat("第二块") + DONE)
    assert not list(agent.stream(CONFIG, MESSAGES, stopped=lambda: True))
    conn.request.assert_not_called()
    stop = False
    it = agent.stream(CONFIG, MESSAGES, stopped=lambda: stop)
    assert next(it) == {"delta": "第一块"}
    stop = True
    assert not list(it)
    assert response.closed
    conn.close.assert_called_once()


def test_stop_during_tls_handshake_does_not_submit_prompt(wire):
    conn, _ = wire(chat("unexpected") + DONE)
    assert not list(agent.stream(CONFIG, MESSAGES, stopped=lambda: conn.connect.called))
    conn.request.assert_not_called()
    conn.close.assert_called_once()


def test_stop_between_provider_heartbeats(wire):
    conn, response = wire(b": ping\n\n: ping\n\n" + chat("unexpected") + DONE)
    assert not list(agent.stream(CONFIG, MESSAGES, stopped=lambda: response.tell() > 0))
    assert response.closed
    conn.close.assert_called_once()


def test_caller_close_releases_provider_socket(wire):
    conn, response = wire(chat("中断") + DONE)
    it = agent.stream(CONFIG, MESSAGES)
    assert next(it)["delta"] == "中断"
    it.close()
    assert response.closed
    conn.close.assert_called_once()


def test_limit_accounts_for_comments_and_across_events(wire, monkeypatch):
    monkeypatch.setattr(agent, "MAX_RESPONSE", 160)
    wire(b":" + b"x" * 100 + b"\n\n" + chat("test") + DONE)
    with pytest.raises(ValueError, match="过大"):
        list(agent.stream(CONFIG, MESSAGES))
    monkeypatch.setattr(agent, "MAX_RESPONSE", 1000)
    monkeypatch.setattr(agent, "MAX_TEXT", 4)
    wire(chat("1234") + chat("5") + DONE)
    with pytest.raises(ValueError, match="过长"):
        list(agent.stream(CONFIG, MESSAGES))


def test_unsupported_stream_prompt_without_billed_retry(wire):
    conn, response = wire(KEY.encode(), status=400)
    with pytest.raises(ValueError, match="关闭流式") as error:
        list(agent.stream(CONFIG, MESSAGES))
    assert KEY not in str(error.value)
    assert response.closed and conn.request.call_count == 1
