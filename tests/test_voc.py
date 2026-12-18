import csv
import io
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update

from service import database as db, voc_models
from service.voc_engine import ai
from test_server import create_user, env, login, post

JOBS = "/api/voc/jobs"
CLIENT = {"client_id": "voc-test-client-0001", "voc": True}


def test_voc_import_reports_and_owner_isolation(env):
    client, _ = env
    csrf = login(client)
    data = {"item_id": "542", "host": "business.walmart.com", "files": [{"name": "reviews.csv",
        "content": 'reviewId,reviewTitle,reviewText,rating,date\nv1,Excellent,Great quality,5,2026-01-01\n'
                   'v1,Excellent,Great quality,5,2026-01-01\n'
                   'v2,Disappointed,=Broken after one use,1,2026-01-02\n'}]}
    response = post(client, "/api/voc/import", data, csrf)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["duplicates"] == 1 and result["count"] == 2
    path = f"{JOBS}/{result['id']}"
    report = client.get(path).json()
    assert report["completion"] == "sample" and report["analysis"]["metrics"]["average"] == 3
    assert client.get(path + "/reviews?star=bad&q=broken").json()["total"] == 1
    download = client.get(path + "/export?format=csv")
    records = list(csv.DictReader(io.StringIO(download.content.decode("utf-8-sig"))))
    assert records[1]["text"] == "'=Broken after one use"
    offline = client.get(path + "/export?format=html").text
    assert 'id="report-data"' in offline
    restored = post(client, "/api/voc/import", {"files":[{"name":"report.html","content":offline}]}, csrf)
    assert restored.status_code == 200, restored.text
    assert restored.json()["item_id"] == "542" and restored.json()["count"] == 2
    assert len(client.get(path + "/export?format=json").json()["reviews"]) == 2
    create_user(client, csrf, "voc_other")
    login(client, "voc_other")
    assert client.get(path).status_code == 404
    assert client.get(path + "/export?format=csv").status_code == 404


def test_voc_page_checkpoint_and_duplicate_page(env):
    client, _ = env
    csrf = login(client)
    run = post(client, JOBS, {"item_id":"https://www.walmart.com/ip/Product/123", "page_limit":1}, csrf).json()
    path = f"{JOBS}/{run['id']}"

    def next_job():
        return post(client, "/api/browser/next", CLIENT, csrf).json()

    def submit(job, data, status="ready"):
        return post(client, "/api/browser/voc-result", {**CLIENT, "run_id":run["id"], "seq":job["seq"],
                    "url":job["url"], "data":data, "status":status}, csrf)

    first = next_job()
    assert first["mode"] == "voc-product"
    submit(first, {"product":{"usItemId":"123","name":"Blue product"}})
    job = next_job()
    assert job["mode"] == "voc-reviews" and "page=1" in job["url"]
    assert submit(job, {}, "blocked").json()["status"] == "verifying"
    assert post(client, path, {"action":"resume"}, csrf).status_code == 200
    assert submit(next_job(), {}, "error").json()["status"] == "failed"
    assert client.get(path).json()["next_page"] == 1
    assert post(client, path, {"action":"resume"}, csrf).status_code == 200
    data = {"observed_page":1, "reviews":{"customerReviews":[{"reviewId":"v1","reviewText":"Solid build","rating":5}],
            "reviewsWithTextCount":2, "pagination":{"pages":[{"num":1,"active":True},{"num":2}]}}}
    assert submit(next_job(), data).json()["status"] == "limited"
    assert client.get(path).json()["next_page"] == 2
    post(client, path, {"action":"resume"}, csrf)
    second = next_job()
    assert "page=2" in second["url"]
    data["observed_page"] = 2
    data["reviews"]["pagination"]["pages"] = [{"num":1},{"num":2,"active":True}]
    assert submit(second, data).status_code == 400
    data["reviews"]["customerReviews"][0]["reviewId"] = "v2"
    assert submit(second, data).json()["status"] == "completed"
    assert submit(second, data).json()["status"] == "completed"
    assert client.get(path).json()["pages_completed"] == [1,2]


def test_reviewed_issues_are_bound_to_evidence_scope_and_account(env):
    client, engine = env
    csrf = login(client)
    records = [
        {"id": "low", "item_id": "542", "text": "Very poor quality.", "rating": 2},
        {"id": "high", "item_id": "543", "text": "Poor quality.", "rating": 4},
        {"id": "mid", "item_id": "542", "text": "Poor quality.", "rating": 3},
    ]
    job = post(client, "/api/voc/import", {"item_id": "542", "files": [
        {"name":"reviews.json", "content": json.dumps(records)}]}, csrf).json()
    path = f"{JOBS}/{job['id']}"
    label = "质量 / 耐用性"
    filters = dict(tag=label, sentiment="negative", star="complaints")
    assert client.get(path + "/reviews", params=filters).json()["total"] == 2
    assert client.get(path + "/reviews?method=untrusted").status_code == 400
    def mark(value=True):
        return post(client, path + "/review-topic", {**payload, "reviewed": value}, csrf)
    report = client.get(path).json()
    assert not report["reviewed_topics"]
    payload = dict(variant="all", label=label, revision=report["topic_revisions"][label])
    assert mark("yes").status_code == 400
    assert mark().json()["reviewed_topics"] == [label]
    assert client.get(path).json()["reviewed_topics"] == [label]
    assert client.get(path + "?variant=current").json()["reviewed_topics"] == []
    assert mark(False).json()["reviewed_topics"] == []
    assert mark().json()["reviewed_topics"] == [label]
    assert "topic_checks" not in client.get(JOBS).json()["jobs"][0]
    with engine.begin() as c:
        table = db.voc_reviews
        where = (table.c.job_id == job["id"], table.c.review_id == "high")
        original = c.execute(select(table.c.data).where(*where)).scalar_one()
        tags = [dict(dimension="功能价值", label=label, sentiment="negative", evidence="Poor quality.")]
        c.execute(update(table).where(*where).values(data={**original, "analysis":{"method":"ai", "tags":tags}}))
    assert mark().status_code == 409
    assert not client.get(path).json()["reviewed_topics"]
    for source, expected in (("rule", "low"), ("ai", "high")):
        args = {**filters, "method": source}
        result = client.get(path+"/reviews", params=args).json()
        assert [row["id"] for row in result["rows"]] == [expected]
        out = client.get(path+"/export", params={**args, "format":"json"}).json()
        assert out["filtered_sample"] and out["reviews"] == result["rows"]
    assert client.get(path+"/export?format=json&method=ai").json()["filtered_sample"]
    create_user(client, csrf, "separate")
    csrf = login(client, "separate")
    assert mark().status_code == 404


def test_product_lookup_reaches_beyond_recent_jobs_for_the_same_site_only(env):
    client, engine = env
    csrf = login(client)
    job = post(client, "/api/voc/import", {"item_id":"542","host":"business.walmart.com",
        "files":[{"name":"data.json","content":'[{"id":"a","rating":1,"text":"Poor quality."}]'}]}, csrf).json()
    with engine.begin() as c:
        row = c.execute(select(db.voc_jobs).where(db.voc_jobs.c.id == job["id"])).mappings().one()
        c.execute(db.voc_jobs.insert(), [
            {**row, "id":f"copy-{n}", "created_at":"2031-01-01T00:00:00.000Z",
             "data":{**row["data"], "item_id":"989"}} for n in range(60)])
    def history(host):
        return client.get(JOBS, params={"item_id":"542","host":host}).json()["jobs"]
    assert len(history("www.walmart.com")) == 60
    jobs = history("business.walmart.com")
    assert len(jobs) == 61 and jobs[-1]["id"] == job["id"]
    create_user(client, csrf, "distinct")
    login(client, "distinct")
    assert not history("business.walmart.com")


def test_variant_scope_reason_counts_and_exports_agree(env):
    client, _ = env
    csrf = login(client)
    records = [
        {"id": "bad", "item_id": "542", "text": "Fast shipping, very poor quality.", "rating": 2},
        {"id": "mixed", "item_id": "542", "text": "Good quality. Shipping was slow.", "rating": 2},
        {"id": "high", "item_id": "543", "text": "It works well, but the fan is loud.", "rating": 5},
        {"id": "unknown", "text": "It works well, but the fan is loud.", "rating": 4},
    ]
    result = post(client, "/api/voc/import", {"item_id": "542", "files": [
        {"name": "reviews.json", "content": json.dumps(records)}]}, csrf)
    assert result.status_code == 200, result.text
    path = f"{JOBS}/{result.json()['id']}"
    report = client.get(path + "?variant=current").json()
    assert report["variant_counts"] == {"all": 4, "current": 2, "other": 1, "unknown": 1}
    assert report["analysis"]["metrics"]["count"] == 2
    quality = next(x for x in report["analysis"]["negative"]["items"] if x["label"] == "质量 / 耐用性")
    assert quality["count"] == 1
    filters = {"variant": "current", "star": "bad", "tag": quality["label"], "sentiment": "negative"}
    detail = client.get(path + "/reviews", params=filters).json()
    assert detail["total"] == quality["count"] and detail["rows"][0]["id"] == "bad"
    labels = {(t["label"], t["sentiment"]) for t in detail["rows"][0]["analysis"]["tags"]}
    assert ("物流 / 包装", "positive") in labels and ("物流 / 包装", "negative") not in labels
    exported = client.get(path + "/export", params={**filters, "format": "json"}).json()
    assert exported["count"] == 1 and exported["analysis"]["metrics"]["count"] == 1
    assert exported["filtered_sample"] and [r["id"] for r in exported["reviews"]] == ["bad"]
    scopes = {"other": "high", "unknown": "unknown"}
    for scope, identifier in scopes.items():
        high = client.get(path, params={"variant": scope}).json()["analysis"]["high_star_complaints"]
        assert (high["count"], high["denominator"]) == (1, 1)
        filters = {"variant": scope, "star": "good", "sentiment": "negative"}
        detail = client.get(path + "/reviews", params=filters).json()
        assert [r["id"] for r in detail["rows"]] == [identifier]
        csv_file = client.get(path + "/export", params=filters).content.decode("utf-8-sig")
        row, = csv.DictReader(io.StringIO(csv_file))
        assert row["id"] == identifier
        assert row["item_id_source"] == ("unknown" if scope == "unknown" else "reported")


def test_legacy_backfilled_item_id_is_unverified_without_rewriting_storage(env):
    client, engine = env
    csrf = login(client)
    previous = {"mode": "browser", "source": "browser", "item_id": "542", "reviews": [
        {"id": "legacy-exact", "item_id": "542", "text": "Good quality", "rating": 5},
        {"id": "legacy-other", "item_id": "543", "text": "Poor quality", "rating": 2},
    ]}
    imported = post(client, "/api/voc/import", {"files": [
        {"name": "legacy-voc.json", "content": json.dumps(previous)}]}, csrf).json()
    path = f"{JOBS}/{imported['id']}"
    for label in ("legacy-exact", "legacy-other"):
        criteria = (db.voc_reviews.c.job_id == imported["id"], db.voc_reviews.c.review_id == label)
        with engine.begin() as c:
            stored = c.execute(select(db.voc_reviews.c.data).where(*criteria)).scalar_one()
            stored.pop("item_id_source")
            stored["item_id"] = "542" if label == "legacy-exact" else "543"
            c.execute(update(db.voc_reviews).where(*criteria).values(data=stored))
    assert client.get(path + "/reviews?variant=current").json()["total"] == 0
    row, = client.get(path + "/reviews?variant=unknown").json()["rows"]
    assert row["item_id"] == "" and row["item_id_source"] == "legacy"
    assert client.get(path + "/reviews?variant=other").json()["rows"][0]["item_id"] == "543"
    with engine.connect() as c:
        stored = c.execute(select(db.voc_reviews.c.data).where(
            db.voc_reviews.c.job_id == imported["id"], db.voc_reviews.c.review_id == "legacy-exact"
        )).scalar_one()
    assert stored["item_id"] == "542" and "item_id_source" not in stored


def test_voc_ai_requires_confirmation_and_stores_evidence(env, monkeypatch):
    client, _ = env
    csrf = login(client)
    run = post(client, "/api/voc/import", {"item_id":"123","host":"www.walmart.com","files":[
        {"name":"reviews.json","content":'[{"id":"u1","text":"It is easy to clean","rating":5}]'}]}, csrf).json()
    path = f"{JOBS}/{run['id']}"
    monkeypatch.setattr(ai, "public_config", lambda: {"configured":True,"model":"test"})
    monkeypatch.setattr(ai, "analyze_batch", lambda rows: ai.validate({"reviews":[{"id":"u1","tags":[{
        "dimension":"功能价值","label":"易用","sentiment":"positive","evidence":"easy to clean"}]}]}, rows, model="test"))
    assert post(client, path + "/ai", {"limit":1}, csrf).status_code == 400
    assert post(client, path + "/ai", {"limit":1,"confirm":True}, csrf).status_code == 200
    assert client.get(path).json()["analysis"]["metrics"]["ai_count"] == 1
    label = client.get(path + "/reviews").json()["rows"][0]["analysis"]["tags"][0]
    assert label["evidence"] == "easy to clean"


def test_personal_model_credentials_and_analysis_are_scoped_to_the_account(env, monkeypatch):
    client, engine = env
    csrf = login(client)
    monkeypatch.setenv("VOC_MODEL_SECRET", "test-only-encryption-secret-at-least-32-chars")
    monkeypatch.delenv("VOC_AI_WORKBUDDY_BASE_URL", raising=False)
    key = "fixture-key-personal-claude"
    url = "/api/voc/model"
    saved = post(client, url, {"provider": "claude", "model": "claude-sonnet-test", "api_key": key}, csrf)
    assert saved.status_code == 200 and key not in saved.text
    revision = saved.json()["active"]["revision"]
    with engine.connect() as c:
        assert key not in c.execute(select(db.voc_models.c.sealed_key)).scalar_one()
    for route in (url, JOBS, "/api/state", "/api/backup"):
        assert key not in client.get(route).text
    links = saved.json()["links"]
    assert len(links) == 6 and ["API 大模型 Key 导航", "https://sginb.com/"] in links

    assert post(client, url, {"provider": "deepseek", "model": "deepseek-flash"}, csrf).status_code == 400
    updated = post(client, url, {"provider": "claude", "model": "claude-sonnet-latest"}, csrf)
    assert updated.status_code == 200 and updated.json()["active"]["revision"] != revision
    active = updated.json()["active"]
    calls = []

    def fake_completion(credentials, system, content, *, testing=False):
        calls.append((testing, credentials, content))
        return {"ok": True} if testing else {"reviews": [{"id": "r1", "tags": []}]}

    monkeypatch.setattr(ai, "completion", fake_completion)
    assert post(client, url + "/test", {"config_revision": revision}, csrf).status_code == 400
    assert post(client, url + "/test", {"config_revision": active["revision"]}, csrf).status_code == 200
    assert calls[-1][0] is True and "r1" not in calls[-1][2]
    imported = post(client, "/api/voc/import", {"item_id": "123", "files": [{"name": "reviews.json",
        "content": '[{"id":"r1","text":"Easy to clean","author":"Private Author","rating":5}]'}]}, csrf).json()
    target = JOBS + "/" + imported["id"] + "/ai"
    assert post(client, target, {"confirm": True}, csrf).status_code == 400
    assert post(client, target, {"confirm": True, "config_revision": active["revision"]}, csrf).status_code == 200
    assert calls[-1][1]["key"] == key and calls[-1][1]["provider"] == "claude"
    assert calls[-1][1]["model"] == "claude-sonnet-latest" and "Private Author" not in calls[-1][2]

    create_user(client, csrf, "other_model_user")
    other = login(client, "other_model_user")
    assert client.get(url).json()["active"]["source"] == "server"
    assert post(client, url + "/test", {"config_revision": active["revision"]}, other).status_code == 400
    assert post(client, url, {"action": "remove"}, other).status_code == 200
    owner = login(client)
    assert client.get(url).json()["active"]["revision"] == active["revision"]
    assert post(client, url, {"action": "remove"}, owner).json()["active"]["source"] == "server"


@pytest.mark.parametrize("provider", tuple(voc_models.PROVIDERS))
def test_personal_provider_transport(provider, monkeypatch):
    monkeypatch.setenv("VOC_AI_WORKBUDDY_BASE_URL", "https://workbuddy-gateway.example/v1")
    key = "fixture-key-transport"
    endpoint = voc_models.endpoint(provider)
    seen = []

    def fake_open(req, timeout):
        body = json.loads(req.data)
        headers = {name.lower(): value for name, value in req.header_items()}
        seen.append((req.full_url, headers, body))
        text = '{"ok":true}'
        if provider == "claude":
            response = {"content": [{"type": "thinking", "thinking": "discard"}, {"type": "text", "text": text}]}
        else:
            response = {"choices": [{"message": {"content": "<think>discard</think>" + text}}]}
        return io.BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(ai, "build_opener", lambda handler: SimpleNamespace(open=fake_open))
    ai.test_model({"provider": provider, "model": "fixture-model", "key": key, "base": endpoint})
    path, headers, body = seen[0]
    assert body["model"] == "fixture-model"
    assert path == endpoint + ("/messages" if provider == "claude" else "/chat/completions")
    assert headers["x-api-key" if provider == "claude" else "authorization"] == (key if provider == "claude" else "Bearer " + key)
    if provider == "workbuddy":
        assert headers["x-api-key"] == key
