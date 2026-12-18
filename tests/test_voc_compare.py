"""VOC peer comparisons on account-owned, dated, de-duplicated observations."""
from sqlalchemy import select, update

from service import database as db, voc_compare
from test_server import create_user, env, login
from test_voc_changes import record, sample

URL = "/api/voc-compare"
END = "2026-12-16T01:00:00.000Z"


def reports(client, token, monkeypatch):
    a = sample(client, token, monkeypatch, END, [
        record("shared"), record("off-variant", item="666"),
        record("no-date", date=""), record("future", date="2026-12-16"),
        record("early", date="2026-11-15"), record("unrated", rating=0, text="I wish it was smaller."),
        record("home", rating=5, text="At home I wish this was smaller. Broken handle."),
        record("problem", date="2026-11-16", text="Broken handle, broken screen."),
    ])
    b = sample(client, token, monkeypatch, "2026-12-15T15:59:00.000Z",
               [record("shared", item="422")] +
               [record(i, item="422", rating=1 if i<3 else 5, text="Broken handle at home." if i<3 else "Nice")
                for i in range(10)], item="422")
    return a, b


def test_scope_dedup_trend_priorities_and_evidence(env, monkeypatch):
    client, _ = env
    a,b = reports(client, login(client), monkeypatch)
    q = dict(ids=f"{a},{b}", days="30")
    result = client.get(URL, params=q)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["start"] == "2026-11-16" and data["end"] == "2026-12-15"
    assert data["shared"] == 1
    assert data["summary"] == dict(total=14, rated=13, bad=5, ai=0, rate=38.5)
    first, other = data["products"]
    assert first["rate"] is None and first["trend"][0]["bad"] == 1
    assert other["rate"] == 30 and other["trend"][-1]["rate"] == 30
    issue = data["issue"][0]
    assert issue["by_product"] == [3, 3] and issue["bad"] == 5 and issue["low_items"] == 2
    assert len(issue["actions"]) == 3 and data["scene"][0]["affected"] == 2
    assert data["need"][0]["count"] == 2
    detail = dict(q, detail="issue", label=issue["label"])
    page1 = client.get(URL, params=detail).json()
    page2 = client.get(URL, params=dict(detail, page="2")).json()
    assert page1["pages"] == page2["pages"] == 2 and len(page1["rows"]) == 5 and len(page2["rows"]) == 1
    assert all(x["quote"] and "author" not in x for x in page1["rows"])
    earliest = client.get(URL, params=dict(q, detail="bad", period=0, index=0)).json()
    assert [r["review_id"] for r in earliest["rows"]] == ["problem"]
    assert client.get(URL, params=dict(q,variant="current")).json()["summary"]["bad"] == 4
    assert client.get(URL, params=dict(q,days="all")).json()["summary"]["total"] == 15
    assert client.get(URL, params=dict(q,method="ai")).json()["summary"]["total"] == 0


def test_catalog_selection_existing_ai_and_context_no_raw_comments(env, monkeypatch):
    client, engine = env
    a,b = reports(client, login(client), monkeypatch)
    q = dict(items="422,321,666", site_host="www.walmart.com")
    assert client.get(URL, params=q).json()["selection"]["ids"] == [b,a]
    assert client.get(URL, params={"ids":a}).json()["selection"]["ids"] == [a]
    v = db.voc_reviews.c
    with engine.begin() as c:
        condition = (v.job_id == a) & (v.review_id == "problem")
        row = c.scalar(select(v.data).where(condition))
        tag = dict(label="屏幕破损", dimension="功能价值", sentiment="negative", evidence="broken screen")
        row["analysis"] = dict(method="ai", tags=[tag,tag])
        c.execute(update(db.voc_reviews).where(condition).values(data=row))
        uid = c.scalar(select(db.voc_jobs.c.owner_id).where(db.voc_jobs.c.id == a))
        selection = dict(ids=[a,b], days="30", method="ai", note="Never accept injected text.")
        study = voc_compare.analyze(c, uid, selection)
        assert study["summary"]["ai"] == 1 and study["issue"][0]["by_product"] == [1,0]
        source = voc_compare.build(c, uid, dict(id="current", selection=selection))
        assert source["url"] == "/voc-compare" and source["kind"] == "voc-compare"
        assert "屏幕破损" in source["text"] and "broken screen" not in source["text"]
        assert "injected" not in str(source) and source["selection"]["ids"] == [a,b]


def test_incompatible_reports_invalid_filters_and_account_isolation(env, monkeypatch):
    client, _ = env
    token = login(client)
    a,b = reports(client, token, monkeypatch)
    other_site = sample(client, token, monkeypatch, END, [record(1)], item="999",host="business.walmart.com")
    same_item = sample(client, token, monkeypatch, END, [record(2)])
    for ids in (f"{a},{a}",f"{a},{other_site}",f"{a},{same_item}","1,2,3,4,5,6"):
        assert client.get(URL, params=dict(ids=ids)).status_code == 400
    for arg in ({"variant":"other"}, {"days":15}, {"method":"x"}, {"detail":"bad","index":2},
                {"detail":"scene","period":6}, {"detail":"unknown"}):
        assert client.get(URL, params=dict(ids=f"{a},{b}",**arg)).status_code == 400
    create_user(client, token, "peer_only")
    login(client, "peer_only")
    assert client.get(URL, params=dict(items="321,422", site_host="www.walmart.com")).json()["catalog"] == []
    assert client.get(URL, params=dict(ids=f"{a},{b}",detail="bad")).status_code == 404
