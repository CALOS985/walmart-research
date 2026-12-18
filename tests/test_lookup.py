"""Private search and persistent references, using real dashboard APIs."""
from uuid import uuid4

from sqlalchemy import delete, select, update

from service import auth, database as db, research
from test_server import create_user, env, login, page, post
from test_voc_changes import payload, record

URL = "/api/lookup"


def test_resolve_private_sources_and_no_history_of_terms(env):
    client, engine = env
    assert client.get(URL).status_code == 401
    token = login(client)
    create_user(client, token, "guest")
    assert post(client, URL, {"action": "visit", "kind": "module", "id": "overview"}).status_code == 403
    data = page(maximum=1, host=research.HOSTS[1], keyword="Lemon press")
    data["rows"][0].update(name="Lemon & Honey 10%_Press", brand="Summer")
    response = post(client, "/api/pages/import", {"pages": [data]}, token)
    assert response.status_code == 200, response.text
    preset = client.get("/api/top100/jobs").json()["presets"][1]
    job = post(client, "/api/top100/jobs", {"url": preset["url"], "request_id":str(uuid4())}, token).json()
    item = post(client, "/api/voc/import", payload([record("row-one")]), token).json()
    with engine.begin() as c:
        uid = c.scalar(select(db.users.c.id).where(db.users.c.username=="admin"))
        report = str(uuid4())
        c.execute(db.workspace_entries.insert().values(owner_id=uid, section="reports", scope="agent", id=report,
                  name="Lemon quality", updated_at=auth.now(), data={"text":"no raw evidence in results"}))
    assert not post(client, URL, dict(action="search", q="___"), token).json()["items"]
    assert client.get(URL, params={"q":"%_"}).json()["items"][0]["id"]=="101"
    assert client.get(URL, params={"q":"summer"}).json()["items"][0]["kind"]=="product"
    entries = post(client, URL, dict(action="search", q="leMON"), token).json()["items"]
    assert [x["kind"] for x in entries] == ["keyword","product","report"]
    assert entries[1]["site_host"]==research.HOSTS[1] and "raw evidence" not in str(entries)
    product = post(client, URL, dict(action="resolve", **entries[1]), token).json()
    assert product["keyword_id"]==int(entries[0]["id"]) and product["scope"]==research.HOSTS[1]+"|best_seller|90060"
    voc=client.get(URL,params={"q":"321","category":"voc"}).json()["items"][0]
    top=client.get(URL,params={"q":preset["name"],"category":"top100"}).json()["items"][0]
    assert voc["id"]==item["id"] and top["id"]==job["id"]
    assert client.get(URL).json()==dict(recent=[],favorite=[])
    for row in entries+[voc,top,entries[1]]:
        for action in ("visit","favorite"):
            result = post(client,URL,dict(action=action,**row),token)
            assert result.status_code==200,result.text
    view=client.get(URL).json()
    assert len(view["recent"])==len(view["favorite"])==5
    assert view["recent"][0]["id"]=="101"
    with engine.begin() as c:
        t=db.workspace_entries
        saved=c.scalar(select(t.c.data).where(t.c.section=="lookup",t.c.owner_id==uid))
        assert "Lemon" not in str(saved) and "title" not in str(saved) and "q" not in saved
        c.execute(update(t).where(t.c.id==report).values(name="Fruit report"))
    assert any(x.get("title")=="Fruit report" for x in client.get(URL).json()["favorite"])
    guest=login(client,"guest")
    assert client.get(URL).json()==dict(recent=[],favorite=[])
    assert not client.get(URL,params={"q":"Lemon"}).json()["items"]
    for row in entries+[voc,top]:
        for action in ("resolve","visit","favorite"):
            assert post(client,URL,dict(action=action,owner_id=uid,**row),guest).status_code==404
    token=login(client)
    with engine.begin() as c:
        c.execute(delete(db.workspace_entries).where(db.workspace_entries.c.id==report))
    assert len(client.get(URL).json()["favorite"])==4
    with engine.begin() as c:
        db.clear_research_data(c,uid)
    assert client.get(URL).json()==dict(recent=[],favorite=[])


def test_caps_and_invalid_inputs(env):
    client,engine=env
    token=login(client)
    for data in [dict(action="clear", bucket="views"), dict(action="search", q="bad\x00term"),
                 dict(action="search", q="a"*201),dict(action="search", q="test",category="unknown"),
                 dict(action="visit", kind="module", id="admin"),
                 dict(action="favorite", kind="module",id="/overview"),
                 dict(action="favorite",kind="keyword",id="000000000000000000000000000000000001"),
                 dict(action="resolve",kind="product",id="1",site_host="invalid")]:
        assert post(client,URL,data,token).status_code==400
    with engine.begin() as c:
        uid=c.scalar(select(db.users.c.id))
        identifiers=[str(research.ensure_keyword(c,uid,"summer"+str(i))[0]["id"]) for i in range(25)]
    for kid in identifiers:
        assert post(client,URL,dict(action="visit",kind="keyword",id=kid),token).status_code==200
    data=client.get(URL).json()
    assert [r["id"] for r in data["recent"]]==identifiers[::-1][:20]
    ref=dict(kind="keyword",id=identifiers[-1])
    post(client,URL,dict(action="favorite",**ref),token)
    post(client,URL,dict(action="forget",**ref),token)
    assert len(client.get(URL).json()["recent"])==19
    post(client,URL,dict(action="clear",bucket="recent"),token)
    data=client.get(URL).json()
    assert not data["recent"] and data["favorite"][0]["id"]==ref["id"]
    post(client,URL,dict(action="unfavorite",**ref),token)
    assert not client.get(URL).json()["favorite"]
