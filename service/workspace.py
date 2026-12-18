"""Private table views and product notes. Writes take the authenticated user's lock."""
from datetime import datetime
import re
import uuid

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update

from . import database as db, research as r, scheduling

TABLE = db.workspace_entries
FIELDS = ("table", "search", "scope", "filter", "kind", "group", "min", "max", "rank", "stock", "sort")
TYPES = {"price": "改价", "image": "更换主图", "ads": "广告调整", "promo": "促销", "other": "其他备注"}


def _scope(p):
    if p.get("section") == "views":
        return "views", ""
    if p.get("section") != "timeline" or p.get("site_host") not in r.HOSTS:
        raise ValueError("请选择有效的功能和站点。")
    return "timeline", p["site_host"] + "|" + r.item_id(p.get("item_id"))


def _text(value, limit, field, multiline=False):
    bad = r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]" if multiline else r"[\x00-\x1f\x7f\ud800-\udfff]"
    if not isinstance(value, str) or len(value) > limit or re.search(bad, value):
        raise ValueError(f"{field}最多 {limit} 个字符，请检查输入。")
    return value.strip()


def _view(p):
    name = _text(p.get("name"), 50, "视图名称")
    d = p.get("data")
    if not name or not isinstance(d, dict) or d.get("table") not in ("overview", "top100"):
        raise ValueError("请填写视图名称并选择有效的表格。")
    data = {field: _text(d[field], 500 if field == "search" else 100, "筛选条件") for field in FIELDS if field in d}
    hidden = d.get("hidden", [])
    if not isinstance(hidden, list) or len(hidden) > 32 or any(type(x) is not int or not 0 <= x < 32 for x in hidden):
        raise ValueError("显示列设置无效。")
    data["hidden"] = sorted(set(hidden))
    return name, data


def _note(p):
    d = p.get("data")
    if not isinstance(d, dict) or not isinstance(d.get("kind"), str) or d["kind"] not in TYPES:
        raise ValueError("请选择有效的事件类型。")
    stamp = d.get("when")
    try:
        if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", stamp):
            raise ValueError()
        dt = datetime.fromisoformat(stamp).replace(tzinfo=scheduling.BEIJING)
        if dt.year < 1970 or dt > datetime.now(scheduling.BEIJING):
            raise ValueError()
    except ValueError:
        raise ValueError("请选择有效的北京时间，不能晚于当前时间。") from None
    note = _text(d.get("note", ""), 300, "备注", multiline=True)
    if d["kind"] == "other" and not note:
        raise ValueError("请填写备注内容。")
    return TYPES[d["kind"]], dict(kind=d["kind"], when=stamp, at=r.utc_stamp(dt), note=note)


def _where(uid, section, scope):
    return TABLE.c.owner_id == uid, TABLE.c.section == section, TABLE.c.scope == scope


def list_entries(c, uid, q):
    section, scope = _scope(q)
    t = TABLE.c
    entries = [dict(row) for row in c.execute(select(t.id, t.name, t.updated_at, t.data)
        .where(*_where(uid, section, scope)).order_by(t.updated_at.desc(), t.id)).mappings()]
    if section == "views":
        return dict(entries=entries)
    bounds = r.period_bounds(q.get("period", "all"))
    entries.sort(key=lambda row: row["data"]["at"], reverse=True)
    return dict(entries=entries, start=bounds.start, end=bounds.end)


def change(c, uid, p):
    section, scope = _scope(p)
    clauses = _where(uid, section, scope)
    key = p.get("id", "")
    if not isinstance(key, str) or len(key) > 36:
        raise ValueError("记录编号无效。")
    target = (*clauses, TABLE.c.id == key)
    if key:
        existing = c.execute(select(TABLE).where(*target)).mappings().first()
        if not existing:
            raise HTTPException(404, "当前账号下没有找到这条记录。")
        if p.get("updated_at") and p["updated_at"] != existing["updated_at"]:
            raise HTTPException(409, "记录已在其他页面更新，请刷新后重试。")
    if p.get("action") == "delete" and key:
        c.execute(delete(TABLE).where(*target))
    elif p.get("action") == "save":
        name, data = _view(p) if section == "views" else _note(p)
        if section == "views":
            others = c.execute(select(TABLE.c.name).where(*clauses, TABLE.c.id != key,
                              TABLE.c.data["table"].as_string() == data["table"])).scalars()
            if any(other.casefold() == name.casefold() for other in others):
                raise ValueError("该表格已有同名视图，请修改名称或更新原视图。")
            if key and existing["data"]["table"] != data["table"]:
                raise ValueError("视图不能跨表格修改。")
        values = dict(name=name, data=data, updated_at=r.now())
        if key:
            c.execute(update(TABLE).where(*target).values(**values))
        else:
            limit = 100 if section == "views" else 500
            if c.scalar(select(func.count()).select_from(TABLE).where(*clauses)) >= limit:
                raise ValueError("每个账号最多保存 100 个视图。" if section == "views" else "每件商品最多保存 500 条备注。")
            key = str(uuid.uuid4())
            c.execute(TABLE.insert().values(id=key, owner_id=uid, section=section, scope=scope, **values))
    else:
        raise ValueError("操作无效。")
    return dict(list_entries(c, uid, p), id=key)
