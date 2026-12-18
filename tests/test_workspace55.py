"""Workspace entries are private, scoped and do not own their underlying snapshots."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from service import database as db
from test_server import create_user, env, login, post


def note(item="123"):
    return dict(section="timeline", action="save", item_id=item, site_host="www.walmart.com",
                data=dict(kind="ads", when="2026-01-01T00:10", note="预算 19 → 25 <review>"))


def test_old_account_private_views_and_notes(env):
    client, engine = env
    token = login(client)
    other = create_user(client, token, "second")
    query = dict(section="timeline", item_id="123", site_host="www.walmart.com")
    entry = note()
    view = dict(section="views", action="save", name="重点品", data={"table":"overview", "search":"雪", "hidden":[2, 6]})
    path = "/api/workspace"
    saved = post(client, path, entry, token).json()
    assert saved["entries"][0]["data"]["at"] == "2025-12-31T16:10:00.000Z"
    assert not client.get(path, params={**query, "site_host":"business.walmart.com"}).json()["entries"]
    assert not client.get(path, params={**query, "item_id":"456"}).json()["entries"]
    v = post(client, path, view, token).json()
    assert v["entries"][0]["data"]["hidden"] == [2,6]
    assert post(client, path, view, token).status_code == 400
    assert post(client, path, dict(view,data={"table":"top100"}), token).status_code == 200
    another = login(client, "second")
    for payload, key, lookup in ((view,v["id"],{"section":"views"}),(entry,saved["id"],query)):
        assert client.get(path,params=lookup).json()["entries"] == []
        assert post(client, path, dict(payload,id=key), another).status_code == 404
        assert post(client, path, dict(payload,id=key,action="delete"), another).status_code == 404
        assert post(client, path, payload, another).status_code == 200
    with engine.begin() as c:
        db.clear_research_data(c, other["id"])
        assert len(c.execute(select(db.workspace_entries)).all()) == 3
    token = login(client)
    changed = {**entry, "id":saved["id"], "data":{**entry["data"], "note":"新主图"}}
    assert post(client,path,dict(changed,updated_at="stale"),token).status_code==409
    assert post(client,path,changed,token).json()["entries"][0]["data"]["note"]=="新主图"
    assert post(client,path,dict(changed,action="delete"),token).json()["entries"]==[]
    assert len(client.get(path,params={"section":"views"}).json()["entries"])==2


def test_workspace_rejects_invalid_data(env):
    client, _ = env
    token = login(client)
    path="/api/workspace"
    tomorrow=(datetime.now(timezone.utc)+timedelta(days=2)).strftime("%Y-%m-%dT08:30")
    assert post(client,path,note(),None).status_code==403
    for row in (note("abc"),dict(note(),site_host="other"),dict(note(),section="other"),
                dict(note(),data=dict(kind="image",when=tomorrow)),dict(note(),data=dict(kind="image",when="2026-02-31T01:10")),
                dict(note(),data={**note()["data"],"note":"x"*301}),
                dict(section="views",name="foo",action="save",data=dict(table="overview",hidden=["1"]))):
        assert post(client,path,row,token).status_code==400
