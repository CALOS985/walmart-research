"""Calendar plans use Beijing wall time but persist UTC timestamps."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from service import database as db, scheduling
from service.worker import Worker
from test_server import env, login, post


def test_weekly_crosses_midnight_using_beijing_weekday_and_skips_exact_match():
    # Sunday 23:59 in Beijing. Monday starts while UTC still says Sunday.
    base = datetime(2024, 3, 3, 15, 59, tzinfo=timezone.utc)
    options = dict(weekdays=[7, 1, 1], times=["16:00", "00:00", "00:00"])
    assert scheduling.upcoming("weekly", "00:00", options, base=base) == [
        "2024-03-03T16:00:00.000Z", "2024-03-04T08:00:00.000Z", "2024-03-09T16:00:00.000Z"]
    assert scheduling.upcoming("weekly", "00:00", options, base=base + timedelta(minutes=1), limit=1) == [
        "2024-03-04T08:00:00.000Z"]


@pytest.mark.parametrize("days, expected", [
    ([0, 29, 31], ["2024-02-29", "2024-03-29", "2024-03-31"]),
    ([31], ["2024-03-31", "2024-05-31", "2024-07-31"]),
    ([0], ["2024-02-29", "2024-03-31", "2024-04-30"]),
])
def test_month_end_leap_day_collisions_and_short_months(days, expected):
    base = datetime(2024, 1, 31, 1, tzinfo=timezone.utc)
    options = dict(monthdays=days, times=["09:00"])
    assert scheduling.upcoming("monthly", "09:00", options, base=base) == [
        day + "T01:00:00.000Z" for day in expected]


def test_legacy_daily_interval_and_manual_without_options():
    base = datetime(2024, 12, 31, 15, 30, tzinfo=timezone.utc)
    assert scheduling.upcoming("off", "09:00", base=base) == []
    assert scheduling.upcoming("daily", "09:00", base=base, limit=1) == ["2025-01-01T01:00:00.000Z"]
    assert scheduling.upcoming("interval", "12", base=base, limit=1) == ["2025-01-01T03:30:00.000Z"]


def test_dated_plan_can_start_today_after_one_slot_has_passed():
    options = dict(dates=["2024-02-29"], times=["09:00", "17:00"])
    base = datetime.fromisoformat("2024-02-29T09:05:00+08:00")
    assert scheduling.upcoming("dates", "09:00", options, base=base) == ["2024-02-29T09:00:00.000Z"]
    assert scheduling.upcoming("dates", "09:00", options, base=base + timedelta(hours=8)) == []


@pytest.fixture
def plan(env):
    client, engine = env
    csrf = login(client)
    assert post(client, "/api/keywords", {"keywords": "floor lamp"}, csrf).is_success
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    return client, engine, csrf, f"/api/keywords/{kid}"


def test_preview_save_pause_resume_and_edit_do_not_leak_old_options(plan):
    client, _, csrf, path = plan
    day = datetime.now(timezone.utc).date() + timedelta(days=7)
    first, second = day.isoformat(), (day + timedelta(days=3)).isoformat()
    options = dict(dates=[second, "2024-02-29", first, first], times=["17:00", "09:00"])
    payload = dict(schedule_kind="dates", schedule_value="09:00", schedule_options=options)
    preview = post(client, "/api/schedule/preview", payload, csrf).json()["upcoming"]
    assert preview == [first+"T01:00:00.000Z", first+"T09:00:00.000Z", second+"T01:00:00.000Z"]
    assert client.get("/api/state").json()["keywords"][0]["schedule_kind"] == "off"
    assert post(client, path, payload, csrf).json()["next_run_at"] == preview[0]
    assert client.get("/api/browser/local-status").json()["next_run_at"] == preview[0]
    assert post(client, path, dict(enabled=False), csrf).is_success
    paused = client.get("/api/state").json()["keywords"][0]
    assert not paused["enabled"] and paused["next_run_at"] is None
    assert paused["schedule_options"]["times"] == ["09:00", "17:00"]
    assert client.get("/api/browser/local-status").json()["next_run_at"] is None
    assert post(client, path, dict(enabled=True), csrf).json()["next_run_at"] == preview[0]
    assert post(client, path, dict(schedule_kind="daily", schedule_value="06:15"), csrf).is_success
    daily = client.get("/api/state").json()["keywords"][0]
    assert daily["next_run_at"].endswith("T22:15:00.000Z")
    assert "dates" not in (daily["schedule_options"] or {})


def test_invalid_preview_and_save_leave_existing_schedule_intact(plan):
    client, _, csrf, path = plan
    assert post(client, path, dict(schedule_kind="daily", schedule_value="06:15"), csrf).is_success
    before = client.get("/api/state").json()["keywords"]
    start = datetime.now(timezone.utc).date()
    too_many_dates = [(start + timedelta(days=offset)).isoformat() for offset in range(1, 62)]
    for kind, options in [
        ("weekly", {"weekdays": []}), ("weekly", {"weekdays": [0, 8]}),
        ("monthly", {"monthdays": [32]}), ("dates", {"dates": ["2027-02-29"]}),
        ("dates", {"dates": ["2024-02-29"]}), ("dates", {"dates": too_many_dates}),
        ("daily", {"times": ["24:00"]}),
        ("daily", {"times": ["01:00", "02:00", "03:00", "04:00", "05:00"]}),
    ]:
        payload = dict(schedule_kind=kind, schedule_value="09:00",
                       schedule_options={"times": ["09:00"], **options})
        for url in ("/api/schedule/preview", path):
            response = post(client, url, payload, csrf)
            assert response.status_code == 400, (url, payload, response.text)
    assert client.get("/api/state").json()["keywords"] == before


def test_offline_dates_catch_up_once_then_finish_and_archive(plan):
    client, engine, csrf, path = plan
    # Recreate a client coming online after all four planned slots were missed.
    with engine.begin() as conn:
        conn.execute(update(db.keywords).values(
            schedule_kind="dates", schedule_value="09:00", next_run_at="2024-02-28T01:00:00.000Z",
            schedule_options=dict(dates=["2024-02-28", "2024-02-29"], times=["09:00", "17:00"])))
    assert client.get("/api/browser/local-status").json()["ready"]
    params = {"client_id": "calendar-local-browser-0001", "scheduled_only": True}
    result = post(client, "/api/browser/next", params, csrf).json()
    assert result["action"] == "read" and result["keyword"] == "floor lamp"
    state = client.get("/api/state").json()
    assert state["keywords"][0]["next_run_at"] is None
    assert state["runs"][0]["source"] == "scheduled"
    assert post(client, "/api/runs/"+result["run_id"], {"action": "cancel"}, csrf).is_success
    Worker(engine).schedules()
    assert post(client, "/api/browser/next", params, csrf).json()["action"] == "idle"
    assert not client.get("/api/browser/local-status").json()["ready"]
    assert post(client, path, {"action": "delete"}, csrf).is_success
    assert post(client, "/api/keywords", {"keywords": "FLOOR LAMP"}, csrf).is_success
    key, = client.get("/api/state").json()["keywords"]
    assert key["id"] == state["keywords"][0]["id"] and key["schedule_kind"] == "off"
    assert key["next_run_at"] is None and not key["schedule_options"]


def test_manual_collection_does_not_consume_a_one_time_slot(plan):
    client, engine, csrf, _ = plan
    manual = post(client, "/api/search", {"keyword": "floor lamp"}, csrf).json()["run_ids"][0]
    slot = "2024-02-29T01:00:00.000Z"
    with engine.begin() as conn:
        conn.execute(update(db.keywords).values(
            schedule_kind="dates", schedule_value="09:00", next_run_at=slot,
            schedule_options=dict(dates=["2024-02-29"], times=["09:00"])))
    Worker(engine).schedules()
    assert client.get("/api/browser/local-status").json()["next_run_at"] == slot
    assert post(client, "/api/runs/"+manual, {"action": "cancel"}, csrf).is_success
    Worker(engine).schedules()
    state = client.get("/api/state").json()
    assert state["keywords"][0]["next_run_at"] is None
    assert [(run["source"], run["status"]) for run in state["runs"] if run["id"] != manual] == [
        ("scheduled", "queued")]


def test_worker_advances_weekly_plan_without_creating_duplicate_runs(plan):
    client, engine, csrf, path = plan
    payload = dict(schedule_kind="weekly", schedule_value="09:00",
                   schedule_options=dict(weekdays=[1, 3, 5], times=["09:00", "17:00"]))
    assert post(client, path, payload, csrf).is_success
    with engine.begin() as conn:
        conn.execute(update(db.keywords).values(next_run_at="2024-03-01T01:00:00.000Z"))
    Worker(engine).schedules()
    Worker(engine).schedules()
    state = client.get("/api/state").json()
    assert [run["source"] for run in state["runs"]] == ["scheduled"]
    stamp = state["keywords"][0]["next_run_at"]
    next_local = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8)))
    assert next_local.isoweekday() in [1, 3, 5] and next_local.hour in [9, 17]


def test_upgrade_keeps_existing_daily_schedule_and_is_idempotent(tmp_path):
    engine = db.make_engine(f"sqlite:///{tmp_path / 'legacy.sqlite'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("""CREATE TABLE keywords (id INTEGER PRIMARY KEY, owner_id TEXT, keyword TEXT,
            normalized TEXT, enabled BOOLEAN, schedule_kind TEXT, schedule_value TEXT, next_run_at TEXT, created_at TEXT)""")
        conn.exec_driver_sql("""INSERT INTO keywords VALUES
            (1,'user','bed','bed',1,'daily','17:00','2027-01-01T09:00:00.000Z','2026-01-01T00:00:00.000Z')""")
    db.initialize(engine)
    db.initialize(engine)
    with engine.connect() as conn:
        saved = conn.execute(select(db.keywords)).mappings().one()
        assert saved["schedule_kind"] == "daily" and saved["schedule_value"] == "17:00"
        assert saved["next_run_at"] == "2027-01-01T09:00:00.000Z" and not saved["schedule_options"]
    engine.dispose()
