"""Account-scoped queue and export checkpoints. Excel files stay in the browser's chosen folder."""
import re
import time
import uuid

from sqlalchemy import delete, select, update

from . import top100
from .database import top100_batches as BATCHES

LEASE = 60
PENDING = "pending"


def view(c, uid):
    data = c.execute(select(BATCHES.c.data).where(BATCHES.c.owner_id == uid)).scalar()
    if not data:
        return {"batch": None}
    batch = {"id": data["id"], "options": data["options"], "entries": [dict(entry) for entry in data["entries"]]}
    current = next((entry for entry in batch["entries"] if entry["outcome"] == PENDING), None)
    if current:
        run = c.execute(select(top100.RUNS.c.status, top100.RUNS.c.data).where(
            top100.RUNS.c.owner_id == uid, top100.RUNS.c.id == current["id"])).first()
        if run:
            state = ("待手动验证" if run.data.get("paused") else "采集任务已建立") if run.status in top100.ACTIVE else (
                "已采集 · 待保存 Excel" if run.data["item_count"] else "待确认采集结果")
            current.update(status=state, detail=run.data["progress"])
    return {"batch": batch}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value):
        raise ValueError("批量查询标识无效。")
    return value


def create(c, uid, payload, batch_id, existing):
    if existing:
        if existing["id"] == batch_id:
            return view(c, uid)
        raise ValueError("此账号已有保存的批量队列，请先继续或清空该队列。")
    urls = payload.get("urls")
    if not isinstance(urls, list) or not 1 <= len(urls) <= top100.DAILY_LIMIT:
        raise ValueError(f"每批可加入 1–{top100.DAILY_LIMIT} 个榜单。")
    options = top100.collection_options(payload)
    names = {preset["url"]: preset["name"] for preset in top100.personal_presets(c, uid)}
    entries = [{"id": str(uuid.uuid4()), "url": url, "name": names.get(url) or top100.listing_name(url), "outcome": PENDING}
               for url in dict.fromkeys(map(top100.listing_url, urls))]
    c.execute(BATCHES.insert().values(owner_id=uid, data={"id": batch_id, "options": options, "entries": entries}))
    return view(c, uid)


def command(c, uid, payload):
    action = payload.get("action")
    batch_id = identifier(payload.get("batch_id"))
    holder = identifier(payload.get("holder"))
    where = BATCHES.c.owner_id == uid
    data = c.execute(select(BATCHES.c.data).where(where)).scalar()
    if action == "create":
        return create(c, uid, payload, batch_id, data)
    if not data or data["id"] != batch_id:
        raise ValueError("已保存的队列有变更，请刷新看板。")
    expires = data.get("expires", 0)
    if data.get("holder") != holder and expires > time.time():
        raise ValueError("队列正在另一个看板运行。关闭原页面后，最多等待 60 秒再继续。")
    if action == "clear":
        c.execute(delete(BATCHES).where(where))
        return {"batch": None}
    if action == "release":
        data.update(holder=None, expires=0)
    elif action == "options":
        data["options"] = top100.collection_options(payload)
    elif action == "retry":
        if any(entry["outcome"] == PENDING for entry in data["entries"]):
            raise ValueError("请先完成等待中的榜单。")
        for entry in data["entries"]:
            if entry["outcome"] == "failed":
                entry.update(id=str(uuid.uuid4()), outcome=PENDING)
                entry.pop("detail", None)
                entry.pop("stage", None)
                entry.pop("status", None)
    else:
        data.update(holder=holder, expires=time.time() + LEASE)
        if action != "claim":
            entry = next((item for item in data["entries"] if item["outcome"] == PENDING), None)
            if not entry or payload.get("entry_id") != entry["id"]:
                raise ValueError("队列进度已更新，请刷新看板。")
            rid = entry["id"]
            if action == "prepare":
                existing = c.execute(select(top100.RUNS.c.data).where(
                    top100.RUNS.c.owner_id == uid, top100.RUNS.c.id == rid)).scalar()
                if existing is None:
                    top100.start(c, uid, {**data["options"], "url": entry["url"], "request_id": rid}, name=entry["name"])
                elif existing["url"] != entry["url"]:
                    raise ValueError("此快照的榜单地址与队列不一致。")
            else:
                run = top100.get_run(c, uid, rid)
                if run["status"] in top100.ACTIVE:
                    raise ValueError("当前榜单仍在采集。")
                if action == "stage":
                    name, digest, size = payload.get("name"), payload.get("digest"), payload.get("size")
                    if (not run["item_count"] or not isinstance(name, str) or not re.fullmatch(r"walmart-[a-z0-9-]{1,160}\.xlsx", name)
                            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                            or type(size) is not int or not 0 < size <= 150_000_000):
                        raise ValueError("Excel 保存记录无效。")
                    entry["stage"] = {"name": name, "digest": digest, "size": size}
                elif action == "saved" and entry.get("stage") and payload.get("digest") == entry["stage"]["digest"]:
                    entry.update(outcome="saved", file=entry.pop("stage")["name"],
                                 status="已保存" if run["status"] == "completed" else "已保存部分结果",
                                 detail=str(payload.get("detail") or run["progress"])[:600])
                elif action == "failed" and not run["item_count"]:
                    entry.update(outcome="failed", status="采集失败", detail=run["progress"])
                else:
                    raise ValueError("无法更新当前榜单进度。")
    c.execute(update(BATCHES).where(where).values(data=data))
    return view(c, uid)
