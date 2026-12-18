"""Offline matching, evidence provenance and Beijing date windows for AI research."""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import event, update

from service import agent_context as ctx, agent_research as research, database as db, research as r, scheduling, watch
from test_agent_context import BUSINESS, HOST, board, c, capture, report


@pytest.fixture(autouse=True)
def today(monkeypatch):
    midnight = r.beijing_midnight
    day = datetime(2024, 6, 10, tzinfo=scheduling.BEIJING)
    monkeypatch.setattr(r, "beijing_midnight", lambda stamp=None: day if stamp is None else midnight(stamp))
    return day


def suggestions(c, question, uid="owner", **opts):
    return research.suggest(c, uid, dict(question=question, **opts))["items"]


def build(c, kind, rid, **opts):
    return research.build(c, "owner", dict(kind=kind, id=rid, **opts))


def test_multiple_ids_lookup_by_intent_and_isolation(c):
    previous = capture(c, 1)
    latest = capture(c, 2, price=30)
    capture(c, 3, price=66, uid="another", count=10)
    voc, top = report(c), board(c)
    seen = []
    event.listen(c, "before_cursor_execute", lambda conn, cur, sql, *args: seen.append(sql))
    items = suggestions(c, "比较 Item ID 102 和 101 的价格和库存")
    assert [x["id"] for x in items[:2]] == ["102", "101"]
    assert {x["id"] for x in items} == {"101", "102", voc, latest, top}
    assert not any(x["id"] == previous for x in items)
    assert suggestions(c, "商品 101 差评有哪些")[0]["id"] == voc
    assert suggestions(c, "TOP100 产品 101 在榜单排第几")[0]["id"] == top
    assert suggestions(c, "101 的关键词排名")[0]["kind"] in ("keyword", "product")
    assert suggestions(c, "分析 109 的库存") == []
    assert suggestions(c, "Floor lamp", "another")[0]["id"] != latest
    assert suggestions(c, "查一下 Kitchen", "another") == []
    assert suggestions(c, "库存走势怎么样") == []
    assert "sk-hidden" not in str(items) and "example.test" not in str(items)
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in seen)


def test_search_terms_match_latest_keyword_top100_and_product_titles(c):
    capture(c, 1, keyword="Floor Lamp Modern")
    key = capture(c, 2)
    capture(c, 3, keyword="落地灯")
    top = board(c)
    assert suggestions(c, "请分析 floor lamp 的排名")[0]["id"] == key
    assert suggestions(c, "关键词“落地灯”的趋势")[0]["kind"] == "keyword"
    assert suggestions(c, "查看产品 'Cooler' 所在的 TOP100 榜单")[0]["id"] == top
    assert suggestions(c, "TOP100 Kitchen")[0]["id"] == top
    assert suggestions(c, "TOP100 不存在的榜单") == []
    assert suggestions(c, "hello world") == []
    assert suggestions(c, "关键词‘xx%xx_’") == []


def test_dashboard_followups_no_unrelated_data(c):
    targets = [
        ("keyword", capture(c, 5), "请分析这份关键词快照中的价格带、评分和排名，列出 3 个值得跟踪的商品，并说明依据。"),
        ("product", "101", "总结这件商品的变化，区分确定的事实和可能原因，并建议下一步核查什么。"),
        ("top100", board(c), "根据这份榜单样本，分析头部商品的共同点和可能的差异化机会。"),
        ("voc", report(c), "请按影响程度总结主要差评主题，给出评论依据和可执行的产品改进建议。"),
    ]
    for kind, rid, question in targets:
        candidates = suggestions(c, question, hint={"kind": kind, "id": rid})
        assert [row["id"] for row in candidates] == [rid]
        assert candidates[0]["recommended"]
        assert not suggestions(c, "查一下 blender 的表现", hint={"kind": kind, "id": rid})


def test_focus_words_do_not_open_watchlist_and_partial_matches_require_selection(c):
    rid = capture(c, 9, keyword="Electric Snow Blower")
    question = "分析 Electric Snow Blower 近 30 天的价格走势，找出值得关注的商品。"
    items = suggestions(c, question)
    assert [(x["id"], x["recommended"]) for x in items] == [(rid, True)]
    assert not suggestions(c, "找出值得关注的商品")
    assert not suggestions(c, "哪些值得我关注")
    assert not suggestions(c, "Snow Blower 的变化")[0]["recommended"]
    assert suggestions(c, "今日关注有哪些变化？")[0]["recommended"]


def test_recommend_only_requested_sources_and_disambiguate_hosts(c):
    capture(c, 8)
    voc = report(c)
    top = board(c)

    def selected(question):
        rows = suggestions(c, question)
        assert all(type(row["recommended"]) is bool for row in rows)
        return {row["id"] for row in rows if row["recommended"]}

    assert selected("对比 101 和 102 的库存") == {"101", "102"}
    assert selected("101 的 VOC 评论") == {voc}
    assert selected("对比 101 的价格和差评") == {voc, "101"}
    assert selected("101 在 TOP100 榜单的位置") == {top}
    assert selected("查看最新榜单") == set()
    capture(c, 9, host=BUSINESS)
    assert selected("商品 101") == set()
    assert selected("Floor Lamp") == set()
    assert selected("消费者站商品 101 价格") == {"101"}


def test_windowed_product_trend_stock_and_ranks(c):
    capture(c, 3, price=38, stock=8)
    capture(c, 4, price=30, stock=7)
    capture(c, 5, price=None, stock=None)
    capture(c, 9, price=20, stock=0)
    capture(c, 10, price=49, host=BUSINESS)
    capture(c, 11, price=78, stock=91)
    items = suggestions(c, "帮我看消费者站 101 近 7 天的库存走势")
    assert items[0]["kind"] == "product" and items[0]["site_host"] == HOST
    assert all(it["days"] == 7 for it in items)
    result = research.build(c, "owner", items[0])
    assert result["days"] == 7 and "2024-06-04 至 2024-06-10" in result["text"]
    assert "$38" not in result["text"] and "$49" not in result["text"] and "$78" not in result["text"]
    price, rank, stock = result["charts"]
    assert price["values"] == [30, None, 20]
    assert rank["reverse"] and rank["values"] == [1, 1, 1]
    assert stock["values"] == [7, 0] and "较前次 -7" in result["text"]
    assert stock["labels"] == ["2024-06-04 18:00", "2024-06-09 18:00"]
    assert research.build(c, "owner", result) == result


def test_inventory_refreshed_inside_window_does_not_copy_stale_prices(c, today):
    rid = capture(c, 1, price=93, stock=29)
    t = db.observations.c
    boundary = r.utc_stamp(today - timedelta(days=6))
    c.execute(update(db.observations).where(t.run_id == rid, t.item_id == "101").values(order_limit_at=boundary))
    item = suggestions(c, "查询 101 过去七天库存")[0]
    assert item["id"] == "101" and item["days"] == 7
    result = research.build(c, "owner", item)
    assert result["charts"][0]["values"] == [29] and len(result["charts"]) == 1
    assert "$93" not in result["text"] and "2024-06-04 00:00" in result["text"]
    assert suggestions(c, "查询 102 近7天库存") == []


def test_keyword_days_exclude_old_comparisons_and_use_observed_samples(c):
    old = capture(c, 1, price=90)
    middle = capture(c, 6, price=45)
    capture(c, 7, price=20, postal="10001")
    latest = capture(c, 9, price=10)
    item = suggestions(c, "帮我查近7天 Floor Lamp 关键词平均价格")[0]
    assert item["kind"] == "keyword" and item["id"] == latest
    result = research.build(c, "owner", item)
    assert result["charts"][0]["values"] == [45, 10]
    assert "上次#1 $45.00" in result["text"] and "$90" not in result["text"]
    assert result["charts"][0]["labels"][0] in result["text"]
    assert "无可比快照" in build(c, "keyword", middle, days=7)["text"]
    with pytest.raises(HTTPException) as exc:
        build(c, "keyword", old, days=7)
    assert exc.value.status_code == 404


def test_voc_window_uses_publication_dates_excludes_unrated_and_does_not_send_quotes(c):
    rid = report(c)
    assert suggestions(c, "近7天的商品评论 101") == []
    items = suggestions(c, "近三十天 VOC 101")
    assert items[0]["id"] == rid and items[0]["days"] == 30
    result = research.build(c, "owner", items[0])
    assert result["charts"][0]["values"] == [0, 0, 0, 0, 1]
    assert "2024-05-15" in result["text"] and "2024-05-01" not in result["text"]
    all_reviews = build(c, "voc", rid, days=90)
    assert all_reviews["charts"][0]["values"] == [1, 0, 0, 0, 1]
    assert "Secret complaint" not in str(all_reviews) and "Hidden" not in str(all_reviews)


def test_suggestion_limits_hints_and_ownership(c):
    rid = capture(c, 10, count=9)
    candidate = dict(kind="keyword", id=rid, label="Injected", url="https://redacted.test")
    items = suggestions(c, "分析一下近3天的价格", hint=candidate)
    assert items[0]["id"] == rid and "Injected" not in str(items)
    assert suggestions(c, "分析一下", uid="another", hint=candidate) == []
    assert suggestions(c, "查看 999 的库存", hint=candidate) == []
    assert suggestions(c, "查看 999 的库存", hint={"kind": "product", "id": "999"}) == []
    assert len(suggestions(c, "对比 101 102 103 104 105 106 107 108")) <= 5
    for kind, target in (("keyword", rid), ("voc", report(c)), ("top100", board(c)), ("product", "101")):
        with pytest.raises(HTTPException) as exc:
            research.build(c, "another", {"kind": kind, "id": target})
        assert exc.value.status_code == 404


def test_plots_backed_by_previews_and_old_interface_unchanged(c):
    rid = capture(c, 10, count=40, stock=0)
    voc = report(c)
    top = board(c)
    assert "charts" not in ctx.build(c, "owner", {"kind": "keyword", "id": rid})
    assert build(c, "top100", top)["charts"][0]["values"] == [99.77]
    for kind, target in (("keyword", rid), ("voc", voc), ("top100", top), ("product", "101")):
        result = build(c, kind, target, text="Injected", charts=[{"title": "Injected"}])
        assert "Injected" not in str(result) and 0 < len(result["text"]) <= 5000
        assert 1 <= len(result["charts"]) <= 3
        for chart in result["charts"]:
            assert chart["type"] in ("line", "bar") and chart["title"] and chart["unit"]
            assert 0 < len(chart["labels"]) == len(chart["values"]) <= 18
            assert all(str(label) in result["text"] for label in chart["labels"])
            assert all(value is None or type(value) in (int, float) for value in chart["values"])


def test_today_only_events_do_not_expose_notes(c):
    capture(c, 9, price=100)
    capture(c, 10, price=80)
    watch.mutate(c, "owner", dict(action="save", item_id="101", site_host=HOST, kind="rival", note="Private note"))
    item = suggestions(c, "今日关注有哪些异动？")[0]
    result = research.build(c, "owner", item)
    assert item["kind"] == "watch" and result["charts"][0]["values"] == [1]
    assert "Private" not in str(result) and "20.0%" in result["text"]
    assert research.build(c, "another", item)["charts"] == []


@pytest.mark.parametrize("days", [0, -1, 366, True, "7", [], 7.1])
def test_invalid_windows_rejected(c, days):
    with pytest.raises(ValueError):
        build(c, "watch", "today", days=days)
