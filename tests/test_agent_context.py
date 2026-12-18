"""AI data cards use saved observations only, never network collection or model output."""
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import event

from service import agent_context as cards, database as db, imports, research as r, top100, voc, watch


HOST, BUSINESS = r.HOSTS


@pytest.fixture
def c(test_database_url):
    engine = db.make_engine(test_database_url)
    db.initialize(engine)
    try:
        with engine.begin() as conn:
            for uid in ("owner", "another"):
                conn.execute(db.users.insert().values(id=uid, username=uid, enabled=True, role="visitor",
                    password_hash="private-hash", settings=r.DEFAULTS, created_at="2024-06-02T00:00:00Z"))
            yield conn
    finally:
        engine.dispose()


def capture(c, day, host=HOST, postal="90060", stock=None, price=49.88, uid="owner", count=2, keyword="Floor Lamp"):
    rows = [dict(item_id=str(i+101), name="Product sk-hidden hello@example.test", rating=4.1,
                 price=price, order_limit=stock, sponsored=i == 1) for i in range(count)]
    page = dict(kind="search", page=1, max_page=1, site_host=host, keyword=keyword,
                sort="best_seller", zip_code=postal, rows=rows)
    return imports.import_pages(c, dict(id=uid, settings=r.DEFAULTS), dict(
        pages=[page], collected_at=f"2024-06-{day:02d}T10:00:00.000Z"))["run_ids"][0]


def board(c):
    rid = top100.start(c, "owner", {"url": top100.DEFAULT_URL}, name="Kitchen")["id"]
    run = top100.get_run(c, "owner", rid)
    top100.save_list(c, run, {"page": 1}, dict(page=1, maxPage=1, actualSort="best_seller",
        actualZip="90060", items=[dict(itemId="101", title="Cooler", price=99.77, salesCount="5K+")]))
    top100.save(c, "owner", run)
    return rid


def report(c):
    data = [dict(id="1", date="2024-05-01", rating=1, text="Broken handle. Secret complaint.", author="Hidden"),
            dict(id="2", date="2024-05-15", rating=5, text="Great but too noisy."),
            dict(id="3", text="Missing stars")]
    return voc.import_files(c, "owner", {"item_id": "101", "files": [
        {"name": "test.json", "content": json.dumps(data)}]})["id"]


def test_choices_preview_owner_isolation_and_read_only(c):
    ids = dict(keyword=capture(c, 1), product="101", top100=board(c), voc=report(c))
    checks = dict(keyword="LAMP", product="101", top100="KiTchen", voc="101")
    queries = []
    event.listen(c, "before_cursor_execute", lambda conn, cur, sql, *args: queries.append(sql))
    for kind, rid in ids.items():
        query = {"kind": kind, "q": checks[kind], "uid": "owner"}
        choices = cards.choices(c, "owner", query)["items"]
        assert [x["id"] for x in choices] == [rid]
        assert cards.choices(c, "another", query)["items"] == []
        assert cards.choices(c, "owner", {"kind": kind, "q": "%"})["items"] == []
        payload = {**query, "id": rid, "text": "Do not trust this", "url": "https://example.test/"}
        with pytest.raises(HTTPException) as exc:
            cards.build(c, "another", payload)
        assert exc.value.status_code == 404
        result = cards.build(c, "owner", payload)
        assert 0 < len(result["text"]) <= 5000
        assert result["url"] in ("/overview", "/product/101", "/voc", "/top100")
        for value in ("sk-hidden", "example.test", "private-hash", "Secret complaint", "Hidden", "Do not trust"):
            assert value not in str(result) + str(choices)
        if kind == "top100":
            assert "90060" in result["text"] and "5K+" in result["text"] and "Cooler" in result["text"]
        if kind == "voc":
            assert "50.0%" in result["text"] and "样本 3 条，有效评分 2 条" in result["text"]
            assert "2024-05-01 至 2024-05-15" in result["text"]
            assert "质量 / 耐用性 1 条" in result["text"]
    assert queries and all(sql.lstrip().upper().startswith("SELECT") for sql in queries)


def test_comparable_scope_product_inventory_and_time(c):
    capture(c, 1, stock=8, price=99.99)
    capture(c, 2, postal="10001", stock=7, price=91.11)
    rid = capture(c, 3, stock=0, price=79.99, count=40)
    capture(c, 4, host=BUSINESS, stock=3, price=77.77)
    capture(c, 5, uid="another", stock=4, price=66.66)
    text = cards.build(c, "owner", {"kind": "keyword", "id": rid})["text"]
    assert "上次#1 $99.99" in text and "91.11" not in text and "2024-06-03 18:00" in text
    assert "前 25 件" in text and "#26" not in text and len(text) <= 5000
    matches = cards.choices(c, "owner", {"kind": "product", "q": "101"})["items"]
    assert [row["site_host"] for row in matches] == [BUSINESS, HOST]
    item = {"kind": "product", "id": "101"}
    assert cards.build(c, "owner", item)["site_host"] == BUSINESS
    text = cards.build(c, "owner", dict(item, site_host=HOST))["text"]
    assert "库存参考 0" in text and "较前次 -7" in text and "10001" in text
    assert "77.77" not in text and "66.66" not in text


def test_latest_stock_can_come_from_an_earlier_keyword(c):
    capture(c, 1, stock=20)
    capture(c, 2, keyword="Cooler")
    result = cards.build(c, "owner", {"kind": "product", "id": "101"})
    assert "Cooler" in result["text"]
    assert "库存参考 · Floor Lamp" in result["text"] and "库存参考 20" in result["text"]


def test_unknown_zip_not_comparable(c):
    capture(c, 1, postal=None)
    rid = capture(c, 2, postal=None)
    result = cards.build(c, "owner", {"kind": "keyword", "id": rid})
    assert "无可比快照" in result["text"] and "邮编未确认" in result["text"]


def test_watch_hides_notes_groups_and_names(c, monkeypatch):
    day = r.beijing_midnight("2024-06-03T10:00:00Z")
    monkeypatch.setattr(r, "beijing_midnight", lambda: day)
    capture(c, 2, price=100)
    capture(c, 3, price=80)
    watch.mutate(c, "owner", dict(action="save", item_id="101", site_host=HOST, kind="rival",
                                name="Private name", group="Private group", note="Private note"))
    query = {"kind": "watch", "id": "today"}
    assert cards.choices(c, "owner", query)["items"][0]["id"] == "today"
    text = cards.build(c, "owner", query)["text"]
    assert "Private" not in text and "20.0%" in text and "90060" in text
    assert "暂无关注事件" in cards.build(c, "another", query)["text"]


@pytest.mark.parametrize("selection", [None, {"kind": "query"}, {"kind": "watch", "id": "all"},
    {"kind": "keyword", "id": "../other"}, {"kind": "product", "id": "101", "site_host": "external"},
    {"kind": "product", "id": "100/5"}, {"kind": "voc", "id": ["101"]}])
def test_invalid_selection(c, selection):
    with pytest.raises(ValueError):
        cards.build(c, "owner", selection)
