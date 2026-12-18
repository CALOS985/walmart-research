"""Exercise real auth, dispatch and SQL commits; never contact an AI service."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from service import agent_channels as channels, database as db
from test_server import ORIGIN, create_user, env, login, page, post


API = "/api/agent/"
SAVE = dict(action="save", provider="deepseek", model="sample-model", name="分析渠道", api_key="synthetic-api-key")
ANSWER = {"text": "请关注价格趋势。", "usage": {"input_tokens": 8, "output_tokens": 3, "total_tokens": 11}}


@pytest.fixture(autouse=True)
def complete(monkeypatch):
    monkeypatch.setenv("VOC_MODEL_SECRET", "private-test-value" * 3)
    monkeypatch.setattr(channels, "_request", lambda *a, **kw: pytest.fail("unexpected HTTP request"))
    fake = Mock(return_value=ANSWER)
    monkeypatch.setattr(channels, "complete", fake)
    return fake


@pytest.fixture
def accounts(env):
    client, _ = env
    csrf = login(client)
    visitor = create_user(client, csrf, "guest-agent")
    second = TestClient(client.app, base_url=ORIGIN)
    try:
        yield client, csrf, second, login(second, visitor["username"]), visitor
    finally:
        second.close()


def ok(response):
    assert response.status_code == 200, response.text
    assert SAVE["api_key"] not in response.text and "sealed_key" not in response.text
    return response.json()


def save(client, csrf, **changes):
    result = ok(post(client, API + "channels", {**SAVE, **changes}, csrf))
    return next(item for item in result["channels"] if item["id"] == result["active_id"])


def ask(channel, **changes):
    return {"channel_id": channel["id"], "revision": channel["revision"],
            "token": str(uuid4()), "question": "我应该关注什么？", **changes}


def snapshot(client, csrf):
    result = ok(post(client, "/api/pages/import", {"pages": [page(maximum=1)]}, csrf))
    return dict(kind="keyword", id=result["run_ids"][0])


def test_agent_auth_csrf_and_transient_probes(env, monkeypatch, complete):
    client, _ = env
    for route in ("channels", "threads", "sources?kind=keyword"):
        assert client.get(API + route).status_code == 401
    writes = ("send", "preview", "threads", "channels", "channels/test", "channels/models", "stop")
    for route in writes:
        assert post(client, API + route, {}).status_code == 401
    csrf = login(client)
    for route in writes:
        assert post(client, API + route, {}).status_code == 403
    assert client.get("/agent").status_code == 200
    for route, result in (("models", {"models": ["test"]}), ("test", {"ok": True})):
        probe = Mock(return_value=result)
        monkeypatch.setattr(channels, route, probe)
        assert ok(post(client, API + "channels/" + route, SAVE, csrf)) == result
        assert probe.call_args.args[0]["api_key"] == SAVE["api_key"]
    assert not ok(client.get(API + "channels"))["channels"]
    complete.assert_not_called()


def test_agent_threads_history_and_channel_binding(env, complete):
    client, _ = env
    csrf = login(client)
    first = save(client, csrf)
    question = "分析  最新价格"
    thread = ok(post(client, API + "send", ask(first, question=question), csrf))
    tid = thread["id"]
    assert thread["title"] == "分析 最新价格"
    assert thread["turns"][0]["usage"] == ANSWER["usage"]
    assert thread["turns"][0]["source"] is None
    assert complete.call_args.args[1][-1] == {"role": "user", "content": question}
    rename = dict(id=tid, action="rename", title=" 新  标题 ")
    assert ok(post(client, API + "threads", rename, csrf))["title"] == "新 标题"
    for index in range(1, 8):
        thread = ok(post(client, API + "send", ask(first, thread_id=tid, question=f"问题{index}"), csrf))
    sent = complete.call_args.args[1]
    assert sent[0]["role"] == "system"
    assert [m["content"] for m in sent if m["role"] == "user"] == [f"问题{i}" for i in range(1, 8)]
    assert [m["content"] for m in sent if m["role"] == "assistant"] == [ANSWER["text"]] * 6
    assert len(thread["turns"]) == 8
    summary = ok(client.get(API + "threads"))["items"]
    assert len(summary) == 1 and summary[0]["title"] == "新 标题" and "turns" not in summary[0]
    assert ok(client.get(API + "threads?id=" + tid)) == thread

    second = save(client, csrf, name="备用渠道")
    assert post(client, API + "send", ask(second, thread_id=tid), csrf).status_code == 409
    ok(post(client, API + "channels", dict(action="select", id=first["id"]), csrf))
    edited = save(client, csrf, id=first["id"], model="updated", revision=first["revision"])
    assert post(client, API + "send", ask(first), csrf).status_code == 409
    assert post(client, API + "send", ask(edited, thread_id=tid), csrf).status_code == 409
    assert complete.call_count == 8
    ok(post(client, API + "channels", dict(action="delete", id=edited["id"]), csrf))
    assert ok(client.get(API + "threads?id=" + tid)) == thread
    ok(post(client, API + "threads", dict(id=tid, action="delete"), csrf))
    assert client.get(API + "threads?id=" + tid).status_code == 404
    assert not ok(client.get(API + "threads"))["items"]


def test_agent_cannot_read_or_use_another_accounts_data(accounts, complete):
    client, csrf, guest, other, _ = accounts
    owner = save(client, csrf)
    thread = ok(post(client, API + "send", ask(owner), csrf))
    tid = thread["id"]
    selected = snapshot(client, csrf)
    source = ok(post(client, API + "preview", selected, csrf))
    assert not ok(guest.get(API + "channels"))["channels"]
    assert not ok(guest.get(API + "threads"))["items"]
    assert not ok(guest.get(API + "sources?kind=keyword"))["items"]
    assert guest.get(API + "threads?id=" + tid).status_code == 404
    assert post(guest, API + "send", ask(owner), other).status_code == 400
    assert post(guest, API + "channels/test", {"id": owner["id"]}, other).status_code == 400
    assert post(guest, API + "preview", selected, other).status_code == 404
    own = save(guest, other)
    assert post(guest, API + "send", ask(own, thread_id=tid), other).status_code == 404
    assert post(guest, API + "send", ask(own, source=source), other).status_code == 404
    for action in ("rename", "delete"):
        assert post(guest, API + "threads", dict(id=tid, action=action, title="越权"), other).status_code == 404
    assert ok(client.get(API + "threads?id=" + tid)) == thread
    assert complete.call_count == 1


def test_agent_preview_digest_rechecked_and_client_text_ignored(env, complete):
    client, engine = env
    csrf = login(client)
    channel = save(client, csrf)
    selected = snapshot(client, csrf)
    assert ok(client.get(API + "sources?kind=keyword"))["items"][0]["id"] == selected["id"]
    before = ok(post(client, API + "preview", selected, csrf))
    with engine.begin() as c:
        c.execute(db.observations.update().where(db.observations.c.run_id == selected["id"]).values(price=80.99))
    assert post(client, API + "send", ask(channel, source=before), csrf).status_code == 409
    complete.assert_not_called()
    after = ok(post(client, API + "preview", selected, csrf))
    assert "80.99" in after["text"] and before["digest"] != after["digest"]
    spoof = dict(after, text="spoofed evidence", label="spoofed title")
    response = ok(post(client, API + "send", ask(channel, source=spoof, messages=[{"content": "spoofed"}]), csrf))
    assert response["turns"][0]["source"] == after
    prompt = complete.call_args.args[1][-1]["content"]
    assert "spoofed" not in prompt and "80.99" in prompt and after["label"] in prompt


def test_agent_failure_releases_pending_request(env, complete):
    client, engine = env
    csrf = login(client)
    channel = save(client, csrf)
    for invalid in ({"question": " "}, {"question": "x" * 4001}, {"token": "bad token"}):
        assert post(client, API + "send", ask(channel, **invalid), csrf).status_code == 400
    complete.assert_not_called()
    complete.side_effect = ValueError("模拟服务不可用")
    assert post(client, API + "send", ask(channel), csrf).status_code == 400
    assert not ok(client.get(API + "threads"))["items"]
    with engine.begin() as c:
        assert c.scalar(select(db.agent_requests.c.token)) is None
    complete.side_effect = None
    assert ok(post(client, API + "send", ask(channel), csrf))["turns"][0]["text"] == ANSWER["text"]


class DelayedAnswer:
    """Give the test control over when the mocked provider returns."""
    def __init__(self):
        self.started = Event()
        self.finish = Event()

    def __call__(self, *_):
        self.started.set()
        assert self.finish.wait(10)
        return ANSWER


def test_agent_cancel_concurrent_and_late_response(accounts, complete):
    client, csrf, visitor, other, _ = accounts
    channel = save(client, csrf)
    body = ask(channel)
    stop = dict(token=body["token"])
    delayed = DelayedAnswer()
    complete.side_effect = delayed
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(post, client, API + "send", body, csrf)
        try:
            assert delayed.started.wait(5)
            assert not ok(post(visitor, API + "stop", stop, other))["stopped"]
            assert post(client, API + "send", ask(channel), csrf).status_code == 409
            assert ok(post(client, API + "stop", stop, csrf))["stopped"]
        finally:
            delayed.finish.set()
        assert request.result().status_code == 409
    assert not ok(client.get(API + "threads"))["items"]
    assert complete.call_count == 1


def test_agent_stopped_reply_cannot_claim_retried_request_with_same_token(env, complete):
    client, _ = env
    csrf = login(client)
    body = ask(save(client, csrf), question="旧问题")
    first, retry = DelayedAnswer(), DelayedAnswer()
    responses = iter((first, retry))
    complete.side_effect = lambda *args: next(responses)(*args)
    with ThreadPoolExecutor(2) as pool:
        original = pool.submit(post, client, API + "send", body, csrf)
        try:
            assert first.started.wait(5)
            assert ok(post(client, API + "stop", dict(token=body["token"]), csrf))["stopped"]
            repeated = pool.submit(post, client, API + "send", dict(body, question="重新提问"), csrf)
            assert retry.started.wait(5)
            first.finish.set()
            assert original.result(timeout=5).status_code == 409
            assert not ok(client.get(API + "threads"))["items"]
        finally:
            first.finish.set()
            retry.finish.set()
        assert ok(repeated.result())["turns"][0]["question"] == "重新提问"
    assert len(ok(client.get(API + "threads"))["items"]) == 1


def test_agent_does_not_restore_deleted_thread_when_answer_arrives(env, complete):
    client, _ = env
    csrf = login(client)
    channel = save(client, csrf)
    tid = ok(post(client, API + "send", ask(channel), csrf))["id"]
    delayed = DelayedAnswer()
    complete.side_effect = delayed
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(post, client, API + "send", ask(channel, thread_id=tid), csrf)
        try:
            assert delayed.started.wait(5)
            ok(post(client, API + "threads", dict(action="delete", id=tid), csrf))
        finally:
            delayed.finish.set()
        assert request.result().status_code == 404
    assert not ok(client.get(API + "threads"))["items"]
    complete.side_effect = None
    assert ok(post(client, API + "send", ask(channel), csrf))["id"] != tid


def test_admin_clear_revokes_inflight_and_removes_only_guest_agent_data(accounts, env, complete):
    client, csrf, visitor, other, guest = accounts
    _, engine = env
    owner = save(client, csrf)
    saved = ok(post(client, API + "send", ask(owner), csrf))
    channel = save(visitor, other)
    ok(post(visitor, API + "send", ask(channel), other))
    delayed = DelayedAnswer()
    complete.side_effect = delayed
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(post, visitor, API + "send", ask(channel), other)
        try:
            assert delayed.started.wait(5)
            ok(post(client, "/api/admin/users/" + guest["id"],
                    dict(action="clear_data", confirm_username=guest["username"]), csrf))
        finally:
            delayed.finish.set()
        assert request.result().status_code == 401
    with engine.begin() as c:
        for table in (db.agent_threads, db.agent_channels, db.agent_requests):
            assert not c.scalar(select(table.c.owner_id).where(table.c.owner_id == guest["id"]))
    login(visitor, guest["username"])
    assert not ok(visitor.get(API + "threads"))["items"]
    assert not ok(visitor.get(API + "channels"))["channels"]
    assert ok(client.get(API + "threads?id=" + saved["id"])) == saved
    assert ok(client.get(API + "channels"))["active_id"] == owner["id"]
