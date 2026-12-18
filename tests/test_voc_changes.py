"""Account-scoped changes over existing observations and verified labels only."""
import json

from sqlalchemy import select, update

from service import database as db, voc
from test_server import create_user, env, login, post


def record(key, date="2026-12-14", item="321", rating=1, text="Broken handle"):
    return dict(id=str(key), item_id=item, rating=rating, date=date, text=text)


def payload(records, item="321", host="www.walmart.com"):
    return {"item_id": item, "host": host, "files": [{"name":"sample.json","content":json.dumps(records)}]}


def sample(client, csrf, monkeypatch, stamp, records, **fields):
    monkeypatch.setattr(voc, "now", lambda: stamp)
    response = post(client, "/api/voc/import", payload(records, **fields), csrf)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def url(rid):
    return f"/api/voc/jobs/{rid}/changes"


def test_fresh_and_published_do_not_mix_old_reviews_dates_sites_or_variants(env, monkeypatch):
    client, engine = env
    token = login(client)
    first = sample(client, token, monkeypatch, "2026-12-01T12:00:00.000Z",
                   [record(1), record(2, item="422"), record(3, item="")])
    # Legacy reports have no observation timestamp. Reopen without rewriting them.
    with engine.begin() as c:
        for row in c.execute(select(db.voc_reviews)).mappings().all():
            data = row["data"]
            data.pop("observed_at")
            c.execute(update(db.voc_reviews).where(db.voc_reviews.c.review_id == row["review_id"])
                      .values(data=data))
    second = sample(client, token, monkeypatch, "2026-12-11T16:10:00.000Z", [record(4)])
    sample(client, token, monkeypatch, "2026-12-12T22:00:00.000Z", [record(5)], host="business.walmart.com")
    sample(client, token, monkeypatch, "2026-12-12T23:00:00.000Z", [record(5)], item="322")
    report = sample(client, token, monkeypatch, "2026-12-15T11:00:00.000Z",
                    [record(1), record(2), record(3, item=""), record(4), record(5), record(5),
                     record(6, date="2026-12-12"), record(7, date=""), record(8, date="2026-12-16"),
                     record(9, rating=5), record(10, item="422", date="2026-11-01")])
    data = client.get(url(report)).json()
    assert data["since"] == "2026-12-12"
    assert data["window"] == "fresh" and data["small"]
    assert data["counts"] == dict(all=dict(total=10, bad=9), fresh=dict(total=6, bad=5),
                                  published=dict(total=2, bad=1))
    assert {row["id"] for row in data["rows"]} == {"5","6","7","8","10"}
    assert data["topics"][0]["percent"] is None
    new = client.get(url(report)+"?window=published").json()
    assert [row["id"] for row in new["rows"]] == ["5"]
    # The copy of review 2 in the first report belonged to a different variant.
    current = client.get(url(report)+"?variant=current&window=published").json()
    assert {row["id"] for row in current["rows"]} == {"2","5"}
    assert client.get(url(report)+"?variant=other").json()["counts"]["fresh"]["total"] == 1
    assert client.get(url(report)+"?variant=unknown").json()["counts"]["fresh"]["total"] == 0
    assert client.get(url(report)+"?variant=wrong").status_code == 400
    assert client.get(url(report)+"?window=other").status_code == 400
    assert client.get(url(report)+"?page=abc").status_code == 400
    assert client.get(url(first)).json()["previous_at"] is None
    assert client.get(url(second)).json()["counts"]["fresh"]["total"] == 1


def test_ai_negative_mentions_use_distinct_ids_and_the_right_denominator(env, monkeypatch):
    client, engine = env
    token = login(client)
    report = sample(client, token, monkeypatch, "2026-12-15T11:00:00.000Z",
                    [record(i) for i in range(12)] + [record(12, rating=5)])
    table = db.voc_reviews
    tag = dict(label="质量 / 耐用性", dimension="功能价值", sentiment="negative", evidence="Broken handle")
    with engine.begin() as c:
        for row in c.execute(select(table)).mappings().all():
            i = int(row["review_id"])
            if i not in (10, 11):
                ai = dict(method="ai", tags=[tag, tag] if i < 7 or i == 12 else [])
                c.execute(update(table).where(table.c.review_id == row["review_id"])
                          .values(data={**row["data"],"analysis":ai}))
    data = client.get(url(report)).json()
    assert data["window"] == "all" and not data["small"] and data["method"] == "ai"
    assert data["current"] == dict(total=13,bad=12,ai=10,rule=2,coverage=83.3,analyzed=10)
    issue, = data["topics"]
    assert issue["count"] == 7 and issue["percent"] == 70
    second = client.get(url(report), params={"topic":tag["label"],"page":"2"}).json()
    assert second["total"] == 7 and len(second["rows"]) == 2
    assert client.get(url(report)+"?method=rule").json()["total"] == 2
    assert client.get(url(report)+"?method=bad").status_code == 400


def test_peer_requires_own_account_other_item_same_source_site_and_fixed_window(env, monkeypatch):
    client, _ = env
    token = login(client)
    report = sample(client, token, monkeypatch,"2026-12-15T05:00:00.000Z",
                    [record(i) for i in range(11)] + [record(13,date="")])
    peer = sample(client, token, monkeypatch,"2026-12-14T05:00:00.000Z",
                  [record(i, item="555") for i in range(100,109)] +
                  [record(1),record(11,date="2026-12-15"),record(12,date="2026-11-15"),record(13,date="2026-11-14")],item="555")
    mismatched = sample(client, token, monkeypatch, "2026-12-13T05:00:00.000Z", [record(1)],
                        item="444", host="business.walmart.com")
    for comparison in (mismatched, report):
        assert client.get(url(report)+"?window=compare&compare="+comparison).status_code == 400
    data = client.get(url(report)+"?window=compare&side=peer&compare="+peer).json()
    assert not data["small"] and data["peer_item"] == "555"
    assert data["start"] == "2026-11-15" and data["end"] == "2026-12-14"
    assert data["shared"] == 1 and data["current"]["total"] == data["peer"]["total"] == 10
    assert data["rows"][0]["item_id"] == "555"
    create_user(client, token, "voc_other")
    second = login(client, "voc_other")
    mine = sample(client, second, monkeypatch,"2026-12-16T05:00:00.000Z",[record(1)])
    assert client.get(url(mine)).json()["previous_at"] is None
    assert client.get(url(report)).status_code == 404
    assert client.get(url(mine)+"?window=compare&compare="+peer).status_code == 404
