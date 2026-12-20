"""Check that the offline example can be opened and traced back to its seeded observations."""
from unittest.mock import Mock

from sqlalchemy import select

from examples.demo_seed import seed
from service import agent_channels, database as db
from test_server import env, login


def test_demo_report_matches_imported_observations(env, monkeypatch):
    client, engine = env
    offline = Mock(side_effect=AssertionError("The demo must never call an AI channel"))
    monkeypatch.setattr(agent_channels, "complete", offline)
    with engine.begin() as c:
        user = dict(c.execute(select(db.users).where(db.users.c.username == "admin")).mappings().one())
        user["settings"] = {**user["settings"], "zip_code": "10001", "fetch_inventory": True}
        seed(c, user)
    login(client)
    entry, = client.get("/api/reports").json()["items"]
    report = client.get("/api/reports", params={"id": entry["id"]}).json()
    assert "模拟报告" in report["model"]
    source, = report["sources"]
    assert source["id"] == "100001" and source["kind"] == "product"
    price, rank = source["charts"][:2]
    assert len(price["values"]) == len(rank["values"]) == 14
    for day, amount, position in [(1, 329.99, 11), (10, 329.99, 4), (11, 299.99, 5), (14, 299.99, 1)]:
        assert price["values"][day - 1] == amount and rank["values"][day - 1] == position
        assert f"| 第 {day} 次 | ${amount:.2f} | 第 {position} 名 |" in report["answer"]
    offline.assert_not_called()
