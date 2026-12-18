import copy
import csv
import io
import time
import zipfile

import pytest
from sqlalchemy import func, select, update

from service import auth, browser, database as db, research as r, top100
from service.worker import Worker
from test_server import env, login, post, page, create_user, use_cookie

CLIENT = "browser-client-1234567890"
OTHER = "another-client-123456789"


def call(client, csrf, action, **values):
    return post(client, "/api/browser/" + action, dict(client_id=CLIENT, **values), csrf)


def advance(engine, rid):
    with engine.begin() as c:
        row = c.execute(select(db.runs).where(db.runs.c.id == rid)).mappings().one()
        data = copy.deepcopy(row["data"])
        data["browser"]["not_before"] = 0
        c.execute(update(db.runs).where(db.runs.c.id == rid).values(data=data))


def submit(client, csrf, job, data):
    return call(client, csrf, "page", run_id=job["run_id"], seq=job["seq"], url=job["url"], page=data)


def test_three_pages_with_idempotency_and_worker_separation(env, tmp_path):
    client, engine = env
    csrf = login(client)
    result = post(client, "/api/search", {"keyword":"floor lamp"}, csrf).json()
    rid = result["run_ids"][0]
    assert Worker(engine, tmp_path/"profiles").next_job() is None
    for n in range(1, 4):
        if n > 1:
            advance(engine, rid)
        job = call(client, csrf, "next").json()
        assert job["action"] == "read" and job["seq"] == n-1
        data = page(n, ids=(str(100+n),))
        response = submit(client, csrf, job, data)
        assert response.status_code == 200, response.text
        replay = submit(client, csrf, job, data)
        assert replay.status_code == 200, replay.text
        if n == 1:
            assert call(client, csrf, "next").json()["action"] == "wait"
    assert response.json()["action"] == "finished"
    with engine.connect() as c:
        run = r.load_run(c, c.execute(select(db.users.c.id)).scalar(), rid)
        assert run["status"] == "completed" and run["page_count"] == 3
        assert c.execute(select(func.count()).select_from(db.pages)).scalar() == 3
        assert list(c.execute(select(db.observations.c.rank).order_by(db.observations.c.rank)).scalars()) == [1,2,3]
    assert call(client, csrf, "next").json()["action"] == "idle"


def test_keyword_parallel_window_keeps_search_pages_in_order(env):
    client, engine = env
    csrf = login(client)
    assert post(client, "/api/settings", {"fetch_inventory": True}, csrf).status_code == 200
    rid = post(client, "/api/search", {"keyword": "floor lamp"}, csrf).json()["run_ids"][0]
    first = call(client, csrf, "next", keyword_parallel=True).json()
    assert [read["url"] for read in first["parallel_reads"]] == [first["url"]]
    second = submit(client, csrf, first, page(1, ids=("101", "102"))).json()
    assert second["action"] == "read"
    assert [read["url"].rsplit("page=", 1)[1] for read in second["parallel_reads"]] == ["2", "3"]
    early = call(client, csrf, "page", run_id=rid, seq=second["seq"]+1,
                 url=second["parallel_reads"][1]["url"], page=page(3, ids=("104",)))
    assert early.status_code == 400
    third = submit(client, csrf, second, page(2, ids=("102", "103"))).json()
    products = submit(client, csrf, third, page(3, ids=("104",))).json()
    assert [read["url"].rsplit("/", 1)[1] for read in products["parallel_reads"]] == ["101", "102", "103"]
    with engine.connect() as c:
        rows = c.execute(select(db.observations.c.item_id, db.observations.c.rank)
                         .where(db.observations.c.run_id == rid).order_by(db.observations.c.rank)).all()
        assert rows == [("101", 1), ("102", 2), ("103", 4), ("104", 5)]
    assert "parallel_reads" not in call(client, csrf, "next").json()


@pytest.mark.parametrize("fetch_details", [False, True])
def test_inventory_off_for_keyword_collection_and_detail_metrics(env, fetch_details):
    client, engine = env
    csrf = login(client)
    assert client.get("/api/state").json()["settings"]["fetch_inventory"] is False
    assert post(client, "/api/settings", {"fetch_details": fetch_details}, csrf).status_code == 200
    # Older dashboard code sent this flag automatically. The account switch controls new jobs.
    rid = post(client, "/api/search", {"keyword": "floor lamp", "include_inventory": True}, csrf).json()["run_ids"][0]
    listing = page(ids=("101",), maximum=1)
    listing["rows"][0]["order_limit"] = 12
    result = submit(client, csrf, call(client, csrf, "next").json(), listing).json()
    if fetch_details:
        assert result["url"].endswith("/ip/101")
        advance(engine, rid)
        detail = dict(kind="product", site_host=r.HOSTS[0], zip_code=listing["zip_code"],
                      row=dict(item_id="101", name="Floor lamp", price=19, order_limit=250))
        result = submit(client, csrf, call(client, csrf, "next").json(), detail).json()
    assert result["action"] == "finished"
    with engine.connect() as c:
        row = c.execute(select(db.observations).where(db.observations.c.run_id == rid)).mappings().one()
        assert row["rank"] == 1 and row["order_limit"] is None
        assert row["price"] == (19 if fetch_details else 49.88)
        assert row["snapshot_meta"]["order_limit_status"] == "not_read"


def test_inventory_reads_canonical_product_page_and_supplements_snapshot(env):
    client, engine = env
    csrf = login(client)
    assert post(client, "/api/settings", {"fetch_inventory": True}, csrf).status_code == 200
    rid = post(client, "/api/search", {"keyword": "floor lamp"}, csrf).json()["run_ids"][0]
    listing = page(1, ids=("101", "102", "103"), maximum=1)
    listing["rows"][2]["order_limit"] = 0
    assert submit(client, csrf, call(client, csrf, "next").json(), listing).status_code == 200

    def submit_detail(run_id, iid, value, suffix="product-name"):
        advance(engine, run_id)
        job = call(client, csrf, "next").json()
        assert job["url"].endswith("/ip/" + iid)
        data = dict(kind="product", site_host=r.HOSTS[0], zip_code=listing["zip_code"], row=dict(
            item_id=iid, name="Detail page", price=21, order_limit=value))
        response = call(client, csrf, "page", run_id=run_id, seq=job["seq"],
                        url=f"https://{r.HOSTS[0]}/ip/{suffix}/{iid}", page=data)
        assert response.status_code == 200, response.text
        return response.json()

    assert submit_detail(rid, "101", 250)["action"] == "wait"
    assert submit_detail(rid, "102", None)["action"] == "finished"
    settings = {"fetch_inventory": False, "zip_mode": "fixed", "zip_code": "90060"}
    assert post(client, "/api/settings", settings, csrf).status_code == 200
    fill = post(client, "/api/inventory/refresh", {"snapshot_id": rid, "item_ids": ["101", "102", "103"]}, csrf).json()
    assert fill["missing"] == 1
    patch_id = fill["run_ids"][0]
    assert call(client, csrf, "next").json()["url"].endswith("/ip/102")
    assert call(client, csrf, "pause", run_id=patch_id, message="商品页读取超时").json()["action"] == "paused"
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    interrupted = client.get(f"/api/dashboard?keyword_id={kid}").json()["products"][1]
    assert interrupted["order_limit_status"] == "read_interrupted"
    assert interrupted["snapshot_meta"]["detail_error"] == "商品页读取超时"
    assert call(client, csrf, "resume", run_id=patch_id).status_code == 200
    job = call(client, csrf, "next").json()
    detail = dict(kind="product", site_host=r.HOSTS[0], zip_code="95829",
                  row=dict(item_id="102", name="Detail page", order_limit=500))
    assert submit(client, csrf, job, detail).json()["action"] == "finished"

    snapshot = client.get(f"/api/dashboard?keyword_id={kid}&items=101,102,103").json()
    assert snapshot["latest_run"]["id"] == rid and snapshot["saved_snapshot_count"] == 1
    assert [row["order_limit"] for row in snapshot["products"]] == [250, 500, 0]
    product = snapshot["products"][1]
    assert product["order_limit_at"] and product["order_limit_status"] == "available"
    assert product["snapshot_meta"]["search_zip"] == "90060"
    assert product["snapshot_meta"]["order_limit_zip"] == "95829"
    assert product["snapshot_meta"]["detail_zip"] == "95829"
    scoped_points = next(series for series in snapshot["series"] if series["item_id"] == "102")["inventory_points"]
    other_region = client.get(f"/api/dashboard?keyword_id={kid}&item_id=102&scope={r.HOSTS[0]}|best_seller|95829").json()
    other_observation = other_region["series"][0]["inventory_points"][0]
    assert (other_observation["zip_code"], other_observation["order_limit"]) == ("95829", 500)
    assert scoped_points == [other_observation]
    assert all(row["price"] == 49.88 for row in snapshot["products"])
    exported = csv.DictReader(io.StringIO(client.get(f"/api/export?keyword_id={kid}").text.lstrip("\ufeff")))
    item = next(row for row in exported if row["item_id"] == "102")
    assert (item["context_zip"], item["order_limit_zip"], item["order_limit"]) == ("90060", "95829", "500")
    assert post(client, "/api/inventory/refresh", {"snapshot_id": rid}, csrf).json() == {"run_ids": [], "missing": 0}


def test_inventory_starts_while_top100_is_leased_to_another_dashboard(env):
    client, _ = env
    csrf = login(client)
    snapshot_id = post(client, "/api/pages/import", {"pages": [page(ids=("101",), maximum=1)]},
                       csrf).json()["run_ids"][0]
    top = post(client, "/api/top100/jobs", {"url": top100.DEFAULT_URL}, csrf).json()
    other = {"client_id": OTHER, "top100": True, "inventory": True}
    first = post(client, "/api/browser/next", other, csrf).json()
    assert first["run_id"] == top["id"] and first["action"] == "batch"
    assert call(client, csrf, "next", top100=True, inventory=True).json()["action"] == "busy"

    rid = post(client, "/api/inventory/refresh", {"snapshot_id": snapshot_id}, csrf).json()["run_ids"][0]
    incompatible = call(client, csrf, "next", top100=True, inventory=False).json()
    assert incompatible["action"] == "busy" and "TOP100" in incompatible["progress"]
    job = call(client, csrf, "next", top100=True, inventory=True).json()
    assert (job["run_id"], job["source"], job["action"]) == (rid, "inventory", "read")
    assert job["url"] == "https://www.walmart.com/ip/101"
    wait = post(client, "/api/browser/next", other, csrf).json()
    assert wait["action"] == "busy" and wait["source"] == "inventory"

    product = dict(kind="product", site_host=r.HOSTS[0], zip_code="90060",
                   row=dict(item_id="101", name="Floor lamp", order_limit=250))
    assert submit(client, csrf, job, product).json()["action"] == "finished"
    again = post(client, "/api/browser/next", other, csrf).json()
    assert again["run_id"] == top["id"] and again["reads"] == first["reads"]


def test_inventory_resumes_legacy_zip_pause_and_reopens_parallel_tabs(env):
    client, engine = env
    csrf = login(client)
    items = ("101", "102", "103", "104")
    listing = page(ids=items, maximum=1)
    snapshot = post(client, "/api/pages/import", {"pages": [listing]}, csrf).json()["run_ids"][0]
    rid = post(client, "/api/inventory/refresh", {"snapshot_id": snapshot}, csrf).json()["run_ids"][0]

    def detail(iid, value, postal="90060"):
        return dict(kind="product", site_host=r.HOSTS[0], zip_code=postal,
                    row=dict(item_id=iid, name="Floor lamp " + iid, order_limit=value))

    job = call(client, csrf, "next", inventory=True).json()
    assert "parallel_reads" not in job
    assert submit(client, csrf, job, detail(items[0], 0)).json()["action"] == "wait"
    with engine.begin() as c:
        data = c.execute(select(db.runs.c.data).where(db.runs.c.id == rid)).scalar_one()
        data["browser"].update(paused=True, inventory_zip_mismatch=True, paused_at=time.time() - 600,
                               deadline=time.time() - 30)
        c.execute(update(db.runs).where(db.runs.c.id == rid).values(data=data))
    job = call(client, csrf, "next", inventory=True, keyword_parallel=True).json()
    assert job["run_id"] == rid and job["seq"] == 1 and job["action"] == "read"
    assert [read["url"].rsplit("/", 1)[1] for read in job["parallel_reads"]] == list(items[1:])
    for index, (iid, postal) in enumerate(zip(items[1:], ("95829", None, "90060")), start=1):
        assert job["url"].endswith("/" + iid) and job["seq"] == index
        job = submit(client, csrf, job, detail(iid, index, postal)).json()
    assert job["action"] == "finished"
    with engine.connect() as c:
        assert list(c.execute(select(db.observations.c.order_limit).where(db.observations.c.run_id == snapshot)
                              .order_by(db.observations.c.rank)).scalars()) == [0, 1, None, 3]


def test_inventory_rejects_wrong_item_or_origin_on_redirect():
    expected = "https://www.walmart.com/ip/101"
    assert browser.valid_source("https://www.walmart.com/ip/floor-lamp/101", expected)
    assert not browser.valid_source("https://www.walmart.com/ip/floor-lamp/102", expected)
    assert not browser.valid_source("https://business.walmart.com/ip/floor-lamp/101", expected)


def test_details_from_another_postal_code_do_not_replace_snapshot_metrics(env):
    client, engine = env
    csrf = login(client)
    post(client, "/api/settings", {"fetch_details": True, "fetch_inventory": True}, csrf)
    rid = post(client, "/api/search", {"keyword":"floor lamp"}, csrf).json()["run_ids"][0]
    assert submit(client, csrf, call(client, csrf, "next").json(),
                  page(ids=("101",), postal="90060", maximum=1)).status_code == 200
    advance(engine, rid)
    product = dict(kind="product", site_host=r.HOSTS[0], zip_code="10001",
                   row=dict(item_id="101", name="Detail", price=19, order_limit=250))
    assert submit(client, csrf, call(client, csrf, "next").json(), product).json()["action"] == "finished"
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    row = client.get(f"/api/dashboard?keyword_id={kid}").json()["products"][0]
    assert row["price"] == 49.88 and row["order_limit"] is None
    assert row["order_limit_status"] == "zip_mismatch" and row["snapshot_meta"]["detail_zip"] == "10001"


def test_details_reviews_and_page_limit(env):
    client, engine = env
    csrf = login(client)
    post(client, "/api/settings", {"fetch_details": True, "fetch_reviews": True, "fetch_inventory": True,
                                  "review_page_limit": 2}, csrf)
    rid = post(client, "/api/search", {"keyword":"floor lamp"}, csrf).json()["run_ids"][0]
    job = call(client, csrf, "next", keyword_parallel=True).json()
    assert submit(client, csrf, job, page(1, ids=("101",), maximum=1)).status_code == 200
    advance(engine, rid)
    job = call(client, csrf, "next", keyword_parallel=True).json()
    assert job["url"].endswith("/ip/101")
    assert [read["key"] for read in job["parallel_reads"]] == ["product:0:1", "reviews:0:1"]
    row = dict(item_id="101",name="Enriched",price=22,rating=4.5,rating_count=100,review_count=3,order_limit=250)
    product = dict(kind="product",site_host=r.HOSTS[0],zip_code="90060",row=row)
    assert submit(client, csrf, job, product).status_code == 200
    for n in [1,2]:
        advance(engine, rid)
        job = call(client, csrf, "next", keyword_parallel=True).json()
        assert [read["key"] for read in job["parallel_reads"]] == [f"reviews:0:{n}"]
        data = dict(kind="reviews",site_host=r.HOSTS[0],zip_code="90060",page=n,max_page=3,row={**row, "order_limit": 99},
            dates=[dict(key="review-"+str(n),date="2026-01-0"+str(n))])
        response = submit(client, csrf, job, data)
        assert response.status_code == 200, response.text
    assert response.json()["action"] == "finished"
    with engine.connect() as c:
        product = c.execute(select(db.products.c.data)).scalar()
        assert product["earliest_review"] == "2026-01-01" and not product["earliest_complete"]
        assert c.execute(select(db.observations.c.order_limit)).scalar_one() == 250
        assert c.execute(select(func.count()).select_from(db.reviews)).scalar() == 2
        run = c.execute(select(db.runs.c.data)).scalar()
        assert run["status"] == "completed_with_warnings"


def test_worker_pauses_a_stalled_page_and_only_validated_data_resumes(env):
    client, engine = env
    csrf = login(client)
    rid = post(client, "/api/search", {"keyword":"floor lamp"}, csrf).json()["run_ids"][0]
    first = call(client, csrf, "next").json()
    accepted = submit(client, csrf, first, page(1, ids=("101",), maximum=2))
    assert accepted.status_code == 200
    with engine.begin() as c:
        run = r.load_run(c, c.execute(select(db.users.c.id)).scalar_one(), rid)
        run["browser"]["page_started_at"] = time.time() - browser.PAGE_WAIT_SECONDS - 5
        c.execute(update(db.runs).where(db.runs.c.id == rid).values(data=run))
    Worker(engine).schedules()
    waiting = call(client, csrf, "next").json()
    assert waiting["action"] == "paused" and "读取超时" in waiting["progress"]
    assert waiting["seq"] == 1 and "page=2" in waiting["url"]
    rejected = call(client, csrf, "page", run_id=rid, seq=1, url=waiting["url"], resume=True,
                    page=page(2, ids=("102",), keyword="wrong", maximum=2)).json()
    assert rejected["action"] == "paused"
    finished = call(client, csrf, "page", run_id=rid, seq=1, url=waiting["url"], resume=True,
                    page=page(2, ids=("102",), maximum=2)).json()
    assert finished["action"] == "finished" and finished["status"] == "completed"
    with engine.connect() as c:
        assert c.execute(select(db.pages.c.page).where(db.pages.c.run_id == rid)
                         .order_by(db.pages.c.page)).scalars().all() == [1, 2]


def test_pause_resume_lease_and_bad_page_savepoint(env):
    client, engine = env
    csrf = login(client)
    rid = post(client, "/api/search", {"keyword":"floor lamp"}, csrf).json()["run_ids"][0]
    job = call(client, csrf, "next").json()
    other = post(client, "/api/browser/next", {"client_id":OTHER}, csrf)
    assert other.json()["action"] == "busy"
    assert post(client, "/api/browser/page", dict(client_id=OTHER,run_id=rid,seq=0,url=job["url"],page=page()), csrf).status_code == 400
    blocked = call(client, csrf, "pause", run_id=rid, message="请完成真人验证").json()
    assert blocked["action"] == "paused"
    assert call(client, csrf, "next").json()["action"] == "paused"
    assert call(client, csrf, "resume", run_id=rid).json()["action"] == "read"
    bad = page(keyword="different")
    assert submit(client, csrf, job, bad).json()["action"] == "paused"
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(db.products)).scalar() == 0
    call(client, csrf, "resume", run_id=rid)
    assert submit(client, csrf, job, page()).status_code == 200
    advance(engine, rid)
    job = call(client, csrf, "next").json()
    repeated = submit(client, csrf, job, page(2)).json()
    assert repeated["action"] == "paused" and "重复" in repeated["progress"]
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(db.pages)).scalar() == 1
    # Lease expiry allows another local browser to take over without sharing sessions.
    with engine.begin() as c:
        row = c.execute(select(db.runs).where(db.runs.c.id==rid)).mappings().one()
        data = copy.deepcopy(row["data"]);data["browser"]["lease_until"] = time.time()-1
        c.execute(update(db.runs).where(db.runs.c.id==rid).values(data=data))
    assert post(client, "/api/browser/next", {"client_id":OTHER}, csrf).json()["action"] == "paused"


def test_browser_routes_auth_owner_disable_and_download(env):
    client, engine = env
    assert client.get("/api/browser/download").status_code == 401
    assert client.get("/api/browser/release").status_code == 401
    csrf = login(client)
    visitor = create_user(client, csrf, "local-browser")
    admin_cookie = client.cookies.get(auth.COOKIE)
    vc = login(client, "local-browser")
    visitor_cookie = client.cookies.get(auth.COOKIE)
    rid = post(client, "/api/search", {"keyword":"floor lamp"}, vc).json()["run_ids"][0]
    job = call(client, vc, "next").json()
    assert post(client, "/api/browser/next", {"client_id":CLIENT}).status_code == 403
    config = client.get("/api/browser/config").json()
    assert len(config["extension_id"]) == 32 and config["collector_mode"] == "extension"
    notice = client.get("/api/browser/release").json()
    assert notice["server_version"] == config["server_version"] and notice["assistant_version"] == config["version"]
    assert notice["notice_version"] == browser.PUBLIC_NOTICE_VERSION
    archive = zipfile.ZipFile(io.BytesIO(client.get("/api/browser/download").content))
    assert archive.testzip() is None
    assert set(archive.namelist()) == {"walmart-server-collector/"+n for n in [
        "manifest.json","background.js","local-schedule.js","README.md","page-parser.js","top100-parser.js",
        "icon.png","installed.html","installed.css","installed.js"]}
    use_cookie(client, admin_cookie)
    assert call(client, csrf, "pause", run_id=rid).status_code == 404
    assert post(client, "/api/admin/users/"+visitor["id"], {"enabled":False}, csrf).status_code == 200
    use_cookie(client, visitor_cookie)
    assert submit(client, vc, job, page()).status_code in [401,403]
    with engine.connect() as c:
        assert c.execute(select(db.runs.c.status).where(db.runs.c.id==rid)).scalar() == "cancelled"


def test_legacy_jobs_move_to_tabs_and_headless_setting_rejected(env, tmp_path):
    client,engine=env
    csrf=login(client)
    assert post(client,"/api/settings",{"collector_mode":"headless"},csrf).status_code==400
    rid=post(client,"/api/search",{"keyword":"bed"},csrf).json()["run_ids"][0]
    with engine.begin() as c:
        data=copy.deepcopy(c.execute(select(db.runs.c.data).where(db.runs.c.id==rid)).scalar())
        data["options"].pop("collector_mode")
        data["options"]["mode"]="headless"
        c.execute(update(db.runs).where(db.runs.c.id==rid).values(data=data))
    assert Worker(engine,tmp_path/"profiles").next_job() is None
    job=call(client,csrf,"next").json()
    assert job["action"]=="read" and job["run_id"]==rid
    with engine.connect() as c:
        data=c.execute(select(db.runs.c.data).where(db.runs.c.id==rid)).scalar()
        assert data["options"]["collector_mode"]=="extension"
    assert client.get("/health").json()["headless_enabled"] is False


def test_partial_legacy_history_is_preserved_and_stopped(env):
    client,engine=env
    csrf=login(client)
    rid=post(client,"/api/search",{"keyword":"floor lamp"},csrf).json()["run_ids"][0]
    with engine.begin() as c:
        uid=c.execute(select(db.users.c.id)).scalar()
        run=r.save_search(c,uid,rid,page(1,ids=("101",)))
        run["options"]["collector_mode"]="headless"
        r.save_run(c,uid,run)
    assert call(client,csrf,"next").json()["action"]=="idle"
    with engine.connect() as c:
        assert c.execute(select(db.runs.c.status).where(db.runs.c.id==rid)).scalar()=="interrupted"
        assert c.execute(select(func.count()).select_from(db.observations)).scalar()==1
