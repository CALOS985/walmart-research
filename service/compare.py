"""Compare the same owner's products over a single, stable listing context."""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import json
import re
import uuid

from fastapi import HTTPException
from sqlalchemy import String, and_, case, cast, func, select

from . import database as db, research as r, top100, watch
from .agent_context import SITES, _date, _safe


HISTORY_LIMIT = 180
MAX_OPTIONS = 120
MAX_SAVED = 50
SECT = "comparisons"
SCOPE = "products"


def _identifier(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,36}", text):
        raise ValueError("记录编号无效。")
    return text


def _params(obj, *, require=False):
    if not hasattr(obj, "get"):
        raise ValueError("请选择对比商品。")
    source = _identifier(obj.get("source", ""))
    period = obj.get("period", "30d")
    if period not in ("7d", "30d", "90d", "180d", "365d", "all"):
        raise ValueError("请选择 7、30、90、180、365 天或全部时间。")
    raw = obj.get("ids", [])
    if isinstance(raw, str):
        raw = raw.split(",", 5) if raw else []
    if (not isinstance(raw, list) or len(raw) > 5 or any(not isinstance(i, str) for i in raw)
            or len(raw) != len(set(raw)) or require and (len(raw) < 2 or not source)):
        raise ValueError("请选择同一分组中 2–5 件不同的商品。")
    ids = [r.item_id(i) for i in raw]
    mine = obj.get("mine", "")
    if mine != "" and mine not in ids:
        raise ValueError("自家商品须在对比商品中。")
    return dict(source=source, period=period, ids=ids, mine=mine)


def _bounds(period):
    end = r.beijing_midnight() + timedelta(days=1)
    start = r.utc_stamp(end - timedelta(days=int(period[:-1]))) if period != "all" else None
    return r.HistoryBounds(start, r.utc_stamp(end))


def _keyword_query(uid):
    t, k = db.runs.c, db.keywords.c
    pages = t.data["expected_pages"].as_integer()
    postal = case((t.context_zip.in_(r.UNKNOWN_ZIPS), "unknown"), else_=t.context_zip)
    return (select(t.id, t.collected_at.label("at"), t.keyword_id.label("key"), k.keyword.label("name"),
                   t.site_host, t.sort, postal.label("zip"), pages.label("pages"))
            .select_from(db.runs.join(db.keywords, and_(k.id == t.keyword_id, k.owner_id == uid)))
            .where(*r.saved_searches(uid), t.data["search_complete"].as_integer() == 1,
                   t.data["page_count"].as_integer() == pages))


def _top_query(uid):
    t = db.top100_runs.c
    d = t.data
    pages = d["page_count"].as_integer()
    return (select(t.id, t.created_at.label("at"), d["url"].as_string().label("key"),
                   d["name"].as_string().label("name"), d["page_contexts"].label("contexts"),
                   pages.label("pages"))
            .where(t.owner_id == uid, pages > 0, d["item_count"].as_integer() > 0,
                   d["expected_pages"].as_integer() == pages,
                   d["truncated"].as_boolean().is_not(True), d["listing_issue"].as_string().is_(None)))


def _scope(row):
    if "contexts" in row:
        pages = row["contexts"] or []
        def consistent(key):
            values = {p.get(key) for p in pages}
            return next(iter(values)) if len(pages) == row["pages"] and len(values) == 1 else None
        host, postal, order = top100.HOST, consistent("zip"), consistent("sort")
        kind = "top100"
    else:
        host, postal, order = row["site_host"], row["zip"], row["sort"]
        kind = "keyword"
    return kind, row["key"], host, order or "unknown", postal or "unknown", row["pages"]


def _public(row):
    kind, key, host, order, postal, pages = _scope(row)
    sort = {"best_seller": "Best Seller", "best_match": "Best Match", "unknown": "排序未确认"}.get(order, order)
    name = row["name"] or (top100.listing_name(key) if kind == "top100" else "未命名")
    label = " · ".join(("关键词" if kind == "keyword" else "TOP100", name, SITES[host], sort,
                        "邮编" + (postal if postal != "unknown" else "未确认"), f"{pages} 页"))
    return dict(id=row["id"], label=label, at=row["at"], kind=kind, site_host=host,
                sort=order, zip=postal, pages=pages)


def _groups(c, uid, source):
    # Rank in SQL to avoid materializing a complete account's capture history.
    k = _keyword_query(uid).subquery()
    t = k.c
    window = func.row_number().over(partition_by=(t.key, t.site_host, t.sort, t.zip, t.pages),
                                    order_by=(t.at.desc(), t.id.desc()))
    ranked = select(k, window.label("rn")).subquery()
    kw = select(ranked).where(ranked.c.rn == 1).order_by(ranked.c.at.desc(), ranked.c.id.desc()).limit(1000)
    a = db.top100_runs.c
    tops = _top_query(uid).order_by(a.created_at.desc(), a.id.desc()).limit(500)
    indexed = {}
    wanted = None
    for query in (kw, tops):
        for row in c.execute(query).mappings():
            group = _scope(row)
            indexed.setdefault(group, row)
            if row["id"] == source:
                wanted = group
    if source and not wanted:
        # An older anchor from a saved set may since have been superseded.
        anchor = c.execute(_keyword_query(uid).where(db.runs.c.id == source)).mappings().first()
        if not anchor:
            anchor = c.execute(_top_query(uid).where(a.id == source)).mappings().first()
        if not anchor:
            raise HTTPException(404, "该完整快照不存在或已删除，请重新选择分组。")
        wanted = _scope(anchor)
        if wanted not in indexed:
            recent, _ = _samples(c, uid, wanted, r.HistoryBounds())
            indexed[wanted] = recent[-1] if recent else anchor
    ordered = sorted(indexed.values(), key=lambda row: (row["at"], row["id"]), reverse=True)
    current = wanted or (_scope(ordered[0]) if ordered else None)
    return current, indexed, [_public(row) for row in ordered]


def _samples(c, uid, group, bounds):
    kind, key, host, order, postal, pages = group
    if kind == "keyword":
        t = db.runs.c
        q = (_keyword_query(uid).where(t.keyword_id == key, t.site_host == host, t.sort == order,
             r.zip_filter(postal), t.data["expected_pages"].as_integer() == pages,
             *bounds.filters(t.collected_at)).order_by(*r.HISTORY_ORDER).limit(HISTORY_LIMIT + 1))
    else:
        t = db.top100_runs.c
        q = (_top_query(uid).where(t.data["url"].as_string() == key, t.data["page_count"].as_integer() == pages,
             *bounds.filters(t.created_at)).order_by(t.created_at.desc(), t.id.desc()).limit(1001))
    result = []
    capped = False
    for n, row in enumerate(c.execute(q).mappings()):
        if n >= 1000:
            capped = True
            break
        if _scope(row) != group:
            continue
        if len(result) >= HISTORY_LIMIT:
            capped = True
            break
        result.append(row)
    return result[::-1], capped


def _fingerprint(group):
    return sha256(json.dumps(group, ensure_ascii=True).encode()).hexdigest()


def _saved(c, uid, groups):
    t = db.workspace_entries.c
    latest = {_fingerprint(group): record["id"] for group, record in groups.items()}
    query = (select(t.id, t.name, t.updated_at, t.data)
             .where(t.owner_id == uid, t.section == SECT, t.scope == SCOPE).order_by(t.updated_at.desc(), t.id))
    values = []
    for rec in c.execute(query):
        data = dict(rec.data)
        data["source"] = latest.get(data.pop("group", ""), data["source"])
        values.append(dict(id=rec.id, name=rec.name, updated_at=rec.updated_at, **data))
    return values


def _owner(c, t, uid):
    # As in watch._readings, prefer the narrower (run_id, item_id) index on SQLite.
    owner = cast(t.owner_id, String) if c.dialect.name == "sqlite" else t.owner_id
    return owner == uid


def _candidates(c, uid, scope, runs, watched, query):
    if scope["kind"] == "keyword":
        t = db.observations.c
        title, image = t.snapshot_meta["name"].as_string(), t.snapshot_meta["image"].as_string()
        conditions = [_owner(c, t, uid)]
    else:
        t = db.top100_items.c
        title, image = t.data["title"].as_string(), t.data["image"].as_string()
        conditions = []
    # The run IDs come exclusively from authenticated, complete parent runs.
    ids = [row["id"] for row in runs] or [scope["id"]]
    recency = case({rid: n for n, rid in enumerate(ids)}, value=t.run_id)
    pos = func.row_number().over(partition_by=t.item_id, order_by=recency.desc())
    latest = (select(t.run_id, t.item_id, t.rank, title.label("name"), image.label("image"),
                     recency.label("recent"), pos.label("pos")).where(*conditions, t.run_id.in_(ids))).subquery()
    a = latest.c
    stmt = select(latest).where(a.pos == 1)
    if query:
        stmt = stmt.where(a.item_id.contains(query, autoescape=True) |
                          func.lower(a.name).contains(query.lower(), autoescape=True))
    choices = {}
    for row in c.execute(stmt.order_by((a.item_id == query).desc(), a.recent.desc(), a.rank).limit(MAX_OPTIONS)):
        choices[row.item_id] = dict(item_id=row.item_id, name=row.name or row.item_id,
            image=top100.image_url(row.image), rank=row.rank if runs and row.run_id == ids[-1] else None,
            kind=watched.get(row.item_id, {}).get("kind", ""))
    for iid, info in watched.items():
        if query.casefold() not in (iid + " " + info["name"]).casefold():
            continue
        choices.setdefault(iid, dict(item_id=iid, name=info["name"], image="", rank=None, kind=info["kind"]))
    return list(choices.values())[:MAX_OPTIONS]


def _point(t, kind, at):
    if kind == "top100":
        d = t["data"]
        return dict(name=d.get("title"), image=d.get("image"), price=d.get("price"), rank=t["rank"],
                    organic_rank=None, rating=d.get("rating"), rating_count=d.get("reviews"), review_count=None,
                    order_limit=d.get("orderLimit"), order_limit_at=d.get("orderLimitAt"),
                    stock_zip=d.get("orderLimitZip"), seller=d.get("sellerId"), variant=d.get("variantId"),
                    previous=(d.get("previousOrderLimitAt"), d.get("previousOrderLimit"), d.get("previousOrderLimitZip")))
    m = t["snapshot_meta"] or {}
    return dict(name=m.get("name"), image=m.get("image"), price=t["price"], rank=t["rank"],
                organic_rank=t["organic_rank"], rating=t["rating"], review_count=t["review_count"],
                rating_count=t["rating_count"], order_limit=t["order_limit"], order_limit_at=t["order_limit_at"] or
                (at if t["order_limit"] is not None else None), stock_zip=m.get("order_limit_zip"),
                seller=m.get("seller_id"), variant=m.get("variant_id"))


def _readings(c, uid, scope, runs, ids, bounds):
    readings, stocks = {}, defaultdict(dict)
    stamps = {row["id"]: row["at"] for row in runs}
    if not ids or not stamps:
        return readings, stocks

    def stock(iid, stamp, qty, postal, origin):
        if (qty is not None and stamp and r.inventory_instant(stamp) and
                (not bounds.start or stamp >= bounds.start) and stamp < bounds.end):
            stocks[iid][stamp] = (qty, postal, origin)

    if scope["kind"] == "keyword":
        table = db.observations
        a = db.inventory_archive.c
        query = (select(a.item_id, a.observed_at, a.order_limit, a.zip_code).where(a.owner_id == uid,
                 a.run_id.in_(stamps), a.item_id.in_(ids)))
        rank = func.row_number().over(partition_by=a.item_id, order_by=a.observed_at.desc())
        recent = query.add_columns(rank.label("rn")).subquery()
        for row in c.execute(select(recent).where(recent.c.rn <= 2)):
            stock(row.item_id, row.observed_at, row.order_limit, row.zip_code, "archive")
        filters = [_owner(c, table.c, uid)]
    else:
        table, filters = db.top100_items, []
    query = select(table).where(table.c.run_id.in_(stamps), table.c.item_id.in_(ids), *filters)
    for t in c.execute(query).mappings():
        iid, rid = t["item_id"], t["run_id"]
        value = _point(t, scope["kind"], stamps[rid])
        readings[rid, iid] = value
        stock(iid, value["order_limit_at"], value["order_limit"], value["stock_zip"], "actual")
        prior = value.pop("previous", None)
        if prior and prior[0] not in stocks[iid]:
            stock(iid, *prior, "prior")
    return readings, stocks


def _reviews(c, uid, site, ids):
    """Most recent saved report per item. Denominator excludes unrated comments."""
    if not ids:
        return {}
    t, v = db.voc_jobs.c, db.voc_reviews.c
    iid = t.data["item_id"].as_string()
    position = func.row_number().over(partition_by=iid, order_by=(t.created_at.desc(), t.id.desc()))
    reports = (select(t.id, t.created_at, iid.label("item_id"), position.label("pos"))
               .where(t.owner_id == uid, t.status.in_(("completed", "limited", "imported")), t.data["host"].as_string() == site,
                      iid.in_(ids), select(v.job_id).where(v.job_id == t.id).exists()).subquery())
    stars = v.data["rating"].as_integer()
    query = (select(reports.c.item_id, reports.c.created_at, func.count().label("total"),
                    func.sum(case((stars.in_((1, 2)), 1), else_=0)).label("negative"))
             .join_from(reports, db.voc_reviews, v.job_id == reports.c.id)
             .where(reports.c.pos == 1, stars.in_((1, 2, 3, 4, 5)))
             .group_by(reports.c.item_id, reports.c.created_at))
    return {row.item_id: dict(bad_rate=round(100 * row.negative / row.total, 1), bad_total=row.total,
                              voc_at=row.created_at) for row in c.execute(query)}


def _identities(c, uid, ids, site, watched, readings):
    """Keep a selected item visible when it drops out of the current range."""
    names = {iid: dict(name=watched[iid]["name"], image="") for iid in ids if iid in watched}
    unseen = set(ids) - set(names) - {iid for _, iid in readings}
    if unseen:
        t = db.products.c
        for row in c.execute(select(t.item_id, t.data).where(t.owner_id == uid, t.site_host == site, t.item_id.in_(unseen))):
            names[row.item_id] = dict(name=row.data.get("name"), image=row.data.get("image"))
            unseen.discard(row.item_id)
    if unseen and site == top100.HOST:
        p, j = db.top100_items.c, db.top100_runs.c
        pos = func.row_number().over(partition_by=p.item_id, order_by=(j.created_at.desc(), j.id.desc()))
        query = (select(p.item_id, p.data, pos.label("n")).join_from(db.top100_items, db.top100_runs, j.id == p.run_id)
                 .where(j.owner_id == uid, p.item_id.in_(unseen)).subquery())
        for row in c.execute(select(query).where(query.c.n == 1)):
            names[row.item_id] = dict(name=row.data.get("title"), image=row.data.get("image"))
            unseen.discard(row.item_id)
    if unseen:
        raise HTTPException(404, "部分商品未在当前账号的该站点保存，请重新选择。")
    return names


def _stock(readings, postal, notes):
    samples = sorted(readings)[-2:]
    result = dict(order_limit=None, order_limit_at=None, stock_zip=None, stock_delta=None,
                  previous_stock_at=None, previous_stock_zip=None)
    if not samples:
        return result
    at = samples[-1]
    n, region, _ = readings[at]
    result.update(order_limit=n, order_limit_at=at, stock_zip=region)
    if region and region != postal:
        notes.append("库存与快照邮编不同")
    if len(samples) == 2:
        before = samples[0]
        previous, prior_region, prior_source = readings[before]
        result.update(stock_delta=n-previous, previous_stock_at=before, previous_stock_zip=prior_region)
        if prior_source == "prior":
            notes.append("上次库存来自榜单补采记录，可能跨榜单")
        if not region or not prior_region or prior_region != region:
            notes.append("两次库存邮编不同或未确认")
    return result


def _present(iid, scope, runs, readings, stocks, identity, watched, stats, comparable):
    seen = [(run["at"], readings[run["id"], iid]) for run in runs if (run["id"], iid) in readings]
    latest = readings.get((runs[-1]["id"], iid), {}) if runs else {}
    baseline = readings.get((runs[0]["id"], iid), {}) if comparable else {}
    last_seen, info = seen[-1] if seen else (None, identity)
    notes = []
    if not latest:
        notes.append("最近快照未上榜" if seen else "本范围未观测到")
    if any(record.get("seller") != info.get("seller") for _, record in seen):
        notes.append("卖家信息有变化")
    if any(record.get("variant") != info.get("variant") for _, record in seen):
        notes.append("变体信息有变化")
    if not info.get("seller") or not info.get("variant"):
        notes.append("卖家或变体未确认")
    if stats:
        notes.append("VOC 为最近已保存的采集或导入样本，含全部变体")
    def diff(metric, sign=1):
        new, old = latest.get(metric), baseline.get(metric)
        return sign*(new-old) if new is not None and old is not None else None
    return dict(item_id=iid, name=info.get("name") or iid, image=top100.image_url(info.get("image")),
                kind=watched.get(iid, {}).get("kind", ""), price=latest.get("price"), rank=latest.get("rank"),
                organic_rank=latest.get("organic_rank"), rank_delta=diff("rank", -1),
                organic_delta=diff("organic_rank", -1), rating=latest.get("rating"),
                rating_count=latest.get("rating_count"), review_count=latest.get("review_count"),
                review_delta=diff("review_count"), bad_rate=stats.get("bad_rate"),
                bad_total=stats.get("bad_total"), voc_at=stats.get("voc_at"), last_seen_at=last_seen,
                seller=info.get("seller"), variant=info.get("variant"), warnings=notes,
                **_stock(stocks, scope["zip"], notes))


def _assemble(c, uid, selection, query="", *, full=True):
    current, groups, labels = _groups(c, uid, selection["source"])
    result = dict(**selection, rows=[], history=[], candidates=[], groups=labels, warnings=[],
                  saved=_saved(c, uid, groups) if full else [], at=None, baseline_at=None)
    ids = selection["ids"]
    if not current:
        if ids:
            raise ValueError("需要先保存至少一份完整快照。")
        return result
    scope = _public(groups[current])
    result["source"] = scope["id"]
    site, notes = scope["site_host"], result["warnings"]
    bounds = _bounds(selection["period"])
    runs, capped = _samples(c, uid, current, bounds)
    comparable = len(runs) > 1 and runs[0]["at"] < runs[-1]["at"]
    if not runs:
        notes.append("所选日期内没有完整快照，请切换时间范围。")
    elif not comparable:
        notes.append("需要至少两个不同采集时间的完整快照才能计算区间变化。")
    if capped:
        notes.append(f"仅展示最近匹配的最多 {HISTORY_LIMIT} 次完整快照，区间变化按展示首尾计算。")
    if scope["zip"] == "unknown" or scope["sort"] == "unknown":
        notes.append("未确认邮编或排序，跨期数据可能不可比。")
    if scope["kind"] == "top100":
        notes.append("榜单提供展示排名和评分/评论合计，不能推算自然排名和文字评论数。")
    if runs:
        result["at"] = runs[-1]["at"]
        result["baseline_at"] = runs[0]["at"] if comparable else None
    watched = {row["item_id"]: row for row in watch.items(c, uid)["items"] if row["site_host"] == site}
    if full:
        result["candidates"] = _candidates(c, uid, scope, runs, watched, query)
    if not ids:
        return result
    readings, stocks = _readings(c, uid, scope, runs, ids, bounds)
    names = _identities(c, uid, ids, site, watched, readings)
    stats = _reviews(c, uid, site, ids)
    result["rows"] = [_present(iid, scope, runs, readings, stocks[iid], names.get(iid, {}), watched,
                               stats.get(iid, {}), comparable) for iid in ids]
    metrics = ("price", "rank", "organic_rank", "rating", "rating_count", "review_count", "order_limit",
               "order_limit_at", "stock_zip")
    for run in runs:
        points = []
        for iid in ids:
            record = readings.get((run["id"], iid), {})
            points.append(dict(item_id=iid, **{m: record.get(m) for m in metrics}))
        result["history"].append(dict(id=run["id"], at=run["at"], points=points))
    if len({row["order_limit_at"] for row in result["rows"] if row["order_limit_at"]}) > 1:
        notes.append("各商品的库存采集时间不同，差值仅反映最近两次可用读数，不等于销量。")
    if len({row["stock_zip"] for row in result["rows"] if row["stock_zip"]}) > 1:
        notes.append("不同商品的库存邮编不一致，请核对履约地区。")
    return result


def route(c, uid, mutate, p, q):
    if not mutate:
        return _assemble(c, uid, _params(q), watch._text(q.get("q", ""), 80, "搜索词"))
    table = db.workspace_entries
    t = table.c
    clauses = (t.owner_id == uid, t.section == SECT, t.scope == SCOPE)
    key = _identifier(p.get("id", ""))
    target = (*clauses, t.id == key)
    if key:
        old = c.execute(select(t.updated_at).where(*target)).first()
        if not old:
            raise HTTPException(404, "该组合不存在或已删除。")
        if p.get("updated_at") and old.updated_at != p.get("updated_at"):
            raise HTTPException(409, "对比组合已更新，请刷新后再试。")
    if p.get("action") == "delete" and key:
        c.execute(table.delete().where(*target))
    elif p.get("action") == "save":
        name = watch._text(p.get("name"), 50, "组合名称")
        if not name:
            raise ValueError("请输入组合名称。")
        names = list(c.execute(select(t.name).where(*clauses, t.id != key)).scalars())
        if name.casefold() in {n.casefold() for n in names}:
            raise ValueError("组合名称已存在，请更名或选择更新。")
        if len(names) >= MAX_SAVED:
            raise ValueError(f"每个账号最多保存 {MAX_SAVED} 个组合。")
        data = _params(p, require=True)
        group, groups, _ = _groups(c, uid, data["source"])
        site = group[2]
        watched = {row["item_id"]: row for row in watch.items(c, uid)["items"] if row["site_host"] == site}
        _identities(c, uid, data["ids"], site, watched, {})
        data.update(group=_fingerprint(group), source=groups[group]["id"])
        values = dict(data=data, name=name, updated_at=r.now())
        if key:
            c.execute(table.update().where(*target).values(**values))
        else:
            key = str(uuid.uuid4())
            c.execute(table.insert().values(**values, id=key, owner_id=uid, section=SECT, scope=SCOPE))
        return dict(id=key, saved=_saved(c, uid, groups))
    else:
        raise ValueError("对比组合操作无效。")
    return dict(id=key, saved=_saved(c, uid, {}))


def build(c, uid, selection):
    """Build a reproducible, owner-checked summary. Never trust text or metrics from clients."""
    params = _params(selection.get("selection"), require=True)
    data = _assemble(c, uid, params, full=False)
    if not data["at"]:
        raise ValueError("所选范围内没有可分析的完整快照。")
    source = data["source"]
    params["source"] = source
    scope = next(x for x in data["groups"] if x["id"] == source)
    label = f"竞品对比 · {len(data['rows'])} 件 · " + _safe(scope["label"], 60)
    lines = [_safe(scope["label"], 300), f"时间均为北京时间。{len(data['history'])} 次完整快照，最新 {_date(data['at'])}。",
             "排名变化为正表示提升，文字评论变化按期末减期初。库存参考按最近两次读数计算，不能当作销量。",
             "VOC 差评率取最近报告中有效评分的 1–2 星占比，包含全部变体。— 表示缺失，不能当作零。"]
    if data["baseline_at"]:
        lines.append("区间变化基准 " + _date(data["baseline_at"]))
    lines.extend(data["warnings"])
    def value(v):
        return v if v is not None else "—"
    for item in data["rows"]:
        role = "自家" if item["item_id"] == params["mine"] else "对比商品"
        # A watch-only name may be a private alias rather than a product title.
        name = _safe(item["name"], 96) if item["last_seen_at"] else "本时段没有记录"
        lines.append(f"{role} {item['item_id']} · {name}")
        lines.append("，".join(k + str(value(item[v])) for k, v in (
            ("价格 USD ", "price"), ("展示排名 ", "rank"), ("展示变化 ", "rank_delta"),
            ("自然排名 ", "organic_rank"), ("自然变化 ", "organic_delta"), ("评分 ", "rating"),
            ("文字评论 ", "review_count"), ("评论变化 ", "review_delta"),
            ("库存参考 ", "order_limit"), ("库存变化 ", "stock_delta"),
            ("库存邮编 ", "stock_zip"), ("VOC 差评率（%）", "bad_rate"), ("有效评分样本 ", "bad_total"))))
        if item["order_limit_at"]:
            lines.append("库存时间 " + _date(item["order_limit_at"]))
        if item["previous_stock_at"]:
            lines.append("上次库存 " + _date(item["previous_stock_at"]) +
                         " · 邮编" + str(value(item["previous_stock_zip"])))
        if item["voc_at"]:
            lines.append("VOC 报告时间 " + _date(item["voc_at"]))
        if item["warnings"]:
            lines.append(" · ".join(item["warnings"]))
    return dict(kind="compare", id="current", selection=params, label=label, text="\n".join(lines)[:5000], url="/compare")
