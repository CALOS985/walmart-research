"""Durable manual keyword batches. All mutations run under the existing user lock.

The batch owns only the manual jobs it creates. Its live map never exceeds the
normal queue capacity. Pending entries include the keyword registration time,
so a deleted keyword cannot silently apply to a replacement with the same id.
"""
import uuid

from sqlalchemy import select, update

from . import database as db, research as r


def _load(c, uid, *, running_only=False):
    table = db.keyword_batches.c
    statement = select(table.data).where(table.owner_id == uid)
    if running_only:
        statement = statement.where(table.data["status"].as_string() == "running")
    return c.scalar(statement)


def _store(c, uid, batch):
    c.execute(update(db.keyword_batches).where(db.keyword_batches.c.owner_id == uid).values(data=batch))


def _sync(c, uid, batch):
    """Reconcile at most five statuses. Never transfer job logs or captured pages."""
    live = batch["live"]
    counts = dict(queued=0, running=0, waiting=0)
    if live:
        jobs = db.runs.c
        rows = c.execute(select(jobs.id, jobs.status, jobs.data["browser"]["paused"].as_boolean())
                         .where(jobs.owner_id == uid, jobs.id.in_(live)))
        states = {rid: ("waiting" if status == "running" and paused else status)
                  for rid, status, paused in rows}
        for rid in list(live):
            state = states.get(rid)
            if state in counts:
                counts[state] += 1
                continue
            entry = live.pop(rid)
            if state in ("completed", "completed_with_warnings"):
                batch["completed"] += 1
            elif state in ("cancelled", None):
                batch["cancelled"] += 1
            else:
                batch["failed"].append(entry)
    if not live and not batch["pending"] and batch["status"] != "cancelled":
        batch["status"] = "completed"
    return counts


def _summary(c, uid, batch):
    counts = _sync(c, uid, batch)
    used = r.daily_usage(c, uid)
    pending = len(batch["pending"])
    return {key: batch[key] for key in ("id", "created_at", "status", "total", "completed", "cancelled", "skipped")} | {
        **counts, "failed": len(batch["failed"]), "pending": pending,
        "quota_used": used, "quota_limit": r.DAILY_LIMIT,
        "quota_blocked": bool(pending and used >= r.DAILY_LIMIT),
    }


def view(c, uid):
    batch = _load(c, uid)
    return _summary(c, uid, batch) if batch else None


def _result(c, uid, batch, ids, message):
    return dict(batch=_summary(c, uid, batch), run_ids=ids, message=message)


def _fill(c, user, batch):
    """Only ordinary dashboard ticks refill a batch. Preserve due schedules first."""
    uid = user["id"]
    if batch["status"] != "running" or not batch["pending"]:
        return []
    r.enqueue_local_schedules(c, user)
    jobs = db.runs.c
    active = c.execute(select(jobs.keyword_id).where(jobs.owner_id == uid, jobs.status.in_(r.ACTIVE))).scalars().all()
    room = min(r.QUEUE_LIMIT - len(active), r.DAILY_LIMIT - r.daily_usage(c, uid))
    if room <= 0:
        return []

    # A different tab or a scheduled collector may already have handled a
    # deferred keyword. Do not duplicate it, or take ownership of its job.
    busy = set(active)
    busy.update(c.scalars(select(jobs.keyword_id).where(
        jobs.owner_id == uid, jobs.collected_at >= batch["attempt_at"],
        jobs.status.in_(("completed", "completed_with_warnings")),
        jobs.data["source"].as_string().in_(("manual", "scheduled")))))
    keys = db.keywords.c
    ready = []
    pending = batch["pending"]
    while room and pending:
        chunk = pending[:32]
        rows = c.execute(select(keys.id, keys.created_at, keys.keyword).where(
            keys.owner_id == uid, keys.enabled.is_(True), keys.schedule_kind != r.ARCHIVED,
            keys.id.in_([entry[0] for entry in chunk]))).mappings()
        candidates = {key["id"]: key for key in rows}
        consumed = 0
        for kid, born in chunk:
            consumed += 1
            key = candidates.get(kid)
            if not key or key["created_at"] != born or kid in busy:
                batch["skipped"] += 1
                continue
            ready.append(key)
            room -= 1
            if not room:
                break
        del pending[:consumed]
    if not ready:
        return []
    ids = r.enqueue(c, uid, ready, batch["options"])
    for rid, key in zip(ids, ready, strict=True):
        batch["live"][rid] = [key["id"], key["created_at"]]
    return ids


def advance(c, user, active):
    """Return whether the caller should reload its queue after admitting new jobs."""
    uid = user["id"]
    batch = _load(c, uid, running_only=True)
    if not batch:
        return False
    if not batch["pending"] and batch["live"].keys() <= {row["id"] for row in active}:
        return False
    before = (len(batch["live"]), len(batch["pending"]), batch["status"])
    _sync(c, uid, batch)
    # A pending batch can also make room for overdue scheduled jobs.
    check_queue = bool(batch["pending"])
    _fill(c, user, batch)
    if before != (len(batch["live"]), len(batch["pending"]), batch["status"]):
        _sync(c, uid, batch)
        _store(c, uid, batch)
    return check_queue


def start(c, user):
    uid = user["id"]
    existing = _load(c, uid)
    if existing:
        _sync(c, uid, existing)
        if existing["status"] in ("running", "paused"):
            return _result(c, uid, existing, [], "已有采集批次，未重复创建。")
    keys = db.keywords.c
    jobs = db.runs.c
    active = set(c.scalars(select(jobs.keyword_id).where(jobs.owner_id == uid, jobs.status.in_(r.ACTIVE))))
    entries = [[kid, born] for kid, born in c.execute(select(keys.id, keys.created_at).where(
        keys.owner_id == uid, keys.enabled.is_(True), keys.schedule_kind != r.ARCHIVED).order_by(keys.id))]
    if not entries:
        raise ValueError("请先添加或启用关键词。")
    pending = [entry for entry in entries if entry[0] not in active]
    stamp = r.now()
    batch = dict(id=str(uuid.uuid4()), created_at=stamp, attempt_at=stamp, status="running",
                 total=len(entries), pending=pending, live={}, failed=[], completed=0,
                 skipped=len(entries)-len(pending), cancelled=0, options=r.settings(user["settings"]))
    ids = _fill(c, user, batch)
    _sync(c, uid, batch)
    if existing:
        _store(c, uid, batch)
    else:
        c.execute(db.keyword_batches.insert().values(owner_id=uid, data=batch))
    if batch["status"] == "completed":
        message = "关键词已在队列中或已停用，未重复创建。"
    else:
        message = f"已创建采集批次，当前加入 {len(ids)} 个任务。请保持看板打开并连接采集助手。"
    return _result(c, uid, batch, ids, message)


def _cancel(c, uid, batch):
    for rid in batch["live"]:
        run = r.load_run(c, uid, rid, for_update=True)
        if run["status"] in r.ACTIVE:
            r.finish(c, uid, run, "cancelled", "已取消采集批次，已有数据保留。")
    batch["cancelled"] += len(batch["pending"])
    batch["pending"].clear()
    batch["status"] = "cancelled"
    _sync(c, uid, batch)


def disable(c, uid):
    batch = _load(c, uid)
    if batch and batch["status"] in ("running", "paused"):
        _cancel(c, uid, batch)
        _store(c, uid, batch)


def control(c, user, payload):
    uid = user["id"]
    batch = _load(c, uid)
    if not batch or payload.get("batch_id") != batch["id"]:
        raise ValueError("采集批次已变化，请刷新后重试。")
    _sync(c, uid, batch)
    status = batch["status"]
    action = payload.get("action")
    ids = []
    if action == "cancel" and status in ("running", "paused"):
        _cancel(c, uid, batch)
        message = "已取消本批未完成的任务，已有数据保留。"
    elif action == "pause" and status == "running" and batch["pending"]:
        batch["status"] = "paused"
        message = "已暂停续排，已加入队列的任务继续执行。"
    elif action == "resume" and status == "paused":
        batch["status"] = "running"
        ids = _fill(c, user, batch)
        message = "已恢复自动续排。"
    elif action == "retry" and status == "completed" and batch["failed"]:
        batch.update(id=str(uuid.uuid4()), attempt_at=r.now(), status="running", pending=batch["failed"], failed=[])
        ids = _fill(c, user, batch)
        message = "已重新安排失败或部分完成的关键词，原采集记录保留。"
    else:
        raise ValueError("当前批次无法执行该操作，请刷新后重试。")
    _sync(c, uid, batch)
    _store(c, uid, batch)
    return _result(c, uid, batch, ids, message)
