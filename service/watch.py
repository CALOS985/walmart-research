"""Private product watchlists and daily comparisons over existing saved observations.

The authenticated caller holds the users row lock during mutations. A watch never
starts a collector, opens a listing or contacts an AI provider.
"""
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
import math
import re

from fastapi import HTTPException
from sqlalchemy import String, and_, case, cast, func, or_, select

from . import database as db, research as r, top100


MAX_WATCH = 500


def _load(c, uid):
    t = db.watchlists.c
    return c.execute(select(t.data).where(t.owner_id == uid)).scalar()


def items(c, uid):
    return {"items": (_load(c, uid) or {}).get("items", [])}


def _text(value, limit, label, *, multiline=False):
    forbidden = r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]" if multiline else r"[\x00-\x1f\x7f\ud800-\udfff]"
    if not isinstance(value, str) or len(value) > limit or re.search(forbidden, value):
        raise ValueError(f"{label}最多 {limit} 个字符，不能包含无效字符。")
    return value.strip()


def _item(c, uid, host, iid, p, old):
    kind = p.get("kind")
    if kind not in ("mine", "rival", "candidate"):
        raise ValueError("请选择自家、竞品或候选。")
    rank = p.get("rank_limit", old.get("rank_limit", 10))
    drop = p.get("price_drop", old.get("price_drop", 5))
    if type(rank) is not int or not 1 <= rank <= 100:
        raise ValueError("自然排名阈值须为 1–100 的整数。")
    if type(drop) not in (float, int) or not 0.1 <= drop <= 100:
        raise ValueError("降价提醒阈值须为 0.1%–100%。")
    name = _text(p.get("name", old.get("name", "")), 300, "商品名称")
    if not name:
        label = c.execute(select(db.products.c.data["name"].as_string())
                          .where(r.product_key(uid, host, iid))).scalar()
        name = (label or iid)[:300]
    return dict(site_host=host, item_id=iid, name=name, kind=kind, rank_limit=rank, price_drop=drop,
                group=_text(p.get("group", old.get("group", "")), 40, "分组"),
                note=_text(p.get("note", old.get("note", "")), 300, "备注", multiline=True),
                updated_at=r.now())


def mutate(c, uid, p):
    data = _load(c, uid)
    watch = data or {}
    action = p.get("action")
    saved = watch.get("items", [])
    if action in ("save", "remove"):
        host, iid = p.get("site_host"), r.item_id(p.get("item_id"))
        if host not in r.HOSTS:
            raise ValueError("请选择 Walmart 站点。")
        existing = next((it for it in saved if it["site_host"] == host and it["item_id"] == iid), None)
        saved = [it for it in saved if it is not existing]
        if action == "save":
            if len(saved) >= MAX_WATCH:
                raise ValueError(f"每个账号最多关注 {MAX_WATCH} 个商品。")
            saved.insert(0, _item(c, uid, host, iid, p, existing or {}))
        elif not existing:
            raise HTTPException(404, "未找到当前账号的关注商品。")
    elif action not in ("read", "snooze", "unread"):
        raise ValueError("关注操作无效。")

    today = r.beijing_midnight()
    date = today.date().isoformat()
    result = _summary(c, uid, saved, today, watch)
    if action in ("read", "snooze", "unread"):
        event = next((e for e in result["events"] if e["id"] == p.get("id")), None)
        if event is None:
            raise HTTPException(404, "这条提醒已更新，请刷新。")
        event["status"] = {"read": "read", "snooze": "snoozed", "unread": "new"}[action]

    # Only persist today's live event IDs, never duplicate observation data.
    marks = {e["id"]: e["status"] for e in result["events"] if e["status"] != "new"}
    payload = {"items": saved, "date": date, "marks": marks}
    table = db.watchlists
    if data is None:
        c.execute(table.insert().values(owner_id=uid, data=payload))
    else:
        c.execute(table.update().where(table.c.owner_id == uid).values(data=payload))
    return result


def _scope(row):
    return "|".join((row["site_host"], row["sort"], row["zip_code"]))


def _group():
    runs = db.runs.c
    postal = case((runs.context_zip.in_(r.UNKNOWN_ZIPS), "unknown"), else_=runs.context_zip)
    return runs.keyword_id, runs.site_host, runs.sort, postal


def _samples(uid, bounds=r.HistoryBounds()):
    """Latest strictly earlier comparable complete run via the owner/keyword/time index."""
    runs, k = db.runs.c, db.keywords.c
    candidate = db.runs.alias("candidate")
    old = candidate.c
    previous = db.runs.alias("previous")
    pages = runs.data["expected_pages"].as_integer()
    completed = and_(runs.data["search_complete"].as_integer() == 1, pages > 0,
                     runs.data["page_count"].as_integer() == pages)
    prior = (select(old.id).where(old.owner_id == uid, old.keyword_id == runs.keyword_id,
                old.site_host == runs.site_host, old.sort == runs.sort, old.context_zip == runs.context_zip,
                old.status.not_in(r.ACTIVE), old.collected_at < runs.collected_at,
                old.data["search_complete"].as_integer() == 1, old.data["expected_pages"].as_integer() == pages,
                old.data["page_count"].as_integer() == pages, *bounds.filters(old.collected_at))
             .order_by(old.collected_at.desc(), old.id.desc()).limit(1).correlate(db.runs).scalar_subquery())
    source = db.runs.join(db.keywords, and_(k.owner_id == uid, k.id == runs.keyword_id)).outerjoin(
        previous, and_(previous.c.id == prior, previous.c.owner_id == uid, completed,
                       runs.context_zip.not_in(r.UNKNOWN_ZIPS)))
    return (select(runs.id.label("run_id"), runs.collected_at.label("at"), runs.keyword_id, k.keyword,
                   runs.site_host, runs.sort, _group()[-1].label("zip_code"), completed.label("complete"),
                   previous.c.id.label("previous_id"), previous.c.collected_at.label("previous_at"))
            .select_from(source).where(runs.owner_id == uid))


def _run_ids(rows):
    ids = {row[key] for row in rows for key in ("run_id", "previous_id") if row[key]}
    ids = list(ids)
    for start in range(0, len(ids), 300):
        yield ids[start:start+300]


def _readings(c, uid, rows, watched, *, prices=False):
    """Load only implicated runs and item IDs. No per-keyword lookups or product blobs."""
    if not watched:
        return {}
    obs = db.observations.c
    cols = [obs.run_id, obs.item_id, obs.rank, obs.organic_rank]
    if prices:
        meta = obs.snapshot_meta
        cols.extend([obs.price, obs.price_source, meta["seller_id"].as_string().label("seller_id"),
                     meta["variant_id"].as_string().label("variant_id"),
                     meta["detail_zip"].as_string().label("detail_zip"),
                     meta["search_zip"].as_string().label("search_zip")])
    found = defaultdict(dict)
    # On SQLite the plain owner predicate wins over the (run_id, item_id) PK
    # even for one item, scanning all observations in the account. Keep the
    # same equality guard, but let SQLite seek by the much narrower primary key.
    owner = cast(obs.owner_id, String) if c.dialect.name == "sqlite" else obs.owner_id
    for ids in _run_ids(rows):
        stmt = select(*cols).where(owner == uid, obs.run_id.in_(ids), obs.item_id.in_(watched))
        for observation in c.execute(stmt).mappings():
            found[observation["run_id"]][observation["item_id"]] = observation
    return found


def matrix(c, uid, q):
    """One row per actual keyword, site, sort and postal group in the item's history."""
    iid, host = r.item_id(q.get("item_id")), q.get("site_host")
    if host and host not in r.HOSTS:
        raise ValueError("站点无效。")
    period = q.get("period", "all")
    bounds = r.period_bounds(period)
    runs, obs = db.runs.c, db.observations.c
    common = r.saved_searches(uid)
    if host:
        common.append(runs.site_host == host)
    groups = _group()
    position = func.row_number().over(partition_by=groups, order_by=r.HISTORY_ORDER)
    filters = bounds.filters(runs.collected_at)
    in_period = case((and_(*filters), 1), else_=0) if filters else 1
    seen = (select(runs.keyword_id, runs.site_host, runs.sort, groups[-1].label("zip_code"),
                   runs.id.label("last_seen_id"), runs.collected_at.label("last_seen_at"),
                   func.max(in_period).over(partition_by=groups).label("hit"), position.label("pos"))
            .where(*common, select(obs.item_id).where(obs.run_id == runs.id, obs.owner_id == uid,
                                                     obs.item_id == iid).exists()).subquery())
    k = db.keywords.c
    query = (select(seen, k.keyword).join(db.keywords, and_(k.owner_id == uid, k.id == seen.c.keyword_id))
             .where(seen.c.pos == 1).order_by(seen.c.last_seen_at.desc(), seen.c.keyword_id, seen.c.last_seen_id))
    history = {(row["keyword_id"], _scope(row)): row for row in c.execute(query).mappings()}
    if not history:
        return dict(item_id=iid, period=period, rows=[])
    latest = select(runs.id, position.label("pos")).where(*common, *filters).subquery()
    query = _samples(uid, bounds).where(runs.id.in_(select(latest.c.id).where(latest.c.pos == 1)))
    current = {(row["keyword_id"], _scope(row)): row for row in c.execute(query).mappings()
               if (row["keyword_id"], _scope(row)) in history}
    readings = _readings(c, uid, current.values(), [iid])
    output = []
    for key, entry in history.items():
        row = current.get(key, {})
        last = readings.get(row.get("run_id"), {}).get(iid, {})
        prior = readings.get(row.get("previous_id"), {}).get(iid, {})
        if row and not row["complete"]:
            status, reason = "partial", "本次采集不完整，暂不比较"
        elif not entry["hit"]:
            status, reason = "outside", "所选时间内未观测到，其他时段有记录"
        elif not last:
            status, reason = "missing", "本次完整快照未出现"
        elif row["zip_code"] == "unknown":
            status, reason = "seen", "邮编未确认，暂不比较"
        elif not row["previous_id"]:
            status, reason = "seen", "缺少同地区、同排序、同页数的上次完整快照"
        elif not prior:
            status, reason = "seen", "上次完整快照未出现"
        else:
            status, reason = "seen", ""
        output.append(dict(keyword=entry["keyword"], keyword_id=entry["keyword_id"], site_host=entry["site_host"],
            sort=entry["sort"], zip_code=entry["zip_code"], scope=key[1], status=status, reason=reason,
            last_seen_at=entry["last_seen_at"], last_seen_id=entry["last_seen_id"],
            run_id=row.get("run_id"), at=row.get("at"), rank=last.get("rank"), organic_rank=last.get("organic_rank"),
            previous_id=row.get("previous_id"), previous_at=row.get("previous_at"),
            previous_rank=prior.get("rank"), previous_organic_rank=prior.get("organic_rank")))
    return dict(item_id=iid, period=period, rows=output)


def _detail(row, reason, before=None, after=None):
    return dict(keyword=row["keyword"], keyword_id=row["keyword_id"], site_host=row["site_host"],
                sort=row["sort"], zip_code=row["zip_code"], scope=_scope(row), run_id=row["run_id"],
                at=row["at"], previous_id=row["previous_id"], previous_at=row["previous_at"],
                before=before, after=after, reason=reason)


def _price_change(emit, item, sample, previous, observed):
    before, after = previous["price"], observed["price"]
    if before is None or after is None or not 0 < after < before:
        return
    drop = (before - after) * 100 / before
    if not math.isfinite(drop) or drop + 1e-9 < item["price_drop"]:
        return
    # A change in the observed offer is not necessarily a change by one seller.
    # Legacy snapshots only identify the Walmart item, so explicitly flag those.
    missing = []
    source = observed["price_source"]
    if source != previous["price_source"] or source not in ("search", "product"):
        missing.append("价格来源不同或未知")
    if not observed["seller_id"] or previous["seller_id"] != observed["seller_id"]:
        missing.append("卖家")
    if not observed["variant_id"] or previous["variant_id"] != observed["variant_id"]:
        missing.append("变体")
    postal = "detail_zip" if source == "product" else "search_zip"
    if any(o[postal] != sample["zip_code"] for o in (observed, previous)):
        missing.append("价格地区")
    title = f"观测价格下降 {item['price_drop']:g}% 以上"
    reason = f"降幅 {drop:.1f}%"
    if missing:
        title += " · 待核实"
        reason += " · 需核实" + "、".join(missing)
    emit("check" if missing else "price", item, title, _detail(sample, reason, before, after))


def _search_events(c, uid, bounds, watched, emit):
    runs = db.runs.c
    # Active browser tasks that require intervention can straddle midnight.
    paused = runs.data["browser"]["paused"].as_boolean()
    waiting = or_(runs.status == "waiting", and_(runs.status == "running", paused.is_(True)))
    visible = or_(waiting, and_(*bounds.filters(runs.collected_at), runs.status.not_in(r.ACTIVE)))
    query = (_samples(uid).add_columns(runs.status, runs.data["source"].as_string().label("source"),
                runs.data["record_deleted"].as_boolean().label("deleted"))
             .where(visible).order_by(*r.HISTORY_ORDER))
    samples = c.execute(query).mappings().all()
    complete = [s for s in samples if s["complete"] and s["status"] not in (*r.ACTIVE, "waiting")]
    observations = _readings(c, uid, complete, {iid for host, iid in watched}, prices=True)
    seen = set()
    for sample in samples:
        status = sample["status"]
        inventory = sample["source"] == "inventory"
        slot = (sample["keyword_id"], sample["site_host"], sample["sort"], inventory)
        newest = slot not in seen
        seen.add(slot)
        reason = None
        if status in ("waiting", "running"):
            reason = "库存任务等待人工处理" if inventory else "采集等待人工处理"
        elif status == "failed":
            reason = "库存任务未完成，请检查采集记录" if inventory else "采集失败，请检查采集记录"
        elif inventory or status == "cancelled":
            continue
        elif not sample["complete"]:
            reason = "采集页数不完整，暂不比较"
        elif sample["zip_code"] == "unknown":
            reason = "配送邮编未确认，暂不比较"
        if reason:
            if newest and not sample["deleted"]:
                emit("data", None, "采集需处理", _detail(sample, reason))
            continue
        host = sample["site_host"]
        current = observations.get(sample["run_id"], {})
        if not sample["previous_id"]:
            if newest and not sample["deleted"] and any((host, iid) in watched for iid in current):
                emit("data", None, "缺少可比快照", _detail(sample, "没有同地区、同排序、同页数的上次完整快照"))
            continue
        prior = observations.get(sample["previous_id"], {})
        for iid in current.keys() & prior.keys():
            item = watched.get((host, iid))
            if not item:
                continue
            if item["kind"] == "mine":
                before, after = prior[iid]["organic_rank"], current[iid]["organic_rank"]
                if before and after and before <= item["rank_limit"] < after:
                    emit("rank", item, f"自然排名跌出前 {item['rank_limit']}",
                         _detail(sample, "同地区、同排序、同页数的完整快照", before, after))
            elif item["kind"] == "rival":
                _price_change(emit, item, sample, prior[iid], current[iid])


def _top_pairs(c, uid, bounds):
    """Identify pairs for today's URLs. Keep only complete, proven listing contexts."""
    t = db.top100_runs.c
    url = t.data["url"].as_string()
    today = select(url).where(t.owner_id == uid, *bounds.filters(t.created_at))
    query = (select(t.id, t.created_at, url.label("url"), t.data["name"].as_string().label("name"),
                    t.data["page_count"].as_integer().label("pages"),
                    t.data["page_contexts"].label("contexts"))
             .where(t.owner_id == uid, t.created_at < bounds.end, url.in_(today),
                    t.data["item_count"].as_integer() > 0,
                    t.data["expected_pages"].as_integer() == t.data["page_count"].as_integer(),
                    t.data["truncated"].as_boolean().is_not(True), t.data["listing_issue"].as_string().is_(None))
             .order_by(t.created_at.desc(), t.id.desc()))
    pending = {}
    for row in c.execute(query).mappings():
        if row["created_at"] < bounds.start and not pending:
            break
        contexts = row["contexts"]
        if not contexts or len(contexts) != row["pages"]:
            continue
        postal, sort = contexts[0].get("zip"), contexts[0].get("sort")
        if not postal or not sort or any(p.get("zip") != postal or p.get("sort") != sort for p in contexts):
            continue
        key = (row["url"], postal, sort, row["pages"])
        current = pending.get(key)
        if current and current["created_at"] > row["created_at"]:
            yield dict(keyword=current["name"] or top100.listing_name(row["url"]), keyword_id=None,
                       site_host=top100.HOST, sort=sort, zip_code=postal, run_id=current["id"],
                       at=current["created_at"], previous_id=row["id"], previous_at=row["created_at"])
            pending.pop(key)
        if row["created_at"] >= bounds.start:
            pending[key] = row


def _top_events(c, uid, bounds, watched, emit):
    ids = [iid for host, iid in watched if host == top100.HOST]
    if not ids:
        return
    pairs = list(_top_pairs(c, uid, bounds))
    ranks = defaultdict(dict)
    rows = db.top100_items.c
    for runs in _run_ids(pairs):
        # Runs were selected by account in _top_pairs.
        stmt = select(rows.run_id, rows.item_id, rows.rank).where(
            rows.run_id.in_(runs), rows.item_id.in_(ids), rows.rank <= 100)
        for row in c.execute(stmt):
            ranks[row.run_id][row.item_id] = row.rank
    for pair in pairs:
        current, previous = ranks[pair["run_id"]], ranks[pair["previous_id"]]
        for iid in current.keys() ^ previous.keys():
            added = iid in current
            emit("top_in" if added else "top_out", watched[top100.HOST, iid],
                 "新进 TOP100" if added else "跌出 TOP100",
                 _detail(pair, "同榜单、同地区、同排序、同页数", previous.get(iid), current.get(iid)))


def _summary(c, uid, saved, today, watch):
    date = today.date().isoformat()
    bounds = r.HistoryBounds(r.utc_stamp(today), r.utc_stamp(today + timedelta(days=1)))
    marks = watch.get("marks", {}) if watch.get("date") == date else {}
    watched = {(item["site_host"], item["item_id"]): item for item in saved}
    events = {}

    def emit(category, item, title, detail):
        # Merge related keyword changes and retain each underlying comparison.
        host = detail["site_host"]
        key = (category, host, item["item_id"] if item else detail["keyword_id"])
        event = events.setdefault(key, dict(type=category, site_host=host, title=title,
            item_id=item["item_id"] if item else "", name=item["name"] if item else detail["keyword"],
            kind=item["kind"] if item else "", details=[], at=detail["at"]))
        event["details"].append(detail)
        event["at"] = max(event["at"], detail["at"])

    _search_events(c, uid, bounds, watched, emit)
    _top_events(c, uid, bounds, watched, emit)
    for key, event in events.items():
        # A fresh comparison gets its own identity even if the keyword and item are unchanged.
        evidence = [(d["run_id"], d["previous_id"], d["before"], d["after"], d["reason"])
                    for d in event["details"]]
        event["id"] = sha256(str((uid, date, key, evidence)).encode()).hexdigest()
        event["status"] = marks.get(event["id"], "new")
    runs = db.runs.c
    latest = c.execute(select(func.max(runs.collected_at)).where(*r.saved_searches(uid),
                       runs.data["search_complete"].as_integer() == 1)).scalar()
    ordered = sorted(events.values(), key=lambda e: (e["at"], e["id"]), reverse=True)
    return dict(items=saved, events=ordered, date=date, latest_at=latest)


def summary(c, uid):
    watch = _load(c, uid) or {}
    return _summary(c, uid, watch.get("items", []), r.beijing_midnight(), watch)
