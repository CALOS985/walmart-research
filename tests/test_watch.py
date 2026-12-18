"""v2.3.53 watchlists: real authenticated routes with isolated snapshots, no live collector."""
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from service import database as db, research as r, scheduling, top100, watch
from test_server import create_user, env, login, page, post


HOST, BUSINESS = r.HOSTS
PATH = "/api/watch"
TODAY = datetime(2024, 6, 25, tzinfo=scheduling.BEIJING)


@pytest.fixture(autouse=True)
def freeze_reporting_day(monkeypatch):
    midnight = r.beijing_midnight
    monkeypatch.setattr(r, "beijing_midnight", lambda stamp=None: TODAY if stamp is None else midnight(stamp))


def stamp(hours):
    return r.utc_stamp(TODAY + timedelta(hours=hours))


def capture(client, token, hour, *pages):
    result = post(client, "/api/pages/import", {"pages": pages, "collected_at": stamp(hour)}, token)
    assert result.status_code == 200, result.text
    return result.json()["run_ids"]


def save(client, token, iid="123", kind="mine", **kwargs):
    args = dict(action="save", site_host=HOST, item_id=iid, kind=kind)
    result = post(client, PATH, {**args, **kwargs}, token)
    assert result.status_code == 200, result.text
    return result.json()


def matrix(client, iid="123", **kwargs):
    response = client.get(PATH + "/product", params=dict(item_id=iid, **kwargs))
    assert response.status_code == 200, response.text
    return response.json()["rows"]


def test_watch_private_owner_updates_validation_and_clear(env):
    client, engine = env
    assert client.get(PATH).status_code == 401
    token = login(client)
    create_user(client, token, "another")
    assert post(client, PATH, {"action": "save"}).status_code == 403
    req = {"action": "save", "item_id": "123", "site_host": HOST, "kind": "mine"}
    for field, bad in (("kind", "invalid"), ("item_id", "1/2"), ("item_id", "１２３"),
                       ("site_host", "external"), ("group", "z"*41), ("note", "\0"), ("name", "w"*301),
                       ("rank_limit", True), ("rank_limit", 101), ("price_drop", 0.09),
                       ("note", "z"*301), ("action", "invalid")):
        assert post(client, PATH, {**req, field: bad}, token).status_code == 400
    assert client.get(PATH + "/product?item_id=123&site_host=external").status_code == 400
    assert client.get(PATH + "/product?item_id=123&period=invalid").status_code == 400
    assert client.get(PATH + "/product?item_id=not-a-number").status_code == 400

    save(client, token, name="落地灯", group="家电", note="参考\n夏季", rank_limit=5)
    update = save(client, token, kind="rival", group="  新品  ", price_drop=12.5, owner_id="another")
    saved, = update["items"]
    assert saved["name"] == "落地灯" and saved["kind"] == "rival" and saved["note"] == "参考\n夏季"
    assert saved["group"] == "新品" and saved["rank_limit"] == 5 and saved["price_drop"] == 12.5
    assert "owner_id" not in saved
    save(client, token, site_host=BUSINESS, kind="candidate")
    assert len(client.get(PATH + "/items").json()["items"]) == 2
    remove = {**req, "action": "remove"}
    other = login(client, "another")
    assert post(client, PATH, remove, other).status_code == 404
    assert client.get(PATH).json()["items"] == []
    save(client, other, name="我的收藏")
    token = login(client)
    assert post(client, PATH, remove, token).json()["items"][0]["site_host"] == BUSINESS
    with engine.begin() as c:
        uid = c.execute(select(db.users.c.id).where(db.users.c.username == "admin")).scalar_one()
        db.clear_research_data(c, uid)
        assert watch.items(c, uid) == {"items": []}
    login(client, "another")
    assert client.get(PATH).json()["items"][0]["name"] == "我的收藏"


def test_watch_cross_keyword_matrix_date_status_station_and_source(env):
    client, _ = env
    token = login(client)
    create_user(client, token, "another")
    single = dict(maximum=1, ids=("123",))
    capture(client, token, -240, page(keyword="long ago", **single))
    capture(client, token, -24, page(keyword="old", **single), page(keyword="partial", **single))
    capture(client, token, -1, page(keyword="new", **single))
    capture(client, token, 2, page(keyword="old", ids=("111",), maximum=1),
            page(keyword="partial", ids=("222",)), page(keyword="new", host=BUSINESS, **single),
            page(keyword="new", postal="10001", **single), page(keyword="new", postal=None, **single),
            page(keyword="new", maximum=1, ids=("102", "123")))
    rows = matrix(client, period="7d", site_host="")
    assert len(rows) == 7
    outside, = [row for row in rows if row["keyword"] == "long ago"]
    assert outside["status"] == "outside" and outside["last_seen_at"] == stamp(-240)
    assert outside["run_id"] is None and outside["rank"] is None
    disappeared, = [row for row in rows if row["keyword"] == "old"]
    assert disappeared["status"] == "missing" and disappeared["rank"] is None
    assert disappeared["last_seen_at"] == stamp(-24) and disappeared["previous_rank"] == 1
    partial, = [row for row in rows if row["keyword"] == "partial"]
    assert partial["status"] == "partial" and partial["previous_id"] is None
    hit, = [row for row in rows if row["keyword"] == "new" and row["scope"] == HOST+"|best_seller|90060"]
    assert hit["status"] == "seen" and (hit["rank"], hit["organic_rank"]) == (2, 1)
    assert hit["previous_organic_rank"] == hit["previous_rank"] == 1
    assert hit["at"] == hit["last_seen_at"] == stamp(2) and hit["last_seen_id"] == hit["run_id"]
    evidence = PATH + "/observation?item_id=123&run_id=" + hit["last_seen_id"]
    proof = client.get(evidence).json()
    assert proof["rank"] == 2 and proof["organic_rank"] == 1 and proof["page"] == 1
    assert len(matrix(client, site_host=BUSINESS)) == 1
    assert len(matrix(client, site_host=HOST)) == 6
    assert not any(row["previous_id"] for row in matrix(client, period="custom:2024-06-25:2024-06-25"))
    assert matrix(client, iid="404") == []
    login(client, "another")
    assert client.get(evidence).status_code == 404
    assert matrix(client) == []


def test_watch_rank_event_merge_day_boundary_seen_reset_and_private_ids(env, monkeypatch):
    client, _ = env
    token = login(client)
    create_user(client, token, "another")

    def batch(hour, keywords, ids):
        capture(client, token, hour, *(page(keyword=w, ids=ids, maximum=1) for w in keywords))

    words = ["floor lamp", "modern", "floor"]
    batch(-1, words, ("123", "101"))
    batch(0, words[:2], ("101", "123"))
    assert client.get(PATH).json()["events"] == []
    data = save(client, token, rank_limit=1)
    assert data["date"] == "2024-06-25" and data["latest_at"] == stamp(0)
    event, = data["events"]
    assert event["type"] == "rank" and {d["keyword"] for d in event["details"]} == set(words[:2])
    assert all((d["before"], d["after"]) == (1, 2) and d["previous_at"] == stamp(-1) for d in event["details"])
    assert event["name"] == "Test product 123"
    assert event["status"] == "new"
    for action, state in (("read", "read"), ("unread", "new"), ("snooze", "snoozed")):
        response = post(client, PATH, {"action": action, "id": event["id"]}, token)
        assert response.json()["events"][0]["status"] == state
        assert client.get(PATH).json()["events"][0]["status"] == state
    other = login(client, "another")
    assert post(client, PATH, {"action": "read", "id": event["id"]}, other).status_code == 404
    assert client.get(PATH).json()["events"] == []
    token = login(client)
    batch(2, words[2:], ("101", "123"))
    updated, = client.get(PATH).json()["events"]
    assert updated["id"] != event["id"] and len(updated["details"]) == 3 and updated["status"] == "new"
    assert post(client, PATH, {"action": "read", "id": event["id"]}, token).status_code == 404
    monkeypatch.setattr(r, "beijing_midnight", lambda: TODAY + timedelta(days=1))
    assert client.get(PATH).json()["events"] == []


def test_watch_no_synthetic_rank_with_partial_sponsored_zip_sort_or_page_changes(env):
    client, _ = env
    token = login(client)
    ids = ("123", "119")
    words = ["incomplete", "area", "unknown", "sort", "pages", "missing", "ad"]
    capture(client, token, -3, *(page(maximum=1, keyword=w, ids=ids) for w in words))
    ad = page(maximum=1, keyword="ad", ids=ids[::-1])
    ad["rows"][1]["sponsored"] = True
    capture(client, token, 1, page(keyword="incomplete", ids=ids[::-1]),
            page(maximum=1, keyword="area", postal="95829", ids=ids[::-1]),
            page(maximum=1, keyword="unknown", postal=None, ids=ids[::-1]),
            dict(page(maximum=1, keyword="sort", ids=ids[::-1]), sort="best_match"),
            page(maximum=2, keyword="pages", ids=ids[::-1]),
            page(maximum=2, keyword="pages", ids=("111",), number=2),
            page(maximum=1, keyword="missing", ids=("111",)), ad)
    events = save(client, token, rank_limit=1)["events"]
    assert all(event["type"] == "data" for event in events)
    assert {event["name"] for event in events} == set(words[:5])
    assert all(not row["previous_id"] for row in matrix(client) if row["keyword"] in words[:5])


def test_watch_competitor_price_threshold_and_unverified_seller(env):
    client, engine = env
    token = login(client)
    p = page(maximum=1, ids=("123",))
    p["rows"][0]["price"] = 100
    previous, = capture(client, token, -1, p)
    p["rows"][0]["price"] = 90
    current, = capture(client, token, 1, p)
    assert save(client, token, kind="rival", price_drop=11)["events"] == []
    event, = save(client, token, kind="rival", price_drop=10)["events"]
    assert event["type"] == "check" and "卖家" in event["details"][0]["reason"]
    assert (event["details"][0]["before"], event["details"][0]["after"]) == (100, 90)
    with engine.begin() as c:
        for rid in (current, previous):
            t = db.observations
            row = c.execute(select(t.c.snapshot_meta).where(t.c.run_id == rid)).scalar_one()
            c.execute(t.update().where(t.c.run_id == rid).values(snapshot_meta={**row, "seller_id":"store", "variant_id":"123"}))
    event, = client.get(PATH).json()["events"]
    assert event["type"] == "price"
    assert save(client, token, kind="candidate")["events"] == []


def test_watch_top100_known_matching_context_only(env):
    client, engine = env
    token = login(client)
    save(client, token, kind="candidate")
    save(client, token, iid="456", kind="candidate")
    with engine.begin() as c:
        uid = c.execute(select(db.users.c.id).where(db.users.c.username == "admin")).scalar_one()
        def listing(hour, iid, postal="90060", **overrides):
            rid = str(uuid4())
            data = dict(url=top100.DEFAULT_URL, name="落地灯榜", page_count=1, expected_pages=1, item_count=1,
                        page_contexts=[{"sort":"best_seller", "zip":postal}])
            c.execute(db.top100_runs.insert().values(id=rid, owner_id=uid, created_at=stamp(hour),
                status="completed", data={**data, **overrides}))
            c.execute(db.top100_items.insert().values(run_id=rid, item_id=iid, rank=1, detail="pending", data={}))
            return rid
        previous = listing(-1, "123")
        listing(0, "456", postal=None)
        listing(1, "456", postal="95829")
        listing(2, "456", truncated=True)
        listing(3, "456", expected_pages=3)
        assert watch.summary(c, uid)["events"] == []
        current = listing(4, "456")
    events = client.get(PATH).json()["events"]
    assert {(e["item_id"],e["type"]) for e in events} == {("123","top_out"),("456","top_in")}
    for event in events:
        entry, = event["details"]
        assert (entry["keyword"],entry["previous_id"],entry["run_id"]) == ("落地灯榜",previous,current)


def test_watch_action_required_survives_midnight_but_resolved_issue_disappears(env):
    client, engine = env
    login(client)
    with engine.begin() as c:
        uid = c.execute(select(db.users.c.id).where(db.users.c.username == "admin")).scalar_one()
        key, _ = r.ensure_keyword(c, uid, "desk")
        rid, = r.enqueue(c, uid, [key], r.DEFAULTS, stamp=stamp(-1))
        run = r.load_run(c, uid, rid)
        run.update(status="running", browser={"paused": True})
        r.save_run(c, uid, run)
    event, = client.get(PATH).json()["events"]
    assert event["type"] == "data" and event["details"][0]["run_id"] == rid
    with engine.begin() as c:
        run.update(browser={"paused": False})
        r.save_run(c, uid, run)
    assert client.get(PATH).json()["events"] == []


def test_watch_removed_keyword_history_remains_scoped_to_site(env):
    client, engine = env
    token = login(client)
    capture(client, token, -24, page(host=BUSINESS, maximum=1, ids=("123",)))
    with engine.begin() as c:
        key = c.execute(select(db.keywords)).mappings().one()
        r.remove_keyword(c, key["owner_id"], key["id"])
    row, = matrix(client)
    assert row["rank"] == 1 and row["scope"] == BUSINESS+"|best_seller|90060"
    assert matrix(client, site_host=HOST) == []
    detail = client.get("/api/dashboard", params={"keyword_id": row["keyword_id"], "scope":row["scope"],
                        "item_id":"123", "period":"all"}).json()
    assert detail["latest_run"]["id"] == row["run_id"]
    assert detail["detail"]["latest"]["rank"] == row["rank"]
