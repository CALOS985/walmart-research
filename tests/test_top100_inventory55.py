"""Manual TOP100 stock collection. All pages and times are local fixtures."""
from service import top100
from test_server import env, login, post, create_user
from test_top100 import CLIENT


def exercise(client, csrf):
    def send(path, payload, expected=200):
        reply = post(client, path, payload, csrf)
        assert reply.status_code == expected, reply.text
        return reply.json()

    def work():
        return send("/api/browser/next", {"client_id": CLIENT, "top100": True})["reads"][0]

    def submit(data, status="ready"):
        item = work()
        return send("/api/browser/top100-results", {"client_id": CLIENT, "run_id": item["run_id"],
            "results": [dict(seq=item["seq"], url=item["url"], status=status, data=data)]})

    def start(n=2):
        rid = send("/api/top100/jobs", {"url": top100.DEFAULT_URL, "workers": 1})["id"]
        response = submit(dict(page=1, maxPage=1, actualZip="90060", actualSort="best_seller",
                               items=[dict(itemId=str(101+i), title=f"Table {i}", price=10) for i in range(n)]))
        assert response["action"] == "finished"
        return "/api/top100/jobs/" + rid

    return start, send, submit, work


def test_stock_refresh_zero_cross_zip_stale_and_failed_reads(env, monkeypatch):
    client, _ = env
    start, send, submit, work = exercise(client, login(client))
    stamp = ["2026-02-01T04:00:00.000Z"]
    monkeypatch.setattr(top100, "now", lambda: stamp[0])
    path = start()
    read = lambda: client.get(path).json()["rows"][0]
    selected = dict(action="inventory", mode="selected", scope="first", item_ids=["101"])
    assert send(path, selected)["inventory"]["total"] == 1
    submit(dict(itemId="101", actualZip="90060", orderLimit=0))
    original = read()
    assert original["orderLimitAt"] == stamp[0] and original["orderLimit"] == 0
    assert original["orderLimitDelta"] is None
    stamp[0] = "2026-02-02T03:59:00.000Z"
    send(path, dict(action="inventory", mode="stale"), 400)
    stamp[0] = "2026-02-02T04:00:00.000Z"
    assert send(path, dict(action="inventory", mode="stale"))["inventory"]["total"] == 1
    assert work()["item_id"] == "101"
    submit(dict(itemId="101", actualZip="95829", orderLimit=24))
    second = read()
    assert second["orderLimitDelta"] == 24 and second["previousOrderLimit"] == 0
    assert second["orderLimitZip"] == "95829" and second["previousOrderLimitZip"] == "90060"
    assert second["previousOrderLimitAt"] == original["orderLimitAt"]
    assert second["price"] == original["price"] and second["detail"] == "pending"
    stamp[0] = "2026-02-02T04:01:00.000Z"
    send(path, selected)
    submit(dict(itemId="101", actualZip="95829"))
    assert read()["orderLimitAt"] == second["orderLimitAt"] and read()["inventoryStatus"] == "not_exposed"
    assert "保留原有" in client.get(path).json()["inventory"]["message"]
    send(path, dict(action="inventory", mode="stale", stale_hours=72))
    submit(None, "error")
    submit(None, "error")
    assert read()["inventoryStatus"] == "failed" and read()["orderLimit"] == 24
    send(path, selected)
    send(path, {"action": "stop"})
    assert read()["orderLimitAt"] == second["orderLimitAt"]
    assert "保留原有" in client.get(path).json()["inventory"]["message"]
    send(path, selected)
    submit(dict(itemId="101", orderLimit=4))
    third = read()
    assert third["orderLimitDelta"] == -20 and third["previousOrderLimitAt"] == second["orderLimitAt"]
    assert third["inventoryStatus"] == "available" and "inventoryError" not in third
    stamp[0] = "2026-02-02T06:01:00.000Z"
    send(path, dict(action="inventory", mode="stale", stale_hours=2))
    submit(dict(itemId="101", orderLimit=4))
    assert read()["orderLimitDelta"] == 0


def test_stock_refresh_scope_and_ownership(env):
    client, _ = env
    csrf = login(client)
    create_user(client, csrf, "inventory_other")
    start, send, submit, work = exercise(client, csrf)
    path = start(101)
    selected = dict(action="inventory", mode="selected", scope="first", item_ids=["101"])
    for invalid in ({"item_ids": []}, {"item_ids": ["101", "999"]}, {"item_ids": ["201"]},
                    {"item_ids": [True]}, {"stale_hours": 0}, {"stale_hours": True}, {"mode": "other"}):
        send(path, {**selected, **invalid}, 400)
    assert send(path, {**selected, "item_ids": ["101", "101"]})["inventory"]["total"] == 1
    submit(dict(itemId="101", orderLimit=24, actualZip="01234"))
    second = start()
    send(second, selected)
    submit(dict(itemId="101", orderLimit=8, actualZip="01234"))
    assert client.get(second).json()["rows"][0]["orderLimitDelta"] == -16
    assert client.get(path).json()["rows"][0]["orderLimit"] == 24
    alt_start, alt_send, alt_submit, _ = exercise(client, login(client, "inventory_other"))
    alt_send(path, selected, 404)
    third = alt_start()
    alt_send(third, selected)
    alt_submit(dict(itemId="101", orderLimit=33, actualZip="01234"))
    assert client.get(third).json()["rows"][0]["previousOrderLimit"] is None
