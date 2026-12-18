from types import SimpleNamespace
from uuid import uuid4

from service import top100
from test_server import env, login, create_user, post

CLIENT = "test-top100-client-0001"


def test_top100_presets_and_batch_start_retry(env):
    client, _ = env
    csrf = login(client)
    presets = client.get("/api/top100/jobs").json()["presets"]
    assert len(presets) == len({p["url"] for p in presets}) == len({p["name"] for p in presets}) == 20
    for preset in presets:
        response = client.get("/api/top100/preview", params={"url": preset["url"] + "&page=2#listing"})
        assert response.json() == preset
    baby = next(p for p in presets if p["name"] == "top-100-baby")
    assert baby["url"] == "https://www.walmart.com/shop/top-100-baby?sort=best_seller"
    assert client.get("/api/top100/preview", params={"url": baby["url"].replace("baby", "other")}).status_code == 400
    payload = {"url": baby["url"], "request_id": "ea2eab9c-61cd-4477-8c77-1cdf062b3601"}
    first = post(client, "/api/top100/jobs", payload, csrf).json()
    retry = post(client, "/api/top100/jobs", payload, csrf).json()
    assert first["id"] == retry["id"] == payload["request_id"]
    assert retry["name"] == "top-100-baby" and "rows" not in retry
    assert post(client, "/api/top100/jobs", {**payload, "workers": 1}, csrf).status_code == 400
    assert len(client.get("/api/top100/jobs").json()["runs"]) == 1


def test_top100_personal_presets_are_private_and_named_in_saved_jobs(env):
    client, _ = env
    jobs_path = "/api/top100/jobs"
    presets_path = "/api/top100/presets"
    assert client.get(jobs_path).status_code == 401
    owner = login(client)
    create_user(client, owner, "other_presets")
    url = "https://www.walmart.com/browse/home/123?sort=best_seller"
    named = {"name": "我的家居榜", "url": url}
    assert post(client, presets_path, {**named, "url": "https://example.com/browse/home"}, owner).status_code == 400
    assert post(client, presets_path, {**named, "url": top100.DEFAULT_URL}, owner).status_code == 400
    saved = post(client, presets_path, {**named, "url": url+"&page=2#results"}, owner)
    assert saved.status_code == 200, saved.text
    entry, = saved.json()["personal_presets"]
    assert entry == {"id": entry["id"], **named}
    assert post(client, presets_path, named, owner).status_code == 400
    assert client.get(jobs_path).json()["personal_presets"] == [entry]
    assert client.get("/api/top100/preview", params={"url": url}).json() == named

    other = login(client, "other_presets")
    assert client.get(jobs_path).json()["personal_presets"] == []
    assert client.get("/api/top100/preview", params={"url": url}).json()["name"] != named["name"]
    edit_path = presets_path + "/" + entry["id"]
    assert post(client, edit_path, {**named, "name": "他人修改"}, other).status_code == 404
    assert post(client, edit_path, {"action": "delete"}, other).status_code == 404
    theirs = post(client, presets_path, {**named, "name": "另一个账号的榜单"}, other).json()["personal_presets"]
    assert theirs[0]["id"] != entry["id"]

    owner = login(client)
    assert client.get(jobs_path).json()["personal_presets"] == [entry]
    renamed = "家居榜 / 每日"
    assert post(client, edit_path, {**named, "name": renamed}, owner).json()["personal_presets"][0]["name"] == renamed
    batch_path = "/api/top100/batch"
    batch_args = {"batch_id": str(uuid4()), "holder": str(uuid4())}
    batch = post(client, batch_path, {**batch_args, "action": "create", "urls": [url]}, owner).json()["batch"]
    assert batch["entries"][0]["name"] == renamed
    assert post(client, edit_path, {"action": "delete"}, owner).json() == {"personal_presets": []}
    run_id = batch["entries"][0]["id"]
    assert post(client, batch_path, {**batch_args, "action": "prepare", "entry_id": run_id}, owner).status_code == 200
    run = client.get(f"{jobs_path}/{run_id}").json()
    assert run["name"] == renamed and run["export_name"] == top100.listing_name(url)
    assert client.get(jobs_path).json()["presets"] == top100.PRESETS
    login(client, "other_presets")
    assert client.get(jobs_path).json()["personal_presets"] == theirs
    assert client.get(batch_path).json() == {"batch": None}


def test_top100_list_details_retry_and_owner(env):
    client, _ = env
    csrf = login(client)

    def send(path, payload):
        response = post(client, "/api/" + path, payload, csrf)
        assert response.status_code == 200, response.text
        return response.json()

    def next_job():
        return send("browser/next", {"client_id": CLIENT, "top100": True})

    def submit(job, results):
        return send("browser/top100-results", {"client_id": CLIENT, "run_id": job["run_id"], "results": results})

    def read(work, data, status="ready"):
        return dict(seq=work["seq"], status=status, url=work["url"], data=data)

    def item(iid):
        return dict(itemId=iid, title="Product "+iid, image="https://i5.walmartimages.com/a.jpg",
                    priceText="$19.99", orderLimit=2 if iid == "111" else None)

    assert post(client,"/api/top100/jobs",{"url":"https://example.com/shop/deals/top100"},csrf).status_code==400
    started = send("top100/jobs", {"url": top100.DEFAULT_URL+"&page=7", "workers": 2, "detail_enabled": True})
    rid = started["id"]
    assert started["url"] == top100.DEFAULT_URL
    assert post(client,"/api/top100/jobs",{"url":top100.DEFAULT_URL},csrf).status_code==400
    first = next_job()
    work = first["reads"][0]
    paused = submit(first,[read(work,None,"blocked")])
    assert paused["action"] == "paused" and paused["focus"]["slot"] == 1
    resumed = send("browser/top100-resume", {"client_id": CLIENT, "run_id": rid})
    assert resumed["action"] == "batch"
    data = read(work, dict(page=1,maxPage=2,items=[item("111"),item("222")]))
    updated = submit(first,[data])
    assert updated["reads"][0]["page"] == 2
    assert submit(first,[data])["reads"] == updated["reads"]
    second = submit(updated,[read(updated["reads"][0], dict(page=2,maxPage=2,items=[item("222"),item("333")]))])
    assert [w["slot"] for w in second["reads"]] == [1,2]
    assert [w["item_id"] for w in second["reads"]] == ["111","222"]
    w0,w1 = second["reads"]
    payload = [{**read(w0, dict(itemId="111",brand="Brand 111",salesCount="10K+",cartCount="200+",orderLimit=250)),
                "url":"https://www.walmart.com/ip/a-product/111"}, read(w1,None,"error")]
    second = submit(second,payload)
    third = submit(second,[read(w, dict(itemId="333",brand="Brand 333",orderLimit=0)) if w["item_id"]=="333" else read(w,None,"error")
                           for w in second["reads"]])
    assert third["action"] == "finished" and third["status"] == "partial"
    snapshot = client.get(f"/api/top100/jobs/{rid}").json()
    assert [(row["rank"],row["itemId"],row["page"],row["detail"]) for row in snapshot["rows"]] == [
        (1,"111",1,"ok"),(2,"222",1,"failed"),(3,"333",2,"ok")]
    assert snapshot["rows"][0]["brand"] == "Brand 111" and snapshot["rows"][0]["priceText"] == "$19.99"
    assert [row["orderLimit"] for row in snapshot["rows"]] == [None, None, None]
    send(f"top100/jobs/{rid}",{"action":"retry"})
    retry = next_job()
    assert len(retry["reads"])==1 and retry["reads"][0]["item_id"]=="222"
    assert submit(retry,[read(retry["reads"][0],dict(itemId="222",brand="Recovered"))])["status"]=="completed"
    assert len(client.get("/api/top100/jobs").json()["runs"])==1
    assert client.get("/api/state").json()["keywords"]==[]
    create_user(client,csrf,"other_owner")
    other = login(client,"other_owner")
    assert client.get("/api/top100/jobs").json()["runs"]==[]
    assert client.get(f"/api/top100/jobs/{rid}").status_code==404
    assert post(client,f"/api/top100/jobs/{rid}",{"action":"delete"},other).status_code==404
    csrf = login(client)
    send(f"top100/jobs/{rid}",{"action":"delete"})
    assert client.get(f"/api/top100/jobs/{rid}").status_code==404


def test_top100_inventory_backfill_follows_scope_and_updates_the_saved_snapshot(env):
    from sqlalchemy import select, update
    from service import database as db

    client, engine = env
    csrf = login(client)
    jobs = "/api/top100/jobs"
    started = post(client, jobs, {"url": top100.DEFAULT_URL, "workers": 1}, csrf).json()
    snapshot_path = f"{jobs}/{started['id']}"

    def next_read():
        return post(client, "/api/browser/next", {"client_id": CLIENT, "top100": True}, csrf).json()["reads"][0]

    def submit(work, data, status="ready"):
        response = post(client, "/api/browser/top100-results", {
            "client_id": CLIENT, "run_id": started["id"],
            "results": [{"seq": work["seq"], "url": work["url"], "status": status, "data": data}],
        }, csrf)
        assert response.status_code == 200, response.text
        return response.json()

    rows = [dict(itemId=str(i), title=f"Product {i}", price=10, orderLimit=500) for i in range(1001, 1102)]
    assert started["detail_enabled"] is False
    result = submit(next_read(), dict(page=1, maxPage=1, actualZip="90060", actualSort="best_seller", items=rows))
    assert result["action"] == "finished"
    listing = client.get(snapshot_path).json()
    assert all(row["orderLimit"] is None and row["detail"] == "pending" for row in listing["rows"])

    # Keep existing zero counts and simulate a historical row without an inventory field.
    with engine.begin() as conn:
        items = db.top100_items
        saved = conn.execute(select(items).where(items.c.run_id == started["id"], items.c.rank.between(2, 100))).mappings().all()
        for row in saved:
            conn.execute(update(items).where(items.c.run_id == started["id"], items.c.item_id == row["item_id"])
                         .values(data={**row["data"], "orderLimit": 0}))
        first = listing["rows"][0]
        historical = {key: value for key, value in first.items() if key not in ("rank", "detail", "orderLimit")}
        conn.execute(update(items).where(items.c.run_id == started["id"], items.c.rank == 1).values(data=historical))

    queued = post(client, snapshot_path, {"action": "inventory", "scope": "first"}, csrf).json()
    assert queued["phase"] == "inventory" and queued["inventory"]["total"] == 1
    assert queued["quality"] == listing["quality"]
    assert post(client, snapshot_path, {"action": "inventory", "scope": "all"}, csrf).status_code == 400
    work = next_read()
    assert work["mode"] == "top100-detail" and work["item_id"] == "1001"
    completed = submit(work, dict(itemId="1001", actualZip="95829", price=100, orderLimit=250))
    assert completed["action"] == "finished"
    snapshot = client.get(snapshot_path).json()
    assert snapshot["status"] == listing["status"] and snapshot["created_at"] == listing["created_at"]
    assert snapshot["inventory"]["saved"] == 1 and snapshot["detail_ok"] == 0
    first = snapshot["rows"][0]
    assert (first["rank"], first["price"], first["orderLimit"], first["orderLimitZip"]) == (1, 10, 250, "95829")
    assert snapshot["rows"][1]["orderLimit"] == 0 and snapshot["rows"][-1]["orderLimit"] is None
    assert post(client, snapshot_path, {"action": "inventory", "scope": "first"}, csrf).status_code == 400

    queued = post(client, snapshot_path, {"action": "inventory", "scope": "all"}, csrf).json()
    assert queued["inventory"]["total"] == 1
    work = next_read()
    assert work["item_id"] == "1101"
    retry = submit(work, None, "error")["reads"][0]
    assert retry["item_id"] == work["item_id"] and retry["seq"] > work["seq"]
    assert submit(retry, None, "error")["action"] == "finished"
    snapshot = client.get(snapshot_path).json()
    assert snapshot["inventory"]["failed"] == 1 and snapshot["rows"][-1]["inventoryStatus"] == "failed"
    assert snapshot["status"] == listing["status"]


def test_top100_comparison_uses_the_same_observed_delivery_area(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    stamps = iter(f"2026-01-0{day}T00:00:00.000Z" for day in (1, 2, 3))
    stamp = ""
    monkeypatch.setattr(top100, "now", lambda: stamp)

    def collect(postal, items):
        nonlocal stamp
        stamp = next(stamps)
        run = post(client, "/api/top100/jobs", {"url": top100.DEFAULT_URL, "detail_enabled": False}, csrf).json()
        job = post(client, "/api/browser/next", {"client_id": CLIENT, "top100": True}, csrf).json()
        work = job["reads"][0]
        result = {"seq": work["seq"], "status": "ready", "url": work["url"],
                  "data": {"page": 1, "maxPage": 1, "actualSort": "best_seller", "actualZip": postal,
                           "items": [{"itemId": item, "title": "Product " + item} for item in items]}}
        assert post(client, "/api/browser/top100-results", {
            "client_id": CLIENT, "run_id": run["id"], "results": [result]}, csrf).status_code == 200
        return client.get(f"/api/top100/jobs/{run['id']}").json()

    earlier = collect("90060", ["101", "102"])
    assert collect("10001", ["102"])["comparison"] is None
    latest = collect("90060", ["103", "101"])
    assert latest["comparison"] == {"previous_at": earlier["created_at"], "ranks": {"101": 1, "102": 2}}


def test_top100_stop_keeps_partial_rows(env):
    client,_ = env
    csrf=login(client)
    draft=post(client,"/api/top100/jobs",{"url":top100.DEFAULT_URL,"detail_enabled":False},csrf).json()
    job=post(client,"/api/browser/next",{"client_id":CLIENT,"top100":True},csrf).json()
    work=job["reads"][0]
    payload=dict(client_id=CLIENT,run_id=draft["id"],results=[dict(seq=work["seq"],status="ready",url=work["url"],
        data=dict(page=1,maxPage=2,items=[dict(itemId="123",title="Saved product")]))])
    assert post(client,"/api/browser/top100-results",payload,csrf).status_code==200
    stopped=post(client,"/api/top100/jobs/"+draft["id"],{"action":"stop"},csrf).json()
    assert stopped["status"]=="cancelled" and stopped["rows"][0]["title"]=="Saved product"
    next_job=post(client,"/api/browser/next",{"client_id":CLIENT,"top100":True},csrf).json()
    assert next_job["action"]=="idle"


def test_batch_restores_after_eight_saved_and_retries_only_failed(env):
    client, _ = env
    csrf = login(client)
    batch_id, holder, other_holder = (str(uuid4()) for _ in range(3))
    path = "/api/top100/batch"

    def command(action, expected=200, **fields):
        answer = post(client, path, {"action": action, "batch_id": batch_id, "holder": holder, **fields}, csrf)
        assert answer.status_code == expected, answer.text
        return answer.json()

    urls = [entry["url"] for entry in top100.PRESETS]
    entries = command("create", urls=urls, detail_enabled=False)["batch"]["entries"]
    assert len(entries) == 20
    command("claim")
    command("claim", holder=other_holder, expected=400)

    def capture(entry, items):
        rid = entry["id"]
        command("prepare", entry_id=rid)
        job = post(client, "/api/browser/next", {"client_id": CLIENT, "top100": True}, csrf).json()
        work = job["reads"][0]
        reply = post(client, "/api/browser/top100-results", {"client_id": CLIENT, "run_id": rid, "results": [
            {"seq": work["seq"], "status": "ready", "url": work["url"],
             "data": {"page": 1, "maxPage": 1, "items": items, "actualSort": "best_seller", "actualZip": "95829"}}]}, csrf)
        assert reply.status_code == 200, reply.text

    for entry in entries[:8]:
        capture(entry, [{"itemId": "123", "title": "Floor lamp"}])
        command("stage", entry_id=entry["id"], name="walmart-test.xlsx", digest="a" * 64, size=100)
        command("saved", entry_id=entry["id"], digest="a" * 64)
    csrf = login(client)
    resumed = client.get(path).json()["batch"]["entries"]
    assert [entry["outcome"] for entry in resumed] == ["saved"] * 8 + ["pending"] * 12
    assert resumed[8]["id"] == entries[8]["id"]
    command("prepare", entry_id=entries[7]["id"], expected=400)
    for entry in entries[8:]:
        capture(entry, [])
        command("failed", entry_id=entry["id"])
    retried = command("retry")["batch"]["entries"]
    assert retried[:8] == resumed[:8]
    assert all(entry["outcome"] == "pending" and entry["id"] != old["id"]
               for entry, old in zip(retried[8:], entries[8:]))
    create_user(client, csrf, "other_owner")
    csrf = login(client, "other_owner")
    assert client.get(path).json() == {"batch": None}
    command("claim", expected=400)


def test_top100_sort_mismatch_marks_snapshot_for_review(env):
    client, _ = env
    csrf = login(client)
    run = post(client, "/api/top100/jobs", {"url": top100.DEFAULT_URL, "detail_enabled": False}, csrf).json()
    browser = {"client_id": CLIENT, "top100": True}
    job = post(client, "/api/browser/next", browser, csrf).json()
    for number, sort in [(1, "best_seller"), (2, "best_match"), (2, "best_match")]:
        work = job["reads"][0]
        data = {"page": number, "maxPage": 2, "actualSort": sort, "actualZip": "95829",
                "items": [{"itemId": str(number), "title": "Floor lamp"}]}
        result = {"seq": work["seq"], "status": "ready", "url": work["url"], "data": data}
        job = post(client, "/api/browser/top100-results", {**browser, "run_id": run["id"], "results": [result]}, csrf).json()
    snapshot = client.get(f"/api/top100/jobs/{run['id']}").json()
    assert snapshot["status"] == "partial" and snapshot["page_count"] == 1
    assert snapshot["quality"]["state"] == "anomaly" and "不一致" in snapshot["quality"]["reason"]
    assert snapshot["quality"]["observed_sort"] == "best_seller" and snapshot["quality"]["observed_zip"] == "95829"
    assert [row["itemId"] for row in snapshot["rows"]] == ["1"]


def test_top100_reconnect_after_browser_was_offline(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    clock = [1000]
    monkeypatch.setattr(top100, "time", SimpleNamespace(time=lambda: clock[0]))
    run = post(client, "/api/top100/jobs", {"url": top100.DEFAULT_URL}, csrf).json()
    first = post(client, "/api/browser/next", {"client_id": CLIENT, "top100": True}, csrf).json()
    clock[0] += 3600
    retry = post(client, "/api/browser/next", {"client_id": CLIENT + "-new", "top100": True}, csrf).json()
    assert retry["run_id"] == run["id"] and retry["reads"] == first["reads"]


def test_batch_saves_timed_out_details_and_switches_unstarted_entries(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    clock = [1000]
    monkeypatch.setattr(top100, "time", SimpleNamespace(time=lambda: clock[0]))
    monkeypatch.setenv("MAX_JOB_SECONDS", "60")
    batch_id, holder = str(uuid4()), str(uuid4())
    browser = {"client_id": CLIENT, "top100": True}

    def send(path, body):
        response = post(client, "/api/" + path, body, csrf)
        assert response.status_code == 200, response.text
        return response.json()

    def batch(action, **body):
        return send("top100/batch", {"action": action, "batch_id": batch_id, "holder": holder, **body})

    def save_listing(rid):
        work = send("browser/next", browser)["reads"][0]
        result = {"seq": work["seq"], "status": "ready", "url": work["url"],
                  "data": {"page": 1, "maxPage": 1, "items": [{"itemId": "123", "title": "Floor lamp"}]}}
        return send("browser/top100-results", {**browser, "run_id": rid, "results": [result]})

    entries = batch("create", urls=[top100.DEFAULT_URL, top100.PRESETS[1]["url"]], detail_enabled=True)["batch"]["entries"]
    first, second = [entry["id"] for entry in entries]
    batch("prepare", entry_id=first)
    assert save_listing(first)["reads"][0]["mode"] == "top100-detail"
    clock[0] += 61
    assert send("browser/next", browser)["status"] == "partial"
    snapshot = client.get(f"/api/top100/jobs/{first}").json()
    assert snapshot["quality"]["state"] == "complete" and len(snapshot["rows"]) == 1
    assert "详情补抓达到时长上限" in snapshot["progress"] and "已补 0/1" in snapshot["progress"]
    batch("options", detail_enabled=False, workers=3)
    recovered = batch("prepare", entry_id=first)["batch"]["entries"][0]
    assert recovered["status"] == "已采集 · 待保存 Excel"
    assert client.get(f"/api/top100/jobs/{first}").json()["detail_enabled"] is True
    batch("stage", entry_id=first, name="walmart-test.xlsx", digest="a" * 64, size=100)
    batch("saved", entry_id=first, digest="a" * 64)
    batch("prepare", entry_id=second)
    assert save_listing(second)["status"] == "completed"
    next_snapshot = client.get(f"/api/top100/jobs/{second}").json()
    assert next_snapshot["detail_enabled"] is False and next_snapshot["workers"] == 3
