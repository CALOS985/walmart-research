"""Date selection in overview, tracking, preferences and exported search results."""
import csv
import io

from service import research
from test_browser_collector import call, submit
from test_server import create_user, env, login, page, post


LEAP_DAY = "custom:2024-02-29:2024-02-29"
START = "2024-02-28T16:00:00.000Z"
LAST = "2024-02-29T15:59:59.999Z"
END = "2024-02-29T16:00:00.000Z"


def capture(client, csrf, stamp, *, postal="90060", inventory=None, maximum=1):
    listing = page(ids=("101",), postal=postal, maximum=maximum)
    if inventory is not None:
        listing["rows"][0]["order_limit"] = inventory
    result = post(client, "/api/pages/import", {"pages": [listing], "collected_at": stamp}, csrf)
    assert result.status_code == 200, result.text
    return result.json()["run_ids"][0]


def filters(client, period=LEAP_DAY, **kwargs):
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    return {"keyword_id": kid, "period": period, **kwargs}


def export(client, params):
    response = client.get("/api/export", params=params)
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.text.lstrip("\ufeff"))))


def test_single_beijing_day_applies_to_overview_tracking_comparison_and_export(env):
    client, _ = env
    csrf = login(client)
    capture(client, csrf, "2024-02-28T15:59:59.999Z")
    first = capture(client, csrf, START)
    other_zip = capture(client, csrf, "2024-02-29T05:00:00Z", postal="95829")
    partial = capture(client, csrf, "2024-02-29T10:00:00Z", maximum=3)
    latest = capture(client, csrf, LAST)
    capture(client, csrf, END)
    capture(client, csrf, "2024-03-01T09:00:00Z", postal="95829")
    params = filters(client)
    board = client.get("/api/dashboard", params=params).json()
    assert board["period"] == LEAP_DAY
    assert (board["range_start"], board["range_end_exclusive"]) == (START, END)
    assert board["latest_run"]["id"] == latest
    assert board["snapshot_count"] == 3 and board["partial_snapshot_count"] == 1
    assert board["saved_snapshot_count"] == 7 and board["trend_snapshot_count"] == 4
    assert {g["zip_code"]: (g["in_range"], g["total"]) for g in board["history_groups"]} == {
        "90060": (3, 5), "95829": (1, 2)}
    assert board["comparison"]["previous_at"] == START
    assert board["comparison"]["current_at"] == LAST
    assert len(board["comparison"]["rows"][0]["rank_history"]) == 2
    assert [p["run_id"] for p in board["series"][0]["points"]] == [first, other_zip, partial, latest]
    detail = client.get("/api/dashboard", params={**params, "item_id": "101"}).json()
    assert detail["detail"]["latest"]["run_id"] == latest and detail["series"] == board["series"]
    assert [row["collected_at"] for row in export(client, params)] == [START, "2024-02-29T10:00:00.000Z", LAST]


def test_unknown_postal_snapshot_pagination_stays_inside_cross_year_range(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    monkeypatch.setattr(research, "SNAPSHOT_PAGE_SIZE", 1)
    older = capture(client, csrf, "2023-12-30T15:59:59.999Z", postal=None)
    first = capture(client, csrf, "2023-12-31T00:00:00+08:00", postal=None)
    latest = capture(client, csrf, "2024-01-01T23:59:59.999+08:00", postal=None)
    newer = capture(client, csrf, "2024-01-02T00:00:00+08:00", postal=None)
    params = filters(client, "custom:2023-12-31:2024-01-01", scope=f"{research.HOSTS[0]}|best_seller|unknown")
    board = client.get("/api/dashboard", params=params).json()
    assert board["latest_run"]["id"] == latest
    assert board["unknown_history"]["pages"] == 2
    selected = {**params, "snapshot": first, "history_page": 2}
    older_page = client.get("/api/dashboard", params=selected).json()
    assert older_page["unknown_history"]["snapshots"][0]["id"] == first
    assert [r["collected_at"] for r in export(client, selected)] == ["2023-12-30T16:00:00.000Z"]
    for outside in (older, newer):
        for path in ("/api/dashboard", "/api/export"):
            assert client.get(path, params={**params, "snapshot": outside}).status_code == 404


def test_inventory_reads_use_observation_date_even_on_an_older_ranking(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    old = capture(client, csrf, "2024-02-20T08:00:00Z", inventory=10)
    for stamp, value in [(START, 3), (LAST, 0), (END, 7)]:
        monkeypatch.setattr(research, "now", lambda: stamp)
        queued = post(client, "/api/inventory/refresh", {"snapshot_id": old, "item_ids": ["101"],
                      "refresh_existing": True}, csrf)
        assert queued.status_code == 200, queued.text
        job = call(client, csrf, "next").json()
        detail = dict(kind="product", site_host=research.HOSTS[0], zip_code="95829",
                      row=dict(item_id="101", name="Product 101", order_limit=value))
        assert submit(client, csrf, job, detail).json()["action"] == "finished"
    capture(client, csrf, "2024-03-01T00:10:00Z", postal="10001", inventory=123)
    params = filters(client, item_id="101")
    board = client.get("/api/dashboard", params=params).json()
    assert board["latest_run"] is None and board["context"]["zip_code"] == "90060"
    assert board["series"][0]["points"] == []
    assert [(p["time"], p["order_limit"]) for p in board["series"][0]["inventory_points"]] == [(START, 3), (LAST, 0)]
    assert export(client, params) == []
    current = client.get("/api/dashboard", params={**params, "period": "custom:2024-03-01:2024-03-01"}).json()
    assert [p["order_limit"] for p in current["series"][0]["inventory_points"]] == [7, 123]
    previous = client.get("/api/dashboard", params={**params, "period": "custom:2024-02-20:2024-02-20"}).json()
    assert previous["products"][0]["previous_inventory"]["time"] == LAST


def test_empty_range_and_owner_specific_preferences(env):
    client, _ = env
    csrf = login(client)
    capture(client, csrf, END)
    params = filters(client, scope="")
    board = client.get("/api/dashboard", params=params).json()
    assert board["context"]["zip_code"] is None and board["latest_run"] is None
    assert board["snapshot_count"] == board["trend_snapshot_count"] == 0
    assert board["saved_snapshot_count"] == 1 and board["history_groups"][0]["in_range"] == 0
    assert not board["products"] and not board["series"] and board["comparison"] is None
    assert export(client, params) == []
    assert post(client, "/api/dashboard/preferences", params, csrf).json() == params
    create_user(client, csrf, "second")
    login(client)
    assert client.get("/api/state").json()["dashboard_preferences"] == params
    other = login(client, "second")
    assert client.get("/api/state").json()["dashboard_preferences"] == {}
    assert post(client, "/api/dashboard/preferences", params, other).status_code == 404
    for path in ("/api/dashboard", "/api/export"):
        assert client.get(path, params=params).status_code == 404


def test_custom_period_validation_shared_by_preferences_and_reads(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    capture(client, csrf, START)
    monkeypatch.setattr(research, "now", lambda: START)  # Beijing has just entered Feb 29.
    params = filters(client, scope="")
    assert post(client, "/api/dashboard/preferences", params, csrf).json() == params
    for invalid in ("custom", "custom::", "custom:2024-02-29", "custom:2024-02-29:2024-02-28",
                    "custom:2024-02-29:2024-03-01", "custom:2024-02-29:2024-02-30",
                    "custom:2024-2-29:2024-02-29", "custom:2023-02-29:2024-02-29",
                    "custom:0001-01-01:2024-02-29", "custom:2024-02-28:9999-12-31",
                    "custom:20240228:20240229", LEAP_DAY + ":extra"):
        query = {**params, "period": invalid}
        assert post(client, "/api/dashboard/preferences", query, csrf).status_code == 400
        for path in ("/api/dashboard", "/api/export"):
            assert client.get(path, params=query).status_code == 400
    assert client.get("/api/state").json()["dashboard_preferences"] == params
