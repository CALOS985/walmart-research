"""Owner-scoped research persistence and v1.1.3 dashboard semantics."""
import calendar
import copy
import csv
import io
import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select, update

from . import database as db, scheduling
from .auth import now

DEFAULT_SITE_HOST = "www.walmart.com"
HOSTS = [DEFAULT_SITE_HOST, "business.walmart.com"]
SORTS = ("best_seller", "best_match")
ACTIVE = ["queued", "running"]
QUEUE_LIMIT = 5
DAILY_LIMIT = 200
# Retain the foreign key for past runs without keeping a monitoring plan.
ARCHIVED = "archived"
DEFAULTS = dict(mode="extension", site_host=DEFAULT_SITE_HOST, sort="best_seller", zip_mode="auto", zip_code="90060",
    delay_seconds=2, keyword_tabs=3, fetch_details=False, fetch_reviews=False, fetch_inventory=False, review_page_limit=50,
    review_refresh_days=30, review_rate=.01, review_lag_days=15, cooldown_enabled=False,
    collector_mode="extension")


def word(v):
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= 200 or re.search(r"[\r\n\x00-\x1f]", v):
        raise ValueError("请输入一个 1–200 字符的关键词。")
    return v.strip()


def item_id(v):
    v = str(v or "")
    if not re.fullmatch(r"[0-9]{1,20}", v):
        raise ValueError("Item ID 必须为 1–20 位数字。")
    return v


def settings(s):
    d = {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}, "mode": "extension", "cooldown_enabled": False}
    if d["collector_mode"] not in ["extension", "headless"]:
        raise ValueError("采集方式无效，请刷新看板。")
    # Stored settings from v2.0/v2.1 are normalized; no server browser can be selected.
    d["collector_mode"] = "extension"
    if d["site_host"] not in HOSTS or d["sort"] not in ["best_seller", "best_match"]:
        raise ValueError("站点或搜索排序无效。")
    if d["zip_mode"] not in ["auto", "fixed"]:
        raise ValueError("配送地区模式无效。")
    d["zip_code"] = str(d["zip_code"])
    if not re.fullmatch(r"[0-9]{5}", d["zip_code"]):
        raise ValueError("邮编须为美国五位邮编。")
    for k, lo, hi in [("delay_seconds", 2, 120), ("keyword_tabs", 1, 3), ("review_page_limit", 1, 1000),
                     ("review_refresh_days", 1, 365), ("review_lag_days", 0, 180), ("review_rate", .0001, 1)]:
        value = float(d[k])
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"{k} 应在 {lo}–{hi} 之间。")
        if k != "review_rate" and value != int(value):
            raise ValueError(f"{k} 须为整数。")
        d[k] = value if k == "review_rate" else int(value)
    if any(type(d[k]) is not bool for k in ["fetch_details", "fetch_reviews", "fetch_inventory"]):
        raise ValueError("采集开关须为布尔值。")
    return d


def due(kind, value, options=None, *, base=None):
    slots = scheduling.upcoming(kind, value, options, base=base, limit=1)
    return slots[0] if slots else None


class HistoryBounds(NamedTuple):
    """Half-open UTC boundaries for Beijing calendar dates."""
    start: str | None = None
    end: str | None = None

    def filters(self, column):
        clauses = []
        if self.start:
            clauses.append(column >= self.start)
        if self.end:
            clauses.append(column < self.end)
        return clauses


def utc_stamp(instant):
    return instant.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def beijing_midnight(stamp=None):
    local = datetime.fromisoformat((stamp or now()).replace("Z", "+00:00")).astimezone(scheduling.BEIJING)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def period_bounds(period):
    if not isinstance(period, str):
        raise ValueError("时间范围无效。")
    if period == "all":
        return HistoryBounds()
    local = beijing_midnight()
    if period.startswith("custom:"):
        if not re.fullmatch(r"custom(?::[0-9]{4}-[0-9]{2}-[0-9]{2}){2}", period):
            raise ValueError("请按 YYYY-MM-DD 格式选择开始和结束日期。")
        try:
            first, last = (datetime.fromisoformat(day).replace(tzinfo=scheduling.BEIJING)
                           for day in period.split(":")[1:])
        except ValueError:
            raise ValueError("请选择有效的日期。") from None
        if first > last:
            raise ValueError("开始日期不能晚于结束日期。")
        if last > local:
            raise ValueError("结束日期不能晚于北京时间今天。")
        try:
            return HistoryBounds(utc_stamp(first), utc_stamp(last + timedelta(days=1)))
        except OverflowError:
            raise ValueError("日期超出支持范围。") from None
    if period in ["3d", "7d", "15d"]:
        local -= timedelta(days=int(period[:-1])-1)
    elif period in ["1m", "3m", "6m", "12m"]:
        month = local.year*12 + local.month-1-int(period[:-1])
        year, month = divmod(month, 12)
        local = local.replace(year=year, month=month+1, day=min(local.day, calendar.monthrange(year, month+1)[1]))
    else:
        raise ValueError("时间范围无效。")
    return HistoryBounds(utc_stamp(local))


def owned(c, table, uid, *clauses, for_update=False):
    query = select(table).where(table.c.owner_id == uid, *clauses)
    row = c.execute(query.with_for_update() if for_update else query).mappings().first()
    if not row:
        raise HTTPException(404, "记录不存在。")
    return dict(row)


def monitored_keyword(c, uid, kid):
    return owned(c, db.keywords, uid, db.keywords.c.id == kid, db.keywords.c.schedule_kind != ARCHIVED)


def batch_schedule(c, uid, payload):
    """Validate the entire selection under the account lock before a single update."""
    ids = payload.get("keyword_ids")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 1000 or
            any(type(kid) is not int or not 1 <= kid <= 2147483647 for kid in ids) or len(set(ids)) != len(ids)):
        raise ValueError("请选择 1–1000 个不重复的关键词。")
    resume = payload.get("resume_paused", False)
    if type(resume) is not bool:
        raise ValueError("恢复监测选项无效。")
    stamps = payload.get("created_at")
    if "created_at" in payload and (not isinstance(stamps, list) or len(stamps) != len(ids)
                                    or any(not isinstance(s, str) for s in stamps)):
        raise ValueError("关键词信息不完整，请刷新列表后重新选择。")

    k = db.keywords.c
    match = (k.owner_id == uid, k.schedule_kind != ARCHIVED, k.id.in_(ids))
    selected = {row.id: row for row in c.execute(
        select(k.id, k.enabled, k.created_at).where(*match).with_for_update())}
    if len(selected) != len(ids):
        raise HTTPException(404, "部分关键词已不可用，未修改任何计划。请刷新列表后重新选择。")
    if stamps and any(selected[kid].created_at != stamp for kid, stamp in zip(ids, stamps)):
        raise HTTPException(409, "部分关键词已重新添加，未修改任何计划。请刷新列表后重新选择。")

    plan, slots = scheduling.requested_plan(payload)
    next_at = slots[0] if slots else None
    paused = sum(not row.enabled for row in selected.values())
    if resume and plan["schedule_kind"] != "off":
        plan.update(enabled=True, next_run_at=next_at)
        resumed = paused
    else:
        plan["next_run_at"] = case((k.enabled, next_at)) if next_at else None
        resumed = 0
    c.execute(update(db.keywords).where(*match).values(**plan))
    paused -= resumed
    return dict(ok=True, updated=len(ids), paused=paused, resumed=resumed,
                next_run_at=next_at if paused < len(ids) else None)


def remove_keyword(c, uid, kid, *, created_at=None):
    """Called under the same account lock as collecting and scheduling."""
    key = monitored_keyword(c, uid, kid)
    if created_at is not None and key["created_at"] != created_at:
        raise ValueError("该关键词已重新添加，请刷新列表后再操作。")
    runs = select(db.runs.c.id).where(db.runs.c.owner_id == uid, db.runs.c.keyword_id == kid)
    if c.execute(runs.where(db.runs.c.status.in_([*ACTIVE, "waiting"])).limit(1)).first():
        raise ValueError("该关键词还有未结束的任务。请等待任务完成，或到「采集记录」取消任务后再删除。")
    match = (db.keywords.c.owner_id == uid, db.keywords.c.id == kid)
    if c.execute(runs.limit(1)).first():
        c.execute(update(db.keywords).where(*match).values(
            enabled=False, schedule_kind=ARCHIVED, schedule_value="", schedule_options=None, next_run_at=None))
    else:
        c.execute(db.keywords.delete().where(*match))


def ensure_keyword(c, uid, text, *, history_only=False):
    text = word(text)
    old = c.execute(select(db.keywords).where(db.keywords.c.owner_id == uid,
        db.keywords.c.normalized == text.casefold())).mappings().first()
    if old and (old["schedule_kind"] != ARCHIVED or history_only):
        return dict(old), False
    if not history_only and c.execute(select(func.count()).select_from(db.keywords).where(
            db.keywords.c.owner_id == uid, db.keywords.c.schedule_kind != ARCHIVED)).scalar() >= 1000:
        raise ValueError("每个账号最多保存 1000 个关键词。")
    data = dict(owner_id=uid, keyword=text, normalized=text.casefold(), enabled=not history_only,
        schedule_kind=ARCHIVED if history_only else "off", schedule_value="" if history_only else "09:00",
        schedule_options=None, next_run_at=None, created_at=now())
    if old:
        # Explicitly re-adding a keyword reuses history, never its former timer.
        c.execute(update(db.keywords).where(db.keywords.c.owner_id == uid,
            db.keywords.c.id == old["id"]).values(**data))
        return {**data, "id": old["id"]}, True
    result = c.execute(db.keywords.insert().values(**data))
    return {**data, "id": result.inserted_primary_key[0]}, True


def run_data(row):
    return {**row["data"], **{k: row[k] for k in ["id", "keyword_id", "status", "collected_at", "site_host", "sort", "context_zip"]}}


def load_run(c, uid, rid, *, for_update=False):
    return run_data(owned(c, db.runs, uid, db.runs.c.id == rid, for_update=for_update))


def save_run(c, uid, r):
    c.execute(update(db.runs).where(db.runs.c.id == r["id"], db.runs.c.owner_id == uid).values(
        status=r["status"], collected_at=r["collected_at"], context_zip=r["context_zip"], data=r))


def daily_usage(c, uid, stamp=None):
    day = beijing_midnight(stamp)
    lower, upper = utc_stamp(day), utc_stamp(day + timedelta(days=1))
    runs = db.runs.c
    # collected_at advances on the first captured page. Keep the original day
    # for tasks that were queued before midnight but started afterwards.
    created = func.coalesce(runs.data["queued_at"].as_string(), runs.collected_at)
    return c.scalar(select(func.count()).select_from(db.runs).where(
        runs.owner_id == uid, runs.collected_at >= lower, created >= lower, created < upper))


def enqueue(c, uid, keys, s, source="manual", stamp=None):
    s = settings(s)
    active = c.execute(select(db.runs.c.keyword_id).where(
        db.runs.c.owner_id == uid, db.runs.c.status.in_(ACTIVE))).scalars().all()
    queued = set(active)
    used = None
    started = now()
    created = []
    for key in keys:
        if key["id"] in queued:
            continue
        if len(active)+len(created) >= QUEUE_LIMIT and source != "import":
            raise ValueError("每个账号最多同时有 5 个排队或采集任务，请稍后再试。")
        if source != "import":
            if used is None:
                used = daily_usage(c, uid, started)
            if used + len(created) >= DAILY_LIMIT:
                raise ValueError("已达到每个账号每日 200 次采集上限，北京时间零点重置。")
        rid = str(uuid.uuid4())
        r = dict(id=rid, keyword_id=key["id"], keyword=key["keyword"], source=source, status="queued",
            collected_at=stamp or started, queued_at=stamp or started, started_at=None, finished_at=None, page_count=0, expected_pages=3,
            search_complete=0, context_zip="auto" if s["zip_mode"] == "auto" else s["zip_code"],
            site_host=s["site_host"], sort=s["sort"], options=s, logs=[], warnings=[], verification=None,
            progress="等待当前浏览器打开采集标签页；请保持看板网页打开", error=None)
        c.execute(db.runs.insert().values(id=rid, owner_id=uid, keyword_id=key["id"], status=r["status"],
            collected_at=r["collected_at"], site_host=r["site_host"], sort=r["sort"], context_zip=r["context_zip"], data=r))
        queued.add(key["id"])
        created.append(rid)
    return created


def scheduled_keywords(uid):
    return (db.keywords.c.owner_id == uid, db.keywords.c.enabled.is_(True),
            db.keywords.c.schedule_kind.in_(scheduling.KINDS))


def enqueue_schedule(c, user, key):
    """Advance a due plan and enqueue its snapshot under the caller's user lock."""
    stamp = now()
    if (not key["enabled"] or key["schedule_kind"] not in scheduling.KINDS or
            not key["next_run_at"] or key["next_run_at"] > stamp):
        return
    uid = user["id"]
    # Coalesce missed slots into a single scheduled run and advance from now.
    next_at = due(key["schedule_kind"], key["schedule_value"], key.get("schedule_options"),
                  base=datetime.fromisoformat(stamp.replace("Z", "+00:00")))
    if not enqueue(c, uid, [key], user["settings"], "scheduled"):
        # An unrelated manual/inventory job should not consume a one-time plan.
        pending = c.execute(select(db.runs.c.id).where(db.runs.c.owner_id == uid,
            db.runs.c.keyword_id == key["id"], db.runs.c.status.in_(ACTIVE),
            db.runs.c.data["source"].as_string() == "scheduled").limit(1)).first()
        if not pending:
            return
    c.execute(update(db.keywords).where(db.keywords.c.id == key["id"], db.keywords.c.owner_id == uid).values(
        next_run_at=next_at))


def enqueue_local_schedules(c, user):
    due_keys = list(c.execute(select(db.keywords).where(*scheduled_keywords(user["id"]),
        db.keywords.c.next_run_at <= now()).order_by(db.keywords.c.next_run_at, db.keywords.c.id).limit(QUEUE_LIMIT)).mappings())
    for key in due_keys:
        try:
            enqueue_schedule(c, user, key)
        except ValueError:
            break  # Leave remaining plans due until the browser has queue capacity.


def migrate_browser_jobs(c, uid):
    """Keep history, move untouched legacy jobs to tabs, and stop mixed-source partial jobs."""
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).first()
    rows = c.execute(select(db.runs).where(db.runs.c.owner_id == uid,
        db.runs.c.status.in_(ACTIVE)).with_for_update()).mappings().all()
    changed = 0
    for row in rows:
        run = run_data(row)
        if run["options"].get("collector_mode") == "extension":
            continue
        changed += 1
        if run["page_count"]:
            finish(c, uid, run, "interrupted", "已停用服务器采集，已采数据保留；请重新查询，在当前浏览器开始新快照。")
        else:
            run.update(status="queued", options=settings(run["options"]), started_at=None,
                error=None, verification=None, progress="已切换为当前浏览器标签页采集，等待连接采集助手")
            run.pop("browser", None)
            run["logs"].append(dict(time=now(), text=run["progress"]))
            save_run(c, uid, run)
    return changed


def finish(c, uid, r, status, error=None):
    r.update(status=status, error=error, finished_at=now(), progress=error or "采集完成", verification=None)
    r["logs"].append(dict(time=now(), text=error or "已保存本次真实采集数据。"))
    save_run(c, uid, r)


def delete_run_record(c, uid, run):
    if run["status"] in (*ACTIVE, "waiting"):
        raise ValueError("请先结束或取消任务，再删除采集记录。")
    if not run.get("record_deleted"):
        run["record_deleted"] = True
        save_run(c, uid, run)


def validate_page(p):
    if not isinstance(p, dict) or p.get("site_host") not in HOSTS:
        raise ValueError("网页站点无效。")
    postal = p.get("zip_code")
    p["zip_code"] = postal if isinstance(postal, str) and re.fullmatch(r"[0-9]{5}", postal) else None
    if p.get("kind") == "search":
        word(p.get("keyword"))
        if p.get("sort") not in ["best_seller", "best_match"] or not isinstance(p.get("rows"), list) or len(p["rows"]) > 300:
            raise ValueError("搜索结果格式无效。")
    elif p.get("kind") not in ["product", "reviews"] or not isinstance(p.get("row"), dict):
        raise ValueError("网页类型无效。")
    if p.get("kind") in ["search", "reviews"]:
        for k in ["page", "max_page"]:
            if type(p.get(k)) is not int or not 1 <= p[k] <= 10000:
                raise ValueError("分页无效。")
        if p["max_page"] < p["page"]:
            raise ValueError("分页顺序无效。")
    for row in p.get("rows", [p.get("row")]):
        if not isinstance(row, dict):
            raise ValueError("商品记录格式无效。")
        item_id(row.get("item_id"))
        if not isinstance(row.get("name"), str) or len(row["name"]) > 5000:
            raise ValueError("商品名称无效。")
        for k in ["price", "rating", "rating_count", "review_count"]:
            value = row.get(k)
            if value is not None and (type(value) not in [int, float] or not math.isfinite(value) or value < 0 or
                value > (5 if k == "rating" else 2_000_000_000 if k.endswith("count") else 1e12) or (k.endswith("count") and int(value) != value)):
                raise ValueError("商品指标无效。")
        order_limit = row.get("order_limit")
        if order_limit is not None and (type(order_limit) is not int or not 0 <= order_limit <= 2_147_483_647):
            raise ValueError("商品可下单数量无效。")
        row["url"] = f'https://{p["site_host"]}/ip/{row["item_id"]}'
    dates = p.get("dates", [])
    if not isinstance(dates, list) or len(dates) > 1000:
        raise ValueError("评论日期格式无效。")
    for d in dates:
        if not isinstance(d, dict) or not isinstance(d.get("key"), str) or not 1 <= len(d["key"]) <= 1000:
            raise ValueError("评论标识无效。")
        if not isinstance(d.get("date"), str):
            raise ValueError("评论日期格式无效。")
        parsed = datetime.strptime(d.get("date", ""), "%Y-%m-%d")
        if parsed.strftime("%Y-%m-%d") != d["date"] or d["date"] > now()[:10]:
            raise ValueError("评论日期无效。")
    return p


def product_key(uid, host, iid):
    return and_(db.products.c.owner_id == uid, db.products.c.site_host == host, db.products.c.item_id == iid)


def upsert_product(c, uid, host, row, stamp):
    condition = product_key(uid, host, row["item_id"])
    old = c.execute(select(db.products.c.data).where(condition)).scalar()
    data = dict(old or {}, item_id=row["item_id"], url=row["url"])
    for k in ["name", "image", "brand"]:
        data[k] = row.get(k) or data.get(k) or (row["item_id"] if k == "name" else None)
    for k, v in dict(first_seen=stamp, earliest_review=None, earliest_complete=0, review_pages=0,
                     review_total_pages=None, review_checked_at=None).items():
        data.setdefault(k, v)
    if old is None:
        c.execute(db.products.insert().values(owner_id=uid, site_host=host, item_id=row["item_id"], data=data))
    else:
        c.execute(update(db.products).where(condition).values(data=data))
    return data


def save_search(c, uid, rid, raw, *, include_inventory=True):
    p = validate_page(copy.deepcopy(raw))
    r = load_run(c, uid, rid)
    if r["status"] not in ACTIVE:
        return r
    if (p["site_host"], p["sort"], p["keyword"].strip().casefold()) != (r["site_host"], r["sort"], r["keyword"].casefold()):
        raise ValueError("网页关键词、站点或排序与任务不一致。")
    previous = c.execute(select(db.pages).where(db.pages.c.owner_id == uid, db.pages.c.run_id == rid)
                         .order_by(db.pages.c.page)).mappings().all()
    if p["page"] != len(previous)+1 or p["page"] > 3:
        raise ValueError("搜索必须从第 1 页连续保存，不能推测缺失页排名。")
    # Calculate fingerprint independently; uploads may not supply their own trusted fingerprint.
    import hashlib
    fingerprint = hashlib.sha256(",".join(row["item_id"] for row in p["rows"]).encode()).hexdigest()
    if p["rows"] and any(old["fingerprint"] == fingerprint for old in previous):
        raise ValueError("网站返回了重复结果页，已停止。")
    actual = p.get("zip_code") if re.fullmatch(r"\d{5}", str(p.get("zip_code", ""))) else None
    if r["options"]["zip_mode"] == "fixed":
        if actual != r["context_zip"]:
            raise ValueError("采集页面配送地区与固定邮编不同；可改为跟随网页地区后重新查询。")
    else:
        known = next((old["actual_zip"] for old in previous if old["actual_zip"]), None)
        if actual and known and actual != known:
            raise ValueError("翻页时配送地区改变，已保留部分数据并停止。")
        r["context_zip"] = (actual or "unknown") if not previous else (
            "unknown" if r["context_zip"] == "unknown" or not actual else r["context_zip"])
        warning = "未确认所有页面邮编，标记为地区未知；仅显示本次快照，不拼接其他地区曲线。"
        if r["context_zip"] == "unknown" and warning not in r["warnings"]:
            r["warnings"].append(warning)
    if not previous and r["source"] != "import":
        r["collected_at"] = now()
    offset = sum(old["row_count"] for old in previous)
    organic = c.execute(select(func.count()).select_from(db.occurrences).where(
        db.occurrences.c.owner_id == uid, db.occurrences.c.run_id == rid, db.occurrences.c.sponsored == False)).scalar()
    for index, row in enumerate(p["rows"], 1):
        sponsored = bool(row.get("sponsored"))
        organic += not sponsored
        upsert_product(c, uid, r["site_host"], row, r["collected_at"])
        order_limit = row.get("order_limit") if include_inventory else None
        obs = dict(owner_id=uid, run_id=rid, item_id=row["item_id"], rank=offset+index,
            organic_rank=None if sponsored else organic, page=p["page"], position=index, sponsored=sponsored,
            **{k: row.get(k) for k in ["price", "rating", "rating_count", "review_count"]}, order_limit=order_limit,
            metric_source="search", price_source="search",
            snapshot_meta=dict(name=row["name"], brand=row.get("brand"), image=row.get("image"), search_zip=actual,
                search_price=row.get("price"), search_rating=row.get("rating"),
                search_rating_count=row.get("rating_count"), search_review_count=row.get("review_count"),
                order_limit_source="search" if order_limit is not None else None,
                order_limit_zip=actual if order_limit is not None else None,
                order_limit_status="available" if order_limit is not None else "not_read"))
        exists = c.execute(select(db.observations.c.item_id).where(db.observations.c.owner_id == uid,
            db.observations.c.run_id == rid, db.observations.c.item_id == row["item_id"])).scalar()
        if not exists:
            c.execute(db.observations.insert().values(**obs))
        c.execute(db.occurrences.insert().values(**{k: obs[k] for k in db.occurrences.c.keys()}))
    c.execute(db.pages.insert().values(owner_id=uid, run_id=rid, page=p["page"],
        row_count=len(p["rows"]), fingerprint=fingerprint, actual_zip=actual))
    r.update(page_count=len(previous)+1, expected_pages=min(3, p["max_page"]), status="running")
    r["search_complete"] = int(r["page_count"] >= r["expected_pages"])
    r["progress"] = f'已保存搜索第 {p["page"]}/{r["expected_pages"]} 页'
    r["logs"].append(dict(time=now(), text=r["progress"]+f' · {len(p["rows"])} 个展示位置'))
    save_run(c, uid, r)
    return r


def inventory_instant(value):
    try:
        instant = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else None


def save_observation_detail(c, uid, rid, context_zip, page, *, inventory_backfill=False, refresh_existing=False,
                            observed_at=None, metrics=False, include_inventory=True):
    row = page["row"]
    postal = page.get("zip_code")
    postal = postal if re.fullmatch(r"[0-9]{5}", str(postal)) else None
    observations = db.observations.c
    conditions = [observations.owner_id == uid, observations.run_id == rid, observations.item_id == row["item_id"]]
    if inventory_backfill and not refresh_existing:
        conditions.append(observations.order_limit.is_(None))
    record = c.execute(select(observations.snapshot_meta, observations.order_limit, observations.order_limit_at)
        .where(*conditions).with_for_update()).first()
    if not record:
        return 0
    meta = dict(record.snapshot_meta or {})
    stamp = observed_at or now()
    expected_zip = meta.get("search_zip") or context_zip
    known_context = bool(re.fullmatch(r"[0-9]{5}", str(expected_zip)))
    mismatch = known_context and postal is not None and postal != expected_zip
    unverified = known_context and postal is None
    result = "zip_unknown" if unverified else "zip_mismatch" if mismatch and not inventory_backfill else "read"
    if page["kind"] == "product":
        meta.update(detail_zip=postal, detail_at=stamp, detail_source=page["kind"], detail_status=result)
        meta.pop("detail_error", None)
    changes = {"snapshot_meta": meta}
    reads_inventory = include_inventory and page["kind"] == "product"
    value = row.get("order_limit") if reads_inventory else None
    if metrics and not (mismatch or unverified):
        updated = {k: row[k] for k in ("price", "rating", "rating_count", "review_count") if row.get(k) is not None}
        changes.update(updated)
        if updated:
            meta["metric_details"] = {**(meta.get("metric_details") or {}), **{
                key: {"source": page["kind"], "observed_at": stamp, "zip_code": postal} for key in updated
            }}
            changes["metric_source"] = "product"
        if "price" in changes:
            changes["price_source"] = "product"
    if value is not None and result == "read":
        if refresh_existing and record.order_limit is not None:
            previous_at = record.order_limit_at
            if inventory_instant(previous_at) is None:
                previous_at = c.execute(select(db.runs.c.collected_at).where(db.runs.c.id == rid)).scalar_one()
            previous_instant = inventory_instant(previous_at)
            if previous_instant and inventory_instant(stamp) <= previous_instant:
                return 0
            if previous_instant:
                previous_zip = meta.get("order_limit_zip") or (context_zip if context_zip not in UNKNOWN_ZIPS else None)
                c.execute(db.inventory_archive.insert().values(owner_id=uid, run_id=rid, item_id=row["item_id"],
                    observed_at=previous_at, order_limit=record.order_limit, zip_code=previous_zip,
                    source=meta.get("order_limit_source")))
        changes.update(order_limit=value, order_limit_at=stamp)
        meta.update(order_limit_source="product", order_limit_zip=postal, order_limit_status="available")
    if reads_inventory and record.order_limit is None and "order_limit" not in changes:
        meta["order_limit_status"] = result if result != "read" else "not_exposed"
    c.execute(update(db.observations).where(*conditions).values(**changes))
    return int("order_limit" in changes)


def enrich(c, uid, rid, raw, complete=False, page_count=0, *, include_inventory=True):
    p = validate_page(copy.deepcopy(raw))
    r = load_run(c, uid, rid) if rid else None
    if r and (r["site_host"] != p["site_host"] or r["status"] not in ACTIVE):
        raise ValueError("任务已结束或商品站点不一致。")
    row, host = p["row"], p["site_host"]
    product = upsert_product(c, uid, host, row, r["collected_at"] if r else now())
    for d in p.get("dates", []):
        cond = and_(db.reviews.c.owner_id == uid, db.reviews.c.site_host == host,
            db.reviews.c.item_id == row["item_id"], db.reviews.c.review_key == d["key"])
        if c.execute(select(db.reviews.c.review_key).where(cond)).scalar() is None:
            c.execute(db.reviews.insert().values(owner_id=uid, site_host=host, item_id=row["item_id"],
                review_key=d["key"], date=d["date"], collected_at=now()))
    earliest = c.execute(select(func.min(db.reviews.c.date)).where(db.reviews.c.owner_id == uid,
        db.reviews.c.site_host == host, db.reviews.c.item_id == row["item_id"])).scalar()
    known_dates = [d for d in [earliest, product.get("earliest_review")] if d]
    product.update(earliest_review=min(known_dates) if known_dates else None, review_pages=max(product["review_pages"], page_count),
        review_total_pages=p.get("max_page") or product["review_total_pages"],
        earliest_complete=int(bool(product["earliest_complete"] or complete)))
    if complete:
        product["review_checked_at"] = now()
    c.execute(update(db.products).where(product_key(uid, host, row["item_id"])).values(data=product))
    if r:
        save_observation_detail(c, uid, rid, r["context_zip"], p, metrics=True, include_inventory=include_inventory)


def compact_runs(c, uid, history=False):
    """Keep logs, parser payloads, settings and item lists off the polling path."""
    r = db.runs.c
    d = r.data
    is_inventory = d["source"].as_string() == "inventory"
    if c.dialect.name == "postgresql":
        # Legacy imports may store JSON null rather than an array.
        is_inventory = and_(is_inventory, func.json_typeof(d["inventory_items"]) == "array")
    fields = [r.id, r.keyword_id, r.status, r.collected_at, r.site_host, r.sort, r.context_zip,
              *(d[k].as_string().label(k) for k in ("keyword", "source", "error", "progress", "inventory_target")),
              *(d[k].as_integer().label(k) for k in ("page_count", "expected_pages", "inventory_saved")),
              d["browser"]["paused"].as_boolean().label("paused"),
              d["browser"]["item_index"].as_integer().label("item_index"),
              case((is_inventory, func.json_array_length(d["inventory_items"])),
                   else_=0).label("inventory_count")]
    query = select(*fields).where(r.owner_id == uid, d["record_deleted"].as_boolean().is_not(True))
    # A long-lived waiting task may be older than the last page of imports.
    latest = query.order_by(r.collected_at.desc(), r.id.desc()).limit(200 if history else 30)
    rows = [dict(row) for row in c.execute(latest).mappings()]
    if len(rows) == (200 if history else 30):
        seen = {row["id"] for row in rows}
        rows.extend(dict(row) for row in c.execute(query.where(r.status.in_(ACTIVE))).mappings()
                    if row["id"] not in seen)
    for row in rows:
        row["browser"] = dict(paused=bool(row.pop("paused")), item_index=row.pop("item_index"))
    return rows


def state(c, u, *, compact=""):
    uid, s = u["id"], settings(u["settings"])
    keys = [dict(k) for k in c.execute(select(db.keywords).where(db.keywords.c.owner_id == uid,
                                     db.keywords.c.schedule_kind != ARCHIVED)
                                     .order_by(db.keywords.c.id)).mappings()]
    history_only = [dict(k) for k in c.execute(select(db.keywords.c.id, db.keywords.c.keyword)
        .where(db.keywords.c.owner_id == uid, db.keywords.c.schedule_kind == ARCHIVED,
               select(db.runs.c.id).where(*saved_searches(uid), db.runs.c.keyword_id == db.keywords.c.id).exists())
        .order_by(db.keywords.c.id)).mappings()]
    jobs = compact_runs(c, uid, compact == "history") if compact else [run_data(r) for r in c.execute(select(db.runs).where(
        db.runs.c.owner_id == uid, db.runs.c.data["record_deleted"].as_boolean().is_not(True))
                          .order_by(db.runs.c.collected_at.desc()).limit(200)).mappings()]
    clauses = [db.runs.c.owner_id == uid, db.runs.c.site_host == s["site_host"],
        db.runs.c.sort == s["sort"], db.runs.c.data["page_count"].as_integer() > 0]
    if s["zip_mode"] == "fixed":
        clauses.append(db.runs.c.context_zip == s["zip_code"])
    last_times = dict(c.execute(select(db.runs.c.keyword_id, func.max(db.runs.c.collected_at))
                               .where(*clauses).group_by(db.runs.c.keyword_id)).all())
    for k in keys:
        k["last_collected"] = last_times.get(k["id"])
        k.pop("owner_id", None)
        k.pop("normalized", None)
    from . import keyword_batch
    return dict(keywords=keys, archived_keywords=history_only, runs=jobs, settings=s, collector={}, database="SQL", timezone="Asia/Shanghai",
                batch=keyword_batch.view(c, uid),
                dashboard_preferences=u["settings"].get("dashboard_preferences", {}))


def history_scope(value):
    if not isinstance(value, str):
        raise ValueError("历史分组无效。")
    if not value:
        return None
    host, sort, postal = (value.split("|", 2) + ["", ""])[:3]
    if host not in HOSTS or sort not in SORTS or not re.fullmatch(r"[0-9]{5}|unknown", postal):
        raise ValueError("历史分组无效。")
    return host, sort, postal


def dashboard_preferences(c, u, payload):
    period = payload.get("period", "7d")
    period_bounds(period)
    scope = payload.get("scope", "")
    history_scope(scope)
    kid = payload.get("keyword_id")
    if type(kid) is not int or kid < 1:
        raise ValueError("请选择关键词。")
    owned(c, db.keywords, u["id"], db.keywords.c.id == kid)
    preferences = dict(period=period, scope=scope, keyword_id=kid)
    c.execute(update(db.users).where(db.users.c.id == u["id"]).values(
        settings={**u["settings"], "dashboard_preferences": preferences}))
    return preferences


HISTORY_ORDER = (db.runs.c.collected_at.desc(), db.runs.c.id.desc())
UNKNOWN_ZIPS = ("auto", "unknown")
SNAPSHOT_PAGE_SIZE = 30


def saved_searches(uid):
    return [db.runs.c.owner_id == uid, db.runs.c.status.not_in(ACTIVE),
            db.runs.c.data["page_count"].as_integer() > 0]


def saved_history(uid, kid):
    return [*saved_searches(uid), db.runs.c.keyword_id == kid]


def daily_summary(c, uid):
    """One account-wide rollup independent of chart filters, at China midnight."""
    local = beijing_midnight()
    lower, upper = utc_stamp(local), utc_stamp(local + timedelta(days=1))
    r = db.runs.c
    total, keywords, complete = c.execute(select(func.count(), func.count(r.keyword_id.distinct()),
        func.count(case((r.data["search_complete"].as_integer() == 1, 1))))
        .where(*saved_searches(uid), r.collected_at >= lower, r.collected_at < upper)).one()
    return dict(date=local.date().isoformat(), snapshots=total, keywords=keywords, partial=total - complete)


def zip_filter(postal):
    column = db.runs.c.context_zip
    return column.in_(UNKNOWN_ZIPS) if postal == "unknown" else column == postal


def latest_saved(c, clauses):
    return c.execute(select(db.runs).where(*clauses).order_by(*HISTORY_ORDER).limit(1)).mappings().first()


def select_history(c, uid, kid, s, bounds, scope, snapshot):
    saved = saved_history(uid, kid)
    dated = [*saved, *bounds.filters(db.runs.c.collected_at)]
    requested = history_scope(scope)
    host, sort = requested[:2] if requested else (s["site_host"], s["sort"])
    region = requested[2] if requested else s["zip_code"] if s["zip_mode"] == "fixed" else None
    clauses = [*dated, db.runs.c.site_host == host, db.runs.c.sort == sort]
    unconfirmed = None
    if region is None:
        row = latest_saved(c, clauses)
        if not row and bounds.start:
            # Inventory backfills can belong to earlier rankings. Avoid a later ZIP.
            row = latest_saved(c, [*saved, db.runs.c.site_host == host, db.runs.c.sort == sort,
                                   db.runs.c.collected_at < bounds.start,
                                   db.runs.c.context_zip.not_in(UNKNOWN_ZIPS)])
        if row and row["context_zip"] in UNKNOWN_ZIPS:
            confirmed = latest_saved(c, [*clauses, db.runs.c.context_zip.not_in(UNKNOWN_ZIPS)])
            if confirmed:
                unconfirmed = dict(id=row["id"], collected_at=row["collected_at"],
                                   scope="|".join((host, sort, "unknown")))
                row = confirmed
        region = row["context_zip"] if row else None
        if region in UNKNOWN_ZIPS:
            region = "unknown"
    group = [*clauses, zip_filter(region)]
    if snapshot:
        if not requested or region != "unknown":
            raise ValueError("请先选择地区未知的历史分组。")
        rows = [*group, db.runs.c.id == snapshot]
    else:
        rows = group
    latest = latest_saved(c, rows)
    if snapshot and not latest:
        raise HTTPException(404, "当前历史分组和时间范围内没有该快照。")
    if region == "unknown":
        # Keep the snapshot table and export tied to the selected unknown ZIP capture.
        rows = [*group, db.runs.c.id == (latest["id"] if latest else None)]
    return host, sort, region, latest, group, rows, unconfirmed


def history_groups(c, uid, kid, bounds):
    runs = db.runs.c
    postal = case((runs.context_zip.in_(UNKNOWN_ZIPS), "unknown"), else_=runs.context_zip)
    count = func.count()
    filters = bounds.filters(runs.collected_at)
    in_range = func.sum(case((and_(*filters), 1), else_=0)) if filters else count
    groups = c.execute(select(runs.site_host, runs.sort, postal.label("zip_code"),
        count.label("total"), in_range.label("in_range")).where(*saved_history(uid, kid))
        .group_by(runs.site_host, runs.sort, postal)
        .order_by(func.max(runs.collected_at).desc(), runs.site_host, runs.sort, postal)).mappings()
    return [dict(row, scope="|".join((row["site_host"], row["sort"], row["zip_code"]))) for row in groups]


def rank_comparison(c, uid, host, samples):
    if len(samples) < 2:
        return None
    current = samples[-1]
    window = [row for row in samples if row["expected_pages"] == current["expected_pages"]][-7:]
    if len(window) < 2:
        return None
    previous = window[-2]
    o = db.observations.c
    product = db.products.c
    observations = c.execute(select(o.run_id, o.item_id, o.rank, o.organic_rank, o.price,
                                    o.snapshot_meta["name"].as_string().label("name"),
                                    o.snapshot_meta["image"].as_string().label("image"),
                                    product.data["name"].as_string().label("product_name"),
                                    product.data["image"].as_string().label("product_image"))
        .outerjoin_from(db.observations, db.products, and_(product.owner_id == o.owner_id,
            product.site_host == host, product.item_id == o.item_id))
        .where(o.owner_id == uid, o.run_id.in_((current["id"], previous["id"])))
        .order_by(o.rank)).mappings()
    old, new = {}, {}
    for row in observations:
        (new if row["run_id"] == current["id"] else old)[row["item_id"]] = row
    # Keep missing observations as null. A single projection for older ranks avoids
    # loading product metadata or issuing a query for each visible item.
    history = {(row["run_id"], row["item_id"]): row for row in [*old.values(), *new.values()]}
    if len(window) > 2:
        prior = c.execute(select(o.run_id, o.item_id, o.rank, o.organic_rank)
            .where(o.owner_id == uid, o.run_id.in_([sample["id"] for sample in window[:-2]]))).mappings()
        history.update(((row["run_id"], row["item_id"]), row) for row in prior)
    rows = []
    for iid in dict.fromkeys([*new, *old]):
        after, before = new.get(iid, {}), old.get(iid, {})
        product_row = after or before
        entry = {
            "item_id": iid,
            "name": after.get("name") or before.get("name") or product_row["product_name"] or iid,
            "image": after.get("image") or before.get("image") or product_row["product_image"],
        }
        for key in ("rank", "organic_rank", "price"):
            entry[key], entry[f"previous_{key}"] = after.get(key), before.get(key)
        for key in ("rank", "organic_rank"):
            entry[f"{key}_history"] = [history.get((sample["id"], iid), {}).get(key) for sample in window]
        rows.append(entry)
    return {"current_id": current["id"], "current_at": current["collected_at"],
            "previous_at": previous["collected_at"], "rows": rows}


def inventory_history(c, uid, kid, selected, *, host, sort, bounds=HistoryBounds(), limit, before_snapshot=None):
    if not selected:
        return {}
    o, archived, runs = db.observations.c, db.inventory_archive.c, db.runs.c
    observed_at = func.coalesce(func.nullif(o.order_limit_at, ""), runs.collected_at)
    postal = func.coalesce(o.snapshot_meta["order_limit_zip"].as_string(),
                           case((runs.context_zip.not_in(UNKNOWN_ZIPS), runs.context_zip)))
    source = o.snapshot_meta["order_limit_source"].as_string()
    clauses = [*saved_history(uid, kid), runs.site_host == host, runs.sort == sort]
    current_readings = (select(o.item_id, observed_at.label("time"), o.order_limit, postal.label("zip_code"),
        source.label("source"), runs.collected_at.label("snapshot_time"), runs.id.label("run_id"))
        .select_from(db.observations.join(db.runs, and_(runs.id == o.run_id, runs.owner_id == o.owner_id)))
        .where(*clauses, o.owner_id == uid, o.item_id.in_(selected), o.order_limit.is_not(None)))
    archived_readings = (select(archived.item_id, archived.observed_at, archived.order_limit, archived.zip_code,
        archived.source, runs.collected_at, runs.id)
        .select_from(db.inventory_archive.join(db.runs, and_(runs.id == archived.run_id, runs.owner_id == archived.owner_id)))
        .where(*clauses, archived.owner_id == uid, archived.item_id.in_(selected)))
    readings = current_readings.union_all(archived_readings).subquery()
    a = readings.c
    # One observation can appear on more than one saved snapshot.
    samples = select(a.item_id, a.time, a.order_limit, a.zip_code, a.source,
        func.max(a.snapshot_time).label("snapshot_time"), func.max(a.run_id).label("run_id")
        ).group_by(a.item_id, a.time, a.order_limit, a.zip_code, a.source)
    samples = samples.where(*bounds.filters(a.time)).subquery()
    s = samples.c
    readings_scope = samples
    if before_snapshot:
        snapshot_items = db.observations.alias("current_inventory")
        current = snapshot_items.c
        reading_time = func.coalesce(func.nullif(current.order_limit_at, ""), before_snapshot["collected_at"])
        readings_scope = samples.join(snapshot_items, and_(current.run_id == before_snapshot["id"],
            current.owner_id == uid, current.order_limit.is_not(None), current.item_id == s.item_id, s.time < reading_time))
    recent = select(s.item_id, s.time, s.order_limit, s.zip_code, s.source,
        func.row_number().over(partition_by=s.item_id, order_by=(s.time.desc(), s.snapshot_time.desc(),
            s.run_id.desc())).label("position")).select_from(readings_scope).subquery()
    rows = c.execute(select(recent.c.item_id, recent.c.time, recent.c.order_limit, recent.c.zip_code, recent.c.source)
        .where(recent.c.position <= limit).order_by(recent.c.item_id, recent.c.position)).mappings()
    points = {}
    for row in rows:
        if inventory_instant(row["time"]) is None:
            continue  # Legacy backups may contain an unparseable inventory timestamp.
        points.setdefault(row["item_id"], []).append({
            "time": row["time"], "order_limit": row["order_limit"], "source": row["source"],
            "zip_code": row["zip_code"],
        })
    return {item: values[::-1] for item, values in points.items()}


def dashboard(c, u, kid, period="7d", iid=None, selected=None, *, scope="", snapshot="", history_page=1):
    if history_page < 1:
        raise ValueError("快照分页无效。")
    uid, s, bounds = u["id"], settings(u["settings"]), period_bounds(period)
    key = owned(c, db.keywords, uid, db.keywords.c.id == kid)
    host, sort, region, row, group, range_clauses, unconfirmed = select_history(c, uid, kid, s, bounds, scope, snapshot)
    latest = run_data(row) if row else None
    groups = history_groups(c, uid, kid, bounds)
    snapshot_count = c.execute(select(func.count()).select_from(db.runs).where(*range_clauses)).scalar()
    runs = db.runs.c
    complete = runs.data["search_complete"].as_integer()
    partial_count = c.execute(select(func.count()).select_from(db.runs)
        .where(*range_clauses, func.coalesce(complete, 0) != 1)).scalar()
    trend_clauses = [*saved_history(uid, kid), runs.site_host == host, runs.sort == sort,
                     *bounds.filters(runs.collected_at)]
    trend_count = c.execute(select(func.count()).select_from(db.runs).where(*trend_clauses)).scalar()
    unknown = None
    if region == "unknown":
        count = c.execute(select(func.count()).select_from(db.runs).where(*group)).scalar()
        pages = max(1, math.ceil(count / SNAPSHOT_PAGE_SIZE))
        page = min(history_page, pages)
        dates = c.execute(select(db.runs.c.id, db.runs.c.collected_at, db.runs.c.status).where(*group)
            .order_by(*HISTORY_ORDER).offset((page - 1) * SNAPSHOT_PAGE_SIZE).limit(SNAPSHOT_PAGE_SIZE)).mappings()
        unknown = dict(page=page, pages=pages, snapshots=[dict(date) for date in dates])
    # Bound interactive graph payloads; retain all snapshots in SQL and CSV.
    history_limit = 2000
    relevant = c.execute(select(runs.id, runs.collected_at, runs.context_zip,
        complete.label("search_complete")).where(*trend_clauses)
        .order_by(*HISTORY_ORDER).limit(history_limit)).mappings().all()[::-1]
    latest_obs = [dict(o) for o in c.execute(select(db.observations).where(db.observations.c.owner_id == uid,
        db.observations.c.run_id == latest["id"]).order_by(db.observations.c.rank)).mappings()] if latest else []
    selected = (selected or ([iid] if iid else [o["item_id"] for o in latest_obs[:5]]))[:12]
    item_ids = list({o["item_id"] for o in latest_obs} | set(selected) | ({iid} if iid else set()))
    prod = {row["item_id"]: row["data"] for row in c.execute(select(db.products).where(
        db.products.c.owner_id == uid, db.products.c.site_host == host,
        db.products.c.item_id.in_(item_ids))).mappings()} if item_ids else {}
    rows = [{**prod.get(o["item_id"], {}), **o, "collected_at": latest["collected_at"]} for o in latest_obs]
    previous_inventory = inventory_history(c, uid, kid, [row["item_id"] for row in rows if row["order_limit"] is not None],
        host=host, sort=sort, limit=1, before_snapshot=latest)
    for row in rows:
        meta = row["snapshot_meta"] or {}
        for field in ("name", "brand"):
            if field in meta:
                row[field] = meta[field]
        row["order_limit_status"] = ("available" if row["order_limit"] is not None else
                                     meta.get("order_limit_status", "legacy"))
        if row["order_limit"] is not None:
            row["order_limit_observed_at"] = (row["order_limit_at"] if inventory_instant(row["order_limit_at"])
                                              else row["collected_at"])
            row["previous_inventory"] = next(iter(previous_inventory.get(row["item_id"], [])), None)
    ids = [row["id"] for row in relevant]
    o = db.observations.c
    trend_columns = [column for column in o if column.name != "snapshot_meta"]
    obs = c.execute(select(*trend_columns, o.snapshot_meta["search_zip"].as_string().label("zip_code"),
        o.snapshot_meta["detail_zip"].as_string().label("detail_zip"))
        .where(o.owner_id == uid, o.run_id.in_(ids), o.item_id.in_(selected))).mappings().all() if ids and selected else []
    series = []
    lookup = {(o["run_id"], o["item_id"]): o for o in obs}
    inventory = inventory_history(c, uid, kid, selected, host=host, sort=sort, bounds=bounds, limit=history_limit)
    empty_metrics = dict.fromkeys(("rank", "organic_rank", "price", "rating", "rating_count", "review_count", "order_limit"))
    for item in selected:
        points = []
        for sample in relevant:
            observation = lookup.get((sample["id"], item), {})
            collected = bool(sample["search_complete"])
            postal = observation.get("zip_code") or sample["context_zip"]
            points.append({**empty_metrics, **observation, "time": sample["collected_at"], "run_id": sample["id"],
                "search_complete": collected, "state": "observed" if observation else "outside_top3" if collected else "unknown",
                "zip_code": None if postal in UNKNOWN_ZIPS else postal})
        series.append(dict(item_id=item, name=prod.get(item, {}).get("name", item), points=points,
                           inventory_points=inventory.get(item, [])))
    detail = copy.deepcopy(prod.get(iid)) if iid else None
    if detail:
        detail["latest"] = next((r for r in rows if r["item_id"] == iid), None)
        detail["estimated_listing"] = ((datetime.strptime(detail["earliest_review"], "%Y-%m-%d")-
            timedelta(days=s["review_lag_days"])).strftime("%Y-%m-%d") if detail["earliest_review"] else None)
        count = (detail["latest"] or {}).get("review_count")
        detail["estimated_sales"] = round(count/s["review_rate"]) if count is not None else None
    key.pop("owner_id", None)
    key.pop("normalized", None)
    for o in rows:
        o.pop("owner_id", None)
    for se in series:
        for p in se["points"]:
            p.pop("owner_id", None)
    comparison = None
    if not iid and region and region != "unknown":
        comparable = c.execute(select(runs.id, runs.collected_at, runs.data["expected_pages"].as_integer().label("expected_pages"))
            .where(*range_clauses, complete == 1).order_by(*HISTORY_ORDER).limit(history_limit)).mappings().all()
        comparison = rank_comparison(c, uid, host, comparable[::-1])
    return dict(keyword=key, latest_run=latest, products=rows, series=series, detail=detail, period=period,
        comparison=comparison, today=daily_summary(c, uid) if not iid else None,
        trend_latest_at=relevant[-1]["collected_at"] if relevant else None,
        range_start=bounds.start, range_end_exclusive=bounds.end,
        snapshot_count=snapshot_count, partial_snapshot_count=partial_count,
        trend_snapshot_count=trend_count, history_limited=trend_count > history_limit,
        history_limit=history_limit, settings=s, history_groups=groups,
        saved_snapshot_count=sum(g["total"] for g in groups), unknown_history=unknown, unconfirmed_latest=unconfirmed,
        context=dict(site_host=host, zip_code=region, zip_mode=s["zip_mode"], sort=sort, pages=3, timezone="Asia/Shanghai"))


def export_csv(c, u, kid, period, *, scope="", snapshot=""):
    uid = u["id"]
    key = owned(c, db.keywords, uid, db.keywords.c.id == kid)
    _, _, _, _, _, clauses, _ = select_history(c, uid, kid, settings(u["settings"]), period_bounds(period), scope, snapshot)
    fields = ["keyword", "collected_at", "status", "search_complete", "context_zip", "site_host", "sort", "item_id",
        "name", "brand", "title_status", "rank", "organic_rank", "page", "position", "sponsored", "price", "rating", "rating_count",
        "review_count", "order_limit", "order_limit_at", "order_limit_source", "order_limit_zip", "order_limit_status",
        "metric_source", "price_source", "detail_zip", "detail_at", "detail_source", "detail_status", "detail_error",
        "search_price", "search_rating", "search_rating_count", "search_review_count", "search_zip",
        "price_observed_at", "price_zip", "price_page_source"]
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(fields)
    runs, observations = db.runs, db.observations
    source = runs.join(observations, and_(observations.c.run_id == runs.c.id, observations.c.owner_id == uid))
    rows = c.execute(select(runs.c.collected_at, runs.c.status, runs.c.context_zip, runs.c.site_host,
        runs.c.sort, runs.c.data["search_complete"].as_integer().label("search_complete"), observations.c.snapshot_meta,
        *[observations.c[name] for name in fields if name in observations.c])
        .select_from(source).where(*clauses).order_by(runs.c.collected_at, runs.c.id, observations.c.rank)).mappings()

    def safe(value):
        text = str(value if value is not None else "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    for row in rows:
        meta = row["snapshot_meta"] or {}
        values = {**row, **{field: meta.get(field) for field in (
            "name", "brand", "order_limit_source", "order_limit_zip", "order_limit_status", "detail_zip", "detail_at", "detail_source", "detail_status", "detail_error",
            "search_price", "search_rating", "search_rating_count", "search_review_count", "search_zip")},
            "keyword": key["keyword"], "title_status": "captured" if meta.get("name") else "not_captured"}
        price_meta = (meta.get("metric_details") or {}).get("price") or {}
        if not price_meta and "search_price" in meta and values["price_source"] == "search":
            price_meta = {"source": "search", "observed_at": row["collected_at"], "zip_code": meta["search_zip"]}
        if values["price"] is not None:
            values.update(price_observed_at=price_meta.get("observed_at"), price_zip=price_meta.get("zip_code"),
                          price_page_source=price_meta.get("source"))
        if not values["order_limit_status"]:
            values["order_limit_status"] = "available" if row["order_limit"] is not None else "legacy"
        writer.writerow([safe(values.get(name)) for name in fields])
    return output.getvalue()
