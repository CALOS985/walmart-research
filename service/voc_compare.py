"""Compare existing VOC samples. No collection, model calls or saved review copies."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
import re

from sqlalchemy import select

from . import agent_context as ctx, research, voc
from .voc_engine import analysis

MAX_ITEMS = 5
PAGE_SIZE = 5
MIN_RATED = 10
WINDOWS = (30, 90, 180, 360)
# Review hypotheses, never claims about any particular product or seller.
GUIDANCE = {
    "质量 / 耐用性": ("复核故障部位和使用时长，安排重复使用与耐久测试。", "标明材质、适用负载和保养限制。", "出现异常后如何排查，哪些情况应联系售后？"),
    "性能 / 效果": ("复现评论里的使用环境，分别测试启动速度和持续表现。", "给出有测试条件的实测范围，区分峰值和连续表现。", "哪些环境条件会影响实际效果？"),
    "尺寸 / 规格": ("复测外形、内部可用尺寸与安装预留空间。", "补充带单位的尺寸图和实物比例参照。", "购买前应测量哪些位置，需预留多少空间？"),
    "易用 / 清洁": ("请首次使用者完成安装、操作和清洁，记录最常卡住的步骤。", "用分步图示意安装顺序和可拆洗部件。", "首次使用前如何准备，日常怎样清洁？"),
    "外观 / 设计": ("核对颜色、表面处理和使用细节，评估打样调整。", "补充自然光实拍、细节图和变体对照。", "颜色和材质在不同光线下有何差异？"),
    "噪音 / 气味 / 触感": ("先区分声音、气味和触感，再按评论场景做样机复测。", "展示实际使用场景，说明可核实的感官特性。", "哪些表现属于正常现象，何时应停止使用并咨询售后？"),
    "价格 / 性价比": ("核算高频使用功能的成本，评估不同配置组合。", "列明各规格的配件、耗材与单件成本。", "包装包含哪些配件，后续是否需要另购耗材？"),
    "物流 / 包装": ("排查破损部位，验证内衬固定和运输防护。", "补充包装尺寸、箱内清单与签收检查步骤。", "收货后发现破损或缺件怎么办？"),
    "售后 / 退换货": ("梳理退换原因，验证备件供应和处理流程。", "明确当前适用的保修范围与服务入口。", "申请售后需要准备哪些信息？"),
    "售前 / 信息准确性": ("逐项核对实物、配件与商品页描述。", "修订引起误解的规格，标清适用范围与例外。", "如何核实兼容性并选择合适的型号？"),
    "推荐 / 品牌": ("抽查低星原文，区分产品体验与服务问题。", "以可验证的产品特性替代笼统承诺。", "这款产品适合哪些使用场景，有哪些限制？"),
}


def _ids(value):
    if isinstance(value, str):
        value = value.split(",") if value else []
    if (not isinstance(value, list) or len(value) > MAX_ITEMS
            or any(not isinstance(i, str) or not re.fullmatch(r"[\w-]{1,64}", i) for i in value)
            or len(set(value)) != len(value)):
        raise ValueError("请为每件商品选择一份报告，最多 5 件。")
    return value


def _filters(q):
    days, variant, method = str(q.get("days", 90)), q.get("variant", "all"), q.get("method", "all")
    if (days not in (*map(str, WINDOWS), "all") or variant not in ("all", "current")
            or method not in ("rule", "ai", "all")):
        raise ValueError("请检查评论周期、变体范围和标签来源。")
    return dict(days=days, variant=variant, method=method)


def _group(report):
    return report["host"], report["source"], report["sort"]


def _eligible(report):
    return (report["count"] and report["status"] not in voc.ACTIVE
            and voc.public(report).get("ai_status") != "running")


def _card(run):
    at = run.get("last_reviews_at") or run["created_at"]
    return dict(id=run["id"], item_id=run["item_id"], name=str(run["product"].get("name") or "")[:120],
                at=at, count=run["count"], host=run["host"], sort=run["sort"], source=run["source"])


def _catalog(c, uid, items, host, selected):
    """Read the selector independently of review text, including a seeded older report."""
    j = voc.JOBS.c
    history = (select(voc.JOBS).where(j.owner_id == uid, j.status.not_in(voc.ACTIVE),
               j.data["count"].as_integer() > 0).order_by(j.created_at.desc(), j.id.desc()))
    cards = {r["id"]: _card(r) for r in selected}
    if items:
        if host not in research.HOSTS:
            raise ValueError("请选择有效站点。")
        # Choose the largest comparable set, preferring the most recent result on ties.
        groups = defaultdict(dict)
        query = history.where(j.data["item_id"].as_string().in_(items), j.data["host"].as_string() == host)
        for row in c.execute(query.execution_options(yield_per=32)).mappings():
            run = voc.unpack(row)
            if _eligible(run):
                group = groups[_group(run)]
                group.setdefault(run["item_id"], run)
                if len(group) == len(items):
                    break
        best = max(groups.values(), key=len, default={})
        selected.extend(best[i] for i in items if i in best)
        cards.update((r["id"], _card(r)) for r in selected)
    for row in c.execute(history.limit(200).execution_options(yield_per=20)).mappings():
        run = voc.unpack(row)
        if _eligible(run):
            cards[run["id"]] = _card(run)
    return list(cards.values())


def _matches(row):
    """Count one mention per review and topic even when several clauses match."""
    found = {}
    for tag in row["analysis"]["tags"]:
        label = tag["label"]
        if re.search("未满足需求|改进建议|期望建议|用户期望", label):
            kind = "need"
        elif tag["dimension"] == "人群与场景":
            kind = "scene"
        elif tag["sentiment"] == "negative" and row["rating"] in voc.RATINGS["complaints"]:
            kind = "issue"
        else:
            continue
        found.setdefault((kind, label), tag["evidence"])
    return found


def _eligible_rows(c, runs, variant, start, end, *, keys=False, ordered=False):
    """Stream one report at a time. Shared review IDs must be excluded on *all* sides."""
    v = voc.REVIEWS.c
    for index, run in enumerate(runs):
        stamp = v.data["date"].as_string()
        columns = [v.review_id.label("id"), stamp.label("date")]
        if variant == "current":
            columns.extend(v.data[k].as_string().label(k) for k in ("item_id", "item_id_source"))
        query = select(*columns) if keys else select(v.data)
        query = query.where(v.job_id == run["id"], stamp >= (start or "0001-01-01"), stamp <= end)
        if ordered:
            query = query.order_by(stamp.desc(), v.ordinal)
        result = c.execute(query.execution_options(yield_per=100))
        for raw in (result.mappings() if keys else result.scalars()):
            row = voc.review_origin(raw, run["item_id"], legacy=True)
            if variant == "current" and voc.variant_group(row, run["item_id"]) != "current":
                continue
            yield index, row


def _stats():
    return dict(total=0, rated=0, bad=0, ai=0)


def _add(stats, row):
    stats["total"] += 1
    stats["rated"] += row["rating"] in range(1, 6)
    stats["bad"] += row["rating"] in (1, 2)
    stats["ai"] += row["analysis"]["method"] == "ai"


def _rate(stats):
    return {**stats, "rate": analysis.percentage(stats["bad"], stats["rated"])
            if stats["rated"] >= MIN_RATED else None}


def _periods(start, end):
    length = (end - start).days + 1
    count = min(length, 6)
    dates = [start + timedelta(days=i * length // count) for i in range(count+1)]
    return [dict(start=a.isoformat(), end=(b-timedelta(days=1)).isoformat()) for a,b in zip(dates, dates[1:])]


def _drill(q, n):
    kind, label = q.get("detail", ""), q.get("label", "")
    if kind not in ("", "bad", "issue", "scene", "need") or not isinstance(label, str) or len(label)>80:
        raise ValueError("请选择有效的评论证据。")
    index = int(q.get("index", -1))
    page = int(q.get("page", 1))
    period = int(q.get("period", -1))
    if not -1 <= index < n or not 1 <= page <= voc.MAX_REVIEWS or not -1 <= period < 6:
        raise ValueError("请检查证据页码或所选报告。")
    return kind, label, index, page, period


def _analyze(c, runs, filters, q):
    if len({_group(r) for r in runs}) != 1 or len({r["item_id"] for r in runs}) != len(runs):
        raise ValueError("请为不同商品选择同站点、同排序、同采集方式的报告。")
    end = min(voc._report_date(r.get("last_reviews_at") or r["created_at"]) for r in runs)
    days, method = filters["days"], filters["method"]
    start = (end - timedelta(days=int(days)-1)).isoformat() if days != "all" else ""
    # First pass retains only keys, not full reviews. Repeated IDs from variant
    # pools must be removed before the AI/rule filter, regardless of tag origin.
    inventory = Counter()
    first = end.isoformat()
    counts = [0] * len(runs)
    for i, row in _eligible_rows(c, runs, filters["variant"], start, end.isoformat(), keys=True):
        inventory[row["id"]] += 1
        counts[i] += 1
        first = min(first, row["date"])
    periods = _periods(date.fromisoformat(start or first), end)
    kind, label, index, page, period = _drill(q, len(runs))
    if period >= len(periods):
        raise ValueError("该时间段不存在，请重新选择。")
    aggregate = _stats()
    stats = [_stats() for _ in runs]
    points = [[_stats() for _ in periods] for _ in runs]
    topics = defaultdict(lambda: [Counter() for _ in runs])
    matches, rows = 0, []
    for i, raw in _eligible_rows(c, runs, filters["variant"], start, end.isoformat(), ordered=bool(kind)):
        if inventory[raw["id"]] > 1:
            continue
        row, = analysis.annotated([raw])
        if method != "all" and row["analysis"]["method"] != method:
            continue
        slot = next(k for k, p in enumerate(periods) if row["date"] <= p["end"])
        for group in (aggregate, stats[i], points[i][slot]):
            _add(group, row)
        labels = _matches(row)
        bad = row["rating"] in (1, 2)
        for key in labels:
            topics[key][i]["bad" if bad else "other"] += 1
        if (not kind or index not in (-1, i) or period not in (-1, slot)
                or not (bad if kind == "bad" else (kind, label) in labels)):
            continue
        if (page-1)*PAGE_SIZE <= matches < page*PAGE_SIZE:
            rows.append(dict(report=runs[i]["id"], item=runs[i]["item_id"], review_id=row["id"],
                             variant=row["item_id"], date=row["date"], rating=row["rating"],
                             title=row["title"], text=row["text"], method=row["analysis"]["method"],
                             quote=labels.get((kind, label), "")))
        matches += 1

    result = dict(issue=[], need=[], scene=[])
    for (category, topic), cells in topics.items():
        by_product = [x["bad"] + x["other"] for x in cells]
        low = sum(x["bad"] for x in cells)
        result[category].append(dict(label=topic, count=sum(by_product), bad=low,
                                     affected=sum(x > 0 for x in by_product),
                                     low_items=sum(x["bad"] > 0 for x in cells), by_product=by_product))
    for category, groups in result.items():
        if category == "issue":
            groups.sort(key=lambda x: (-x["low_items"], -x["bad"], -x["affected"], -x["count"], x["label"]))
        else:
            groups.sort(key=lambda x: (-x["affected"], -x["count"], x["label"]))
        # Custom AI tags can be unbounded across many reports.
        del groups[30:]
    for t in result["issue"]:
        t["actions"] = GUIDANCE.get(t["label"], (
            "对照原文核实触发条件，先用样机复现，再确定改良方案。",
            "补上适用范围、使用限制和相关实拍图。",
            "遇到该问题时如何确认原因并联系支持？"))
    products = [dict(**_card(run), **_rate(stats[i]), in_range=counts[i], trend=list(map(_rate, points[i])))
                for i, run in enumerate(runs)]
    return dict(products=products, start=start or first, end=end.isoformat(), periods=periods, min_rated=MIN_RATED,
                shared=sum(v > 1 for v in inventory.values()), summary=_rate(aggregate), **result,
                evidence=dict(total=matches, page=page, pages=(matches+PAGE_SIZE-1)//PAGE_SIZE, rows=rows))


def analyze(c, uid, q):
    ids, items = _ids(q.get("ids", [])), _ids(q.get("items", []))
    if items and (ids or any(not re.fullmatch("[0-9]{1,20}", item) for item in items)):
        raise ValueError("请选择有效的商品。")
    filters = _filters(q)
    runs = [voc.get(c, uid, rid) for rid in ids]
    if any(not _eligible(r) for r in runs):
        raise ValueError("请使用已有评论且当前未在采集或分析的报告。")
    data = {}
    if not q.get("detail"):
        data["catalog"] = _catalog(c, uid, items, q.get("site_host"), runs)
    selection = dict(ids=[r["id"] for r in runs], **filters)
    if len(runs) < 2:
        if q.get("detail"):
            raise ValueError("请先选择至少两件商品。")
        return dict(**data, selection=selection)
    study = _analyze(c, runs, filters, q)
    if q.get("detail"):
        return study["evidence"]
    return dict(**data, **study, selection=selection)


def build(c, uid, selection):
    """The assistant receives aggregates only. Never send review text or author data."""
    params = selection.get("selection")
    if selection.get("id") != "current" or not isinstance(params, dict):
        raise ValueError("请先选择对比报告。")
    ids = _ids(params.get("ids"))
    if len(ids) < 2:
        raise ValueError("请至少选择两件商品。")
    data = analyze(c, uid, dict(ids=ids, **_filters(params)))
    if not data["summary"]["total"]:
        raise ValueError("当前范围没有可引用的评论。")
    s = data["selection"]
    lines = [f'按评论发表日 {data["start"]} 至 {data["end"]}，{ctx.SITES[data["products"][0]["host"]]}，'
             + ("全部变体" if s["variant"]=="all" else "仅当前变体")
             + "，标签来源 " + {"all":"规则与已有 AI","rule":"规则","ai":"已有 AI"}[s["method"]],
             f'跨商品重复的 {data["shared"]} 个评论 ID 已从各方剔除。差评为 1–2 星，'
             f'不足 {MIN_RATED} 条有效评分不报告比率。样本不能代表全部买家。']
    for item in data["products"]:
        trend = "、".join(f'{p["end"]} {v["bad"]}/{v["rated"]}' for p,v in zip(data["periods"], item["trend"]))
        lines.append(f'{item["item_id"]} {ctx._safe(item["name"])} · 差评/有效评分 {item["bad"]}/{item["rated"]}，'
                     f'分段期末与差评/有效评分（0/0 表示无样本） {trend}')
    for category, title in (("issue","负面反馈（1–2、4–5 星）"),("scene","人群与场景"),("need","未满足需求")):
        lines.append(title + "，按上方商品顺序列出提及数，单条评论可命中多项")
        for t in data[category][:8]:
            lines.append(f'{ctx._safe(t["label"], 40)} · {t["by_product"]}，其中 {t["bad"]} 条差评')
    return dict(kind="voc-compare", id="current", selection=s, url="/voc-compare",
                label=f"多竞品 VOC · {len(ids)} 件商品", text="\n".join(lines)[:5000])
