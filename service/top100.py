"""Account-scoped TOP100 snapshots and browser collection tasks."""
import os
import re
import time
import uuid
from datetime import datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update

from . import database as db
from .auth import now
from .browser import LEASE_SECONDS, client_id, valid_source
from .research import beijing_midnight, item_id, utc_stamp

HOST = "www.walmart.com"
BASE = f"https://{HOST}"
DEFAULT_URL = f"{BASE}/shop/deals/top100?sort=best_seller"
PRESETS = [
    {"name": name, "url": f"{BASE}/shop/{path}?sort=best_seller"}
    for name, path in (
        ("top100", "deals/top100"),
        ("top-100-tech", "deals/top-100-tech-deals"),
        ("top-100-home", "deals/top-100-home-deals"),
        ("top-100-fashion", "deals/clothing-and-accessories/top-100-fashion-deals"),
        ("top-100-toys", "deals/top-100-toys-deals"),
        ("top-100-laptop", "deals/top-100-laptop-deals"),
        ("top-100-beauty", "deals/top-100-beauty"),
        ("top-100-patio", "deals/top-100-patio-deals"),
        ("top-100-outdoors", "deals/top-100-outdoors-deals"),
        ("top-100-diy", "deals/top-100-diy-deals"),
        ("top-100-seasonal", "deals/top-100-seasonal-deals"),
        ("top-100-auto", "deals/top-100-auto-deals"),
        ("top-100-school-office-art", "deals/school-office-art/top-100"),
        ("top-100-food", "deals/food/top100"),
        ("top-100-health-and-wellness", "deals/top-100-health-and-wellness"),
        ("top-100-baby", "top-100-baby"),
        ("top-100-household-essentials", "deals/household-essentials/top100"),
        ("top-100-pets", "deals/pets/pets-top-100"),
        ("top-100-everyday-essentials", "deals/top-100-everyday-essentials"),
        ("top-100-bikes-and-ride-ons", "deals/top-100-bikes-and-ride-ons"),
    )
]
PRESET_NAMES = {urlsplit(preset["url"]).path: preset["name"] for preset in PRESETS}
IMAGE_HOSTS = {"i5.walmartimages.com", "i5.walmart.com"}
LIST_PATH = re.compile(r"/(?:shop/deals(?:/[A-Za-z0-9_-]+)*|shop/top-100-baby|browse(?:/[A-Za-z0-9_/-]+)?|search)/?")
PRODUCT_PATH = re.compile(r"/ip/(?:[^/]+/)?([0-9]{1,20})/?")
ACTIVE = ("queued", "running")
MAX_PAGES = 30
MAX_ITEMS = 1000
DAILY_LIMIT = 60
RUNS, ITEMS = db.top100_runs, db.top100_items
SUMMARY = ("id", "status", "created_at", "url", "detail_enabled", "workers", "phase", "page_count",
           "expected_pages", "item_count", "detail_ok", "detail_failed", "progress", "paused")


def listing_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise ValueError("请输入 Walmart 列表页地址。")
    url = urlsplit(value.strip())
    if url.scheme != "https" or url.netloc != HOST or not LIST_PATH.fullmatch(url.path):
        raise ValueError("请输入 Walmart 消费者站的活动、分类或搜索列表页。")
    query = urlencode([(key, val) for key, val in parse_qsl(url.query) if key != "page"])
    return url._replace(path=url.path.rstrip("/"), query=query, fragment="").geturl()


def listing_name(address):
    url = urlsplit(address)
    if url.path in PRESET_NAMES:
        return PRESET_NAMES[url.path]
    parts = url.path.strip("/").split("/")
    name = parts[-1].removesuffix("-deals")
    if name in {"top100", "top-100"} and len(parts) > 2:
        name = f"{parts[-2]}-{name}"
    if url.path == "/search":
        name = f"search-{dict(parse_qsl(url.query)).get('q', '')}"
    return re.sub(r"[^a-z0-9-]+", "-", name.lower())[:72].strip("-") or "top100"


def personal_presets(c, uid):
    p = db.top100_presets.c
    return [dict(row) for row in c.execute(select(p.id, p.name, p.url).where(p.owner_id == uid)
        .order_by(p.created_at, p.id)).mappings()]


def preset_name(c, uid, address):
    p = db.top100_presets.c
    return c.execute(select(p.name).where(p.owner_id == uid, p.url == address)).scalar() or listing_name(address)


def save_preset(c, uid, payload, preset_id=None):
    table = db.top100_presets
    owned = (table.c.owner_id == uid, table.c.id == preset_id)
    if preset_id and c.execute(select(table.c.id).where(*owned).with_for_update()).scalar() is None:
        raise HTTPException(404, "找不到这条个人预设。")
    if preset_id and payload.get("action") == "delete":
        c.execute(delete(table).where(*owned))
        return personal_presets(c, uid)
    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or re.search(r"[\x00-\x1f\x7f]", name):
        raise ValueError("请填写 1–80 个字符的榜单名称。")
    url = listing_url(payload.get("url"))
    if len(url) > 2000:
        raise ValueError("榜单地址过长，请使用较短的 Walmart 列表页地址。")
    if any(preset["url"] == url for preset in PRESETS):
        raise ValueError("此地址已在系统预设中，可以直接选择。")
    duplicate = c.execute(select(table.c.id).where(table.c.owner_id == uid, table.c.url == url)).scalar()
    if duplicate and duplicate != preset_id:
        raise ValueError("这个地址已在你的个人预设中。")
    values = {"name": name.strip(), "url": url}
    if preset_id:
        c.execute(update(table).where(*owned).values(**values))
    else:
        c.execute(table.insert().values(id=str(uuid.uuid4()), owner_id=uid, created_at=now(), **values))
    return personal_presets(c, uid)


def page_url(base, page):
    return base if page == 1 else base + ("&" if "?" in base else "?") + f"page={page}"


def unpack(row):
    return {**row["data"], "id": row["id"], "status": row["status"], "created_at": row["created_at"]}


def get_run(c, uid, rid, *, lock=False):
    query = select(RUNS).where(RUNS.c.owner_id == uid, RUNS.c.id == rid)
    row = c.execute(query.with_for_update() if lock else query).mappings().first()
    if not row:
        raise HTTPException(404, "找不到该榜单快照。")
    return unpack(row)


def save(c, uid, run):
    data = {key: value for key, value in run.items() if key not in {"id", "status", "created_at"}}
    c.execute(update(RUNS).where(RUNS.c.owner_id == uid, RUNS.c.id == run["id"])
              .values(status=run["status"], data=data))


def summary(run):
    inventory = run.get("inventory")
    snapshot = inventory.get("snapshot", run) if inventory else run
    contexts = run.get("page_contexts", [])
    sort = {item["sort"] for item in contexts if item["sort"]}
    zips = {item["zip"] for item in contexts if item["zip"]}
    observed_all_pages = len(contexts) == run["page_count"]
    complete = run["page_count"] >= run["expected_pages"] and not run.get("truncated") and not run.get("listing_issue")
    state = ("complete" if complete else "pending" if snapshot["status"] in ACTIVE else
             "anomaly" if run.get("listing_issue") or not run["item_count"] else "partial")
    quality = dict(state=state, reason=run.get("listing_issue") or (snapshot["progress"] if state in {"partial", "anomaly"} else ""),
                   requested_sort=dict(parse_qsl(urlsplit(run["url"]).query)).get("sort"),
                   observed_sort=next(iter(sort)) if observed_all_pages and len(sort) == 1 and all(item["sort"] for item in contexts) else None,
                   observed_zip=next(iter(zips)) if observed_all_pages and len(zips) == 1 and all(item["zip"] for item in contexts) else None)
    export_name = listing_name(run["url"])
    return {**{key: run[key] for key in SUMMARY}, "name": run.get("name") or export_name,
            "export_name": export_name, "quality": quality,
            "inventory": {key: inventory[key] for key in ("total", "processed", "saved", "failed", "message",
                                                         "mode", "stale_hours") if key in inventory}
            if inventory else None}


def recent(c, uid):
    rows = c.execute(select(RUNS).where(RUNS.c.owner_id == uid)
        .order_by(RUNS.c.created_at.desc(), RUNS.c.id.desc()).limit(100)).mappings()
    return [summary(unpack(row)) for row in rows]


def view(c, uid, rid, *, summary_only=False):
    run = get_run(c, uid, rid)
    info = summary(run)
    if summary_only:
        return info
    rows = c.execute(select(ITEMS).where(ITEMS.c.run_id == rid).order_by(ITEMS.c.rank)).mappings()
    rows = [{**row["data"], "rank": row["rank"], "detail": row["detail"]} for row in rows]
    comparison = previous_ranking(c, uid, run, info["quality"])
    return {**info, "rows": rows, "comparison": comparison}


def previous_ranking(c, uid, run, quality):
    if quality["state"] != "complete" or not (quality["observed_zip"] and quality["observed_sort"]):
        return None
    candidates = c.execute(select(RUNS).where(RUNS.c.owner_id == uid,
        RUNS.c.created_at < run["created_at"], RUNS.c.data["url"].as_string() == run["url"])
        .order_by(RUNS.c.created_at.desc()).limit(100)).mappings()
    for candidate in candidates:
        previous = summary(unpack(candidate))["quality"]
        if previous["state"] == "complete" and all(previous[key] == quality[key] for key in ("observed_zip", "observed_sort")):
            ranks = c.execute(select(ITEMS.c.item_id, ITEMS.c.rank).where(ITEMS.c.run_id == candidate["id"])).all()
            return {"previous_at": candidate["created_at"], "ranks": dict(ranks)}
    return None


def active_id(c, uid, statuses=ACTIVE):
    return c.execute(select(RUNS.c.id).where(RUNS.c.owner_id == uid, RUNS.c.status.in_(statuses))
                     .order_by(RUNS.c.created_at).limit(1)).scalar()


def collection_options(payload):
    workers = payload.get("workers", 2)
    details = payload.get("detail_enabled", False)
    if type(workers) is not int or not 1 <= workers <= 3 or type(details) is not bool:
        raise ValueError("请选择 1–3 个详情标签页。")
    return {"workers": workers, "detail_enabled": details}


def start(c, uid, payload, *, name=None):
    address = listing_url(payload.get("url"))
    options = collection_options(payload)
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).scalar_one()
    rid = payload.get("request_id")
    if rid is not None:
        if not isinstance(rid, str) or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", rid):
            raise ValueError("批量采集任务标识无效。")
        existing = c.execute(select(RUNS).where(RUNS.c.id == rid)).mappings().first()
        if existing:
            if existing["owner_id"] != uid:
                raise ValueError("批量采集任务标识无效。")
            run = unpack(existing)
            if address != run["url"] or any(run[key] != value for key, value in options.items()):
                raise ValueError("此批量任务的采集设置已变更。")
            return view(c, uid, rid, summary_only=True)
    if active_id(c, uid):
        raise ValueError("已有榜单任务在运行，请先等待完成或停止。")
    created = now()
    count = c.execute(select(func.count()).select_from(RUNS).where(
        RUNS.c.owner_id == uid, RUNS.c.created_at >= utc_stamp(beijing_midnight(created)))).scalar()
    if count >= DAILY_LIMIT:
        raise ValueError(f"今天已创建 {DAILY_LIMIT} 次榜单任务。")
    run = dict(url=address, name=name or preset_name(c, uid, address), **options, phase="listing", page_count=0, page_contexts=[],
               expected_pages=1, item_count=0, detail_ok=0, detail_failed=0, paused=None, seq=0,
               work=[], fingerprints=[], truncated=False, progress="已排队，等待采集助手。")
    rid = rid or str(uuid.uuid4())
    c.execute(RUNS.insert().values(id=rid, owner_id=uid, created_at=created, status="queued", data=run))
    return view(c, uid, rid)


def finish(run, message=None, status=None):
    if run["phase"] == "inventory":
        inventory = run["inventory"]
        missing = inventory["processed"] - inventory["saved"] - inventory["failed"]
        verb = "补齐" if inventory.get("mode", "missing") == "missing" else "更新"
        inventory["message"] = message or (
            f"库存补采完成，已读取 {inventory['processed']} 件 · {verb} {inventory['saved']} 件"
            f" · 未提供 {missing} 件 · 读取失败 {inventory['failed']} 件。")
        if inventory["processed"] != inventory["saved"] or inventory["pending"]:
            inventory["message"] += "未更新的商品保留原有库存参考。"
        run.update(inventory.pop("snapshot"), work=[], paused=None)
        inventory.pop("pending", None)
        inventory.pop("previous", None)
        for key in ("client", "lease", "deadline"):
            run.pop(key, None)
        return
    message = message or run.get("listing_issue")
    if status is None:
        if not run["item_count"]:
            status = "failed"
        elif message or run["truncated"] or run["detail_failed"]:
            status = "partial"
        else:
            status = "completed"
    if not message:
        if not run["item_count"]:
            message = "列表未返回可采集商品。"
        elif run["detail_failed"]:
            message = f"已保存 {run['item_count']} 个商品，{run['detail_failed']} 个详情可继续补抓。"
        elif run["truncated"]:
            message = f"已保存 {run['item_count']} 个商品，达到列表采集上限。"
        else:
            message = f"采集完成，已保存 {run['item_count']} 个商品。"
    run.update(status=status, progress=message, work=[], paused=None)
    for key in ("client", "lease", "deadline"):
        run.pop(key, None)


def _previous_inventory(c, uid, ids):
    """Prefetch the last successful TOP100 reading, even on a different snapshot.

    One query per batch instead of scanning historical runs for every new reading.
    The inventory refresh is serialized at the account level. The previous reading
    remains valid until its replacement is actually committed.
    """
    d = ITEMS.c.data
    stamp = d["orderLimitAt"].as_string()
    amount = d["orderLimit"].as_integer()
    ordinal = func.row_number().over(partition_by=ITEMS.c.item_id, order_by=(
        stamp.desc().nulls_last(), RUNS.c.created_at.desc(), RUNS.c.id.desc()))
    ranked = (select(ITEMS.c.item_id, amount.label("qty"), stamp.label("at"),
                     d["orderLimitZip"].as_string().label("zip"), ordinal.label("n"))
              .select_from(ITEMS.join(RUNS, RUNS.c.id == ITEMS.c.run_id))
              .where(RUNS.c.owner_id == uid, ITEMS.c.item_id.in_(ids), amount >= 0).subquery())
    return {r.item_id: [r.qty, r.at, r.zip] for r in c.execute(select(ranked).where(ranked.c.n == 1))}


def _expired(data, cutoff):
    if data.get("inventoryStatus") in ("failed", "not_exposed"):
        return True
    stamp = data.get("orderLimitAt")
    if not isinstance(stamp, str):
        return True
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")) <= cutoff
    except (ValueError, TypeError):
        return True


def queue_inventory(c, uid, run, scope, options):
    if scope not in ("first", "all"):
        raise ValueError("请选择前 100 件或页面全量。")
    mode = options.get("mode", "missing")
    if mode not in ("missing", "selected", "stale"):
        raise ValueError("请选择补缺失、刷新选中或刷新过期。")
    hours = options.get("stale_hours", 24)
    if type(hours) is not int or not 1 <= hours <= 8760:
        raise ValueError("过期时长须为 1 到 8760 的整数小时。")
    where = [ITEMS.c.run_id == run["id"]]
    if scope == "first":
        where.append(ITEMS.c.rank <= 100)
    selected = options.get("item_ids")
    if mode == "selected" and selected is None:
        raise ValueError("请先勾选要刷新库存的商品。")
    if selected is not None:
        if (not isinstance(selected, list) or not 1 <= len(selected) <= MAX_ITEMS
                or not all(isinstance(v, str) and re.fullmatch("[0-9]{1,20}", v) for v in selected)):
            raise ValueError("请选择当前范围内的商品。")
        where.append(ITEMS.c.item_id.in_(selected))
    rows = c.execute(select(ITEMS.c.item_id, ITEMS.c.data).where(*where).order_by(ITEMS.c.rank)).all()
    if selected is not None and len(set(selected)) != len(rows):
        raise ValueError("部分商品不属于当前快照或范围，请重新选择。")
    cutoff = datetime.fromisoformat(now().replace("Z", "+00:00")) - timedelta(hours=hours)
    items = []
    for iid, data in rows:
        missing = data.get("orderLimit") is None
        if mode == "missing" and not missing:
            continue
        if mode == "stale" and (missing or not _expired(data, cutoff)):
            continue
        items.append(iid)
    if not items:
        if mode == "stale":
            raise ValueError("当前范围没有已过期的库存参考。")
        raise ValueError("当前范围没有待补采的库存参考。")
    snapshot = {key: run[key] for key in ("status", "progress", "phase")}
    message = f"等待补采 {len(items)} 件商品的库存参考。"
    run.update(phase="inventory", status="queued", progress=message, inventory=dict(
        mode=mode, stale_hours=hours, previous=_previous_inventory(c, uid, items),
        snapshot=snapshot, pending=items, total=len(items), processed=0, saved=0, failed=0, message=message))


def control(c, uid, rid, action, *, scope="all", inventory=None):
    if action in ("retry", "inventory"):
        c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).scalar_one()
    run = get_run(c, uid, rid, lock=True)
    if action in ("retry", "delete", "inventory"):
        batch = c.execute(select(db.top100_batches.c.data).where(db.top100_batches.c.owner_id == uid)).scalar()
        if batch and any(entry["id"] == rid and entry["outcome"] == "pending" for entry in batch["entries"]):
            raise ValueError("此快照仍关联待续跑的队列。请在批量查询中继续或清空队列。")
    if action == "stop" and run["status"] in ACTIVE:
        message = "已停止库存补采，已读取的库存参考已保存。" if run["phase"] == "inventory" else "已停止，已采集结果可继续查看和导出。"
        finish(run, message, "cancelled")
    elif action == "inventory" and run["status"] not in ACTIVE and run["item_count"]:
        if active_id(c, uid):
            raise ValueError("请先等待本账号的其他榜单任务完成。")
        queue_inventory(c, uid, run, scope, inventory or {})
    elif action == "retry" and run["status"] not in ACTIVE and run["detail_ok"] < run["item_count"]:
        if active_id(c, uid):
            raise ValueError("请先停止其他榜单任务。")
        c.execute(update(ITEMS).where(ITEMS.c.run_id == rid, ITEMS.c.detail == "failed").values(detail="pending"))
        run.update(phase="detail", status="queued", detail_failed=0, detail_enabled=True,
                   progress="等待重新补抓商品详情。")
    elif action == "delete" and run["status"] not in ACTIVE:
        c.execute(delete(RUNS).where(RUNS.c.id == rid, RUNS.c.owner_id == uid))
        return {"id": rid, "deleted": True}
    else:
        raise ValueError("该任务当前无法执行这个操作。")
    save(c, uid, run)
    return view(c, uid, rid)


def make_work(run, slot, url, *, page=None, iid=None, attempt=0):
    run["seq"] += 1
    return dict(slot=slot, url=url, seq=run["seq"], mode="top100-list" if page else "top100-detail",
                page=page, item_id=iid, attempt=attempt)


def advance(c, run):
    work = run["work"]
    if run["phase"] == "listing":
        if not work:
            page = run["page_count"] + 1
            work.append(make_work(run, 1, page_url(run["url"], page), page=page))
        run["progress"] = f"正在读取榜单第 {run['page_count']+1}/{run['expected_pages']} 页。"
        return
    slots = [slot for slot in range(1, run["workers"] + 1) if not any(w["slot"] == slot for w in work)]
    if slots:
        active_items = {w["item_id"] for w in work}
        if run["phase"] == "inventory":
            pending = (iid for iid in run["inventory"]["pending"] if iid not in active_items)
        else:
            pending = c.execute(select(ITEMS.c.item_id).where(ITEMS.c.run_id == run["id"], ITEMS.c.detail == "pending",
                ITEMS.c.item_id.not_in(active_items)).order_by(ITEMS.c.rank).limit(len(slots))).scalars()
        for slot, iid in zip(slots, pending):
            work.append(make_work(run, slot, f"{BASE}/ip/{iid}", iid=iid))
    if not work:
        finish(run)
    elif run["phase"] == "inventory":
        inventory = run["inventory"]
        run["progress"] = f"正在补采库存参考 {inventory['processed']}/{inventory['total']} 件，已更新 {inventory['saved']} 件。"
    else:
        run["progress"] = f"正在补抓详情 {run['detail_ok']+run['detail_failed']}/{run['item_count']}。"


def reply(run):
    reads = [{**work, "run_id": run["id"], "delay_seconds": 2} for work in run["work"]]
    action = "finished" if run["status"] not in ACTIVE else "paused" if run["paused"] else "batch"
    active = next((read for read in reads if run["paused"] and read["seq"] == run["paused"]["seq"]), None)
    if not active and reads:
        active = reads[0]
    return dict(tool="top100", run_id=run["id"], action=action, reads=reads, focus=active,
                progress=run["progress"], status=run["status"])


def next_job(c, uid, payload):
    rid = active_id(c, uid)
    if not rid:
        return {"action": "idle"}
    client = client_id(payload)
    run = get_run(c, uid, rid, lock=True)
    if run["status"] not in ACTIVE:
        return {"action": "idle"}
    stamp = time.time()
    if run.get("client") not in (None, client) and run.get("lease", 0) > stamp:
        return {"action": "busy", "progress": "另一看板正在采集该账号的 TOP100 榜单。"}
    if run["status"] == "queued":
        run.update(status="running", deadline=stamp + int(os.getenv("MAX_JOB_SECONDS", "1200")))
    elif not run["paused"] and 0 < run.get("lease", 0) < stamp:
        # A disconnected browser cannot make progress. Exclude time after its collector lease expired.
        run["deadline"] += stamp - run["lease"]
    run.update(client=client, lease=stamp + LEASE_SECONDS)
    if not run["paused"]:
        if run["deadline"] < stamp:
            pages = f"已采榜单 {run['page_count']}/{run['expected_pages']} 页"
            if run["phase"] == "inventory":
                finish(run, "库存补采达到时长上限，已读取的库存参考已保存。")
            elif run["phase"] == "detail":
                finish(run, f"详情补抓达到时长上限。{pages}，已补 {run['detail_ok']}/{run['item_count']} 件商品详情。")
            else:
                finish(run, f"榜单采集达到时长上限。{pages}，已保留取得的结果。")
        else:
            advance(c, run)
    save(c, uid, run)
    return reply(run)


def image_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    return value if parsed.scheme == "https" and parsed.netloc in IMAGE_HOSTS else ""


def clean_item(raw):
    if not isinstance(raw, dict):
        raise ValueError("榜单商品数据无效。")
    iid = item_id(raw.get("itemId"))
    row = dict(itemId=iid, url=f"{BASE}/ip/{iid}", image=image_url(raw.get("image")))
    for field, max_len in {"title": 1000, "brand": 200, "priceText": 60, "wasPrice": 60, "salesText": 300,
                           "salesCount": 40, "cartText": 300, "cartCount": 40, "claimText": 300}.items():
        value = raw.get(field)
        row[field] = " ".join(value.split())[:max_len] if isinstance(value, str) else ""
    for field, limit in {"price": 1_000_000_000, "rating": 5, "reviews": 2_000_000_000}.items():
        value = raw.get(field)
        row[field] = value if type(value) in (int, float) and 0 <= value <= limit and (
            field != "reviews" or int(value) == value) else None
    if row["price"] is not None:
        row["priceText"] = f"${row['price']:,.2f}"
    order_limit = raw.get("orderLimit")
    row["orderLimit"] = order_limit if type(order_limit) is int and 0 <= order_limit <= 2_147_483_647 else None
    row["sponsored"] = raw.get("sponsored") is True
    return row


def save_list(c, run, work, payload):
    page = work["page"]
    max_page = payload.get("maxPage")
    items = payload.get("items")
    if payload.get("page") != page or type(max_page) is not int or not page <= max_page <= 10000:
        raise ValueError("榜单页码与采集请求不一致。")
    if not isinstance(items, list) or len(items) > 300:
        raise ValueError("榜单商品列表格式无效。")
    sort = payload.get("actualSort")
    sort = sort if isinstance(sort, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,29}", sort) else None
    requested = dict(parse_qsl(urlsplit(run["url"]).query)).get("sort")
    if sort and requested and sort != requested:
        raise ValueError(f"榜单实际排序 {sort} 与请求排序 {requested} 不一致。")
    postal = payload.get("actualZip")
    postal = postal if isinstance(postal, str) and re.fullmatch(r"[0-9]{5}", postal) else None
    contexts = run.setdefault("page_contexts", [])
    if postal and any(item["zip"] and item["zip"] != postal for item in contexts):
        raise ValueError("翻页后的 Walmart 配送邮编有变更，已保留此前采集结果。")
    if sort and any(item["sort"] and item["sort"] != sort for item in contexts):
        raise ValueError("翻页后的 Walmart 排序有变更，已保留此前采集结果。")
    rows = [row for row in map(clean_item, items) if row["title"]]
    if not rows:
        run["listing_issue"] = "此页未找到榜单商品。"
        finish(run)
        return
    fingerprint = sha256(",".join(row["itemId"] for row in rows).encode()).hexdigest()
    if fingerprint in run["fingerprints"]:
        raise ValueError("站点翻页后返回了重复榜单，已保留已采集结果。")
    run["fingerprints"].append(fingerprint)
    contexts.append({"sort": sort, "zip": postal})
    known = set(c.execute(select(ITEMS.c.item_id).where(ITEMS.c.run_id == run["id"])).scalars())
    batch = []
    observed_at = now()
    for row in rows:
        iid = row["itemId"]
        if iid in known or not row["title"]:
            continue
        if run["item_count"] >= MAX_ITEMS:
            run["truncated"] = True
            break
        known.add(iid)
        run["item_count"] += 1
        batch.append(dict(run_id=run["id"], item_id=iid, rank=run["item_count"], detail="pending",
                          data={**row, "page": page, "listingZip": postal, "listingAt": observed_at,
                                "priceSource": "listing" if row["price"] is not None or row["priceText"] else None,
                                "orderLimit": None}))
    if batch:
        c.execute(ITEMS.insert(), batch)
    run.update(page_count=page, expected_pages=max(run["expected_pages"], min(max_page, MAX_PAGES)),
               truncated=run["truncated"] or max_page > MAX_PAGES)
    if page >= run["expected_pages"] or run["item_count"] >= MAX_ITEMS:
        if run["item_count"] >= MAX_ITEMS and page < max_page:
            run["truncated"] = True
        if run["detail_enabled"] and run["item_count"]:
            run["phase"] = "detail"
        else:
            finish(run)


def save_detail(c, run, iid, raw):
    detail = clean_item(raw)
    if detail["itemId"] != iid:
        raise ValueError("详情页返回的 Item ID 不一致。")
    where = (ITEMS.c.run_id == run["id"], ITEMS.c.item_id == iid)
    row = dict(c.execute(select(ITEMS.c.data).where(*where)).scalar_one())
    postal = raw.get("actualZip")
    postal = postal if isinstance(postal, str) and re.fullmatch(r"[0-9]{5}", postal) else None
    expected = {context["zip"] for context in run.get("page_contexts", []) if context.get("zip")}
    if expected and postal not in expected:
        raise ValueError("商品页配送邮编与榜单不同。" if postal else "商品页配送邮编未确认。")
    row.pop("detailError", None)
    observed_at = now()
    row.update(detailZip=postal, detailAt=observed_at)
    if row.get("price") is None and not row.get("priceText") and (detail["price"] is not None or detail["priceText"]):
        row["priceSource"] = "product"
    for key in ("brand", "salesText", "salesCount", "cartText", "cartCount"):
        if detail[key]:
            row[key] = detail[key]
    for key in ("claimText", "rating", "reviews", "price", "priceText", "wasPrice", "image"):
        if row.get(key) in (None, "") and detail[key] not in (None, ""):
            row[key] = detail[key]
    c.execute(update(ITEMS).where(*where).values(data=row, detail="ok"))
    run["detail_ok"] += 1


def save_inventory(c, run, iid, raw=None, *, error=None):
    where = (ITEMS.c.run_id == run["id"], ITEMS.c.item_id == iid)
    row = dict(c.execute(select(ITEMS.c.data).where(*where)).scalar_one())
    inventory = run["inventory"]
    attempted_at = now()
    if error:
        row.update(inventoryStatus="failed", inventoryError=error[:300])
        inventory["failed"] += 1
    else:
        detail = clean_item(raw)
        if detail["itemId"] != iid:
            raise ValueError("详情页返回的 Item ID 不一致。")
        value = detail["orderLimit"]
        row.pop("inventoryError", None)
        if value is None:
            row["inventoryStatus"] = "not_exposed"
        else:
            postal = raw.get("actualZip")
            postal = postal if isinstance(postal, str) and re.fullmatch(r"[0-9]{5}", postal) else None
            previous = inventory.get("previous", {}).get(iid)
            if not previous:  # Also handle a task queued before the upgrade.
                previous = [row.get(key) for key in ("orderLimit", "orderLimitAt", "orderLimitZip")]
            qty, at, prior_zip = previous
            row.update(orderLimit=value, orderLimitSource="product", orderLimitAt=attempted_at, orderLimitZip=postal,
                       inventoryStatus="available", previousOrderLimit=qty, previousOrderLimitAt=at,
                       previousOrderLimitZip=prior_zip, orderLimitDelta=value-qty if qty is not None else None)
            inventory["saved"] += 1
    row["inventoryAttemptAt"] = attempted_at
    inventory.get("previous", {}).pop(iid, None)
    c.execute(update(ITEMS).where(*where).values(data=row))
    inventory["pending"].remove(iid)
    inventory["processed"] += 1


def matches_target(url, work):
    if not isinstance(url, str) or len(url) > 4000:
        return False
    parsed = urlsplit(url)
    if work["page"]:
        actual = dict(parse_qsl(parsed.query)).get("page", "1")
        return actual == str(work["page"]) and valid_source(url, work["url"])
    matched = PRODUCT_PATH.fullmatch(parsed.path)
    return parsed.scheme == "https" and parsed.netloc == HOST and matched and matched[1] == work["item_id"]


def failed_read(c, run, work, reason):
    if not work["attempt"]:
        run["work"].append(make_work(run, work["slot"], work["url"], page=work["page"],
                                     iid=work["item_id"], attempt=1))
    elif work["page"]:
        run["listing_issue"] = reason
        finish(run, reason)
    elif run["phase"] == "inventory":
        save_inventory(c, run, work["item_id"], error=reason)
    else:
        where = (ITEMS.c.run_id == run["id"], ITEMS.c.item_id == work["item_id"])
        row = c.execute(select(ITEMS.c.data).where(*where)).scalar_one()
        c.execute(update(ITEMS).where(*where).values(data={**row, "detailError": reason[:300]}, detail="failed"))
        run["detail_failed"] += 1


def leased(c, uid, payload):
    run = get_run(c, uid, payload.get("run_id"), lock=True)
    if run["status"] in ACTIVE and (run.get("client") != client_id(payload) or run.get("lease", 0) < time.time()):
        raise ValueError("榜单任务已由另一看板接管。")
    return run


def submit(c, uid, payload):
    run = leased(c, uid, payload)
    if run["status"] not in ACTIVE or run["paused"]:
        return reply(run)
    results = payload.get("results")
    if not isinstance(results, list) or len(results) > 3 or any(not isinstance(x, dict) for x in results):
        raise ValueError("榜单采集响应无效。")
    work_by_seq = {w["seq"]: w for w in run["work"]}
    for result in results:
        seq = result.get("seq")
        if type(seq) is not int or seq not in work_by_seq:
            continue  # A previously committed result may be submitted again.
        work = work_by_seq.pop(seq)
        status = result.get("status")
        reason = str(result.get("message") or "读取页面超时。")[:300]
        if status == "blocked":
            if not run["paused"]:
                run["paused"] = dict(seq=seq, at=time.time())
                run["progress"] = "Walmart 要求验证。请显示采集标签页，手动处理后点继续。"
            continue
        run["work"].remove(work)
        try:
            if status != "ready":
                raise ValueError(reason)
            if not matches_target(result.get("url"), work) or not isinstance(result.get("data"), dict):
                raise ValueError("返回的 Walmart 地址与任务不一致。")
            if work["page"]:
                save_list(c, run, work, result["data"])
            elif run["phase"] == "inventory":
                save_inventory(c, run, work["item_id"], result["data"])
            else:
                save_detail(c, run, work["item_id"], result["data"])
        except ValueError as error:
            failed_read(c, run, work, str(error))
    if run["status"] == "running" and not run["paused"]:
        advance(c, run)
    save(c, uid, run)
    return reply(run)


def resume(c, uid, payload):
    run = leased(c, uid, payload)
    if run["paused"]:
        run["deadline"] += max(0, time.time() - run["paused"]["at"])
        run["paused"] = None
        advance(c, run)
        save(c, uid, run)
    return reply(run)
