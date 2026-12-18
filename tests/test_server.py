import copy
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from service import auth, database as db, research as r
from service.app import create_app

PASSWORD = "test-password-2026!"
ORIGIN = "http://testserver"


@pytest.fixture
def env(test_database_url):
    app = create_app(test_database_url, ORIGIN, registration=True)
    with TestClient(app, base_url=ORIGIN) as client:
        engine = app.state.engine
        with engine.begin() as c:
            c.execute(db.users.insert().values(id=str(uuid.uuid4()), username="admin", role="admin", enabled=True,
                password_hash=auth.hash_password(PASSWORD), created_at=auth.now(), settings=r.DEFAULTS))
        yield client, engine


def post(client, path, data, csrf=None):
    headers = {"Origin": ORIGIN}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return client.post(path, json=data, headers=headers)


def login(client, name="admin", password=PASSWORD):
    # Separate simulated browser login; do not replace another browser's session.
    client.cookies.clear()
    response = post(client, "/api/auth/login", dict(username=name, password=password))
    assert response.status_code == 200, response.text
    return response.json()["csrf"]


def use_cookie(client, token):
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, token)


def create_user(client, csrf, name, enabled=True):
    response = post(client, "/api/admin/users", dict(username=name, password=PASSWORD, enabled=enabled), csrf)
    assert response.status_code == 200, response.text
    return next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == name)


def page(number=1, ids=("101","102"), host=r.HOSTS[0], keyword="floor lamp", postal="90060", maximum=3):
    return dict(kind="search", site_host=host, keyword=keyword, page=number, max_page=maximum, sort="best_seller",
        zip_code=postal, rows=[dict(item_id=iid, name="Test product "+iid, image=None, brand=None,
            url=f"https://{host}/ip/{iid}", price=49.88, rating=4.1, rating_count=3371, review_count=None,
            sponsored=(iid=="102")) for iid in ids])


def test_import_inventory_matches_same_snapshot_and_region(env):
    client, _ = env
    csrf = login(client)
    search = page(maximum=1)
    details = [dict(kind="product", site_host=search["site_host"], zip_code=postal,
                    row=dict(item_id=iid, name="Product", price=19, order_limit=250))
               for iid, postal in [("101", "90060"), ("102", "10001")]]
    response = post(client, "/api/pages/import", {"pages": [search, *details]}, csrf)
    assert response.status_code == 200, response.text
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    rows = client.get(f"/api/dashboard?keyword_id={kid}").json()["products"]
    assert [row["order_limit"] for row in rows] == [250, None]
    assert [row["price"] for row in rows] == [19, 49.88]
    assert rows[0]["snapshot_meta"]["detail_zip"] == "90060"
    assert rows[0]["name"] == "Test product 101"
    assert response.json()["unmatched_details"][0]["item_id"] == "102"
    assert rows[0]["order_limit_at"] == rows[0]["collected_at"]


def test_registration_approval_and_revoked_sessions(email_outbox, env):
    client, engine = env
    identity = dict(username="Visitor", email=" Visitor@QQ.com ")
    assert post(client, "/api/auth/register/code", identity).status_code == 200
    address, code = email_outbox[-1]
    assert address == "visitor@qq.com"
    response = post(client, "/api/auth/register", {**identity, "code": code, "password": PASSWORD, "role": "admin", "enabled": True})
    assert response.status_code == 200
    assert post(client,"/api/auth/login",dict(username="visitor",password=PASSWORD)).status_code == 403
    csrf = login(client)
    users = {u["username"]: u for u in client.get("/api/admin/users").json()["users"]}
    user = users["visitor"]
    assert user["role"] == "user" and not user["enabled"]
    assert user["email"] == "visitor@qq.com"
    assert users["admin"]["email"] is None
    assert post(client, "/api/admin/users/"+user["id"], {"enabled":True}, csrf).status_code == 200
    admin_cookie = client.cookies.get(auth.COOKIE)
    visitor_csrf = login(client,"Visitor@qq.com")
    assert client.get("/api/auth/me").json()["user"]["email"] == "visitor@qq.com"
    visitor_cookie = client.cookies.get(auth.COOKIE)
    assert post(client,"/api/search",{"keyword":"bed"},visitor_csrf).status_code == 200
    assert client.get("/api/admin/users").status_code == 403
    use_cookie(client, admin_cookie)
    assert post(client,"/api/admin/users/"+user["id"],{"enabled":False},csrf).status_code == 200
    use_cookie(client, visitor_cookie)
    assert client.get("/api/state").status_code == 401
    with engine.connect() as c:
        assert c.execute(select(db.runs.c.status).where(db.runs.c.owner_id==user["id"])).scalar()=="cancelled"
    use_cookie(client, admin_cookie)
    post(client,"/api/admin/users/"+user["id"],{"enabled":True},csrf)
    use_cookie(client,visitor_cookie)
    assert client.get("/api/state").status_code == 401
    login(client,"visitor")
    assert len(client.get("/api/state").json()["keywords"])==1


def test_email_binding_preserves_legacy_logins_and_rejects_code_reuse(email_outbox, env):
    client, _ = env
    register_code = "/api/auth/register/code"
    bind_code = "/api/auth/email/code"
    bind = "/api/auth/email/bind"
    assert "格式" in post(client, register_code, {"username": "visitor", "email": "not-email"}).json()["detail"]
    assert "后缀" in post(client, register_code, {"username": "visitor", "email": "user@other.example"}).json()["detail"]
    assert email_outbox == []
    assert post(client, bind_code, {"email": "owner@gmail.com"}).status_code == 401

    admin = login(client)
    create_user(client, admin, "legacy")
    identity = {"email": "Owner@GMail.com"}
    assert post(client, bind_code, identity).status_code == 403
    assert post(client, bind_code, identity, admin).status_code == 200
    assert post(client, bind_code, identity, admin).status_code == 429
    _, code = email_outbox[-1]
    wrong = "000000" if code != "000000" else "000001"
    for _ in range(5):
        assert post(client, bind, {**identity, "code": wrong}, admin).status_code == 400
    assert post(client, bind, {**identity, "code": code}, admin).status_code == 400
    assert client.get("/api/auth/me").json()["user"]["email"] is None

    identity = {"email": "owner@outlook.com"}
    assert post(client, bind_code, identity, admin).status_code == 200
    _, code = email_outbox[-1]
    legacy = login(client, "legacy")
    assert post(client, bind, {**identity, "code": code}, legacy).status_code == 400
    admin = login(client)
    assert post(client, bind, {**identity, "code": code}, admin).json() == identity
    assert post(client, register_code, {**identity, "username": "other"}).status_code == 409
    legacy = login(client, "legacy")
    assert post(client, bind_code, identity, legacy).status_code == 409
    assert client.get("/api/auth/me").json()["user"]["email"] is None
    login(client, "OWNER@outlook.com")
    assert client.get("/api/auth/me").json()["user"]["username"] == "admin"
    login(client, "admin")


def test_missing_smtp_keeps_username_login_and_prevents_unverified_registration(env):
    client, _ = env
    assert client.get("/api/auth/config").json()["email_verification_enabled"] is False
    identity = {"username": "visitor", "email": "visitor@163.com", "password": PASSWORD}
    assert post(client, "/api/auth/register/code", identity).status_code == 503
    assert post(client, "/api/auth/register", identity).status_code == 503
    csrf = login(client)
    assert post(client, "/api/auth/email/bind", identity, csrf).status_code == 503


def test_admin_clear_data_and_delete_user_are_scoped_and_revoke_sessions(env):
    from service import top100

    client, engine = env
    admin = login(client)
    admin_id = client.get("/api/auth/me").json()["user"]["id"]
    target = create_user(client, admin, "guest-data")
    other = create_user(client, admin, "guest-other")
    target_id = target["id"]
    path = f"/api/admin/users/{target_id}"
    email = "guest-data@qq.com"
    clear = dict(action="clear_data", confirm_username=target["username"])
    remove = dict(action="delete_user", confirm_username=target["username"])
    with engine.begin() as conn:
        conn.execute(db.account_emails.insert().values(user_id=target_id, address=email, verified_at=auth.now()))

    def submit(path, payload):
        response = post(client, path, payload, target_csrf)
        assert response.status_code == 200, response.text
        return response.json()

    target_csrf = login(client, email)
    target_cookie = client.cookies.get(auth.COOKIE)
    assert post(client, path, clear, target_csrf).status_code == 403
    snapshot_id = submit("/api/pages/import", {"pages": [page(maximum=1)]})["run_ids"][0]
    submit("/api/search", {"keyword": "active run"})
    submit("/api/settings", {"fetch_inventory": True})
    preset_url = "https://www.walmart.com/browse/home/123?sort=best_seller"
    submit("/api/top100/presets", {"name": "Personal list", "url": preset_url})
    submit("/api/top100/batch", {"action": "create", "batch_id": str(uuid.uuid4()),
        "holder": str(uuid.uuid4()), "urls": [preset_url]})
    top_id = submit("/api/top100/jobs", {"url": top100.DEFAULT_URL})["id"]
    voc_id = submit("/api/voc/import", {"item_id": "101", "files": [{"name": "reviews.csv",
        "content": "reviewId,reviewTitle,reviewText,rating,date\n1,Good,Works well,5,2026-01-01\n"}]})["id"]
    with engine.begin() as conn:
        conn.execute(db.top100_items.insert().values(run_id=top_id, item_id="101", rank=1, detail="pending", data={}))
        conn.execute(db.inventory_archive.insert().values(owner_id=target_id, run_id=snapshot_id,
            item_id="101", observed_at=auth.now(), order_limit=3))
        conn.execute(db.reviews.insert().values(owner_id=target_id, site_host=r.HOSTS[0], item_id="101",
            review_key="sample", date="2026-01-01", collected_at=auth.now()))
        conn.execute(db.voc_models.insert().values(owner_id=target_id, provider="deepseek", model="sample",
            sealed_key="test data", revision=str(uuid.uuid4())))

    other_csrf = login(client, other["username"])
    assert post(client, "/api/pages/import", {"pages": [page(maximum=1)]}, other_csrf).status_code == 200
    other_cookie = client.cookies.get(auth.COOKIE)
    admin = login(client)
    admin_cookie = client.cookies.get(auth.COOKIE)
    assert post(client, path, clear).status_code == 403
    assert post(client, path, {**clear, "confirm_username": "guest-other"}, admin).status_code == 400
    assert post(client, f"/api/admin/users/{admin_id}", {**remove, "confirm_username": "admin"}, admin).status_code == 404
    assert post(client, path, clear, admin).json() == {"ok": True}
    with engine.connect() as conn:
        owned_tables = [table for table in db.metadata.tables.values() if "owner_id" in table.c]
        for table in owned_tables:
            assert conn.execute(select(table).where(table.c.owner_id == target_id)).first() is None, table.name
        assert conn.execute(select(db.top100_items).where(db.top100_items.c.run_id == top_id)).first() is None
        assert conn.execute(select(db.voc_reviews).where(db.voc_reviews.c.job_id == voc_id)).first() is None

    use_cookie(client, target_cookie)
    assert client.get("/api/state").status_code == 401
    target_csrf = login(client, email)
    state = client.get("/api/state").json()
    assert state["settings"]["fetch_inventory"] is False and state["keywords"] == state["runs"] == []
    assert post(client, "/api/search", {"keyword": "after clear"}, target_csrf).status_code == 200
    target_cookie = client.cookies.get(auth.COOKIE)
    use_cookie(client, admin_cookie)
    assert post(client, path, remove, admin).json() == {"ok": True}
    assert post(client, path, remove, admin).status_code == 404
    actions = {record["action"] for record in client.get("/api/admin/audit").json() if record["target_id"] == target_id}
    assert {"user_data_cleared", "user_deleted"} <= actions
    assert all(user["id"] != target_id for user in client.get("/api/admin/users").json()["users"])
    use_cookie(client, target_cookie)
    assert client.get("/api/state").status_code == 401
    assert post(client, "/api/auth/login", {"username": email, "password": PASSWORD}).status_code == 401
    assert post(client, "/api/auth/login", {"username": target["username"], "password": PASSWORD}).status_code == 401
    use_cookie(client, other_cookie)
    state = client.get("/api/state").json()
    assert len(state["keywords"]) == len(state["runs"]) == 1


def test_auth_origin_csrf_and_session_expiry(env):
    client,engine=env
    for path in ["/api/state","/api/backup","/api/export?keyword_id=1","/api/runs/abc"]:
        assert client.get(path).status_code==401
    assert client.get("/",follow_redirects=False).status_code==303
    assert client.post("/api/auth/login",json=dict(username="admin",password=PASSWORD)).status_code==403
    csrf=login(client)
    assert post(client,"/api/search",{"keyword":"bed"}).status_code==403
    assert client.post("/api/search",json={"keyword":"bed"},headers={"Origin":"https://evil.example","X-CSRF-Token":csrf}).status_code==403
    assert client.get("/api/auth/me").headers["cache-control"]=="no-store"
    assert "httponly" in client.cookies.__repr__().lower() or client.cookies.get(auth.COOKIE)
    with engine.begin() as c:
        c.execute(update(db.sessions).values(expires=time.time()-1))
    assert client.get("/api/state").status_code==401


def test_user_data_scoping_and_tampering(env):
    client,engine=env
    csrf=login(client)
    alice=create_user(client,csrf,"alice")
    bob=create_user(client,csrf,"bob")
    a=login(client,"alice")
    search=post(client,"/api/search",{"keyword":"bed","owner_id":bob["id"]},a).json()
    rid,kid=search["run_ids"][0],search["keyword"]["id"]
    b=login(client,"bob")
    assert client.get("/api/state").json()["keywords"]==[]
    assert client.get("/api/runs/"+rid).status_code==404
    assert client.get(f"/api/dashboard?keyword_id={kid}").status_code==404
    assert client.get(f"/api/export?keyword_id={kid}").status_code==404
    assert post(client,"/api/keywords/"+str(kid),{"enabled":False},b).status_code==404
    assert post(client,"/api/keywords/"+str(kid),{"action":"delete","owner_id":alice["id"]},b).status_code==404
    assert post(client,"/api/collect",{"keyword_ids":[kid]},b).status_code==404
    assert post(client,"/api/runs/"+rid,{"action":"cancel"},b).status_code==404
    assert client.get("/api/backup").json()["runs"]==[]
    with engine.connect() as c:
        assert c.execute(select(db.runs.c.owner_id).where(db.runs.c.id==rid)).scalar()==alice["id"]


def test_private_product_details_and_exports_stay_with_owner(env):
    client, engine = env
    csrf = login(client)
    alice = create_user(client, csrf, "alice")
    bob = create_user(client, csrf, "bob")
    private_id, common_id = "880011002233", "880011002299"
    keys = {}
    for name, uid, ids in [("alice", alice["id"], (private_id, common_id)),
                            ("bob", bob["id"], ("880011002244", common_id))]:
        token = login(client, name)
        payload = page(ids=ids, keyword="bed", maximum=1)
        for row in payload["rows"]:
            row["name"] = name + " private product " + row["item_id"]
            row["price"] = 11 if name == "alice" else 22
        assert post(client, "/api/pages/import", {"pages": [payload]}, token).status_code == 200
        keys[name] = client.get("/api/state").json()["keywords"][0]["id"]
        response = client.get(f"/api/dashboard?keyword_id={keys[name]}&item_id={common_id}")
        assert response.headers["X-Account-ID"] == uid
        assert response.json()["detail"]["name"].startswith(name)
        assert response.json()["detail"]["latest"]["price"] == (11 if name == "alice" else 22)
    # Even a known Item ID must not retrieve another account's product or observations.
    response = client.get(f"/api/dashboard?keyword_id={keys['bob']}&item_id={private_id}")
    assert response.json()["detail"] is None
    assert all(p["state"] != "observed" for series in response.json()["series"] for p in series["points"])
    assert "alice private product" not in response.text
    for path in [f"/api/dashboard?keyword_id={keys['alice']}&item_id={private_id}",
                 f"/api/export?keyword_id={keys['alice']}"]:
        assert client.get(path).status_code == 404
    for path in ["/api/state", "/api/backup", f"/api/export?keyword_id={keys['bob']}"]:
        response = client.get(path)
        assert response.headers["X-Account-ID"] == bob["id"]
        assert private_id not in response.text and "alice private product" not in response.text
    # Fixing the default does not delete existing collected data.
    login(client, "alice")
    assert client.get(f"/api/dashboard?keyword_id={keys['alice']}&item_id={private_id}").json()["detail"]


def test_search_storage_ranking_region_and_export(env):
    client,engine=env
    csrf=login(client)
    uid=client.get("/api/auth/me").json()["user"]["id"]
    search=post(client,"/api/search",{"keyword":"floor lamp"},csrf).json()
    rid,kid=search["run_ids"][0],search["keyword"]["id"]
    with engine.begin() as c:
        run=r.save_search(c,uid,rid,page())
        run=r.save_search(c,uid,rid,page(2,("101","103")))
        run=r.save_search(c,uid,rid,page(3,("104",)))
        detail=dict(kind="reviews",site_host=r.HOSTS[0],zip_code="90060",page=1,max_page=1,
            row=dict(item_id="101",name="",price=None,rating=4.1,rating_count=3371,review_count=17),
            dates=[dict(key="review1",date="2026-01-02")])
        r.enrich(c,uid,rid,detail,complete=True,page_count=1)
        r.finish(c,uid,run,"completed")
    d=client.get(f"/api/dashboard?keyword_id={kid}&item_id=101").json()
    assert [p["rank"] for p in d["products"]]==[1,2,4,5]
    assert d["products"][1]["organic_rank"] is None
    assert d["detail"]["name"]=="Test product 101"
    assert d["detail"]["estimated_sales"]==1700
    assert d["detail"]["earliest_complete"]==1
    assert d["snapshot_count"]==1
    assert len(d["series"][0]["points"])==1
    assert "17" in client.get(f"/api/export?keyword_id={kid}").text
    # A fresh unknown ZIP should not hide the older comparable history.
    for i in range(2):
        payload=dict(pages=[page(maximum=1,postal=None,ids=("201",))])
        assert post(client,"/api/pages/import",payload,csrf).status_code==200
    d=client.get(f"/api/dashboard?keyword_id={kid}").json()
    assert d["context"]["zip_code"]=="90060" and d["snapshot_count"]==1
    assert d["saved_snapshot_count"]==3 and d["unconfirmed_latest"]
    unknown=client.get("/api/dashboard", params={"keyword_id":kid,"scope":d["unconfirmed_latest"]["scope"]}).json()
    assert unknown["context"]["zip_code"]=="unknown" and unknown["snapshot_count"]==1
    assert len(unknown["unknown_history"]["snapshots"])==2


def test_import_transaction_rollback_and_keyword_reuse(env):
    client,engine=env
    csrf=login(client)
    assert post(client,"/api/keywords",{"keywords":"Bed\nbed\nBED\nfloor lamp"},csrf).json()==dict(added=2,duplicates=2)
    bad=dict(pages=[page(),page(3,("103",))])
    assert post(client,"/api/pages/import",bad,csrf).status_code==400
    assert client.get("/api/state").json()["runs"]==[]
    bad=page(maximum=1);bad["rows"][0]["rating"]=-1
    assert post(client,"/api/pages/import",dict(pages=[bad]),csrf).status_code==400
    assert post(client,"/api/settings",{"site_host":"http://127.0.0.1"},csrf).status_code==400
    assert post(client,"/api/settings",{"delay_seconds":1},csrf).status_code==400
    assert post(client,"/api/pages/import",dict(pages=[page(1,("101",)),page(2,("101",))]),csrf).status_code==400
    assert client.get("/api/state").json()["runs"]==[]


def test_backup_merge_idempotent_cross_account(env):
    client,engine=env
    csrf=login(client)
    create_user(client,csrf,"alice")
    a=login(client,"alice")
    assert post(client,"/api/pages/import",dict(pages=[page(maximum=1)]),a).status_code==200
    backup=client.get("/api/backup").json()
    admin=login(client)
    response=post(client,"/api/restore",backup,admin)
    assert response.status_code==200,response.text
    assert len(client.get("/api/state").json()["runs"])==1
    assert post(client,"/api/restore",backup,admin).status_code==200
    assert len(client.get("/api/state").json()["runs"])==1
    copied=client.get("/api/backup").json()
    assert copied["runs"][0]["id"]!=backup["runs"][0]["id"]
    assert not any("owner_id" in row for key in ["runs","observations"] for row in copied[key])
    login(client,"alice")
    assert len(client.get("/api/state").json()["runs"])==1


def test_password_reset_and_admin_protection(env):
    client,engine=env
    csrf=login(client)
    user=create_user(client,csrf,"alice")
    admin_cookie=client.cookies.get(auth.COOKIE)
    login(client,"alice")
    old_cookie=client.cookies.get(auth.COOKIE)
    use_cookie(client,admin_cookie)
    admin_id=client.get("/api/auth/me").json()["user"]["id"]
    assert post(client,"/api/admin/users/"+admin_id,{"enabled":False},csrf).status_code==400
    assert post(client,"/api/admin/users/"+user["id"],{"password":"new-password-2026!"},csrf).status_code==200
    use_cookie(client,old_cookie)
    assert client.get("/api/state").status_code==401
    login(client,"alice","new-password-2026!")
    csrf=client.get("/api/auth/me").json()["csrf"]
    assert post(client,"/api/auth/password",{"old_password":"new-password-2026!","password":PASSWORD},csrf).status_code==200
    assert client.get("/api/state").status_code==401
    login(client,"alice")


def test_rate_limits_persisted(env):
    client,engine=env
    for _ in range(12):
        assert post(client,"/api/auth/login",dict(username="nosuchuser",password=PASSWORD)).status_code==401
    assert post(client,"/api/auth/login",dict(username="nosuchuser",password=PASSWORD)).status_code==429
    with engine.connect() as c:
        assert c.execute(select(db.limits.c.count).where(db.limits.c.key=="login-user:"+auth.token_hash("nosuchuser"))).scalar()==12


def test_sql_persistence_across_app_restart(env):
    client,engine=env
    csrf=login(client)
    post(client,"/api/keywords",{"keywords":"persistent keyword"},csrf)
    app=create_app(engine.url.render_as_string(hide_password=False),ORIGIN)
    with TestClient(app,base_url=ORIGIN) as another:
        login(another)
        assert another.get("/api/state").json()["keywords"][0]["keyword"]=="persistent keyword"


def test_schedule_and_queue_limits(env):
    client,engine=env
    csrf=login(client)
    for i in range(5):
        result=post(client,"/api/search",{"keyword":f"keyword {i}"},csrf)
        assert result.status_code==200
    assert post(client,"/api/search",{"keyword":"sixth"},csrf).status_code==400
    assert len(client.get("/api/state").json()["keywords"])==5
    k=client.get("/api/state").json()["keywords"][0]
    assert post(client,"/api/keywords/"+str(k["id"]),{"schedule_kind":"daily","schedule_value":"09:30"},csrf).status_code==200
    assert client.get("/api/state").json()["keywords"][0]["next_run_at"]
    assert post(client,"/api/keywords/"+str(k["id"]),{"schedule_kind":"daily","schedule_value":"25:00"},csrf).status_code==400


def test_remove_keyword_preserves_snapshots_but_removes_plan(env):
    client, _ = env
    csrf = login(client)
    create_user(client, csrf, "archivereader")
    assert post(client, "/api/pages/import", {"pages": [page(maximum=1)]}, csrf).status_code == 200
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    path = f"/api/keywords/{kid}"
    assert post(client, path, dict(schedule_kind="daily", schedule_value="17:00"), csrf).is_success
    assert client.get("/api/browser/local-status").json()["next_run_at"]
    before = client.get(f"/api/dashboard?keyword_id={kid}").json()
    assert before["products"]
    assert post(client, path, {"action": "delete"}).status_code == 403
    assert post(client, path, {"action": "delete", "created_at": "stale"}, csrf).status_code == 400
    assert post(client, path, {"action": "delete"}, csrf).is_success
    state = client.get("/api/state").json()
    assert state["keywords"] == []
    assert state["archived_keywords"] == [{"keyword": "floor lamp", "id": kid}]
    assert client.get("/api/browser/local-status").json()["next_run_at"] is None
    assert client.get(f"/api/dashboard?keyword_id={kid}").json()["products"] == before["products"]
    assert post(client, path, {"action": "delete"}, csrf).status_code == 404
    assert post(client, path, {"enabled": True}, csrf).status_code == 404
    assert post(client, "/api/collect", {"keyword_ids": [kid]}, csrf).status_code == 404
    assert post(client, "/api/collect", {}, csrf).status_code == 400
    assert not any(u["keyword_count"] for u in client.get("/api/admin/users").json()["users"])
    backup = client.get("/api/backup").json()
    assert post(client, "/api/keywords", {"keywords": "FLOOR LAMP\nfloor lamp"}, csrf).json() == dict(added=1, duplicates=1)
    state = client.get("/api/state").json()
    key, = state["keywords"]
    assert key["id"] == kid and key["enabled"] and key["schedule_kind"] == "off" and key["next_run_at"] is None
    assert key["last_collected"] and not state["archived_keywords"]
    assert post(client, "/api/restore", backup, csrf).is_success
    assert client.get("/api/state").json()["keywords"] == [key]
    csrf = login(client, "archivereader")
    assert post(client, "/api/restore", backup, csrf).is_success
    restored = client.get("/api/state").json()
    assert not restored["keywords"] and restored["archived_keywords"][0]["keyword"] == "floor lamp"


def test_remove_keyword_protects_unfinished_jobs_and_deletes_unused_word(env):
    client, engine = env
    csrf = login(client)
    task = post(client, "/api/search", {"keyword": "desk"}, csrf).json()
    path = "/api/keywords/" + str(task["keyword"]["id"])
    rid = task["run_ids"][0]
    for status in ("queued", "waiting", "running"):
        with engine.begin() as conn:
            conn.execute(update(db.runs).where(db.runs.c.id == rid).values(status=status))
        result = post(client, path, {"action": "delete"}, csrf)
        assert result.status_code == 400 and "采集记录" in result.json()["detail"]
        assert client.get("/api/state").json()["keywords"][0]["enabled"]
    assert post(client, "/api/runs/"+rid, {"action":"cancel"}, csrf).is_success
    assert post(client, path, {"action":"delete"}, csrf).is_success
    assert post(client, "/api/keywords", {"keywords":"lamp"}, csrf).is_success
    kid = client.get("/api/state").json()["keywords"][0]["id"]
    assert post(client, f"/api/keywords/{kid}", {"action":"delete"}, csrf).is_success
    with engine.connect() as conn:
        assert conn.execute(select(db.keywords).where(db.keywords.c.id == kid)).first() is None
    state = client.get("/api/state").json()
    assert state["keywords"] == state["archived_keywords"] == []
    assert state["runs"][0]["status"] == "cancelled"
