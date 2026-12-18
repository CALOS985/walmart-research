"""Explicit, read-only research attachments. Never serialize the original records."""
import re
from collections import Counter
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select

from . import database as db, research as r, scheduling, top100, voc, watch


KINDS = ("keyword", "product", "top100", "voc", "watch")
SITES = dict(zip(r.HOSTS, ("消费者站", "商业站")))
VOC_TOPICS = (("好评主题（4–5 星）", "good", "positive"),
              ("差评主题（1–2 星）", "bad", "negative"),
              ("高星抱怨（4–5 星）", "good", "negative"))
REDACT = re.compile(r"(?<!\S)\S*@\S*|(?:https?://|\bsk-|\bbearer\s+|(?:api[_-]?key|token)\s*[:=]\s*)\S+", re.I)


def _safe(value, size=85):
    if not isinstance(value, str):
        return ""
    return REDACT.sub("〔已隐藏〕", " ".join(value.split()))[:size]


def _date(value):
    dt = r.inventory_instant(value)
    if not dt:
        return "时间未知"
    return dt.astimezone(scheduling.BEIJING).strftime("%Y-%m-%d %H:%M:%S" if dt.second else "%Y-%m-%d %H:%M")


def _zip(value):
    return value if re.fullmatch("[0-9]{5}", value or "") else "未确认"


def _scope(host, sort, postal):
    return f"{SITES.get(host, '美国站')} · {_safe(sort, 30)} · 邮编{_zip(postal)}"


def _price(value):
    return "$" + format(value, ",.2f") if value is not None else "—"


def _value(value):
    return value if value is not None else "—"


class Evidence:
    """One calendar window and one set of rows for both text and plots."""

    def __init__(self, days=None, *, plot=False):
        if days is not None and (type(days) is not int or not 1 <= days <= 365):
            raise ValueError("请选择 1 到 365 天的时间范围。")
        self.days, self.plot, self.charts = days, plot, []
        self.bounds = r.HistoryBounds()
        if days:
            end = r.beijing_midnight() + timedelta(days=1)
            start = end - timedelta(days=days)
            self.bounds = r.HistoryBounds(r.utc_stamp(start), r.utc_stamp(end))
            self.first, self.last = start.date().isoformat(), (end.date() - timedelta(days=1)).isoformat()

    def reviews(self, date):
        return [date >= self.first, date <= self.last] if self.days else []

    def contains(self, stamp):
        return not self.days or bool(stamp and self.bounds.start <= stamp < self.bounds.end)

    def chart(self, title, unit, pairs, *, line=False, reverse=False):
        if not self.plot or len(self.charts) >= 3:
            return
        points = list(pairs)[:18]
        if not any(value is not None for _, value in points):
            return
        labels, values = zip(*points)
        self.charts.append(dict(type="line" if line else "bar", title=title, unit=unit,
                                labels=list(labels), values=list(values), reverse=reverse))


def _kind(query):
    if not hasattr(query, "get") or query.get("kind") not in KINDS:
        raise ValueError("请选择要引用的数据类型。")
    return query["kind"]


def _matches(q, *columns):
    return or_(*(col.icontains(q, autoescape=True) for col in columns)) if q else True


def _products(uid, q="", iid=None, host=None, bounds=r.HistoryBounds()):
    o, runs, p = db.observations.c, db.runs.c, db.products.c
    name = p.data["name"].as_string()
    # Aggregate on small scalar keys before fetching titles from product JSON.
    observed = runs.collected_at
    if bounds.start:
        # An in-window stock refresh may belong to an older keyword snapshot.
        refreshed = and_(o.order_limit.is_not(None), *bounds.filters(o.order_limit_at))
        observed = case((refreshed, o.order_limit_at), else_=runs.collected_at)
    stmt = (select(o.item_id, runs.site_host, func.max(observed).label("at"))
            .select_from(db.observations.join(db.runs, o.run_id == runs.id))
            .where(*r.saved_searches(uid), o.owner_id == uid)
            .group_by(o.item_id, runs.site_host))
    if bounds.start:
        stmt = stmt.where(or_(and_(*bounds.filters(runs.collected_at)), refreshed))
    if iid:
        stmt = stmt.where(o.item_id.in_(iid) if isinstance(iid, list) else o.item_id == iid)
    if host:
        stmt = stmt.where(runs.site_host == host)
    hits = stmt.subquery()
    h = hits.c
    return (select(h.item_id, h.site_host, name.label("name"), h.at)
            .select_from(hits.outerjoin(db.products, and_(p.owner_id == uid, p.site_host == h.site_host,
                                                         p.item_id == h.item_id)))
            .where(_matches(q, h.item_id, name)).order_by(h.at.desc(), h.item_id, h.site_host))


def choices(c, uid, query):
    kind = _kind(query)
    q = query.get("q", "")
    if not isinstance(q, str) or len(q) > 200 or "\x00" in q:
        raise ValueError("请输入不超过 200 字的搜索词。")
    q = q.strip()
    if kind == "watch":
        return {"items": [dict(id="today", label="今日关注", detail="今日事件摘要，不含私人备注")]}
    if kind == "product":
        return {"items": [dict(id=x.item_id, site_host=x.site_host,
                               label=f"{x.item_id} · {_safe(x.name)}", detail=f"{SITES[x.site_host]} · {_date(x.at)}")
                          for x in c.execute(_products(uid, q).limit(30))]}
    if kind == "keyword":
        t = db.runs.c
        name = t.data["keyword"].as_string()
        stmt = (select(t.id, name, t.collected_at, t.site_host, t.sort, t.context_zip)
                .where(*r.saved_searches(uid), _matches(q, name)).order_by(*r.HISTORY_ORDER).limit(30))
        return {"items": [dict(id=rid, label=_safe(label), detail=f"{_date(at)} · {_scope(host, sort, postal)}")
                          for rid, label, at, host, sort, postal in c.execute(stmt)]}
    if kind == "top100":
        t = db.top100_runs.c
        name, count = t.data["name"].as_string(), t.data["item_count"].as_integer()
        title, search, unit = name, _matches(q, name), "件商品"
    else:
        t = db.voc_jobs.c
        name, count = t.data["product"]["name"].as_string(), t.data["count"].as_integer()
        iid = t.data["item_id"].as_string()
        title, search, unit = iid + " · " + func.coalesce(name, "商品评论"), _matches(q, iid, name), "条评论"
    stmt = (select(t.id, title, t.created_at, count).where(t.owner_id == uid, count > 0, search)
            .order_by(t.created_at.desc(), t.id.desc()).limit(30))
    return {"items": [dict(id=rid, label=_safe(label) or "TOP100", detail=f"{_date(at)} · {n} {unit}")
                      for rid, label, at, n in c.execute(stmt)]}


def _required(row):
    if not row:
        raise HTTPException(404, "未找到可引用的数据，请重新选择。")
    return row


def _keyword_prices(c, uid, run, report, lines):
    """Bounded history through this snapshot, excluding incomparable samples."""
    if not report.plot or not run["complete"] or run["zip_code"] in r.UNKNOWN_ZIPS:
        return
    t, o = db.runs.c, db.observations.c
    samples = (select(t.id, t.collected_at).where(
        *r.saved_history(uid, run["keyword_id"]), *report.bounds.filters(t.collected_at),
        t.site_host == run["site_host"], t.sort == run["sort"], t.context_zip == run["zip_code"],
        t.data["page_count"].as_integer() == run["pages"], t.data["expected_pages"].as_integer() == run["pages"],
        t.data["search_complete"].as_integer() == 1,
        or_(t.collected_at < run["at"], t.id == run["run_id"]))
        .order_by(*r.HISTORY_ORDER).limit(12).subquery())
    s = samples.c
    stmt = (select(s.collected_at, func.count(o.price), func.avg(o.price))
            .select_from(samples.join(db.observations, and_(o.run_id == s.id, o.owner_id == uid)))
            .group_by(s.id, s.collected_at).order_by(s.collected_at, s.id))
    prices = [(_date(at), n, round(value, 2) if value is not None else None) for at, n, value in c.execute(stmt)]
    lines.append("同条件完整快照的样本均价（按有价格的商品计算，最多 12 次，商品组合可能变化）")
    lines.extend(f"{at} · {n} 件 · {_price(value)}" for at, n, value in prices)
    report.chart("同条件快照均价", "美元", ((at, v) for at, _, v in prices), line=True)


def _keyword(c, uid, rid, report):
    t, o = db.runs.c, db.observations.c
    run = _required(c.execute(watch._samples(uid, report.bounds)
                              .where(t.id == rid, *r.saved_searches(uid), *report.bounds.filters(t.collected_at))
                              .add_columns(t.data["page_count"].as_integer().label("pages"))).mappings().first())
    label = "关键词 · " + _safe(run["keyword"])
    scope = _scope(run["site_host"], run["sort"], run["zip_code"])
    lines = [label, f"{_date(run['at'])} · {scope} · {run['pages']} 页 · {'完整' if run['complete'] else '部分快照'}"]
    _keyword_prices(c, uid, run, report, lines)
    rows = c.execute(select(o.item_id, o.rank, o.price, o.sponsored, o.rating,
                            o.snapshot_meta["name"].as_string().label("name"))
                     .where(o.owner_id == uid, o.run_id == rid)
                     .order_by(o.rank, o.item_id).limit(25)).all()
    _required(rows)
    old = {}
    if run["previous_id"]:
        lines.append(f"上次同条件完整快照 {_date(run['previous_at'])}。上次未见仅指采集范围内。")
        old = {x.item_id: x for x in c.execute(select(o.item_id, o.rank, o.price).where(
            o.owner_id == uid, o.run_id == run["previous_id"], o.item_id.in_([x.item_id for x in rows])))}
    else:
        lines.append("无可比快照，不推算变化。")
    report.chart("展示排名前十的价格", "美元", ((x.item_id, x.price) for x in rows[:10]))
    report.chart("前十较上次的排名变化（正值为上升）", "名",
                 ((x.item_id, old[x.item_id].rank - x.rank if x.item_id in old else None) for x in rows[:10]))
    report.chart("展示排名前十的评分", "星", ((x.item_id, x.rating) for x in rows[:10]))
    lines.append(f"按展示排名取前 {len(rows)} 件，含广告。价格单位为美元。")
    for x in rows:
        before = old.get(x.item_id)
        delta = " 上次未见" if run["previous_id"] else ""
        if before:
            movement = before.rank - x.rank
            change = f"{'上升' if movement > 0 else '下降'}{abs(movement)}位" if movement else "排名持平"
            delta = f" 上次#{before.rank} {_price(before.price)}，{change}"
        lines.append(f"#{x.rank}{' 广告' if x.sponsored else ''} · {x.item_id} {_safe(x.name, 54)} "
                     f"{_price(x.price)} 评分{_value(x.rating)}{delta}")
    return label, lines, "/overview"


def _product(c, uid, iid, host, report):
    if host and host not in r.HOSTS:
        raise ValueError("请选择有效的站点。")
    item = _required(c.execute(_products(uid, iid=iid, host=host, bounds=report.bounds).limit(1)).first())
    host = item.site_host
    t, o = db.runs.c, db.observations.c
    stmt = (select(t.keyword_id, t.data["keyword"].as_string().label("keyword"), t.collected_at, t.sort,
                   t.context_zip, o.rank, o.price, o.rating, o.rating_count, o.sponsored)
            .select_from(db.observations.join(db.runs, o.run_id == t.id))
            .where(*r.saved_searches(uid), t.site_host == host, o.owner_id == uid, o.item_id == iid))
    label = f"商品 · {iid} · {SITES[host]}"
    lines = [label, _safe(item.name), "最近出现记录（最多 18 次）。仅在同关键词、同地区、同排序下比较排名。"]
    rows = c.execute(stmt.where(*report.bounds.filters(t.collected_at)).order_by(*r.HISTORY_ORDER).limit(18)).all()
    if not rows:
        lines.append("时段内只有库存补采，没有新的排名或价格快照。")
    if report.plot and rows:
        lines.append(f"观测记录 {len(rows)} 次，排名图取最新关键词及排序，可能跨邮编，地区差异会影响数值。")
        report.chart("观测价格", "美元", ((_date(x.collected_at), x.price) for x in reversed(rows)), line=True)
        report.chart("展示排名 · " + _safe(rows[0].keyword, 30), "名",
                     ((_date(x.collected_at), x.rank) for x in reversed(rows)
                      if x.keyword_id == rows[0].keyword_id and x.sort == rows[0].sort), line=True, reverse=True)
    for x in rows:
        lines.append(f"{_date(x.collected_at)} {_safe(x.keyword, 52)} · {_safe(x.sort, 20)} · 邮编{_zip(x.context_zip)}"
                     f" · #{x.rank}{' 广告' if x.sponsored else ''} {_price(x.price)} 评分{_value(x.rating)}"
                     f"（{_value(x.rating_count)} 人）")
    # The latest search and most recent inventory refresh may belong to different keywords.
    stamp = func.coalesce(func.nullif(o.order_limit_at, ""), t.collected_at)
    latest = c.execute(stmt.where(o.order_limit.is_not(None), *report.bounds.filters(stamp))
                       .order_by(stamp.desc(), *r.HISTORY_ORDER).limit(1)).first()
    points = r.inventory_history(c, uid, latest.keyword_id, [iid], host=host, sort=latest.sort,
        bounds=report.bounds, limit=10).get(iid, []) if latest else []
    if points:
        lines.append(f"库存参考 · {_safe(latest.keyword, 52)} · {_safe(latest.sort)} · 按采集时间排列，跨邮编差值不能推断销量。")
        report.chart("库存参考", "件", ((_date(p["time"]), p["order_limit"]) for p in points), line=True)
    else:
        lines.append("暂无库存参考。")
    report.chart("观测评分", "星", ((_date(x.collected_at), x.rating) for x in reversed(rows)), line=True)
    last = None
    for p in points:
        n = p["order_limit"]
        diff = f"（较前次 {n-last:+d}）" if last is not None else ""
        lines.append(f"{_date(p['time'])} 邮编{_zip(p['zip_code'])} 库存参考 {n}{diff}")
        last = n
    return label, lines, "/product/" + iid, host


def _top100(c, uid, rid, report):
    run = top100.summary(top100.get_run(c, uid, rid))
    _required(report.contains(run["created_at"]))
    info, t = run["quality"], db.top100_items.c
    label = "TOP100 · " + _safe(run["name"])
    scope = _scope(top100.HOST, info["observed_sort"] or "排序未确认", info["observed_zip"])
    state = "完整" if info["state"] == "complete" else "未确认完整"
    lines = [label, f"{_date(run['created_at'])} · {scope} · {state} · 共 {run['item_count']} 件",
             "按榜单排名展示前 25 件。销量标来自页面，库存参考不代表销量。"]
    # Child rows have no owner_id. The parent lookup above enforces ownership.
    rows = c.execute(select(t.item_id, t.rank, t.data).where(t.run_id == rid).order_by(t.rank).limit(25)).all()
    stocks = []
    for iid, rank, item in _required(rows):
        stock = item.get("orderLimit") if report.contains(item.get("orderLimitAt")) else None
        stocks.append((iid, stock))
        inventory = (f" 库存参考 {stock}（{_date(item.get('orderLimitAt'))} "
                     f"邮编{_zip(item.get('orderLimitZip'))}）" if stock is not None else "")
        sales = _safe(item.get("salesCount"), 18)
        lines.append(f"#{rank} · {iid} {_safe(item.get('title'), 50)} {_price(item.get('price'))} "
                     f"评分{_value(item.get('rating'))} 销量标{sales or '—'}{inventory}")
    report.chart("榜单前十的价格", "美元", ((iid, row.get("price")) for iid, _, row in rows[:10]))
    report.chart("榜单前十的评分", "星", ((iid, row.get("rating")) for iid, _, row in rows[:10]))
    report.chart("榜单前十的库存参考", "件", stocks[:10])
    return label, lines, "/top100"


def _voc(c, uid, rid, report):
    run = voc.get(c, uid, rid)
    label = "VOC · " + r.item_id(run["item_id"])
    t = db.voc_reviews.c
    rating = t.data["rating"].as_integer()
    dates = func.nullif(t.data["date"].as_string(), "")
    scope = [t.job_id == rid, *report.reviews(dates)]
    distribution = c.execute(select(rating, func.count(), func.min(dates), func.max(dates))
                             .where(*scope).group_by(rating)).all()
    counts = {star: n for star, n, _, _ in distribution}
    start = min((lo for _, _, lo, _ in distribution if lo), default=None)
    end = max((hi for _, _, _, hi in distribution if hi), default=None)
    total = _required(sum(counts.values()))
    rated = sum(counts.get(star, 0) for star in range(1, 6))
    bad = sum(counts.get(star, 0) for star in voc.RATINGS["bad"])
    rate = f"{bad / rated:.1%}" if rated else "—"
    lines = [label, _safe(run.get("product", {}).get("name")),
             f"报告创建 {_date(run['created_at'])} · {SITES.get(run.get('host'), '美国站')} · 邮编未提供 · 全部变体",
             f"已知评论日期 {_safe(start, 10)} 至 {_safe(end, 10)}" if start else "评论日期未知",
             f"样本 {total} 条，有效评分 {rated} 条，其中 1–2 星差评 {bad} 条（{rate}）。仅代表本次已保存样本。",
             " · ".join(f"{i} 星 {counts.get(i, 0)} 条" for i in range(1, 6))]
    # Only saved tag aggregates leave this function. No authors, review text or quotes.
    report.chart("评论星级分布", "条", ((f"{i} 星", counts.get(i, 0)) for i in range(1, 6)))
    query = (select(rating, t.data["analysis"]).where(*scope)
             .order_by(t.ordinal, t.review_id).limit(400))
    labels = {heading: Counter() for heading, _, _ in VOC_TOPICS}
    sample = ai = 0
    for star, analysis in c.execute(query):
        sample += 1
        if not analysis:
            continue
        ai += analysis.get("method") == "ai"
        for heading, stars, polarity in VOC_TOPICS:
            if star in voc.RATINGS[stars]:
                labels[heading].update({_safe(tag["label"], 30) for tag in voc.analysis.matching_tags(
                    {"analysis": analysis}, sentiment=polarity)})
    lines.append(f"已保存的标签按采集顺序取前 {sample} 条评论，其中 AI 分析 {ai} 条。同条同主题仅计一次。")
    for heading, groups in labels.items():
        common = sorted(groups.items(), key=lambda x: (-x[1], x[0]))[:10]
        lines.append(heading + " · " + ("、".join(f"{k} {n} 条" for k, n in common) or "未提取到"))
        report.chart(heading, "条", common)
    return label, lines, "/voc"


def _watch(c, uid, rid, evidence):
    if rid != "today":
        raise ValueError("请选择今日关注。")
    report = watch.summary(c, uid)
    events = report["events"]
    lines = [f"今日关注 · {report['date']} · {len(report['items'])} 件关注商品 · 共 {len(events)} 个事件",
             "按时间倒序，每个事件仅列一条最新依据，最多 18 个事件。"]
    if evidence.plot and events:
        kinds = dict(price="观测降价", rank="排名下滑", data="采集异常", check="降价待核实",
                     top_in="新进 TOP100", top_out="跌出 TOP100")
        grouped = Counter(kinds.get(e["type"], "其他") for e in events)
        lines.append("全部事件 · " + "、".join(f"{k} {n} 个" for k, n in grouped.items()))
        evidence.chart("今日关注事件分布", "个", grouped.items())
    for event in events[:18]:
        d = max(event["details"], key=lambda x: x["at"])
        scope = _scope(d["site_host"], d["sort"], d["zip_code"])
        value = ""
        if d["before"] is not None or d["after"] is not None:
            before, after = (v if v is not None else "—" for v in (d["before"], d["after"]))
            value = f" · {_date(d['previous_at'])} 至本次 {before} → {after}"
        lines.append(f"{_date(d['at'])} · {scope} · {_safe(d['keyword'], 45)} · {event['item_id']} "
                     f"{_safe(event['title'])} · {_safe(d['reason'])}{value}")
    if not events:
        lines.append("今日暂无关注事件。")
    return "今日关注", lines, "/overview"


def _report(c, uid, selection, report):
    kind = _kind(selection)
    rid = selection.get("id")
    extra = {}
    if kind == "product":
        rid = r.item_id(rid)
        label, lines, url, host = _product(c, uid, rid, selection.get("site_host"), report)
        extra["site_host"] = host
    else:
        if not isinstance(rid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,36}", rid):
            raise ValueError("请选择一项已保存的数据。")
        loader = {"keyword": _keyword, "top100": _top100, "voc": _voc, "watch": _watch}[kind]
        label, lines, url = loader(c, uid, rid, report)
    if report.plot:
        extra["charts"] = report.charts
    if report.days:
        extra["days"] = report.days
        if kind == "watch":
            lines.insert(0, "今日关注只记录今天的事件。对比基准可能早于今天。")
        else:
            field = {"voc": "评论发布日期", "product": "观测与库存补采时间",
                     "keyword": "快照采集时间", "top100": "榜单创建时间"}[kind]
            lines.insert(0, f"近 {report.days} 天 · {report.first} 至 {report.last} · 按{field}筛选。")
    text = "\n".join(["时间均为北京时间，缺失值以 — 表示。", *filter(None, lines)])
    if len(text) > 5000:
        text = text[:4980].rsplit("\n", 1)[0] + "\n其余记录已省略。"
    return dict(kind=kind, id=rid, label=label, text=text, url=url, **extra)


def build(c, uid, selection):
    return _report(c, uid, selection, Evidence())
