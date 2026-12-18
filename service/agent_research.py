"""Account-local evidence retrieval. Questions select fixed SQLAlchemy reads, never SQL or model tools."""
import re
import unicodedata
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from . import agent_context as ctx, database as db, research as r


# Calendar ranges always include today in Beijing. Keep numeric IDs separate from dates and ranks.
_WINDOW = re.compile(r"(?:最近|近|过去|这|前|last\s*|past\s*)?\s*"
                     r"([0-9]+|[一二两三四五六七八九十百]+)\s*(?:个\s*)?(天|日|周|星期|月|days?)(?![a-z])", re.I)
_TOP = re.compile(r"(?<![a-z0-9])top[ -]*100(?![-a-z0-9])|榜单|排行榜|百强")
_VOC = re.compile(r"(?<![a-z])voc(?![a-z])|评论|评价|好评|差评|口碑|低星|抱怨|投诉|痛点|反馈|review[s]?")
_WATCH = re.compile(r"(?:今日|今天|我的|已|查看|查询|本日)的?关注|关注(?:清单|列表|事件|动态|提醒|预警)|"
                    r"(?:今日|今天|我的|新)(?:的)?(?:预警|提醒|异动)|^(?:关注|预警|提醒|异动)$|watchlist")
_ITEM = re.compile(r"(?:(?:item\s*(?:id)?|商品\s*(?:id|编号)|产品\s*id|编号|/ip/(?:[^\s/]+/)?)\s*[:#=]?\s*"
                   r"([0-9]{1,20})(?![0-9])|(?<![a-z0-9.$-])([0-9]{3,20})(?![a-z0-9.-]|\s*(?:个|件|元|名|美元|%|年)))")
_QUOTED = re.compile(r"""["'“‘「《]([^"'”’」》]{1,200})["'”’」》]""")
_ENGLISH_STOP = re.compile(
    r"(?<![a-z0-9-])(?:and|vs|versus|for|the|of|show|find|my|compare|analyze|analyse|please|what|are|is|on|with|"
    r"prices?|stock|inventory|trends?|keywords?|rankings?|ranks?|ratings?|products?|item|id)(?![a-z0-9-])")
_CHINESE_STOP = re.compile(
    r"帮我|请问|一下|查查|查询|看看|查看|分析|对比|比较|哪些|什么|如何|怎样|怎么|为什么|有没有|是否|"
    r"情况|表现|原因|建议|总结|汇总|最近|近期|最新|今天|今日|昨天|所有|全部|当前|这个|这款|我的|"
    r"商品|产品|竞品|关键词|关键字|搜索词|自然|展示|位置|排名|排行|价格|售价|降价|库存|参考|走势|趋势|变化|"
    r"变动|波动|销量|星级|评分|样本|数量|数据|监控|快照|记录|历史|采集|风险|报告|下降|上升|"
    r"这两款|这两个|这份|这件|该款|本次|本页|主要|平均|对照|结果|图表|多少|详情|差异|不同|分布|"
    r"根据|整理|提炼|列出|找出|提供|说明|依据|给出|主题|头部|值得|追踪|跟踪|机会|共同点|可执行|改进|关注|异动|"
    r"影响程度|区分|事实|确定|可能|下一步|核查|和|与|及|的|吗|请|看|查|比|有")


def _number(raw):
    if raw.isdecimal():
        return int(raw[:5])
    digits = "零一二三四五六七八九"
    raw = raw.replace("两", "二")
    if len(raw) == 1 and raw in digits:
        return digits.index(raw)
    match = re.fullmatch(r"(?:([一二三四五六七八九])百)?(?:([一二三四五六七八九]?)十)?([一二三四五六七八九]?)", raw)
    if not match:
        return 0
    hundreds, tens, ones = match.groups()
    return 100 * digits.index(hundreds or "零") + 10 * (digits.index(tens or "一") if "十" in raw else 0) + digits.index(ones or "零")


def _parse(question):
    question = " ".join(unicodedata.normalize("NFKC", question).casefold().split())
    periods = set()
    for value, unit in _WINDOW.findall(question):
        periods.add(_number(value) * {"周": 7, "星期": 7, "月": 30}.get(unit, 1))
    if not periods and "今天" in question:
        periods.add(1)
    if len(periods) > 1:
        raise ValueError("一次请选择一个时间范围，例如近 7 天。")
    if re.search(r"昨天|前天|上周|上个月|上月|[0-9]{4}[-年/][0-9]{1,2}", question):
        raise ValueError("自动匹配支持含今天的连续天数，请使用“近 7 天”等说法或手动选择历史快照。")
    days = next(iter(periods), None)
    kinds = set()
    for kind, pattern in (("watch", _WATCH), ("voc", _VOC), ("top100", _TOP)):
        if pattern.search(question):
            kinds.add(kind)
    if re.search(r"关键词|关键字|搜索词|keyword", question):
        kinds.add("keyword")
    if re.search(r"价格|库存|商品|产品|竞品|排名|售价|price|inventory|item|stock|rank", question):
        kinds.add("product")
    host = r.HOSTS[1] if "商业站" in question else r.HOSTS[0] if "消费者站" in question else None
    text = _WINDOW.sub(" ", question.replace("商业站", " ").replace("消费者站", " "))
    text = _TOP.sub(" ", text)
    text = re.sub(r"(?:邮编|zip)\s*[:#]?\s*[0-9]{5}|(?:前|第)\s*[0-9]+\s*(?:名|个|位)?", " ", text)
    ids = list(dict.fromkeys(a or b for a, b in _ITEM.findall(text)))
    if text.strip().isdecimal() and len(text.strip()) <= 20:
        ids = [text.strip()]
    text = _ITEM.sub(" ", text)
    quoted = _QUOTED.findall(text)
    text = _ENGLISH_STOP.sub(" ", _VOC.sub(" ", _WATCH.sub(" ", _QUOTED.sub(" ", text))))
    names = re.findall(r"[a-z][a-z0-9_-]*(?:\s+[a-z0-9][a-z0-9_-]*)*|[\u4e00-\u9fff]{2,}", _CHINESE_STOP.sub(" ", text))
    terms = list(dict.fromkeys(term.strip() for term in quoted + names if term.strip() and len(term.strip()) <= 200))
    return days, kinds, ids, terms[:6], host


def _terms(column, terms):
    return [column.icontains(word, autoescape=True) for word in terms]


def _latest(stmt, key, at, rid):
    """At most one snapshot per target so a frequently sampled item cannot crowd out others."""
    ranked = stmt.add_columns(func.row_number().over(partition_by=key, order_by=(at.desc(), rid.desc()))
                              .label("position")).subquery()
    return (select(ranked).where(ranked.c.position == 1)
            .order_by(ranked.c.at.desc(), ranked.c.id.desc()).limit(15))


def _keyword_rows(c, uid, terms, ids, host, window):
    t, k, o = db.runs.c, db.keywords.c, db.observations.c
    stmt = (select(t.id, k.keyword.label("name"), t.site_host, t.collected_at.label("at"), t.context_zip, t.sort)
            .select_from(db.runs.join(db.keywords, t.keyword_id == k.id))
            .where(*r.saved_searches(uid), k.owner_id == uid, *window.bounds.filters(t.collected_at)))
    if host:
        stmt = stmt.where(t.site_host == host)
    filters = _terms(k.normalized, terms)
    if ids:
        # The preview displays the first 25 ranked rows. Never cite an invisible match.
        filters.append(select(o.item_id).where(o.run_id == t.id, o.owner_id == uid,
                       o.item_id.in_(ids), o.rank <= 25).exists())
    if filters:
        stmt = stmt.where(or_(*filters))
    return c.execute(_latest(stmt, [t.keyword_id, t.site_host], t.collected_at, t.id))


def _top_rows(c, uid, terms, ids, host, window):
    if host == r.HOSTS[1]:
        return []
    t, item = db.top100_runs.c, db.top100_items.c
    name = t.data["name"].as_string()
    stmt = select(t.id, name.label("name"), t.created_at.label("at")).where(
        t.owner_id == uid, t.data["item_count"].as_integer() > 0, *window.bounds.filters(t.created_at))
    criteria = _terms(item.data["title"].as_string(), terms)
    if ids:
        criteria.append(item.item_id.in_(ids))
    if criteria:
        shown = select(item.item_id).where(item.run_id == t.id, item.rank <= 25, or_(*criteria)).exists()
        stmt = stmt.where(or_(shown, *_terms(name, terms)))
    return c.execute(_latest(stmt, t.data["url"].as_string(), t.created_at, t.id))


def _voc_rows(c, uid, terms, ids, host, window):
    t, row = db.voc_jobs.c, db.voc_reviews.c
    name = t.data["product"]["name"].as_string()
    iid, site = t.data["item_id"].as_string(), t.data["host"].as_string()
    stmt = select(t.id, name.label("name"), t.created_at.label("at"), iid.label("iid"), site.label("host")
                  ).where(t.owner_id == uid, t.data["count"].as_integer() > 0)
    if window.days:
        stmt = stmt.where(select(row.review_id).where(row.job_id == t.id,
                          *window.reviews(row.data["date"].as_string())).exists())
    if host:
        stmt = stmt.where(site == host)
    if ids or terms:
        stmt = stmt.where(or_(iid.in_(ids), *_terms(name, terms)))
    return c.execute(_latest(stmt, [iid, site], t.created_at, t.id))


def build(c, uid, selection):
    if not isinstance(selection, dict):
        raise ValueError("请选择要引用的数据。")
    window = ctx.Evidence(selection.get("days"), plot=True)
    try:
        return ctx._report(c, uid, selection, window)
    except HTTPException as exc:
        if window.days and exc.status_code == 404:
            raise HTTPException(404, "所选时间内没有可引用的记录，请修改范围或重新选择。") from None
        raise


def suggest(c, uid, p):
    question = p.get("question") if isinstance(p, dict) else None
    if (not isinstance(question, str) or not question.strip() or len(question) > 4000
            or re.search(r"[\x00\ud800-\udfff]", question)):
        raise ValueError("请输入 1 至 4000 字的问题。")
    days, kinds, all_ids, terms, host = _parse(question)
    ids = all_ids[:5]
    window = ctx.Evidence(days)
    hits = []
    matched_ids = set()
    # A reference to a product in a review or chart question is not, by itself, a
    # request to attach the separate tracking record and every related snapshot.
    product_wanted = not kinds.intersection(("voc", "keyword", "top100", "watch")) or re.search(
        r"价格|库存|追踪|售价|降价|price|stock|inventory", question, re.I)
    if "keyword" in kinds and ids and terms:
        product_wanted = True

    def offer(kind, rid, label, reason, *, iid=None, site=None, name="", priority=False):
        candidate = dict(kind=kind, id=rid, label=ctx._safe(label, 110), reason=reason)
        if days:
            candidate["days"] = days
        if site:
            candidate["site_host"] = site
        explicit = iid in ids
        exact = (name or "").casefold() in terms
        if explicit:
            matched_ids.add(iid)
        score = 120 if priority else 0
        if kind in kinds:
            score += 90 if kind in ("voc", "top100", "watch") else 30
        score += 30 if explicit else 40 if exact else 0
        if kind == "product" and explicit:
            score += 10
        target = None
        if priority:
            target = ("page", kind)
        elif kind == "product" and product_wanted and (explicit or exact):
            target = (kind, iid if explicit else name.casefold())
        elif kind == "voc" and kind in kinds and (explicit or exact):
            target = (kind, iid if explicit else name.casefold())
        elif kind in ("keyword", "top100") and exact:
            target = (kind, name.casefold())
        elif kind in ("keyword", "top100") and kind in kinds and ids and not terms:
            target = (kind, "by_item")
        hits.append((-score, ids.index(iid) if explicit else len(ids), target, candidate))

    hint = p.get("hint")
    # A page hint supplies a target for follow-ups, never a fallback for an unknown named target.
    if hint and isinstance(hint, dict) and not ids and not terms and (
            not kinds.intersection(("watch", "voc", "keyword", "top100")) or
            isinstance(hint.get("kind"), str) and hint["kind"] in kinds):
        try:
            source = ctx._report(c, uid, hint, window)
        except (HTTPException, ValueError):
            source = None
        if source and (not host or source.get("site_host", host) == host):
            item = source["id"] if source["kind"] == "product" else None
            offer(source["kind"], source["id"], source["label"], "来自当前页面的已保存资料",
                  site=source.get("site_host"), iid=item, priority=True)

    if "watch" in kinds:
        offer("watch", "today", "今日关注", "今日关注事件仅覆盖北京时间今天", priority=not ids and not terms)
    targeted = bool(terms or ids)
    if targeted or not hits and "keyword" in kinds:
        for row in _keyword_rows(c, uid, terms, ids, host, window):
            scope = ctx._scope(row.site_host, row.sort, row.context_zip)
            offer("keyword", row.id, "关键词 · " + ctx._safe(row.name),
                  f"{ctx._date(row.at)} · {scope}", name=row.name)
    if targeted:
        name = db.products.c.data["name"].as_string()
        stmt = ctx._products(uid, iid=ids or None, host=host, bounds=window.bounds)
        if not ids:
            stmt = stmt.where(or_(*_terms(name, terms)))
        for row in c.execute(stmt.limit(15)):
            offer("product", row.item_id, f"商品 · {row.item_id} · {ctx._safe(row.name)}",
                  f"{ctx.SITES[row.site_host]} · 最近观测 {ctx._date(row.at)}",
                  site=row.site_host, iid=row.item_id, name=row.name)
    if targeted or not hits and "voc" in kinds:
        for row in _voc_rows(c, uid, terms, ids, host, window):
            offer("voc", row.id, f"VOC · {row.iid} · {ctx._safe(row.name) or '商品评论'}",
                  f"{ctx.SITES.get(row.host, '美国站')} · 报告创建 {ctx._date(row.at)}", iid=row.iid, name=row.name)
    if targeted or not hits and "top100" in kinds:
        for row in _top_rows(c, uid, terms, ids, host, window):
            offer("top100", row.id, "TOP100 · " + (ctx._safe(row.name) or "榜单"),
                  f"榜单快照 · {ctx._date(row.at)}", name=row.name)

    unique = {}
    for _, _, target, item in sorted(hits, key=lambda x: x[:2]):
        unique.setdefault((item["kind"], item["id"], item.get("site_host")), (target, item))
    # Resolve ambiguity before truncation, so hiding a second site cannot select the first.
    counts = Counter(target for target, _ in unique.values() if target)
    candidates = [dict(item, recommended=counts[target] == 1) for target, item in unique.values()]
    items = sorted(candidates, key=lambda x: not x["recommended"])[:5]
    notes = []
    if days:
        notes.append(f"近 {days} 天按北京时间计算，包含今天。VOC 按评论发布日期筛选。")
    if not items:
        notes.append("当前账号没有匹配的记录。请补充关键词、Item ID 或手动选择资料。")
    elif not ids and not terms and not hint and "watch" not in kinds:
        notes.append("未指定具体对象，已列出该类别最近的资料，请核对后选择。")
    elif not any(item["recommended"] for item in items):
        notes.append("没有唯一的直接匹配，请核对站点、日期和商品后勾选。")
    elif len(items) > 1:
        notes.append("已勾选直接匹配的资料。请核对站点、日期和商品，可按需调整。")
    else:
        notes.append("请预览资料后确认是否引用。")
    shown = {item["kind"] for item in items}
    for kind, name in (("voc", "VOC 评论"), ("top100", "TOP100 榜单"), ("keyword", "关键词快照")):
        if items and kind in kinds and kind not in shown:
            notes.append(f"当前候选中没有匹配的{name}，其他资料仅供参考。")
    if len(ids) > 1 and len(matched_ids) < len(ids):
        notes.append("部分 Item ID 未匹配到独立的商品或评论记录。")
    if len(all_ids) > 5 or len(unique) > 5:
        notes.append("最多列出 5 份，请缩小查询范围查看更多目标。")
    return {"items": items, "note": "".join(notes)}
