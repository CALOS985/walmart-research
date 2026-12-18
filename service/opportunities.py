"""Read-only opportunity signals from comparable, account-owned saved samples."""
from collections import Counter, defaultdict
from statistics import median
import re

from fastapi import HTTPException
from sqlalchemy import String, cast, func, select

from . import agent_context as ctx, compare, database as db, research as r, top100, voc

HISTORY = 30
DAYS = ("7", "30", "90", "180", "365", "all")
RULES = [
    "当前位次（30 分） · 前 3 名得 30 分，第 4–10、11–20、21–50、51–100 名依次得 24、16、8、3 分。",
    "排名动量（25 分） · 较上次上升得 10 分，连续上升至少 2 次得 25 分。断档重新计算。",
    "低评高排（20 分） · 排名前 20 且文字评论数不超过 100 条和样本中位数中的较小值。至少需 5 件有评论数，缺失不得分。",
    "新晋上榜（15 分） · 本组样本中此前未上榜，近 3 次才首次进入前 100，得 8 分。上榜后每次均上升且至少提升一次，记为新品增长，得 15 分。",
    "高价稳位（10 分） · 至少 5 件有价格，当前价高于中位数，近 3 次均在前 20 且名次极差不超过 3 名。",
    "可信度看商品出现次数与覆盖率。至少 5 次且覆盖 80% 为高，至少 3 次且覆盖 50% 为中，其余为低。首次出现仅指所选样本，不能推定实际上架时间。",
    "分组涵盖至多 1000 个关键词分组和最近 500 次完整榜单。每组取最近 30 次不同时间的完整快照，只分析最近一次前 100 名。价格和文字评论中位数仅统计有值商品。品牌占比取前 20 名中第一品牌件数除以已知品牌的商品件数，至少需 5 件且覆盖半数。",
    "改良机会取同站点最新 VOC 报告的前 200 条评论中，日期在范围内的 1–2 星负面标签。同条同主题计一次，至少两个商品出现才标记，不参与评分。报告可能包含多个变体。",
    "各项分数相加，缺少证据的项计 0 分，原始缺失指标留空。评分用于安排调研顺序，不代表销量或成功概率。",
]


def _catalog(c, uid, anchor, kind):
    """Resolve the exact same user-owned group as the comparison view."""
    current, indexed, choices = compare._groups(c, uid, anchor)
    if anchor and kind and current[0] != kind:
        raise ValueError("来源和快照不匹配。")
    by_id = {record["id"]: (key, record) for key, record in indexed.items()}
    groups = []
    selected = key = None
    for choice in choices:
        run_id = choice["id"]
        scope, row = by_id[run_id]
        name = row["name"] or (top100.listing_name(scope[1]) if scope[0] == "top100" else "未命名")
        group = dict(choice, run_id=run_id, name=name)
        for field in ("zip", "sort"):
            if group[field] == "unknown":
                group[field] = None
        groups.append(group)
        if selected is None and (scope == current if anchor else not kind or scope[0] == kind):
            selected, key = group, scope
    return groups, selected, key


def _readings(c, uid, group, runs):
    """Latest ranking supplies the cohort. Do not backfill missing values from other runs."""
    latest = runs[-1][1]
    ids = [rid for at, rid in runs]
    keyword = group["kind"] == "keyword"
    if keyword:
        o = db.observations.c
        owner = cast(o.owner_id, String) if c.dialect.name == "sqlite" else o.owner_id
        query = select(o.run_id, o.item_id, o.organic_rank, o.price, o.review_count).where(
            owner == uid, o.organic_rank.between(1, 100))
        meta = o.snapshot_meta
        info = (o.rating, meta["name"].as_string(), meta["image"].as_string(), meta["brand"].as_string())
    else:
        # The parent run IDs were scoped by owner in _catalog. The generic 'reviews'
        # number on the listing can include ratings without text, so leave it blank.
        o = db.top100_items.c
        query = select(o.run_id, o.item_id, o.rank, o.data["price"].as_float(), None).where(
            o.rank.between(1, 100))
        info = (o.data["rating"].as_float(), o.data["title"].as_string(),
                o.data["image"].as_string(), o.data["brand"].as_string())
    items, points = {}, {}
    for rid, iid, rank, price, reviews, rating, name, image, brand in c.execute(
            query.add_columns(*info).where(o.run_id == latest)):
        items[iid] = dict(item_id=iid, name=(name or iid)[:300], image=top100.image_url(image),
                          brand=(brand or "").strip()[:100], rating=rating, rank=rank, price=price,
                          review_count=reviews)
        points[rid, iid] = rank, price, reviews
    if items and len(ids) > 1:
        history = query.where(o.run_id.in_(ids[:-1]), o.item_id.in_(list(items)))
        for rid, iid, rank, price, reviews in c.execute(history):
            points[rid, iid] = rank, price, reviews
    for iid, item in items.items():
        trend = []
        for at, rid in runs:
            rank, price, reviews = points.get((rid, iid), (None, None, None))
            trend.append(dict(at=at, run_id=rid, rank=rank, price=price, review_count=reviews))
        item["trend"] = trend
    return sorted(items.values(), key=lambda x: (x["rank"], x["item_id"]))


def _themes(c, uid, host, items, period):
    """Count only stored 1–2 star negative themes, deduplicated within each review."""
    if not items:
        return []
    j, v = db.voc_jobs.c, db.voc_reviews.c
    iid = j.data["item_id"].as_string()
    number = func.row_number().over(partition_by=iid, order_by=(j.created_at.desc(), j.id.desc()))
    jobs = (select(j.id, iid.label("iid"), number.label("n"))
            .where(j.owner_id == uid, iid.in_([i["item_id"] for i in items]),
                   j.status.not_in(voc.ACTIVE), j.data["host"].as_string() == host,
                   j.data["count"].as_integer() > 0).subquery())
    query = (select(jobs.c.iid, v.data["analysis"]["tags"])
             .select_from(jobs.join(db.voc_reviews, jobs.c.id == v.job_id))
             .where(jobs.c.n == 1, v.ordinal <= 200, v.data["rating"].as_integer().in_((1, 2)),
                    *period.reviews(v.data["date"].as_string())))
    per_item = defaultdict(Counter)
    for item_id, tags in c.execute(query):
        per_item[item_id].update({ctx._safe(tag["label"], 40) for tag in (tags or [])
                                  if tag.get("label") and tag.get("sentiment") == "negative"
                                  and tag.get("dimension") != "人群与场景"})
    products, counts = Counter(), Counter()
    for item in items:
        own = per_item[item["item_id"]]
        products.update(own.keys())
        counts.update(own)
        item["issues"] = [dict(label=k, count=n) for k, n in sorted(own.items(), key=lambda x: (-x[1], x[0]))]
    shared = [k for k in sorted(products, key=lambda k: (-products[k], -counts[k], k)) if products[k] > 1]
    return [dict(label=k, items=products[k], count=counts[k]) for k in shared]


def _market(items, issues):
    prices = [i["price"] for i in items if i["price"] is not None]
    reviews = [i["review_count"] for i in items if i["review_count"] is not None]
    head = [i["brand"] for i in items if i["rank"] <= 20]
    brands = Counter(b.casefold() for b in head if b)
    known = sum(brands.values())
    top_brand = top_share = None
    if known >= 5 and known * 2 >= len(head):
        key, count = brands.most_common(1)[0]
        top_brand = next(b for b in head if b.casefold() == key)
        top_share = round(count * 100 / known, 1)
    return dict(median_price=round(median(prices), 2) if prices else None,
                median_reviews=median(reviews) if reviews else None,
                top_share=top_share, top_brand=top_brand, top_size=len(head), brand_samples=known,
                price_samples=len(prices), review_samples=len(reviews), issues=issues)


def _score(item, market):
    trend = item["trend"]
    ranks = [point["rank"] for point in trend]
    rank = ranks[-1]
    previous = ranks[-2] if len(ranks) > 1 else None
    first = next(i for i, n in enumerate(ranks) if n is not None)
    samples = sum(n is not None for n in ranks)
    streak = 0
    for before, after in zip(ranks[-2::-1], ranks[::-1]):
        if before is None or before <= after:
            break
        streak += 1
    new = first > 0 and len(ranks) - first <= 3
    growth = new and streak > 0 and streak == len(ranks) - first - 1
    confidence = ("高" if samples >= 5 and samples >= .8 * len(ranks)
                  else "中" if samples >= 3 and samples >= .5 * len(ranks) else "低")
    item.update(streak=streak, is_new=new, samples=samples, confidence=confidence, first_at=trend[first]["at"],
                first_rank=ranks[first], rank_delta=previous - rank if previous is not None else None)

    factors, tags = [], []

    def add(label, points, cap, reason):
        factors.append(dict(label=label, points=points, max=cap, reason=reason))

    points = next(p for limit, p in [(3, 30), (10, 24), (20, 16), (50, 8), (100, 3)] if rank <= limit)
    add("当前位次", points, 30, f"本次排名第 {rank}。")
    if streak >= 2:
        tags.append("连续上升")
    add("排名动量", 25 if streak >= 2 else 10 if streak else 0, 25,
        "缺少上一次可比排名。" if previous is None else
        f"第 {previous} → {rank} 名，连续上升 {streak} 次。")
    reviews = item["review_count"]
    if reviews is None or market["review_samples"] < 5:
        add("低评高排", 0, 20, "没有文字评论数。" if reviews is None else "可比较的文字评论数不足 5 件。")
    else:
        threshold = min(100, market["median_reviews"])
        low = rank <= 20 and reviews <= threshold
        if low:
            tags.append("低评高排")
        add("低评高排", 20 if low else 0, 20, f"文字评论 {reviews} 条，门槛 ≤{threshold:g} 条且排名前 20。")
    if new:
        tags.append("新晋上榜")
    if growth:
        tags.append("新品增长")
    add("新晋上榜", 15 if growth else 8 if new else 0, 15,
        f"样本内初见第 {ranks[first]} 名，随后连续上升 {streak} 次。" if growth else
        "近 3 次首次入榜，尚未持续提升。" if new else "未观测到近期首次进入前 100 名。")
    price = item["price"]
    if price is None or market["price_samples"] < 5:
        add("高价稳位", 0, 10, "无当前价格。" if price is None else "可比较的价格不足 5 件。")
    else:
        recent = ranks[-3:]
        stable = (len(recent) == 3 and None not in recent and max(recent) <= 20 and max(recent) - min(recent) <= 3)
        premium = price > market["median_price"] and stable
        if premium:
            tags.append("高价稳位")
        add("高价稳位", 10 if premium else 0, 10,
            f"当前 {ctx._price(price)}，中位数 {ctx._price(market['median_price'])}。"
            + ("近 3 次排名稳定在前 20。" if stable else "近 3 次未满足稳位条件或样本不足。"))
    shared = {i["label"] for i in market["issues"]}
    if any(issue["label"] in shared for issue in item["issues"]):
        tags.append("改良机会")
    item.update(score=sum(f["points"] for f in factors), factors=factors, tags=tags)


def analyze(c, uid, q):
    """Use run_id as an owned group anchor. A changed source invalidates an AI preview."""
    days = str(q.get("days", "30"))
    kind = q.get("kind", "")
    anchor = q.get("run_id", "")
    if days not in DAYS or kind not in ("", "keyword", "top100"):
        raise ValueError("请选择有效的来源和时间范围。")
    if not isinstance(anchor, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,36}", anchor):
        raise ValueError("快照编号无效。")
    period = ctx.Evidence(None if days == "all" else int(days))
    notes = []
    groups, group, key = _catalog(c, uid, anchor, kind)
    runs, rows, issues = [], [], []
    if group:
        samples, capped = compare._samples(c, uid, key, period.bounds)
        # Keep the last snapshot per instant so duplicate imports cannot add momentum.
        runs = list({s["at"]: s["id"] for s in samples}.items())
        if not runs:
            notes.append("所选日期内没有完整快照，可扩大时间范围。")
        elif not group["zip"] or not group["sort"]:
            notes.append("邮编或排序未确认，只分析最新一次，不计算跨次变化。")
            runs = runs[-1:]
        elif len(runs) == 1:
            notes.append("仅有一次完整快照，暂无法判断增长趋势和首次入榜。")
        elif capped or len(runs) > HISTORY:
            notes.append(f"历史记录较多，仅分析最近 {HISTORY} 次不同时间的完整快照。")
        runs = runs[-HISTORY:]
        if runs:
            rows = _readings(c, uid, group, runs)
            issues = _themes(c, uid, group["site_host"], rows, period)
            if not rows:
                notes.append("最新快照缺少符合条件的排名。")
            if group["kind"] == "top100":
                notes.append("TOP100 的评分与评论合计不等于文字评论数，低评高排项不计分。")
    else:
        notes.append("暂无完整快照，请先采集关键词或 TOP100 榜单。")
    market = _market(rows, issues)
    for row in rows:
        _score(row, market)
    rows.sort(key=lambda i: (-i["score"], i["rank"], i["item_id"]))
    if market["top_share"] is not None and market["brand_samples"] >= 10 and market["top_share"] <= 20:
        notes.append("前 20 名中第一品牌占已知品牌商品的比例不超过 20%，品牌较分散。请结合评论门槛判断竞争强度。")
    return dict(groups=groups, group=group, days=days, samples=len(runs),
                notes=notes, rules=RULES, market=market, items=rows,
                rank_label="榜单排名" if (key[0] if key else kind) == "top100" else "自然排名")


def build(c, uid, selection):
    q = selection.get("selection")
    if (not isinstance(q, dict) or selection.get("id") != "current" or not q.get("run_id")
            or q.get("kind") not in ("keyword", "top100")):
        raise ValueError("请选择要引用的选品分组。")
    ids = q.get("ids", [])
    if not isinstance(ids, list) or len(ids) > 5 or any(not isinstance(i, str) for i in ids):
        raise ValueError("请选择至多 5 件商品。")
    ids = [r.item_id(i) for i in ids]
    if len(ids) != len(set(ids)):
        raise ValueError("请勿重复引用商品。")
    data = analyze(c, uid, q)
    group = data["group"]
    pool = {i["item_id"]: i for i in data["items"]}
    ids = ids or list(pool)[:5]
    if not ids or any(i not in pool for i in ids):
        raise HTTPException(404, "所选商品不在当前选品样本内，请重新选择。")
    params = dict(kind=group["kind"], run_id=group["run_id"], days=data["days"], ids=ids)
    label = "选品机会 · " + ctx._safe(group["name"], 60)
    window = f"近 {data['days']} 天" if data["days"] != "all" else "全部时间"
    market = data["market"]
    lines = [ctx._safe(group["label"], 280),
             f"{window} · 北京时间 · 最近 {ctx._date(group['at'])}，共 {data['samples']} 次完整快照，"
             f"本期前 100 有 {len(pool)} 件商品。采用{data['rank_label']}，名次越小越靠前。",
             f"样本价格中位数 {ctx._price(market['median_price'])}，文字评论中位数 {ctx._value(market['median_reviews'])} 条。",
             "评分只用于安排调研顺序，不能推定销量或成功率。首次出现限本组样本，与上架时间无关。缺失值用 — 表示。",
             *data["notes"]]
    for iid in ids:
        item = pool[iid]
        lines.extend([
            f"商品 {iid} · {ctx._safe(item['name'])} · {item['score']}/100，可信度{item['confidence']}，"
            f"出现 {item['samples']} 次，{ctx._date(item['first_at'])} 初见第 {item['first_rank']} 名。",
            f"现第 {item['rank']} 名，较上次上升名次 {ctx._value(item['rank_delta'])}，"
            f"价格 {ctx._price(item['price'])}，文字评论 {ctx._value(item['review_count'])} 条，评分 {ctx._value(item['rating'])}。",
            "标签 " + ("、".join(item["tags"]) or "无"),
            " ".join(f"{f['label']} {f['points']}/{f['max']} {f['reason']}" for f in item["factors"]),
            "最近 10 次排名（从早到晚） " + " → ".join(str(ctx._value(p["rank"])) for p in item["trend"][-10:]),
        ])
        if item["issues"]:
            lines.append("VOC 差评标签（可能含变体） " + "、".join(
                f"{i['label']} {i['count']} 条" for i in item["issues"][:3]))
    return dict(kind="opportunities", id="current", selection=params, label=label, url="/opportunities",
                text="\n".join(lines)[:5000])
