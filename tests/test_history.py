import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from service import database as db, research
from service.app import create_app
from test_browser_collector import call, submit
from test_server import ORIGIN, create_user, env, login, page, post


def test_trend_includes_observations_from_other_postal_codes_and_partial_snapshots(env):
    client, engine = env
    csrf = login(client)
    full = historical_page(client, csrf, days=2, item="101", postal="95829")
    partial = historical_page(client, csrf, days=1, item="101", postal="95829")
    other_postal = historical_page(client, csrf, days=3, item="101", postal="90060")
    unknown = historical_page(client, csrf, days=0, item="101", postal=None)
    historical_page(client, csrf, days=0, item="101", postal="95829", sort="best_match")
    historical_page(client, csrf, days=0, item="101", postal="95829", site=research.HOSTS[1])
    with engine.begin() as connection:
        record = connection.execute(select(db.runs.c.data).where(db.runs.c.id == partial)).scalar_one()
        connection.execute(update(db.runs).where(db.runs.c.id == partial).values(
            status="interrupted", data={**record, "search_complete": 0, "expected_pages": 3}))
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    result = client.get("/api/dashboard", params={"keyword_id": kid}).json()
    assert result["saved_snapshot_count"] == 6 and result["snapshot_count"] == 2
    assert result["trend_snapshot_count"] == 4 and result["partial_snapshot_count"] == 1
    points = result["series"][0]["points"]
    assert [(point["run_id"], point["zip_code"]) for point in points] == [
        (other_postal, "90060"), (full, "95829"), (partial, "95829"), (unknown, None)]
    assert points[2]["state"] == "observed" and not points[2]["search_complete"]
    assert result["latest_run"]["id"] == partial


def historical_page(client, csrf, *, days, item, postal, site=research.HOSTS[0], sort="best_seller"):
    stamp = datetime.now(timezone.utc) - timedelta(days=days, minutes=10)
    payload = page(ids=(item,), host=site, postal=postal, maximum=1)
    payload["sort"] = sort
    response = post(client, "/api/pages/import", {"pages": [payload], "collected_at": stamp.isoformat()}, csrf)
    assert response.status_code == 200, response.text
    return response.json()["run_ids"][0]


def test_refresh_replaces_inventory_and_keeps_each_successful_observation(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    listing = page(ids=("101", "102"), postal="90060", maximum=1)
    listing["rows"][0]["order_limit"] = 99
    listing["rows"][1]["order_limit"] = 15
    snapshot_time = datetime.now(timezone.utc) - timedelta(days=2)
    snapshot_id = post(client, "/api/pages/import", {"pages": [listing], "collected_at": snapshot_time.isoformat()},
        csrf).json()["run_ids"][0]
    keyword = client.get("/api/state").json()["keywords"][0]["id"]
    params = {"keyword_id": keyword, "items": "102"}
    original = client.get("/api/dashboard", params=params).json()["products"][0]
    assert original["order_limit_observed_at"] == original["collected_at"]
    assert original["previous_inventory"] is None

    def refresh(value, at):
        monkeypatch.setattr(research, "now", lambda: at)
        queued = post(client, "/api/inventory/refresh", {"snapshot_id": snapshot_id, "item_ids": ["101"],
            "refresh_existing": True}, csrf)
        assert queued.status_code == 200 and queued.json()["missing"] == 1
        job = call(client, csrf, "next").json()
        detail = dict(kind="product", site_host=research.HOSTS[0], zip_code="95829",
            row=dict(item_id="101", name="Updated name", order_limit=value, price=999))
        assert submit(client, csrf, job, detail).json()["action"] == "finished"
        return client.get("/api/dashboard", params=params).json()

    now = datetime.now(timezone.utc)
    first = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    second = (now + timedelta(seconds=1)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    third = (now + timedelta(seconds=2)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    updated = refresh(0, first)
    row = updated["products"][0]
    assert row["order_limit"] == 0 and row["order_limit_observed_at"] == first
    assert row["previous_inventory"] == {"order_limit": 99, "time": original["collected_at"],
        "zip_code": "90060", "source": "search"}
    assert row["snapshot_meta"]["order_limit_zip"] == "95829"
    assert [row[key] for key in ("collected_at", "rank", "name", "price")] == [
        original[key] for key in ("collected_at", "rank", "name", "price")]
    assert updated["products"][1]["order_limit"] == 15 and updated["saved_snapshot_count"] == 1

    updated = refresh(25, second)
    row = updated["products"][0]
    assert row["order_limit"] == 25 and row["previous_inventory"]["order_limit"] == 0
    assert row["previous_inventory"]["time"] == first
    assert refresh(None, third)["products"][0]["order_limit_observed_at"] == second
    chart = client.get("/api/dashboard", params={**params, "items": "101"}).json()["series"][0]
    assert [point["order_limit"] for point in chart["inventory_points"]] == [99, 0, 25]


def test_inventory_trend_uses_backfill_time_and_combines_postal_codes(env):
    client, _ = env
    csrf = login(client)
    older = historical_page(client, csrf, days=14, item="101", postal="90060")
    for postal, limit, days in [("90060", 0, 2), ("10001", 999, 1)]:
        listing = page(ids=("101",), postal=postal, maximum=1)
        listing["rows"][0]["order_limit"] = limit
        stamp = datetime.now(timezone.utc) - timedelta(days=days)
        assert post(client, "/api/pages/import", {"pages": [listing], "collected_at": stamp.isoformat()}, csrf).status_code == 200
    assert post(client, "/api/inventory/refresh", {"snapshot_id": older}, csrf).status_code == 200
    job = call(client, csrf, "next").json()
    detail = dict(kind="product", site_host=research.HOSTS[0], zip_code="90060",
                  row=dict(item_id="101", name="Product 101", order_limit=250))
    assert submit(client, csrf, job, detail).json()["action"] == "finished"

    kid = client.get("/api/state").json()["keywords"][0]["id"]
    params = {"keyword_id": kid, "period": "3d", "scope": f"{research.HOSTS[0]}|best_seller|90060"}
    overview = client.get("/api/dashboard", params=params).json()["series"][0]
    tracking = client.get("/api/dashboard", params={**params, "item_id": "101"}).json()["series"][0]
    assert len(overview["points"]) == 2 and all(p["run_id"] != older for p in overview["points"])
    points = overview["inventory_points"]
    assert points == tracking["inventory_points"]
    assert [(p["order_limit"], p["source"], p["zip_code"]) for p in points] == [
        (0, "search", "90060"), (999, "search", "10001"), (250, "product", "90060")]
    assert points[0]["time"] == overview["points"][0]["time"] < points[1]["time"] < points[2]["time"]


def test_inventory_at_same_instant_keeps_distinct_postal_codes_without_duplicate_readings(env):
    client, _ = env
    csrf = login(client)
    stamp = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    for postal, value in [("90060", 0), ("95829", 250), ("90060", 0)]:
        listing = page(ids=("101",), postal=postal, maximum=1)
        listing["rows"][0]["order_limit"] = value
        assert post(client, "/api/pages/import", {"pages": [listing], "collected_at": stamp}, csrf).status_code == 200
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    points = client.get(f"/api/dashboard?keyword_id={kid}").json()["series"][0]["inventory_points"]
    assert sorted((p["zip_code"], p["order_limit"]) for p in points) == [("90060", 0), ("95829", 250)]


def test_delete_collection_record_keeps_snapshots_and_is_owner_scoped(env):
    client, _ = env
    csrf = login(client)
    saved = historical_page(client, csrf, days=1, item="501", postal="90060")
    queued = post(client, "/api/search", {"keyword": "different keyword"}, csrf).json()["run_ids"][0]

    def change(rid, action, token):
        return post(client, f"/api/runs/{rid}", {"action": action}, token)

    assert change(queued, "delete_record", csrf).status_code == 400
    assert change(queued, "cancel", csrf).status_code == 200
    assert change(queued, "delete_record", csrf).status_code == 200
    assert change(saved, "delete_record", csrf).status_code == 200
    assert change(saved, "delete_record", csrf).status_code == 200
    state = client.get("/api/state").json()
    assert state["runs"] == []
    kid = next(key["id"] for key in state["keywords"] if key["keyword"] == "floor lamp")
    assert client.get(f"/api/dashboard?keyword_id={kid}").json()["latest_run"]["id"] == saved
    assert "Test product 501" in client.get(f"/api/export?keyword_id={kid}").text
    backup = client.get("/api/backup").json()

    create_user(client, csrf, "other_owner")
    other = login(client, "other_owner")
    assert change(saved, "delete_record", other).status_code == 404
    assert post(client, "/api/restore", backup, other).status_code == 200
    restored = client.get("/api/state").json()
    assert restored["runs"] == []
    kid = next(key["id"] for key in restored["keywords"] if key["keyword"] == "floor lamp")
    assert client.get(f"/api/dashboard?keyword_id={kid}").json()["products"][0]["item_id"] == "501"


def test_comparison_and_export_keep_the_captured_context_and_names(env):
    client, engine = env
    csrf = login(client)
    for days, ids, postal, title, max_page in [
        (4, ("101", "102"), "90060", "旧标题", 1),
        (3, ("101",), "10001", "其他地区", 1),
        (2, ("103", "101"), "90060", "新标题", 1),
        (1, ("101",), "90060", "部分快照", 3),
    ]:
        search = page(ids=ids, postal=postal, maximum=max_page)
        main = next(row for row in search["rows"] if row["item_id"] == "101")
        main.update(name=title, image=f"https://i5.walmartimages.com/101-{days}.png")
        if days == 4:
            search["rows"][1]["image"] = "https://i5.walmartimages.com/102.png"
        stamp = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        assert post(client, "/api/pages/import", {"pages": [search], "collected_at": stamp}, csrf).status_code == 200
    with engine.begin() as connection:
        connection.execute(update(db.observations).where(db.observations.c.item_id == "102").values(snapshot_meta=None))
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    scope = f"{research.HOSTS[0]}|best_seller|90060"
    params = {"keyword_id": kid, "scope": scope}
    board = client.get("/api/dashboard", params=params).json()
    assert board["products"][0]["name"] == "部分快照"
    result = {row["item_id"]: row for row in board["comparison"]["rows"]}
    assert (result["101"]["previous_rank"], result["101"]["rank"]) == (1, 2)
    assert result["103"]["previous_rank"] is None and result["102"]["rank"] is None
    assert result["101"]["rank_history"] == [1, 2]
    assert result["102"]["rank_history"] == [2, None]
    assert result["103"]["organic_rank_history"][0] is None
    assert board["comparison"]["current_id"] != board["latest_run"]["id"]
    assert result["101"]["name"] == "新标题"
    assert result["101"]["image"] == "https://i5.walmartimages.com/101-2.png"
    assert result["102"]["name"] == "Test product 102"
    assert result["102"]["image"] == "https://i5.walmartimages.com/102.png"
    assert result["103"]["image"] is None
    exported = list(csv.DictReader(io.StringIO(client.get("/api/export", params=params).text.lstrip("\ufeff"))))
    assert [row["name"] for row in exported if row["item_id"] == "101"] == ["旧标题", "新标题", "部分快照"]


def test_overview_daily_rollup_and_seven_comparable_ranks(env, monkeypatch):
    client, engine = env
    csrf = login(client)
    ids = [historical_page(client, csrf, days=days, item="101" if days != 4 else "102",
                           postal="90060") for days in reversed(range(10))]
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    board = client.get(f"/api/dashboard?keyword_id={kid}&period=all").json()
    comparison = board["comparison"]
    assert comparison["current_id"] == ids[-1]
    assert comparison["rows"][0]["rank_history"] == [1, 1, None, 1, 1, 1, 1]
    with engine.begin() as c:
        for rid, stamp in zip(ids[:3], ["2040-01-01T15:59:59.999Z","2040-01-01T16:00:00.000Z","2040-01-02T15:59:59.999Z"]):
            c.execute(update(db.runs).where(db.runs.c.id == rid).values(collected_at=stamp))
        monkeypatch.setattr(research, "now", lambda: "2040-01-02T03:00:00.000Z")
        uid = c.execute(select(db.runs.c.owner_id).where(db.runs.c.id == ids[0])).scalar_one()
        assert research.daily_summary(c, uid) == dict(date="2040-01-02", snapshots=2, keywords=1, partial=0)
        assert research.daily_summary(c, "other")["snapshots"] == 0


def test_history_counts_group_selection_export_and_unknown_pagination(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    older = historical_page(client, csrf, days=40, item="101", postal="95829")
    historical_page(client, csrf, days=3, item="101", postal="95829")
    historical_page(client, csrf, days=3, item="202", postal="90060")
    historical_page(client, csrf, days=2, item="202", postal="90060")
    older_unknown = historical_page(client, csrf, days=1, item="301", postal=None)
    newest_unknown = historical_page(client, csrf, days=0, item="302", postal=None)
    other_site = historical_page(client, csrf, days=1, item="401", postal="95829",
                                 site=research.HOSTS[1], sort="best_match")
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    known_scope = f"{research.HOSTS[0]}|best_seller|95829"
    unknown_scope = f"{research.HOSTS[0]}|best_seller|unknown"
    store_scope = f"{research.HOSTS[1]}|best_match|95829"

    def get_history(**filters):
        response = client.get("/api/dashboard", params={"keyword_id": kid, **filters})
        assert response.status_code == 200, response.text
        return response.json()

    def export(**filters):
        response = client.get("/api/export", params={"keyword_id": kid, **filters})
        assert response.status_code == 200, response.text
        return list(csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))))

    default = get_history()
    assert default["saved_snapshot_count"] == 7
    assert default["snapshot_count"] == 2 and default["context"]["zip_code"] == "90060"
    assert default["unconfirmed_latest"]["id"] == newest_unknown
    by_group = {g["scope"]: (g["in_range"], g["total"]) for g in default["history_groups"]}
    assert by_group[known_scope] == (1, 2) and by_group[unknown_scope] == (2, 2)

    known = get_history(period="all", scope=known_scope)
    assert known["snapshot_count"] == 2
    assert known["series"][0]["points"][0]["run_id"] == older
    assert known["trend_snapshot_count"] == 6
    assert [row["item_id"] for row in export(period="all", scope=known_scope)] == ["101", "101"]
    assert len(export(period="7d", scope=known_scope)) == 1
    other = get_history(period="all", scope=store_scope, item_id="401")
    assert other["latest_run"]["id"] == other_site and other["detail"]["name"] == "Test product 401"
    assert [row["site_host"] for row in export(period="all", scope=store_scope)] == [research.HOSTS[1]]

    monkeypatch.setattr(research, "SNAPSHOT_PAGE_SIZE", 1)
    unknown = get_history(period="all", scope=unknown_scope, snapshot=older_unknown, history_page=2)
    assert unknown["snapshot_count"] == 1 and unknown["latest_run"]["id"] == older_unknown
    assert unknown["unknown_history"]["pages"] == 2
    assert [row["id"] for row in unknown["unknown_history"]["snapshots"]] == [older_unknown]
    assert [row["item_id"] for row in export(period="all", scope=unknown_scope, snapshot=older_unknown)] == ["301"]
    assert client.get("/api/dashboard", params={"keyword_id": kid, "scope": unknown_scope, "snapshot": older}).status_code == 404
    assert client.get("/api/dashboard", params={"keyword_id": kid, "scope": "invalid"}).status_code == 400


def test_history_preferences_survive_logout_and_service_restart(env, test_database_url):
    client, _ = env
    csrf = login(client)
    historical_page(client, csrf, days=30, item="101", postal="95829")
    historical_page(client, csrf, days=0, item="201", postal=None)
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    preference = {"keyword_id": kid, "period": "all", "scope": f"{research.HOSTS[0]}|best_seller|95829"}
    assert post(client, "/api/dashboard/preferences", preference, csrf).json() == preference
    assert post(client, "/api/settings", {"delay_seconds": 3}, csrf).status_code == 200
    create_user(client, csrf, "another_user")
    assert post(client, "/api/auth/logout", {}, csrf).status_code == 200
    with TestClient(create_app(test_database_url, ORIGIN), base_url=ORIGIN) as new_client:
        login(new_client)
        state = new_client.get("/api/state").json()
        assert state["dashboard_preferences"] == preference
        assert state["settings"]["delay_seconds"] == 3
        assert new_client.get("/api/dashboard", params=preference).json()["saved_snapshot_count"] == 2
        other_csrf = login(new_client, "another_user")
        assert new_client.get("/api/state").json()["dashboard_preferences"] == {}
        assert post(new_client, "/api/dashboard/preferences", preference, other_csrf).status_code == 404
        assert new_client.get("/api/dashboard", params=preference).status_code == 404
        assert new_client.get("/api/export", params=preference).status_code == 404
