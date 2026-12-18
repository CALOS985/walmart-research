"""Account-private quick navigation. Persist references only, never terms or source payloads."""
from collections import defaultdict
import re

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select

from . import auth, database as db, research, top100

TABLE = db.workspace_entries
RECENT = 20
FAVORITES = 100
VIEWS = frozenset("overview briefing agent reports product compare opportunities top100 voc voc-compare "
                  "ads wfs keywords jobs settings help sorftime".split())
KINDS = ("module", "keyword", "product", "top100", "voc", "report")


def _ref(p):
    kind, key = p.get("kind"), p.get("id")
    if kind not in KINDS or not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,36}", key):
        raise ValueError("请选择有效的访问记录。")
    if kind == "module" and key not in VIEWS:
        raise ValueError("未知页面。")
    if kind == "keyword" and (not key.isdecimal() or len(key) > 10 or not 0 < int(key) <= 2147483647):
        raise ValueError("关键词编号无效。")
    if kind == "product":
        if p.get("site_host") not in research.HOSTS or not re.fullmatch("[0-9]{1,20}", key):
            raise ValueError("请检查商品编号和站点。")
        return dict(kind=kind, id=key, site_host=p["site_host"])
    return dict(kind=kind, id=key)


def _index(ref):
    return ref["kind"], ref["id"], ref.get("site_host")


def _match(q, *columns):
    return or_(*(col.icontains(q, autoescape=True) for col in columns))


def _records(c, uid, refs=(), q="", category="", limit=8):
    """Fetch titles only. Saved references are revalidated in groups, not one SQL query per item."""
    grouped = defaultdict(set)
    for ref in refs:
        if ref["kind"] == "module":
            yield ref
        else:
            grouped[ref["kind"]].add(ref["id"])

    def needed(kind):
        return (not category or category == kind) if q else kind in grouped

    def selected(stmt, kind, key, *columns):
        if not q:
            ids = grouped[kind]
            return stmt.where(key.in_([int(i) for i in ids] if kind == "keyword" else ids))
        primary = func.lower(columns[0])
        order = case((primary == q.lower(), 0), (primary.startswith(q.lower(), autoescape=True), 1), else_=2)
        return stmt.where(_match(q, *columns)).order_by(order).limit(limit)

    if needed("keyword"):
        t = db.keywords.c
        seen = select(db.runs.c.id).where(*research.saved_history(uid, t.id)).exists()
        stmt = select(t.id, t.keyword, t.schedule_kind).where(
            t.owner_id == uid, or_(t.schedule_kind != research.ARCHIVED, seen))
        for row in c.execute(selected(stmt, "keyword", t.id, t.keyword).order_by(t.id.desc())):
            yield dict(kind="keyword", id=str(row.id), title=row.keyword,
                       note="仅历史" if row.schedule_kind == research.ARCHIVED else "查看关键词总览")

    if needed("product"):
        t = db.products.c
        title, brand = t.data["name"].as_string(), t.data["brand"].as_string()
        stmt = select(t.item_id, t.site_host, title.label("title")).where(t.owner_id == uid)
        stmt = selected(stmt, "product", t.item_id, t.item_id, title, brand)
        for row in c.execute(stmt.order_by(t.item_id, t.site_host)):
            yield dict(kind="product", id=row.item_id, site_host=row.site_host,
                       title=(row.title or row.item_id)[:180], note="Item " + row.item_id)

    if needed("top100"):
        t = db.top100_runs.c
        name, url = t.data["name"].as_string(), t.data["url"].as_string()
        stmt = select(t.id, t.created_at, name.label("name"), url.label("url"),
                      t.data["item_count"].as_integer().label("qty")).where(t.owner_id == uid)
        stmt = selected(stmt, "top100", t.id, name, url)
        for row in c.execute(stmt.order_by(t.created_at.desc(), t.id.desc())):
            yield dict(kind="top100", id=row.id, title=row.name or top100.listing_name(row.url or "") or "TOP100",
                       at=row.created_at, note=f"{row.qty or 0} 件商品")

    if needed("voc"):
        t = db.voc_jobs.c
        item = t.data["item_id"].as_string()
        name = t.data["product"]["name"].as_string()
        stmt = select(t.id, t.created_at, name.label("name"), item.label("iid"),
                      t.data["count"].as_integer().label("qty")).where(t.owner_id == uid)
        stmt = selected(stmt, "voc", t.id, item, name)
        for row in c.execute(stmt.order_by(t.created_at.desc(), t.id.desc())):
            yield dict(kind="voc", id=row.id, title=(row.name or "商品评论")[:180],
                       at=row.created_at, note=f"Item {row.iid} · {row.qty or 0} 条评论")

    if needed("report"):
        t = TABLE.c
        stmt = select(t.id, t.name, t.updated_at).where(
            t.owner_id == uid, t.section == "reports", t.scope == "agent")
        stmt = selected(stmt, "report", t.id, t.name)
        for row in c.execute(stmt.order_by(t.updated_at.desc(), t.id.desc())):
            yield dict(kind="report", id=row.id, title=row.name, at=row.updated_at, note="调研报告")


def _resolve(c, uid, ref):
    result = next((x for x in _records(c, uid, [ref]) if _index(x) == _index(ref)), None)
    if result is None:
        raise HTTPException(404, "记录已删除或不可访问，请刷新后重试。")
    if ref["kind"] not in ("keyword", "product"):
        return result
    t = db.runs.c
    stmt = select(t.keyword_id, t.site_host, t.sort, t.context_zip, t.id).where(*research.saved_searches(uid))
    if ref["kind"] == "product":
        o = db.observations.c
        stmt = stmt.join(db.observations, t.id == o.run_id).where(
            t.site_host == ref["site_host"], o.owner_id == uid, o.item_id == ref["id"])
    else:
        stmt = stmt.where(t.keyword_id == int(ref["id"]))
    latest = c.execute(stmt.order_by(*research.HISTORY_ORDER).limit(1)).first()
    if latest:
        postal = "unknown" if latest.context_zip in research.UNKNOWN_ZIPS else latest.context_zip
        result.update(keyword_id=latest.keyword_id, scope="|".join((latest.site_host, latest.sort, postal)),
                      snapshot=latest.id if postal == "unknown" else "")
    elif ref["kind"] == "product":
        raise HTTPException(404, "商品暂时没有可打开的关键词快照。")
    else:
        result.update(keyword_id=int(ref["id"]), scope="", snapshot="")
    return result


def _load(c, uid):
    col = TABLE.c
    cond = and_(col.owner_id == uid, col.section == "lookup", col.scope == "personal", col.id == "index")
    return cond, c.scalar(select(col.data).where(cond))


def _hydrate(c, uid, data):
    items = {_index(x): x for x in _records(c, uid, data["favorite"] + data["recent"])}
    return {kind: [items[_index(x)] for x in data[kind] if _index(x) in items]
            for kind in ("favorite", "recent")}


def route(c, uid, mutate, p, q):
    action = p.get("action") if mutate else "search" if "q" in q else "list"
    if action == "search":
        params = p if mutate else q
        term, category = params.get("q"), params.get("category", "")
        if (not isinstance(term, str) or len(term) > 200 or re.search(r"[\x00-\x1f\ud800-\udfff]", term)
                or category not in ("", *KINDS[1:])):
            raise ValueError("请输入 200 字以内的搜索内容。")
        term = term.strip()
        return {"items": list(_records(c, uid, q=term, category=category, limit=40 if category else 8)) if term else []}
    if action == "resolve":
        return _resolve(c, uid, _ref(p))
    condition, stored = _load(c, uid)
    data = dict(stored or {"favorite": [], "recent": []})
    if not mutate:
        return _hydrate(c, uid, data)
    if action == "clear":
        bucket = p.get("bucket")
        if bucket not in ("favorite", "recent"):
            raise ValueError("请选择需要清空的列表。")
        data[bucket] = []
    elif action in ("visit", "favorite", "unfavorite", "forget"):
        ref = _ref(p)
        bucket = "recent" if action in ("visit", "forget") else "favorite"
        remaining = [x for x in data[bucket] if x != ref]
        if action in ("visit", "favorite"):
            if not any(_index(x) == _index(ref) for x in _records(c, uid, [ref])):
                raise HTTPException(404, "记录已删除或不可访问，请刷新后重试。")
            if bucket == "favorite" and len(remaining) >= FAVORITES:
                # Reclaim slots left by deleted reports and snapshots without retaining their names.
                valid = {_index(x) for x in _records(c, uid, remaining)}
                remaining = [x for x in remaining if _index(x) in valid]
                if len(remaining) >= FAVORITES:
                    raise ValueError("已收藏 100 项，请先取消部分收藏。")
            remaining.insert(0, ref)
        data[bucket] = remaining[:RECENT if bucket == "recent" else FAVORITES]
    else:
        raise ValueError("未知的快捷导航操作。")
    # Writes are serialized by auth.authenticate on the owner's account.
    if stored != data:
        if stored:
            c.execute(TABLE.update().where(condition).values(updated_at=auth.now(), data=data))
        else:
            c.execute(TABLE.insert().values(owner_id=uid, section="lookup", scope="personal",
                                          id="index", name="快捷导航", updated_at=auth.now(), data=data))
    return {"ok": True}
