"""Account-local daily/weekly alerts computed entirely from saved observations.

The API caller locks the authenticated user for writes. Only rules and acknowledgement
IDs are persisted. Changing a source or clearing research data cannot leave a copy
of an obsolete alert in the inbox or an AI preview.
"""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
import re

from fastapi import HTTPException
from sqlalchemy import String, and_, case, cast, func, select

from . import agent_context as ctx, database as db, research as r, voc, watch

TYPES = ("rank", "price", "stock", "voc", "opportunity")
DEFAULTS = dict(rank_limit=10, price_drop=10, stock_drop=20, bad_rate=30,
                low_reviews=100, high_rank=10, enabled=list(TYPES), group="")
LIMIT = 500
TABLE = db.workspace_entries


def _validate(rules, groups):
    if not isinstance(rules, dict) or set(rules) != set(DEFAULTS):
        raise ValueError("请检查预警规则是否完整。")
    for field in ("rank_limit", "price_drop", "stock_drop", "bad_rate", "low_reviews", "high_rank"):
        low, high = (0, 100000) if field == "low_reviews" else (1, 100)
        if type(rules[field]) is not int or not low <= rules[field] <= high:
            raise ValueError(f"预警阈值须为 {low}–{high} 的整数。")
    enabled = rules["enabled"]
    if (not isinstance(enabled, list) or any(e not in TYPES for e in enabled)
            or len(enabled) != len(set(enabled))):
        raise ValueError("请检查启用的预警类型。")
    if rules["group"] not in ["", *groups]:
        raise ValueError("请选择当前账号已有的关注分组。")


def _where(uid, scope):
    t = TABLE.c
    return t.owner_id == uid, t.section == "briefing", t.scope == scope


def _save(c, uid, scope, key, data):
    where = (*_where(uid, scope), TABLE.c.id == key)
    values = dict(data=data, updated_at=r.now())
    if not c.execute(TABLE.update().where(*where).values(**values)).rowcount:
        c.execute(TABLE.insert().values(owner_id=uid, section="briefing", scope=scope,
                                       id=key, name=scope, **values))


def _window(days, end_date):
    if str(days) not in ("1", "7"):
        raise ValueError("请选择日报或周报。")
    today = r.beijing_midnight().date()
    if end_date is None:
        end_date = today.isoformat()
    try:
        end = date.fromisoformat(end_date)
        if end.isoformat() != end_date or not date(1970, 1, 7) <= end <= today:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("请选择有效的结束日期，不能晚于北京时间今天。") from None
    start = (end - timedelta(days=int(days)-1)).isoformat()
    return int(days), start, end_date, today.isoformat(), r.period_bounds(f"custom:{start}:{end_date}")


def _event(kind, item, sample, title, detail, before, after, *, report_id=None):
    source = {field: sample.get(field) for field in
              ("at", "keyword", "keyword_id", "run_id", "previous_id", "previous_at", "zip_code")}
    source["scope"] = watch._scope(sample) if sample.get("run_id") else None
    if sample.get("history_zip"):
        # An inventory backfill may report a different delivery ZIP from the
        # keyword run. Link the chart to the run, but label the inventory ZIP.
        source["scope"] = watch._scope(dict(sample, zip_code=sample["history_zip"]))
    return dict(type=kind, level="opportunity" if kind == "opportunity" else "risk",
                item_id=item["item_id"], name=item.get("name") or item["item_id"],
                site_host=item["site_host"], group=item.get("group", ""), title=title,
                detail=detail, before=before, after=after, report_id=report_id, **source)


def _movements(c, uid, samples, rules, watched, emit):
    ids = {iid for (_, iid), it in watched.items()
           if (it["kind"] == "mine" and "rank" in rules["enabled"])
           or (it["kind"] == "rival" and "price" in rules["enabled"])}
    pairs = [s for s in samples if s["previous_id"]]
    rows = watch._readings(c, uid, pairs, ids, prices=True)
    for s in pairs:
        current, prior = rows.get(s["run_id"], {}), rows.get(s["previous_id"], {})
        for iid in sorted(current.keys() & prior.keys()):
            item = watched.get((s["site_host"], iid))
            if not item:
                continue
            old, new = prior[iid], current[iid]
            if item["kind"] == "mine" and "rank" in rules["enabled"]:
                a, b = old["organic_rank"], new["organic_rank"]
                if a and b and a <= rules["rank_limit"] < b:
                    emit(_event("rank", item, s, f"自然排名跌出前 {rules['rank_limit']}",
                                f"第 {a} → 第 {b}，下降 {b-a} 位。", a, b))
            elif item["kind"] == "rival" and "price" in rules["enabled"]:
                if any(old[k] and new[k] and old[k] != new[k] for k in ("seller_id", "variant_id")):
                    continue
                def change(kind, product, title, detail):
                    a, b = detail["before"], detail["after"]
                    check = " · 待核实" if kind == "check" else ""
                    emit(_event("price", product, s, "竞品观测价格下降" + check,
                                f"{ctx._price(a)} → {ctx._price(b)}，{detail['reason']}。", a, b))
                watch._price_change(change, dict(item, price_drop=rules["price_drop"]), s, old, new)


def _opportunities(c, uid, samples, rules, watched, emit):
    # Use the last complete run per context. Never substitute rating_count for review_count.
    latest = {}
    for s in samples:
        latest.setdefault((s["keyword_id"], watch._scope(s)), s)
    runs = {s["run_id"]: s for s in latest.values()}
    ids = list(runs)
    o = db.observations.c
    owner = cast(o.owner_id, String) if c.dialect.name == "sqlite" else o.owner_id
    for offset in range(0, len(ids), 400):
        stmt = (select(o.run_id, o.item_id, o.organic_rank, o.review_count,
                       o.snapshot_meta["name"].as_string().label("name"))
                .where(owner == uid, o.run_id.in_(ids[offset:offset+400]),
                       o.organic_rank.between(1, rules["high_rank"]), o.sponsored.is_(False),
                       o.review_count.between(0, rules["low_reviews"])))
        for row in c.execute(stmt):
            s = runs[row.run_id]
            host = s["site_host"]
            item = watched.get((host, row.item_id))
            if (rules["group"] and not item) or (item and item["kind"] == "mine"):
                continue
            item = item or dict(site_host=host, item_id=row.item_id, name=row.name)
            emit(_event("opportunity", item, dict(s, previous_id=None, previous_at=None),
                        "低评高排", f"自然排名第 {row.organic_rank}，文字评论 {row.review_count} 条。",
                        None, row.organic_rank))


def _search(c, uid, bounds, rules, watched, emit, notes):
    runs = db.runs.c
    pages = runs.data["expected_pages"].as_integer()
    compare = bool(watched) and ("rank" in rules["enabled"] or "price" in rules["enabled"])
    if compare:
        source = watch._samples(uid)
    else:
        # Most new accounts only use opportunity alerts. Don't run correlated
        # predecessor lookups on their complete history for the unread badge.
        k = db.keywords.c
        source = (select(runs.id.label("run_id"), runs.collected_at.label("at"), k.keyword,
                         runs.keyword_id, runs.site_host, runs.sort, watch._group()[-1].label("zip_code"))
                  .join(db.keywords, and_(k.id == runs.keyword_id, k.owner_id == uid)))
    stmt = (source.where(*r.saved_searches(uid), *bounds.filters(runs.collected_at),
            runs.data["search_complete"].as_integer() == 1, runs.data["page_count"].as_integer() == pages)
            .order_by(*r.HISTORY_ORDER).limit(1501))
    samples = c.execute(stmt).mappings().all()
    if len(samples) > 1500:
        samples = samples[:1500]
        notes.append("关键词统计限最近 1,500 次完整快照。")
    if compare:
        _movements(c, uid, samples, rules, watched, emit)
        if samples and not any(s["previous_id"] for s in samples):
            notes.append("缺少同关键词、站点、排序、邮编和页数的前次完整快照，暂不比较排名与价格。")
    if "opportunity" in rules["enabled"]:
        _opportunities(c, uid, samples, rules, watched, emit)
    return len({s["keyword_id"] for s in samples}), len(samples)


def _stock(c, uid, bounds, rules, watched, emit):
    """Use the observation time, including replaced inventory on an older snapshot.

    Compare only identical item, keyword, source, sort, site and confirmed delivery
    postcode. Collapse repeated imports of the same instant before calculating lag.
    """
    o, a, s, k = db.observations.c, db.inventory_archive.c, db.runs.c, db.keywords.c
    ids = list({iid for host, iid in watched})
    live = select(o.run_id, o.item_id, o.order_limit.label("qty"), o.order_limit_at.label("stamp"),
                  o.snapshot_meta["order_limit_zip"].as_string().label("postal"),
                  o.snapshot_meta["order_limit_source"].as_string().label("origin")).where(
        o.owner_id == uid, o.item_id.in_(ids), o.order_limit.is_not(None))
    archive = select(a.run_id, a.item_id, a.order_limit, a.observed_at, a.zip_code, a.source).where(
        a.owner_id == uid, a.item_id.in_(ids), a.observed_at < bounds.end)
    stock = live.union_all(archive).subquery()
    t = stock.c
    at = func.coalesce(func.nullif(t.stamp, ""), s.collected_at)
    parts = [s.keyword_id, s.site_host, s.sort, t.item_id, t.postal, t.origin]
    points = (select(*parts, at.label("at"), func.max(t.run_id).label("run_id"),
                     func.min(t.qty).label("qty"))
              .select_from(stock.join(db.runs, t.run_id == s.id))
              .where(*r.saved_searches(uid), at < bounds.end, t.postal.is_not(None),
                     t.origin.in_(("product", "search")))
              .group_by(*parts, at).having(func.min(t.qty) == func.max(t.qty))).subquery()
    p = points.c
    key = [p.keyword_id, p.site_host, p.sort, p.item_id, p.postal, p.origin]

    def lag(column):
        return func.lag(column).over(partition_by=key, order_by=p.at)

    changes = select(points, lag(p.qty).label("prior"), lag(p.at).label("previous_at"),
                     lag(p.run_id).label("previous_id")).subquery()
    ch = changes.c
    stmt = (select(changes, k.keyword, watch._group()[-1].label("history_zip")).select_from(changes)
            .join(db.keywords, and_(k.id == ch.keyword_id, k.owner_id == uid))
            .join(db.runs, and_(s.id == ch.run_id, s.owner_id == uid))
            .where(*bounds.filters(ch.at), ch.prior > 0, ch.qty >= 0,
                   (ch.prior-ch.qty) * 100.0 >= ch.prior * float(rules["stock_drop"])))
    for row in c.execute(stmt).mappings():
        item = watched.get((row["site_host"], row["item_id"]))
        if not item or not re.fullmatch("[0-9]{5}", row["postal"]):
            continue
        a, b = row["prior"], row["qty"]
        instants = [r.inventory_instant(row[key]) for key in ("previous_at", "at")]
        if all(instants) and instants[0] < instants[1]:
            emit(_event("stock", item, dict(row, zip_code=row["postal"]), "库存参考下降",
                        f"{a:,} → {b:,}，减少 {a-b:,}（{(a-b)*100/a:.1f}%）。库存参考不等于销量。",
                        a, b))


def _reports(c, uid, bounds, rules, watched, emit, notes):
    j, v = db.voc_jobs.c, db.voc_reviews.c
    query = (select(j.id, j.created_at, j.data["host"].as_string().label("host"),
                    j.data["item_id"].as_string().label("iid"),
                    j.data["product"]["name"].as_string().label("name"))
             .where(j.owner_id == uid, *bounds.filters(j.created_at), j.status.not_in(voc.ACTIVE),
                    j.data["count"].as_integer() > 0)
             .order_by(j.created_at.desc(), j.id.desc()))
    if "voc" not in rules["enabled"]:
        return c.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    latest = {}
    total = 0
    for row in c.execute(query):
        total += 1
        key = row.host, row.iid
        if not rules["group"] or key in watched:
            latest.setdefault(key, row)
    if len(latest) > 100:
        notes.append("VOC 预警最多分析本期最近 100 件商品，每件取同站点最新一份报告。")
    # Count only the report's own dated and rated sample. Never fetch review text
    # or reviewer identities, or combine the same review across several reports.
    by_date = defaultdict(dict)
    for row in list(latest.values())[:100]:
        day = r.beijing_midnight(row.created_at).date()
        by_date[day][row.id] = row
    for day, jobs in by_date.items():
        stars = v.data["rating"].as_integer()
        stamp = v.data["date"].as_string()
        query = (select(v.job_id, func.count(), func.sum(case((stars <= 2, 1), else_=0)))
                 .where(v.job_id.in_(jobs), stars.between(1, 5),
                        stamp.between((day-timedelta(days=29)).isoformat(), day.isoformat()))
                 .group_by(v.job_id).having(func.count() >= 5))
        for job_id, count, bad in c.execute(query):
            if bad*100 < rules["bad_rate"] * count:
                continue
            row = jobs[job_id]
            rate = round(bad*100/count, 1)
            item = watched.get((row.host, row.iid)) or dict(site_host=row.host, item_id=row.iid, name=row.name)
            emit(_event("voc", item, dict(at=row.created_at), "近期差评率偏高",
                        f"报告日前 30 天（含当日）有评分的 {count} 条样本中，1–2 星 {bad} 条"
                        f"（{rate:g}%），可能含其他变体。", None, rate, report_id=job_id))
    return total


def _summary(c, uid, window, rules, watched):
    days, start, end, today, bounds = window
    notes = []
    events = []
    # Keep a bounded set of the latest alerts; risk precedes opportunity at the
    # display limit, with deterministic ties regardless of database row order.
    def priority(e):
        return e["level"] == "risk", e["at"], e["id"]

    def emit(event):
        key = tuple(event[f] for f in ("type", "item_id", "site_host", "run_id", "previous_id",
                                       "report_id", "at", "previous_at", "before", "after", "detail"))
        event["id"] = sha256(str((uid, key)).encode()).hexdigest()
        events.append(event)
        if len(events) > LIMIT*2:
            events[:] = sorted(events, key=priority, reverse=True)[:LIMIT+1]

    if not watched and any(t in rules["enabled"] for t in ("rank", "price", "stock")):
        notes.append("请在「今日关注」添加自家商品或竞品，匹配排名、降价和库存预警。")
    keywords, samples = _search(c, uid, bounds, rules, watched, emit, notes)
    reports = _reports(c, uid, bounds, rules, watched, emit, notes)
    if watched and "stock" in rules["enabled"]:
        _stock(c, uid, bounds, rules, watched, emit)
    if len(events) > LIMIT:
        notes.append(f"本期提醒较多，优先展示风险，统计和显示最多 {LIMIT} 条。")
        events = sorted(events, key=priority, reverse=True)[:LIMIT]
    events.sort(key=lambda e: (e["at"], e["id"]), reverse=True)
    t = TABLE.c
    rows = c.execute(select(t.data).where(*_where(uid, "read"), t.id.between(start, end))).scalars()
    read = {key for ids in rows for key in ids}
    for e in events:
        e["read"] = e["id"] in read
    risk = sum(e["level"] == "risk" for e in events)
    metrics = dict(samples=samples, keywords=keywords, watched=len(watched), reports=reports,
                   risk=risk, opportunity=len(events)-risk)
    return dict(days=days, start_date=start, end_date=end, today=today, notes=notes, metrics=metrics,
                rules=rules, events=events, unread=sum(not e["read"] for e in events))


def _state(c, uid):
    items = watch.items(c, uid)["items"]
    groups = sorted({it["group"] for it in items if it.get("group")})
    rules = c.scalar(select(TABLE.c.data).where(*_where(uid, "rules"), TABLE.c.id == "current"))
    return items, groups, rules or DEFAULTS.copy()


def _result(c, uid, window, items, groups, rules):
    watched = {(it["site_host"], it["item_id"]): it for it in items
               if not rules["group"] or it.get("group") == rules["group"]}
    result = _summary(c, uid, window, rules, watched)
    if rules["group"] and rules["group"] not in groups:
        result["notes"].insert(0, "原关注分组已不存在，请更新预警规则。")
    return dict(result, groups=groups)


def summary(c, uid, days=1, end_date=None):
    return _result(c, uid, _window(days, end_date), *_state(c, uid))


def unread(c, uid):
    return summary(c, uid)["unread"]


def _mark(c, uid, result, p):
    action = p["action"]
    ids = p.get("ids") if action == "read_all" else [p.get("id")]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= LIMIT or
            any(not isinstance(i, str) or len(i) != 64 for i in ids)):
        raise ValueError("请选择有效的提醒。")
    selected = set(ids)
    if selected - {e["id"] for e in result["events"]}:
        raise HTTPException(404, "提醒已更新，请刷新后再试。")
    by_day = defaultdict(set)
    for e in result["events"]:
        if e["id"] in selected:
            day = r.beijing_midnight(e["at"]).date().isoformat()
            by_day[day].add(e["id"])
            e["read"] = action != "unread"
    for day, keys in by_day.items():
        t = TABLE.c
        old = set(c.scalar(select(t.data).where(*_where(uid, "read"), t.id == day)) or [])
        updated = old - keys if action == "unread" else old | keys
        _save(c, uid, "read", day, sorted(updated))
    result["unread"] = sum(not e["read"] for e in result["events"])


def route(c, uid, mutate, p, q):
    params = p if mutate else q
    window = _window(params.get("days", 1), params.get("end_date"))
    items, groups, rules = _state(c, uid)
    if mutate:
        if p.get("action") == "rules":
            rules = p.get("rules")
            _validate(rules, groups)
            _save(c, uid, "rules", "current", rules)
        elif p.get("action") not in ("read", "unread", "read_all"):
            raise ValueError("未知的简报操作。")
    result = _result(c, uid, window, items, groups, rules)
    if mutate and p["action"] != "rules":
        _mark(c, uid, result, p)
    current = result["days"] == 1 and result["end_date"] == result["today"]
    result["today_unread"] = result["unread"] if current else unread(c, uid)
    return result


def build(c, uid, selection):
    q = selection.get("selection")
    if not isinstance(q, dict) or selection.get("id") != "current" or "days" not in q:
        raise ValueError("请选择要解读的简报。")
    result = summary(c, uid, q["days"], q.get("end_date"))
    m, events = result["metrics"], result["events"]
    if not (events or m["samples"] or m["reports"]):
        raise HTTPException(404, "所选时段没有可引用的简报数据。")
    params = dict(days=result["days"], end_date=result["end_date"])
    label = "经营日报" if result["days"] == 1 else "经营周报"
    lines = [f"{label} · 北京时间 {result['start_date']} 至 {result['end_date']}",
             f"{m['keywords']} 个关键词，{m['samples']} 次完整快照，关注 {m['watched']} 件，"
             f"VOC 报告 {m['reports']} 份。按当前规则识别 {m['risk']} 条风险，{m['opportunity']} 条机会。",
             "只引用个人保存的观测。库存参考不能推算销量，低评高排不能证明市场需求。"
             "注意价格来源、邮编和评论变体差异。", *result["notes"]]
    if len(events) > 20:
        lines.append("下列仅为最近 20 条提醒。")
    for e in events[:20]:
        lines.append(f"{ctx._date(e['at'])} · {ctx.SITES.get(e['site_host'], '美国站')} · 商品 {e['item_id']} "
                     f"{ctx._safe(e['keyword'], 40)} · {e['title']} · {ctx._safe(e['detail'], 160)}")
    return dict(kind="briefing", id="current", label=f"{label} · {result['end_date']}",
                url="/briefing", selection=params, text="\n".join(lines)[:5000])
