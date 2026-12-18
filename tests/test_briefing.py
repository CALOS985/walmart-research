"""Daily brief, private rules and notification acknowledgements over local fixtures."""
import json

from sqlalchemy import event, select

from service import agent, briefing as b, database as db, research as r, voc
from test_agent_context import c
from test_server import env, create_user, login, page, post
from test_watch import HOST, BUSINESS, freeze_reporting_day, stamp, capture, save

PATH = "/api/briefing"


def daily(client, **options):
    result = client.get(PATH, params=options)
    assert result.status_code == 200, result.text
    return result.json()


def change(client, csrf, action, **options):
    result = post(client, PATH, dict(action=action, **options), csrf)
    assert result.status_code == 200, result.text
    return result.json()


def _sample(reverse=False, **changes):
    p = page(maximum=1, ids=("101", "103", "104", "102"), **changes)
    p["rows"][0].update(price=90 if reverse else 100, order_limit=80 if reverse else 100)
    p["rows"][2].update(review_count=10)
    p["rows"][3].update(review_count=2)
    if not reverse:
        p["rows"][0], p["rows"][1] = p["rows"][1], p["rows"][0]
    return p


def test_real_sources_private_rules_read_and_erase(env):
    client, engine = env
    assert client.get(PATH).status_code == 401
    token = login(client)
    create_user(client, token, "another")
    assert post(client, PATH, {"action": "read"}).status_code == 403
    assert daily(client)["events"] == []
    save(client, token, "101", "rival", name="Competitor", group="竞品", note="私人备注")
    save(client, token, "103", "mine", group="自家")
    first = capture(client, token, -1, _sample())[0]
    last = capture(client, token, 0, _sample(True))[0]
    result = daily(client)
    assert result["metrics"] == dict(samples=1, keywords=1, watched=2, reports=0, risk=2, opportunity=1)
    assert {e["type"] for e in result["events"]} == {"price", "stock", "opportunity"}
    rules = dict(result["rules"], rank_limit=1)
    data = change(client, token, "rules", rules=rules)
    assert daily(client) == data
    events = {e["type"]: e for e in data["events"]}
    assert data["groups"] == sorted(["竞品", "自家"])
    assert data["unread"] == data["today_unread"] == 4
    assert client.get(PATH + "/unread").json() == {"unread": 4}
    assert events["rank"]["run_id"] == last and events["rank"]["previous_id"] == first
    assert events["rank"]["before"] == 1 and events["rank"]["after"] == 2
    assert events["rank"]["scope"] == HOST + "|best_seller|90060"
    assert events["stock"]["before"] == 100 and events["stock"]["after"] == 80
    assert events["price"]["after"] == 90 and "待核实" in events["price"]["title"]
    assert events["opportunity"]["item_id"] == "104" and events["opportunity"]["after"] == 3
    assert "私人备注" not in str(data)
    rid = events["rank"]["id"]
    assert change(client, token, "read", id=rid)["unread"] == 3
    assert daily(client, days=7)["today_unread"] == 3
    ids = [e["id"] for e in data["events"]]
    assert change(client, token, "read_all", ids=ids)["unread"] == 0
    assert change(client, token, "unread", id=rid, days=7)["today_unread"] == 1
    assert daily(client)["unread"] == 1
    assert change(client, token, "rules", rules=dict(rules, group="竞品"))["metrics"]["watched"] == 1
    assert {e["item_id"] for e in daily(client)["events"]} == {"101"}
    assert change(client, token, "rules", rules=dict(rules, group="自家"))["unread"] == 1
    assert change(client, token, "rules", rules=dict(rules, enabled=[]))["events"] == []
    assert change(client, token, "rules", rules=rules)["unread"] == 1
    other = login(client, "another")
    assert daily(client)["rules"] == b.DEFAULTS and daily(client)["events"] == []
    assert post(client, PATH, {"action": "read", "id": rid, "owner_id": "admin"}, other).status_code == 404
    login(client)
    assert daily(client)["unread"] == 1
    with engine.begin() as conn:
        uid = conn.scalar(select(db.users.c.id).where(db.users.c.username == "admin"))
        db.clear_research_data(conn, uid)
        assert b.summary(conn, uid)["rules"] == b.DEFAULTS
        assert b.unread(conn, uid) == 0


def test_calendar_boundaries_rank_safety_and_inputs(env):
    client, _ = env
    token = login(client)
    save(client, token, "103", "mine")
    change(client, token, "rules", rules=dict(b.DEFAULTS, rank_limit=1, enabled=["rank"]))
    capture(client, token, -24*7, _sample(True))
    capture(client, token, -24*6, _sample())
    capture(client, token, 0, _sample(True, postal="10001"), _sample(True, host=BUSINESS),
            _sample(True, postal=None), dict(_sample(True), max_page=2))
    ad = _sample(True)
    ad["rows"][1]["sponsored"] = True
    capture(client, token, 1, ad)
    capture(client, token, 24, _sample())
    assert daily(client)["events"] == []
    week = daily(client, days=7, end_date="2024-06-25")
    assert (week["start_date"], week["end_date"]) == ("2024-06-19", "2024-06-25")
    assert week["metrics"]["samples"] == 5 and week["events"] == []
    assert daily(client, end_date="2024-06-19")["metrics"]["samples"] == 1
    for day in ("2024-06-26", "2024-02-31", "20240624", "1969-12-31", "x"):
        assert client.get(PATH, params=dict(end_date=day)).status_code == 400
    assert client.get(PATH, params=dict(days=2)).status_code == 400
    for invalid in (None, {}, True, "string", dict(b.DEFAULTS, stock_drop=True),
                    dict(b.DEFAULTS, bad_rate=0), dict(b.DEFAULTS, low_reviews=100001),
                    dict(b.DEFAULTS, enabled=["invalid"]), dict(b.DEFAULTS, group="other"),
                    dict(b.DEFAULTS, enabled=["price", "price"])):
        assert post(client, PATH, dict(action="rules", rules=invalid), token).status_code == 400
    for action in ("unknown", "read", "read_all"):
        assert post(client, PATH, dict(action=action), token).status_code == 400


def test_inventory_backfills_use_actual_time_and_not_cross_zip(env):
    client, engine = env
    token = login(client)
    save(client, token, "101", "mine")
    rid = capture(client, token, -72, page(maximum=1))[0]
    with engine.begin() as conn:
        user = conn.scalar(select(db.users.c.id).where(db.users.c.username == "admin"))
        for hour, value, postal in [(-24, 100, "90060"), (-1, 20, "10001"), (0, 70, "90060"), (2, 0, "10001")]:
            detail = dict(kind="product", zip_code=postal, row=dict(item_id="101", order_limit=value))
            assert r.save_observation_detail(conn, user, rid, "90060", detail,
                inventory_backfill=True, refresh_existing=True, observed_at=stamp(hour)) == 1
    alert, old = daily(client)["events"]
    assert alert["zip_code"] == "10001" and alert["at"] == stamp(2) and alert["after"] == 0
    assert alert["scope"] == HOST + "|best_seller|90060"
    assert alert["before"] == 20 and alert["previous_at"] == stamp(-1)
    assert old["zip_code"] == "90060" and old["at"] == stamp(0) and old["after"] == 70
    assert old["before"] == 100 and old["previous_at"] == stamp(-24)
    assert not daily(client, end_date="2024-06-24")["events"]


def test_report_window_ai_preview_and_read_only(c, monkeypatch):
    monkeypatch.setattr(voc, "now", lambda: stamp(3))
    def report(iid, stars):
        data = [dict(id=str(i), date="2024-06-01", rating=star, text="Leaked body", author="secret")
                for i, star in enumerate(stars)]
        data.append(dict(id="old", date="2024-05-26", rating=1, text="Older complaint"))
        return voc.import_files(c, "owner", {"item_id": iid, "files": [
            {"name": "report.json", "content": json.dumps(data)}]})["id"]
    rid = report("101", [1, 2, 3, 5, 5])
    report("102", [1, 1, 1, 1])
    report("103", [1, 3, 3, 5, 5])
    sql = []
    event.listen(c, "before_cursor_execute", lambda conn, cur, statement, *args: sql.append(statement))
    d = b.summary(c, "owner", 7, "2024-06-25")
    assert d["metrics"]["reports"] == 3
    e, = d["events"]
    assert e["type"] == "voc" and e["report_id"] == rid and e["after"] == 40
    assert b.summary(c, "another")["events"] == []
    selection = dict(kind="briefing", id="current", text="malicious", selection=dict(days=7, end_date=d["end_date"]))
    preview = agent.preview(c, "owner", selection)
    assert preview["url"] == "/briefing" and preview["selection"] == selection["selection"]
    assert "40%" in preview["text"] and len(preview["text"]) <= 5000
    assert not any(phrase in str(preview) + str(d) for phrase in ("secret", "Leaked", "malicious"))
    assert all(query.lstrip().startswith("SELECT") for query in sql)


def test_no_watch_opportunities_and_bounded_inbox(env, monkeypatch):
    client, _ = env
    token = login(client)
    monkeypatch.setattr(b, "LIMIT", 2)
    snapshot = page(maximum=1, ids=("101", "103", "104", "105", "106", "107"))
    for row in snapshot["rows"]:
        row["review_count"] = 0
    capture(client, token, 2, snapshot)
    summary = daily(client)
    assert len(summary["events"]) == 2 and summary["unread"] == 2
    assert summary["metrics"]["opportunity"] == 2
    assert any("最多 2 条" in note for note in summary["notes"])
    assert summary["events"] == daily(client)["events"]
