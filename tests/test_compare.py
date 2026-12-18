"""Cross-user, comparison window, metric provenance, saved lists and AI tests."""
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from service import compare, database as db, research as r, scheduling, top100
from test_server import create_user, env, login, page, post


TODAY = datetime(2025, 11, 8, tzinfo=scheduling.BEIJING)
PATH = "/api/compare"


@pytest.fixture(autouse=True)
def freeze(monkeypatch):
    midnight = r.beijing_midnight
    monkeypatch.setattr(r, "beijing_midnight", lambda stamp=None: TODAY if stamp is None else midnight(stamp))


def stamp(hours):
    return r.utc_stamp(TODAY + timedelta(hours=hours))


def capture(client, token, hour, ids=("101", "102"), *, count=19, amount=None, **opts):
    raw = page(ids=ids, maximum=opts.pop("maximum", 1), **opts)
    for row in raw["rows"]:
        row.update(review_count=count, order_limit=amount)
    res = post(client, "/api/pages/import", {"pages": [raw], "collected_at": stamp(hour)}, token)
    assert res.status_code == 200, res.text
    return res.json()["run_ids"][0]


def get(client, **opts):
    res = client.get(PATH, params=opts)
    assert res.status_code == 200, res.text
    return res.json()


def owner(c):
    return c.scalar(select(db.users.c.id).where(db.users.c.username == "admin"))


def test_scope_and_bounds(env):
    client, _ = env
    assert client.get(PATH).status_code == 401
    token = login(client)
    blank = get(client)
    assert not blank["groups"] and not blank["history"]
    older = capture(client, token, -145, count=1)
    first = capture(client, token, -144, ("101","102","103"), count=10, amount=17)
    latest = capture(client, token, 0, ("103","101"), count=0, amount=0)
    capture(client, token, 1, postal="30030")
    capture(client, token, 2, host=r.HOSTS[1])
    capture(client, token, 3, postal=None)
    partial = capture(client, token, 4, maximum=3)
    assert client.get(PATH, params={"source":partial}).status_code == 404
    data = get(client, source=older, period="7d", ids="103,101,102", mine="101")
    assert len(data["groups"]) == 4 and data["source"] == latest
    assert data["baseline_at"] == stamp(-144) and data["at"] == stamp(0)
    assert [j["id"] for j in data["history"]] == [first, latest]
    assert [p["rank"] for p in data["history"][0]["points"]] == [3,1,2]
    a,b,missing = data["rows"]
    assert (a["rank_delta"], a["organic_delta"], b["rank_delta"]) == (2, 1, -1)
    assert a["review_count"] == 0 and a["review_delta"] == -10
    assert a["stock_delta"] == -17 and a["order_limit"] == 0
    assert missing["rank"] is missing["price"] is missing["review_delta"] is None
    assert missing["last_seen_at"] == stamp(-144)
    assert missing["organic_rank"] is None
    assert [row["item_id"] for row in get(client, source=first, q="103")["candidates"]] == ["103"]
    assert get(client, source=first, q="%")["candidates"] == []
    assert get(client, source=first, period="all", ids="101")["baseline_at"] == stamp(-145)


def test_private_groups_and_ai(env):
    client, engine = env
    token = login(client)
    create_user(client, token, "other")
    first = capture(client, token, -48)
    plan = dict(ids=["102","101"], period="7d", source=first, mine="101")
    form = dict(plan, action="save", name="测试")
    assert post(client, PATH, form).status_code == 403
    saved = post(client, PATH, form, token)
    assert saved.status_code == 200, saved.text
    key = saved.json()["id"]
    assert post(client, PATH, form, token).status_code == 400
    new = capture(client, token, -1)
    assert get(client)["saved"][0]["source"] == new
    proof = dict(kind="compare", id="current", selection=plan, text="forged")
    snapshot = post(client, "/api/agent/preview", proof, token)
    assert snapshot.status_code == 200 and "forged" not in snapshot.json()["text"]
    assert post(client, "/api/agent/preview", snapshot.json(), token).json()["digest"] == snapshot.json()["digest"]
    with engine.begin() as c:
        summary = compare.build(c, owner(c), {"selection":plan, "kind":"compare","id":"current", "text":"forged"})
        assert "forged" not in summary["text"] and "自家 101" in summary["text"]
        assert summary["selection"]["source"] == new
        assert summary == compare.build(c, owner(c), summary)
    other = login(client, "other")
    assert post(client, "/api/agent/preview", proof, other).status_code == 404
    second = capture(client, other, -24, ids=("999", "102"))
    assert not get(client)["saved"]
    assert client.get(PATH, params={"source":new}).status_code == 404
    assert client.get(PATH, params={"source":second, "ids":"101,102"}).status_code == 404
    assert post(client, PATH, form, other).status_code == 404
    for action in ("save", "delete"):
        assert post(client, PATH, dict(form, action=action, id=key), other).status_code == 404
    token = login(client)
    assert post(client, PATH, dict(form, id=key, updated_at="older"), token).status_code == 409
    assert post(client, PATH, dict(form, id=key, name="主力"), token).json()["saved"][0]["name"] == "主力"
    assert not post(client, PATH, {"action":"delete","id":key}, token).json()["saved"]
    assert post(client, PATH, form, token).status_code == 200
    with engine.begin() as c:
        db.clear_research_data(c, owner(c))
    assert not get(client)["saved"]


def test_voc_inventory_and_labels(env):
    client, engine = env
    token = login(client)
    rid = capture(client, token, -20, amount=13)
    other = create_user(client, token, "other")
    with engine.begin() as c:
        uid = owner(c)
        for user, hour, ratings in ((uid, -5, [5]), (uid, -3, [1,2,3,4,5,None]), (other["id"], -1, [1])):
            jid = str(uuid4())
            c.execute(db.voc_jobs.insert().values(id=jid, owner_id=user, created_at=stamp(hour),
                status="completed", data=dict(item_id="101",host=r.HOSTS[0])))
            for n, rating in enumerate(ratings):
                c.execute(db.voc_reviews.insert().values(job_id=jid, ordinal=n, review_id=str(n),
                    data={"rating":rating}))
        c.execute(db.observations.update().where(db.observations.c.item_id == "101").values(
            order_limit=7, order_limit_at=stamp(-2), snapshot_meta=dict(order_limit_zip="10010",seller_id="new")))
        c.execute(db.inventory_archive.insert().values(owner_id=uid, run_id=rid, item_id="101",
            order_limit=14, observed_at=stamp(-20), zip_code="90060"))
    post(client, "/api/watch", dict(action="save", site_host=r.HOSTS[0], item_id="101", kind="mine"), token)
    data = get(client, source=rid, ids="101,102")
    a, b = data["rows"]
    assert (a["bad_rate"],a["bad_total"],a["voc_at"]) == (40,5,stamp(-3))
    assert b["bad_rate"] is None and a["stock_delta"] == -7 and a["kind"] == "mine"
    assert a["seller"] == "new" and a["previous_stock_at"] == stamp(-20)
    assert a["rank_delta"] is None and any("邮编" in warning for warning in a["warnings"])


def test_top_listing_and_validation(env):
    client, engine = env
    token = login(client)
    with engine.begin() as c:
        uid = owner(c)
        def listing(hour, ids, postal="90060", **overrides):
            rid = str(uuid4())
            data = dict(url=top100.DEFAULT_URL, name="落地灯榜", page_count=1, expected_pages=1, item_count=len(ids),
                        page_contexts=[{"sort":"best_seller", "zip":postal}])
            c.execute(db.top100_runs.insert().values(id=rid, owner_id=uid, created_at=stamp(hour),
                status="completed", data={**data, **overrides}))
            for n,iid in enumerate(ids):
                c.execute(db.top100_items.insert().values(run_id=rid, item_id=iid, rank=n+1, detail="pending",
                    data=dict(title="Cool "+iid,reviews=30,orderLimit=5,orderLimitAt=stamp(hour),
                              orderLimitZip="90060",previousOrderLimit=8,previousOrderLimitAt=stamp(hour-1))))
            return rid
        first = listing(-3,["123","456"])
        latest = listing(-2,["456","123"])
        listing(-1,["123","456"],postal="20020")
        listing(1,["123","456"],truncated=True)
    d = get(client, source=first, ids="456,123")
    assert d["source"] == latest and len(d["groups"]) == 2
    assert [row["rank_delta"] for row in d["rows"]] == [1,-1]
    a = d["rows"][0]
    assert a["organic_rank"] is a["review_count"] is None and a["rating_count"] == 30
    assert a["order_limit"] == 5 and a["stock_delta"] == 0
    form = dict(source=latest, ids=["123","456"], action="save", name="榜单")
    assert post(client, PATH, form, token).status_code == 200
    for opts in ({"ids":"123,123"}, {"ids":"1,2,3,4,5,6"}, {"period":"4d"}, {"q": "x"*81}, {"mine":"123"}):
        assert client.get(PATH, params=opts).status_code == 400
    for opts in ({"ids":["123"]}, {"ids":[]}, {"ids":[None,"abc"]}, {"name":"\x00"}, {"name":" "},
                 {"source":None}, {"period":23}, {"mine":"567"}, {"action":"other"}):
        assert post(client, PATH, dict(form, **opts), token).status_code == 400


def test_empty_window_watch_names_and_bounded_history(env, monkeypatch):
    client, _ = env
    token = login(client)
    old = capture(client, token, -250)
    empty = get(client, source=old, ids="101,102", period="7d")
    assert not empty["history"] and empty["at"] is None and empty["rows"][0]["rank"] is None
    plan = dict(ids=["101","102"], period="7d", source=old)
    proof = dict(kind="compare", id="current", selection=plan)
    assert post(client, "/api/agent/preview", proof, token).status_code == 400
    watch = dict(action="save", site_host=r.HOSTS[0], item_id="506", kind="mine", name="私人别名", note="保密备注")
    assert post(client, "/api/watch", watch, token).status_code == 200
    first = capture(client, token, -40)
    second = capture(client, token, -20)
    third = capture(client, token, -1)
    monkeypatch.setattr(compare, "HISTORY_LIMIT", 2)
    plan.update(source=first, ids=["506","101"])
    fresh = get(client, source=first, ids="506,101")
    assert [r["id"] for r in fresh["history"]] == [second, third]
    assert any("仅展示" in msg for msg in fresh["warnings"])
    preview = post(client, "/api/agent/preview", proof, token)
    assert preview.status_code == 200, preview.text
    assert "私人别名" not in preview.json()["text"] and "保密备注" not in preview.json()["text"]
    capture(client, token, 1, ids=("102","101"))
    assert post(client, "/api/agent/preview", proof, token).json()["digest"] != preview.json()["digest"]
