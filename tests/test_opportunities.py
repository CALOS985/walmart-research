"""Bounded read-only signals over existing snapshots; no market or model requests."""
from datetime import datetime, timedelta
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import event, update

from service import database as db, imports, opportunities as op, research as r, scheduling, top100, voc
from test_agent_context import BUSINESS, HOST, board, c, capture, report
from test_server import create_user, env, login, page, post


def load(c, kind="keyword", **options):
    return op.analyze(c, "owner", {"days": "all", "kind": kind, **options})


def snapshot(c, day, ids, **options):
    rows = [dict(item_id=str(i), name=f"Test {i}", brand="Brand" if i in (1, 2, 3) else f"B{i}",
                 price=49 if i == 1 else 30, rating_count=50000, review_count=1 if i == 1 else 300)
            for i in ids]
    page = dict(kind="search", page=1, max_page=1, site_host=HOST, keyword="snow", sort="best_seller",
                zip_code="90060", rows=rows)
    page.update(options)
    return imports.import_pages(c, dict(id="owner", settings=r.DEFAULTS), dict(
        pages=[page], collected_at=f"2024-06-{day:02d}T10:00:00.000Z"))["run_ids"][0]


def test_empty_no_collection_or_writes(c):
    sql = []
    event.listen(c, "before_cursor_execute", lambda conn, cur, statement, *args: sql.append(statement))
    data = op.analyze(c, "owner", {})
    assert not data["groups"] and not data["items"] and data["group"] is None
    assert data["market"]["median_reviews"] is None and data["notes"]
    assert all(s.startswith("SELECT") for s in sql)


def test_cohort_and_full_scores(c):
    first = snapshot(c, 1, [2, 3, 4, 5, 6])
    snapshot(c, 2, [2, 3, 1, 4, 5, 6])
    snapshot(c, 3, [2, 1, 3, 4, 5, 6])
    last = snapshot(c, 4, [1, 2, 3, 4, 5, 6])
    data = load(c, run_id=first)
    assert data["samples"] == 4 and data["group"]["run_id"] == last
    assert data["market"] == dict(median_price=30, median_reviews=300, top_brand="Brand", top_share=50,
                                  top_size=6, brand_samples=6, price_samples=6, review_samples=6, issues=[])
    winner = data["items"][0]
    assert winner["item_id"] == "1" and winner["score"] == 100
    assert winner["is_new"] and winner["confidence"] == "中"
    assert [t["rank"] for t in winner["trend"]] == [None, 3, 2, 1]
    assert winner["rank_delta"] == 1 and winner["first_rank"] == 3 and winner["samples"] == 3
    assert set(winner["tags"]) == {"新晋上榜", "新品增长", "连续上升", "低评高排", "高价稳位"}
    for item in data["items"]:
        assert item["score"] == sum(f["points"] for f in item["factors"])
        assert sum(f["max"] for f in item["factors"]) == 100


def test_partial_ad_and_missing_count_do_not_score_as_low(c):
    run = capture(c, 1, count=110)
    snapshot(c, 2, [1, 2, 3, 4, 5], max_page=3, keyword="Floor Lamp")
    data = load(c)
    assert data["group"]["run_id"] == run and data["samples"] == 1
    assert len(data["items"]) == 100 and not any(i["item_id"] == "102" for i in data["items"])
    assert all(not i["tags"] and i["score"] <= 30 and i["confidence"] == "低" for i in data["items"])
    assert data["market"]["top_share"] is None


def test_gaps_and_duplicate_instants(c):
    snapshot(c, 1, [3, 2, 1])
    snapshot(c, 2, [2, 1, 3])
    snapshot(c, 2, [2, 1, 3])
    snapshot(c, 3, [2, 3])
    snapshot(c, 4, [1, 2, 3])
    snapshot(c, 5, [1, 2, 3], zip_code="10001")
    snapshot(c, 6, [1, 2, 3], sort="best_match")
    snapshot(c, 7, [1, 2, 3], site_host=BUSINESS)
    data = load(c, run_id=next(g["run_id"] for g in load(c)["groups"] if g["at"].startswith("2024-06-04")))
    assert data["samples"] == 4 and len(data["groups"]) == 4
    one = next(i for i in data["items"] if i["item_id"] == "1")
    assert not one["is_new"] and one["rank_delta"] is None and one["streak"] == 0 and not one["tags"]
    assert [t["rank"] for t in one["trend"]] == [3, 2, None, 1]


def test_unknown_region_displayed_once(c):
    capture(c, 1, postal=None)
    last = capture(c, 2, postal=None)
    result = load(c)
    assert result["samples"] == 1 and "未确认" in result["notes"][0]
    assert result["items"][0]["trend"][0]["run_id"] == last


def test_board_conservative_reviews_and_scope(c):
    keyword = capture(c, 1)
    run_id = board(c)
    item = db.top100_items.c
    c.execute(update(db.top100_items).where(item.run_id == run_id).values(data=dict(reviews=1, title="cooler")))
    data = load(c, kind="top100")
    assert {g["run_id"] for g in data["groups"]} == {keyword, run_id}
    assert data["rank_label"] == "榜单排名" and data["items"][0]["review_count"] is None
    assert data["market"]["review_samples"] == 0 and data["notes"]
    assert not op.analyze(c, "another", {})["groups"]
    with pytest.raises(HTTPException) as error:
        op.analyze(c, "another", {"run_id": run_id})
    assert error.value.status_code == 404


def test_only_comparable_board_observations(c):
    runs = db.top100_runs.c
    for day, zip_code, sort in [(1, "90060", "best_seller"), (2, "90210", "best_seller"),
                                (3, "90060", None), (4, "90060", "best_seller")]:
        rid = board(c)
        run = top100.get_run(c, "owner", rid)
        run["page_contexts"] = [{"zip": zip_code, "sort": sort}]
        top100.save(c, "owner", run)
        c.execute(update(db.top100_runs).where(runs.id == rid).values(created_at=f"2024-06-0{day}T00:00:00.000Z"))
    data = load(c, kind="top100")
    assert len(data["groups"]) == 3 and data["samples"] == 2
    assert [t["at"][9] for t in data["items"][0]["trend"]] == ["1", "4"]


def test_beijing_window_not_nearest_fallback(c, monkeypatch):
    snapshot(c, 1, [1, 2])
    snapshot(c, 2, [2, 1])
    stamp = datetime(2024, 6, 8, tzinfo=scheduling.BEIJING)
    monkeypatch.setattr(r, "beijing_midnight", lambda: stamp)
    assert load(c, days="7")["samples"] == 1
    stamp += timedelta(days=1)
    data = load(c, days="7")
    assert len(data["groups"]) == 1 and data["samples"] == 0 and data["items"] == []


def test_shared_voc_uses_negative_low_stars_and_same_host(c):
    capture(c, 1, count=5)
    report(c)
    reviews = [dict(id="1", date="2024-05-01", rating=1, text="Broken handle. Private content.")]
    for host in [BUSINESS, HOST]:
        voc.import_files(c, "owner", {"item_id": "103", "host": host, "files": [
            {"name": "secondary.json", "content": json.dumps(reviews)}]})
        data = load(c)
        if host == BUSINESS:
            assert not data["market"]["issues"]
    assert data["market"]["issues"] == [dict(label="质量 / 耐用性", items=2, count=2)]
    assert {i["item_id"] for i in data["items"] if "改良机会" in i["tags"]} == {"101", "103"}
    assert "Private content" not in str(data) and "Hidden" not in str(data)


def test_owner_and_stable_ai_preview(c):
    run = capture(c, 1, price=11, count=6)
    foreign = capture(c, 3, price=444, uid="another")
    query = dict(kind="keyword", run_id=run, days="all", ids=["103", "101"])
    request = dict(kind="opportunities", id="current", selection=query, text="fake")
    data = op.build(c, "owner", request)
    assert op.build(c, "owner", data) == data
    assert data["text"].find("商品 103") < data["text"].find("商品 101")
    assert all(token not in data["text"] for token in ("sk-hidden", "example.test", "fake", "444", "商品 104"))
    with pytest.raises(HTTPException):
        op.build(c, "owner", dict(request, selection=dict(query, run_id=foreign)))
    with pytest.raises(HTTPException):
        op.build(c, "owner", dict(request, selection=dict(query, ids=["999"])))
    for ids in (["101", "101"], "101", ["1"] * 6, [False], ["x"]):
        with pytest.raises(ValueError):
            op.build(c, "owner", dict(request, selection=dict(query, ids=ids)))
    capture(c, 2, price=25, count=6)
    assert op.build(c, "owner", data)["text"] != data["text"]


@pytest.mark.parametrize("bad", [{"kind": "users"}, {"run_id": "../"}, {"days": "-1"}, {"days": []}])
def test_bad_request(c, bad):
    with pytest.raises(ValueError):
        op.analyze(c, "owner", bad)


def test_window_is_bounded_and_uses_fixed_query_count(c):
    for day in range(1, 7):
        capture(c, day, count=9)
    sql = []
    event.listen(c, "before_cursor_execute", lambda conn, cur, statement, *args: sql.append(statement))
    data = load(c)
    assert data["samples"] == 6 and data["items"][0]["confidence"] == "高"
    assert len(sql) <= 6 and all(s.startswith("SELECT") for s in sql)


def test_large_history_keeps_latest_unique_instants(c):
    for n in range(33):
        stamp = datetime(2024, 5, 1, 12, tzinfo=scheduling.BEIJING) + timedelta(hours=n)
        imports.import_pages(c, dict(id="owner", settings=r.DEFAULTS),
                             dict(pages=[page(maximum=1)], collected_at=r.utc_stamp(stamp)))
    data = load(c)
    assert data["samples"] == 30 and "30" in data["notes"][0]
    assert data["items"][0]["first_at"] == "2024-05-01T07:00:00.000Z"
    assert not data["items"][0]["is_new"]


def test_api_and_evidence_are_account_scoped(env):
    client, _ = env
    path = "/api/opportunities"
    assert client.get(path).status_code == 401
    csrf = login(client)
    create_user(client, csrf, "other")
    result = post(client, "/api/pages/import", {"pages": [page(maximum=1)]}, csrf)
    rid = result.json()["run_ids"][0]
    query = dict(kind="keyword", days="30", run_id=rid)
    data = client.get(path, params=query).json()
    assert data["group"]["run_id"] == rid and data["rank_label"] == "自然排名"
    assert client.get(path, params=dict(query, days="invalid")).status_code == 400
    payload = dict(kind="opportunities", id="current", selection=dict(query, ids=["101"]))
    first = post(client, "/api/agent/preview", payload, csrf).json()
    assert "商品 101" in first["text"] and first["selection"] == payload["selection"]
    again = post(client, "/api/agent/preview", first, csrf).json()
    assert first["digest"] == again["digest"]
    other = login(client, "other")
    assert not client.get(path).json()["items"]
    assert client.get(path, params=query).status_code == 404
    assert post(client, "/api/agent/preview", payload, other).status_code == 404
