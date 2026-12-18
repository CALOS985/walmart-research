"""Agent v2.3.58 API transactions, using no real channel or research account."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from service import agent, agent_channels as channels, database as db
from test_agent import API, ANSWER, SAVE, accounts, ask, complete, ok, save, snapshot
from test_server import env, login, page, post


STREAM = API + "stream"
SEND = API + "send"
TEMPLATES = API + "templates"


@pytest.fixture(autouse=True)
def stream(monkeypatch, complete):
    def answer(config, messages, stopped):
        assert not stopped()
        yield {"delta": "结合价格\n"}
        yield {"delta": "关注库存。"}
        yield {"usage": ANSWER["usage"]}

    fake = Mock(side_effect=answer)
    monkeypatch.setattr(channels, "stream", fake)
    return fake


def lines(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.headers["x-accel-buffering"] == "no"
    assert "no-store" in response.headers["cache-control"]
    assert SAVE["api_key"] not in response.text and "sealed_key" not in response.text
    events = [json.loads(row) for row in response.content.splitlines()]
    assert events[0] == {"start": True}
    return events


def test_template_lifecycle_cannot_affect_another_account(accounts, complete, stream):
    owner, csrf, guest, other, visitor = accounts
    data = dict(action="save", title="Listing", text="检查搜索词\n按优先级排序")
    saved = ok(post(owner, TEMPLATES, data, csrf))["items"][0]
    assert saved["title"] == data["title"] and saved["text"] == data["text"]
    assert post(owner, TEMPLATES, dict(data, title=" listing "), csrf).status_code == 400
    assert not ok(guest.get(TEMPLATES))["items"]
    for action in ("save", "delete"):
        foreign = dict(data, action=action, id=saved["id"])
        assert post(guest, TEMPLATES, foreign, other).status_code == 404
    own = ok(post(guest, TEMPLATES, data, other))["items"][0]
    edit = dict(data, id=own["id"], text="新内容")
    assert ok(post(guest, TEMPLATES, edit, other))["items"] == [
        dict(id=own["id"], title=data["title"], text="新内容")]
    ok(post(owner, "/api/admin/users/" + visitor["id"],
            dict(action="clear_data", confirm_username=visitor["username"]), csrf))
    login(guest, visitor["username"])
    assert not ok(guest.get(TEMPLATES))["items"]
    assert ok(owner.get(TEMPLATES))["items"] == [saved]
    assert not ok(post(owner, TEMPLATES, dict(action="delete", id=saved["id"]), csrf))["items"]
    complete.assert_not_called()
    stream.assert_not_called()


def test_template_validation_and_limit(env):
    client, _ = env
    csrf = login(client)
    data = dict(action="save", title="摘要", text="提炼重点")
    for invalid in (dict(title="a\nb"), dict(text=""), dict(text="a"*4001), dict(title="a"*51)):
        assert post(client, TEMPLATES, {**data, **invalid}, csrf).status_code == 400
    for number in range(30):
        result = ok(post(client, TEMPLATES, dict(data, title=f"摘要 {number}"), csrf))
    assert len(result["items"]) == result["limit"] == 30
    assert post(client, TEMPLATES, data, csrf).status_code == 400
    item = result["items"][0]
    assert len(ok(post(client, TEMPLATES, dict(data, id=item["id"]), csrf))["items"]) == 30


def test_stream_validates_auth_and_channel_before_starting(env, stream):
    client, _ = env
    for path in (STREAM, TEMPLATES, API + "suggest"):
        assert post(client, path, {}).status_code == 401
    csrf = login(client)
    for path in (STREAM, TEMPLATES, API + "suggest"):
        assert post(client, path, {}).status_code == 403
    channel = save(client, csrf)
    assert post(client, STREAM, ask(channel, question=" "), csrf).status_code == 400
    assert post(client, STREAM, ask(channel, revision="stale"), csrf).status_code == 409
    assert post(client, STREAM, ask(channel, turn_count=1), csrf).status_code == 409
    stream.assert_not_called()


def test_stream_returns_only_committed_turn_and_checks_turn_count(env, stream, complete, monkeypatch):
    client, engine = env
    csrf = login(client)
    channel = save(client, csrf)
    first = ok(post(client, SEND, ask(channel, turn_count=0), csrf))
    tid = first["id"]
    committed = []
    encode = agent._line

    def line(obj):
        # A different connection must already see the new turn before the done event is encoded.
        if "done" in obj:
            with engine.connect() as c:
                committed.append(c.scalar(select(db.agent_threads.c.data).where(db.agent_threads.c.id == tid)))
                assert c.scalar(select(db.agent_requests.c.lease)) is None
        return encode(obj)

    monkeypatch.setattr(agent, "_line", line)
    follow = ask(channel, thread_id=tid, turn_count=1, question="有哪些变化？")
    events = lines(post(client, STREAM, follow, csrf))
    assert events[1:-1] == [{"delta": "结合价格\n"}, {"delta": "关注库存。"}]
    done = events[-1]["done"]
    assert done["id"] == tid and len(done["turns"]) == 1
    turn = done["turns"][0]
    assert turn["question"] == follow["question"] and turn["text"] == "结合价格\n关注库存。"
    assert turn["usage"] == ANSWER["usage"]
    assert committed[0]["turns"] == first["turns"] + [turn]
    assert ok(client.get(API + "threads?id=" + tid))["turns"] == committed[0]["turns"]
    for path in (STREAM, SEND):
        assert post(client, path, follow, csrf).status_code == 409
    assert stream.call_count == complete.call_count == 1
    third = ok(post(client, SEND, ask(channel, thread_id=tid, turn_count=2), csrf))
    assert len(third["turns"]) == 3
    assert complete.call_args.args[1][-2] == {"role": "assistant", "content": turn["text"]}


def test_interrupted_or_empty_stream_never_creates_a_thread(env, stream, complete):
    client, engine = env
    csrf = login(client)
    channel = save(client, csrf)

    def broken(*a, **kw):
        yield {"delta": "部分内容"}
        raise RuntimeError(SAVE["api_key"])

    def refused(*a, **kw):
        raise ValueError("渠道拒绝流式输出")

    for case in (broken, refused, lambda *a, **kw: iter([{"delta": "未完成"}]),
                 lambda *a, **kw: iter([{"delta": " "}, {"usage": {}}])):
        stream.side_effect = case
        events = lines(post(client, STREAM, ask(channel), csrf))
        assert "error" in events[-1] and all("done" not in row for row in events)
        assert not ok(client.get(API + "threads"))["items"]
        with engine.connect() as c:
            assert not c.scalar(select(db.agent_requests.c.token))
    complete.assert_not_called()
    assert stream.call_count == 4


def test_cancel_prevents_late_stream_commit_even_if_upstream_finishes(env, stream):
    client, _ = env
    csrf = login(client)
    channel = save(client, csrf)
    thread = ok(post(client, SEND, ask(channel), csrf))
    body = ask(channel, thread_id=thread["id"], turn_count=1)
    waiting, finish = Event(), Event()

    def delayed(*a, **kw):
        yield {"delta": "未完成"}
        waiting.set()
        assert finish.wait(10)
        yield {"usage": {}}

    stream.side_effect = delayed
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(post, client, STREAM, body, csrf)
        try:
            assert waiting.wait(5)
            assert post(client, STREAM, ask(channel), csrf).status_code == 409
            assert ok(post(client, API + "stop", {"token": body["token"]}, csrf))["stopped"]
        finally:
            finish.set()
        events = lines(request.result())
    assert "error" in events[-1] and "未保存" in events[-1]["error"]
    assert ok(client.get(API + "threads?id=" + thread["id"])) == thread


def test_multi_source_approval_cross_account_and_numbered_evidence(accounts, stream, complete):
    owner, csrf, guest, other, _ = accounts
    channel = save(owner, csrf)
    first = snapshot(owner, csrf)
    second_id = ok(post(owner, "/api/pages/import", {"pages": [page(keyword="side table", maximum=1)]}, csrf))["run_ids"][0]
    second = dict(kind="keyword", id=second_id)
    one, two = [ok(post(owner, API + "preview", item, csrf)) for item in (first, second)]
    foreign = ok(post(guest, API + "preview", snapshot(guest, other), other))
    for sources, expected in (([one, foreign], 404), ([one, one], 400), ([one]*6, 400),
                              ([one, dict(two, digest="stale")], 409), ([one, second], 409)):
        for route in (SEND, STREAM):
            response = post(owner, route, ask(channel, sources=sources), csrf)
            assert response.status_code == expected, response.text
    complete.assert_not_called()
    stream.assert_not_called()
    altered = [dict(one, text="forged data"), dict(two, label="forged title")]
    events = lines(post(owner, STREAM, ask(channel, sources=altered), csrf))
    turn = events[-1]["done"]["turns"][0]
    assert turn["sources"] == [one, two] and turn["source"] is None
    request = stream.call_args.args[1][-1]["content"]
    assert "forged" not in request and "[1]" in request and "[2]" in request
    assert request.index(one["label"]) < request.index(two["label"])
    back = ok(post(owner, SEND, ask(channel, sources=[two, one]), csrf))
    assert back["turns"][0]["sources"] == [two, one]
    assert "forged" not in str(complete.call_args)


def test_suggest_only_previews_private_data_without_model_request(accounts, stream, complete):
    owner, csrf, guest, other, _ = accounts
    selected = snapshot(owner, csrf)
    question = dict(question="帮我分析 floor lamp 的关键词排名价格变化")
    suggested = ok(post(owner, API + "suggest", question, csrf))
    assert 0 < len(suggested["items"]) <= 5
    preview = ok(post(owner, API + "preview", selected, csrf))
    assert any(item["digest"] == preview["digest"] for item in suggested["items"])
    foreign = ok(post(guest, API + "suggest", question, other))
    assert selected["id"] not in str(foreign)
    assert not ok(owner.get(API + "threads"))["items"]
    complete.assert_not_called()
    stream.assert_not_called()
