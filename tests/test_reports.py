"""Report retention, immutable evidence and authorization. All model calls are mocked."""
from uuid import uuid4

from sqlalchemy import select

from service import agent, database as db, reports
from test_agent import accounts, complete, save, snapshot, ask, ok, API
from test_server import env, login, post

URL="/api/reports"
GENERATE=URL+"/generate"


def draft(client,csrf):
    channel=save(client,csrf)
    source=ok(post(client,API+"preview",snapshot(client,csrf),csrf))
    return ask(channel,title="关键词选品机会",category="market",sources=[source])


def test_generation_snapshot_and_isolation(accounts,complete):
    a,key,b,other,_=accounts
    body=draft(a,key)
    assert post(a,GENERATE,body).status_code==403
    for changes in [{"sources":[]},{"title":" "},{"category":"bad"},{"title":"x\nnew title"}]:
        assert post(a,GENERATE,{**body,**changes},key).status_code==400
    assert post(a,GENERATE,dict(body,sources=[dict(body["sources"][0],digest="stale")]),key).status_code==409
    assert not complete.called
    item=ok(post(a,GENERATE,body,key))
    assert item["title"]==body["title"] and item["answer"]==complete.return_value["text"]
    assert item["sources"]==body["sources"] and item["source_count"]==1
    assert "调研报告" in complete.call_args.args[1][0]["content"]
    assert post(a,GENERATE,body,key).status_code==409
    assert complete.call_count==1
    assert not a.get(API+"threads").json()["items"]
    entry=ok(a.get(URL))["items"][0]
    assert entry["title"]==item["title"] and not {"sources","answer","question"}.intersection(entry)
    target=URL+"?id="+item["id"]
    assert ok(a.get(target))==item
    assert not ok(b.get(URL))["items"]
    assert b.get(target).status_code==404
    change=dict(id=item["id"],action="rename",title="复核市场",revision=item["revision"])
    assert post(b,URL,change,other).status_code==404
    assert post(b,URL,dict(change,action="delete"),other).status_code==404
    renamed=ok(post(a,URL,change,key))
    assert renamed["title"]=="复核市场" and renamed["sources"]==item["sources"]
    assert post(a,URL,dict(change,action="delete"),key).status_code==409
    assert ok(post(a,URL,dict(change,action="delete",revision=renamed["revision"]),key))["deleted"]
    assert a.get(target).status_code==404


def test_archive_from_server_turn_and_purge(env,complete):
    client,engine=env
    csrf=login(client)
    body=draft(client,csrf)
    thread=ok(post(client,API+"send",body,csrf))
    data=dict(action="archive",thread_id=thread["id"],title="调研记录",turn=0,answer="spoof",sources=[])
    assert post(client,URL,dict(data,turn=-1),csrf).status_code==400
    item=ok(post(client,URL,data,csrf))
    assert item["answer"]!=data["answer"] and item["sources"]==body["sources"]
    assert ok(post(client,URL,data,csrf))["existing"] and complete.call_count==1
    ok(post(client,API+"threads",dict(action="delete",id=thread["id"]),csrf))
    assert ok(client.get(URL,params={"id":item["id"]}))["answer"]==item["answer"]
    with engine.begin() as c:
        uid=c.scalar(select(db.users.c.id))
        db.clear_research_data(c,uid)
    assert not ok(client.get(URL))["items"]


def test_stop_and_limit_before_charging(env,complete,monkeypatch):
    client,engine=env
    csrf=login(client)
    body=draft(client,csrf)
    def stop(*args):
        with engine.begin() as c:
            uid=c.scalar(select(db.users.c.id))
            assert agent.release(c,uid,body["token"])
        return {"text":"late result"}
    complete.side_effect=stop
    assert post(client,GENERATE,body,csrf).status_code==409
    assert not client.get(URL).json()["items"]
    monkeypatch.setattr(reports,"LIMIT",0)
    assert post(client,GENERATE,dict(body,token=str(uuid4())),csrf).status_code==400
    assert complete.call_count==1
