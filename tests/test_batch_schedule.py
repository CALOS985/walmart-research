"""Batch changes use one plan and stay within the signed-in account."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select

from service import auth, database as db
from test_server import create_user, env, login, page, post


ROUTE = "/api/keywords/schedule"
DAILY = dict(schedule_kind="daily", schedule_value="07:00")


def keywords(client):
    return client.get("/api/state").json()["keywords"]


@pytest.fixture
def selection(env):
    client, _ = env
    csrf = login(client)
    assert post(client, "/api/keywords", {"keywords": "desk\nchair\nlamp"}, csrf).is_success
    first, second, other = keywords(client)
    assert post(client, f"/api/keywords/{second['id']}", dict(enabled=False), csrf).is_success
    assert post(client, f"/api/keywords/{other['id']}", DAILY, csrf).is_success
    return client, csrf, dict(keyword_ids=[second["id"], first["id"]],
                              created_at=[second["created_at"], first["created_at"]])


def test_batch_respects_unselected_and_paused_and_can_resume(selection):
    client, csrf, batch = selection
    other = keywords(client)[-1]
    weekly = dict(schedule_kind="weekly", schedule_options=dict(weekdays=[5, 1], times=["17:00", "09:00"]))
    result = post(client, ROUTE, {**batch, **weekly}, csrf).json()
    active, paused, untouched = keywords(client)
    assert untouched == other
    assert result == dict(ok=True, updated=2, paused=1, resumed=0, next_run_at=active["next_run_at"])
    assert active["enabled"] and active["next_run_at"] > auth.now()
    assert not paused["enabled"] and paused["next_run_at"] is None
    assert active["schedule_options"] == paused["schedule_options"] == dict(
        weekdays=[1, 5], times=["09:00", "17:00"])

    date = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat()
    dated = dict(schedule_kind="dates", schedule_value="09:00", schedule_options=dict(dates=[date]))
    result = post(client, ROUTE, {**batch, **dated, "resume_paused": True}, csrf).json()
    assert result == dict(ok=True, updated=2, paused=0, resumed=1, next_run_at=date+"T01:00:00.000Z")
    active, resumed, untouched = keywords(client)
    assert active["enabled"] and resumed["enabled"] and untouched == other
    assert active["next_run_at"] == resumed["next_run_at"] == result["next_run_at"]
    assert resumed["schedule_options"] == dict(dates=[date], times=["09:00"])


def test_all_paused_and_manual_mode_never_start_unrequested_runs(selection):
    client, csrf, batch = selection
    monthly = dict(schedule_kind="monthly", schedule_options=dict(monthdays=[0], times=["09:00"]))
    paused = post(client, ROUTE, {**monthly, "keyword_ids": batch["keyword_ids"][:1]}, csrf).json()
    assert paused == dict(ok=True, updated=1, resumed=0, paused=1, next_run_at=None)
    assert keywords(client)[1]["schedule_options"]["monthdays"] == [0]
    result = post(client, ROUTE, {**batch, "schedule_kind": "off", "resume_paused": True}, csrf).json()
    assert result == dict(ok=True, updated=2, resumed=0, paused=1, next_run_at=None)
    selected = keywords(client)[:2]
    assert [k["enabled"] for k in selected] == [True, False]
    assert all(k["schedule_kind"] == "off" and k["schedule_options"] is None
               and k["next_run_at"] is None for k in selected)
    assert not client.get("/api/state").json()["runs"]


def test_invalid_selection_or_plan_never_partially_updates(selection):
    client, csrf, batch = selection
    before = keywords(client)
    a, b = batch["keyword_ids"]
    assert post(client, ROUTE, {**batch, **DAILY}).status_code == 403
    for ids in (None, [], str(a), [a, a], [True], [a, 0], [b, 2**64], [a, [b]], list(range(1, 1002))):
        assert post(client, ROUTE, {**DAILY, "keyword_ids": ids}, csrf).status_code == 400
    for invalid in [dict(resume_paused=1), dict(created_at=[]), dict(created_at=[None, None]),
                    dict(schedule_kind="weekly"), dict(schedule_kind="archived"), dict(schedule_value="28:00")]:
        assert post(client, ROUTE, {**DAILY, **batch, **invalid}, csrf).status_code == 400
    changed = {**batch, **DAILY, "created_at": [batch["created_at"][0], "stale"]}
    assert post(client, ROUTE, changed, csrf).status_code == 409
    assert post(client, ROUTE, {**DAILY, "keyword_ids": [b, 999999]}, csrf).status_code == 404
    assert keywords(client) == before


def test_other_accounts_and_archived_keywords_reject_entire_batch(selection):
    client, csrf, batch = selection
    create_user(client, csrf, "other")
    own_id = batch["keyword_ids"][0]
    assert post(client, "/api/pages/import", {"pages": [page(maximum=1)]}, csrf).is_success
    archived = keywords(client)[-1]["id"]
    assert post(client, f"/api/keywords/{archived}", {"action": "delete"}, csrf).is_success
    before = keywords(client)
    assert post(client, ROUTE, {**DAILY, "keyword_ids": [own_id, archived]}, csrf).status_code == 404
    assert keywords(client) == before
    other = login(client, "other")
    assert post(client, "/api/keywords", {"keywords": "table"}, other).is_success
    theirs = keywords(client)
    payload = {**DAILY, "keyword_ids": [theirs[0]["id"], own_id], "resume_paused": True}
    assert post(client, ROUTE, payload, other).status_code == 404
    assert keywords(client) == theirs
    login(client)
    assert keywords(client) == before


def test_select_all_at_account_limit_uses_one_update_and_one_due_time(env):
    client, engine = env
    csrf = login(client)
    with engine.begin() as conn:
        uid = conn.execute(select(db.users.c.id)).scalar_one()
        conn.execute(db.keywords.insert(), [
            dict(owner_id=uid, keyword=str(n), normalized=str(n), enabled=True, schedule_kind="off",
                 schedule_value="09:00", created_at=auth.now()) for n in range(1000)])
    keys = keywords(client)
    payload = dict(keyword_ids=[k["id"] for k in keys], created_at=[k["created_at"] for k in keys],
                   schedule_kind="interval", schedule_value="3")
    updates = []

    @event.listens_for(engine, "before_cursor_execute")
    def track_writes(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE keywords"):
            updates.append(statement)

    result = post(client, ROUTE, payload, csrf).json()
    assert result["updated"] == 1000 and len(updates) == 1
    assert result["next_run_at"] > auth.now()
    assert {k["next_run_at"] for k in keywords(client)} == {result["next_run_at"]}
