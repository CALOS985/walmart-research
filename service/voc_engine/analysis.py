"""Transparent local heuristics and sample-based statistics (no API required)."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, timedelta

STOPWORDS = set("a an the and or of to in on for with from by it its this that these those is are was were be been being i me my we our you your he she they them their as at but so if not no very really just also too can could would should will do did does have has had all any some much more most than then when while after before out up down about into over only one two product item bought buy purchase purchased walmart review like get got use used using works work good great love nice best better happy satisfied recommend well little lot even now still".split())
RULE_VERSION = 2

# Each label is anchored in actual words. Sentiment is estimated per clause,
# so a complaint inside a five-star review is not automatically a positive reason.
TOPICS = [
    ("质量 / 耐用性", "功能价值", r"\b(broken|broke|break|defect\w*|damage\w*|durab\w*|quality|stopped|failed|failure|lasted|leak\w*|dent\w*|scratch\w*)\b|损坏|质量|故障|漏水|耐用|坏了"),
    ("性能 / 效果", "功能价值", r"\b(performance|cool\w*|cold|temperature|freez\w*|heat\w*|speed|power\w*|effective|capacity|function\w*)\b|性能|效果|制冷|温度|效率|速度|容量"),
    ("尺寸 / 规格", "功能价值", r"\b(size|small\w*|large\w*|dimension\w*|measure\w*|fit\w*|space|shelves|shelf|height|width|depth|specs|specifications)\b|尺寸|规格|大小|空间|层架"),
    ("易用 / 清洁", "功能价值", r"\b(easy|easier|difficult|hard to|simple|setup|set up|install\w*|clean\w*|convenient|instructions|control|button)\b|易用|方便|清洁|安装|操作|说明书"),
    ("外观 / 设计", "功能价值", r"\b(design|look\w*|appearance|beautiful|sleek|stylish|color|colour|light\w*|door|finish)\b|外观|设计|漂亮|颜色|门|灯光"),
    ("噪音 / 气味 / 触感", "体验价值", r"\b(nois\w*|loud|quiet|silent|sound|smell\w*|odor|odour|texture|soft|touch|vibrat\w*)\b|噪音|声音|安静|气味|触感|震动"),
    ("价格 / 性价比", "体验价值", r"\b(price|money|cost\w*|worth|value|expensive|cheap|affordable|budget)\b|价格|性价比|贵|便宜|值|钱"),
    ("物流 / 包装", "保障价值", r"\b(deliver\w*|ship\w*|packag\w*|arriv\w*|box|transit|courier)\b|物流|配送|包装|到货|快递"),
    ("售后 / 退换货", "保障价值", r"\b(return\w*|refund\w*|replac\w*|customer service|support|warranty|repair\w*)\b|售后|退货|换货|退款|客服|保修"),
    ("售前 / 信息准确性", "保障价值", r"\b(advertis\w*|description|misrepresent\w*|listing|seller|mislead\w*)\b|售前|描述|宣传|卖家|误导"),
    ("推荐 / 品牌", "体验价值", r"\b(recommend\w*|brand|love|satisfied|disappointed|regret)\b|推荐|品牌|满意|失望|后悔"),
]
SCENES = [
    ("家庭使用", r"\b(home|house|kitchen|family)\b|家庭|家用|厨房"),
    ("办公场景", r"\b(office|workplace|business|desk)\b|办公|公司"),
    ("聚会 / 娱乐", r"\b(party|parties|bar|entertain\w*|friends|garage|patio)\b|聚会|酒吧|朋友|车库"),
    ("礼物 / 送人", r"\b(gift|present|birthday|christmas)\b|礼物|生日|送人"),
    ("旅行 / 户外", r"\b(travel|camp\w*|outdoor|rv)\b|旅行|露营|户外"),
]
NEGATIVE = re.compile(r"\b(bad|poor|broken|broke|defect\w*|damage\w*|fail\w*|stopped|disappoint\w*|regret|terrible|horrible|waste|wrong|loud|noisy|leak\w*|return\w*|refund|expensive|slow|difficult|doesn't|didn't|don't|isn't|won't|can't|not|never|misrepresent\w*|mislead\w*|dent\w*)\b|不好|失望|坏了|问题|退货|噪音|不值|无法|不准|不制冷", re.I)
POSITIVE = re.compile(r"\b(great|good|love|perfect|excellent|amazing|easy|beautiful|quiet|sleek|steady|happy|satisfied|recommend|affordable|fast|on time|convenient|works|well|holds)\b|好用|满意|喜欢|安静|方便|推荐|漂亮", re.I)


def classify(review: dict) -> dict:
    tags = []
    text = review["title"] + ". " + review["text"]
    clauses = [c.strip() for c in re.split(
        r"[.!?;。！？；，\n]|(?<!\d),|,(?!\d)|\b(?:but|however|whereas)\b", text, flags=re.I
    ) if c.strip()]
    for label, dimension, pattern in TOPICS:
        matched = []
        for clause in clauses:
            if not re.search(pattern, clause, re.I):
                continue
            neg = bool(NEGATIVE.search(clause))
            # Common negation of a negative word: "not noisy", "no problems".
            if re.search(r"\b(not|no|never)\s+(very\s+|too\s+)?(noisy|loud|problem\w*|issue\w*|damage\w*)\b|没有问题|没有噪音", clause, re.I):
                neg = False
                sentiment = "positive"
            elif neg:
                sentiment = "negative"
            elif POSITIVE.search(clause):
                sentiment = "positive"
            else:
                sentiment = "neutral"
            if not any(t["sentiment"] == sentiment for t in matched):
                matched.append({"label": label, "dimension": dimension, "sentiment": sentiment,
                                "evidence": clause[:350], "method": "rule"})
        tags.extend([t for t in matched if t["sentiment"] != "neutral"] or matched[:1])
    for label, pattern in SCENES:
        clause = next((c for c in clauses if re.search(pattern, c, re.I)), None)
        if clause:
            tags.append({"label": label, "dimension": "人群与场景", "sentiment": "neutral", "evidence": clause[:350], "method": "rule"})
    for label, pattern in [("购买动机", r"\b(needed|wanted|bought.*for|purchased.*for)\b|为了|需要|购买原因"),
                           ("未满足需求 / 改进建议", r"\b(wish|should|could be|would be better|expected)\b|希望|建议|期待|改进")]:
        clause = next((c for c in clauses if re.search(pattern, c, re.I)), None)
        if clause:
            tags.append({"label": label, "dimension": "人群与场景", "sentiment": "neutral", "evidence": clause[:350], "method": "rule"})
    return {"tags": tags, "method": "rule", "rule_version": RULE_VERSION}


def annotated(rows: list[dict]) -> list[dict]:
    result = []
    for row in rows:
        current = row.get("analysis")
        if not current or (current["method"] == "rule" and current.get("rule_version") != RULE_VERSION):
            row = {**row, "analysis": classify(row)}
        result.append(row)
    return result


def matching_tags(review, label="", sentiment=""):
    return (tag for tag in review["analysis"]["tags"]
            if (not label or tag["label"] == label)
            and (not sentiment or (tag["sentiment"] == sentiment and tag["dimension"] != "人群与场景")))


def words(rows: list[dict], excluded: str = "") -> dict:
    stop = STOPWORDS | {x.strip().lower() for x in re.split(r"[,，\s]+", excluded) if x.strip()}
    def count(subset, phrase=False):
        counter = Counter()
        for r in subset:
            # Use review body once; don't count the title again.
            tokens = re.findall(r"[a-z]+(?:'[a-z]+)?|[\u4e00-\u9fff]{2,6}", r["text"].lower())
            if phrase:
                counter.update(a + " " + b for a, b in zip(tokens, tokens[1:]) if a not in stop and b not in stop and len(a) > 1 and len(b) > 1)
            else:
                counter.update(t for t in tokens if t not in stop and len(t) > 1)
        return [{"word": w, "count": n} for w, n in counter.most_common(50)]
    return {"all": count(rows), "negative": count([r for r in rows if r["rating"] in (1, 2)]),
            "positive": count([r for r in rows if r["rating"] in (4, 5)]), "phrases": count(rows, True)}


def percentage(a, b):
    return round(a * 100 / b, 1) if b else None


def summary(rows: list[dict], meta: dict, excluded: str = "", today: date | None = None) -> dict:
    today = today or date.today()
    rows = annotated(rows)
    rated = [r for r in rows if r["rating"] in range(1, 6)]
    bad = [r for r in rated if r["rating"] <= 2]
    good = [r for r in rated if r["rating"] >= 4]
    start = today - timedelta(days=29)
    recent = [r for r in rated if r["date"] and start.isoformat() <= r["date"] <= today.isoformat()]
    recent_bad = [r for r in recent if r["rating"] <= 2]
    dates = sorted(r["date"] for r in rows if r["date"])
    known_verified = [r for r in rows if r["verified"] is not None]
    known_media = [r for r in rows if r["has_media"] is not None]
    metrics = {"count": len(rows), "rated": len(rated), "invalid_rating": len(rows) - len(rated),
               "average": round(sum(r["rating"] for r in rated) / len(rated), 2) if rated else None,
               "bad": len(bad), "good": len(good), "neutral": sum(r["rating"] == 3 for r in rated),
               "bad_rate": percentage(len(bad), len(rated)), "good_rate": percentage(len(good), len(rated)),
               "recent_count": len(recent), "recent_bad_rate": percentage(len(recent_bad), len(recent)),
               "verified": sum(r["verified"] is True for r in rows), "verified_known": len(known_verified),
               "verified_rate": percentage(sum(r["verified"] is True for r in rows), len(known_verified)),
               "media": sum(r["has_media"] is True for r in rows), "media_known": len(known_media),
               "media_rate": percentage(sum(r["has_media"] is True for r in rows), len(known_media)),
               "date_start": dates[0] if dates else None, "date_end": dates[-1] if dates else None,
               "missing_dates": sum(not r["date"] for r in rows), "as_of": today.isoformat(),
               "ai_count": sum(r["analysis"].get("method") == "ai" for r in rows)}
    stars = [{"star": i, "count": sum(r["rating"] == i for r in rated),
              "percent": percentage(sum(r["rating"] == i for r in rated), len(rated))} for i in range(5, 0, -1)]
    months = defaultdict(list)
    for r in rated:
        if r["date"]:
            months[r["date"][:7]].append(r)
    trend = [{"month": m, "count": len(rs), "average": round(sum(r["rating"] for r in rs) / len(rs), 2),
              "bad_rate": percentage(sum(r["rating"] <= 2 for r in rs), len(rs))} for m, rs in sorted(months.items())]
    def reasons(subset, sentiment):
        buckets = defaultdict(list)
        unmatched = 0
        for r in subset:
            found = set()
            for t in matching_tags(r, sentiment=sentiment):
                if t["label"] not in found:
                    buckets[t["label"]].append({"review_id": r["id"], "text": t["evidence"], "rating": r["rating"]})
                    found.add(t["label"])
            unmatched += not found
        return {"items": [{"label": k, "count": len(v), "percent": percentage(len(v), len(subset)), "examples": v[:3]}
                           for k, v in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
                "denominator": len(subset), "unmatched": unmatched}
    negative = reasons(bad, "negative")
    positive = reasons(good, "positive")
    high_star_complaints = reasons(good, "negative")
    high_star_complaints["count"] = len(good) - high_star_complaints["unmatched"]
    dimensions = []
    for dim in ("人群与场景", "功能价值", "保障价值", "体验价值"):
        counts = Counter()
        for r in rows:
            counts.update(set(t["label"] for t in r["analysis"]["tags"] if t["dimension"] == dim))
        dimensions.append({"dimension": dim, "items": [{"label": k, "count": n} for k, n in counts.most_common(8)]})
    risks = []
    if meta.get("filtered_sample"):
        risks.append({"level": "info", "text": "统计以当前筛选范围为准，网站评论总数对应原任务。"})
    elif meta.get("status") != "completed" or meta.get("completion") != "all_pages":
        risks.append({"level": "info", "text": "当前为部分采集或导入样本，所有分析仅代表已保存评论。"})
    if len(rated) < 30:
        risks.append({"level": "info", "text": "有效评分样本少于 30 条，比例容易波动。"})
    if recent and len(recent) < 10:
        risks.append({"level": "info", "text": "近 30 天样本少于 10 条，近期差评率仅供观察。"})
    if len(recent) >= 10 and metrics["recent_bad_rate"] > (metrics["bad_rate"] or 0) + 5:
        risks.append({"level": "warning", "text": f"近 30 天差评率 {metrics['recent_bad_rate']}%，高于整体 {metrics['bad_rate']}%。"})
    if metrics["bad_rate"] is not None and metrics["bad_rate"] >= 15:
        risks.append({"level": "warning", "text": f"样本差评率达到 {metrics['bad_rate']}%，建议优先复核负面反馈。"})
    if negative["items"]:
        top = negative["items"][0]
        risks.append({"level": "warning", "text": f"差评主要涉及“{top['label']}”：{top['count']} 条，占差评样本 {top['percent']}%；请结合证据原文判断。"})
    if metrics["verified_rate"] is not None and metrics["verified_rate"] < 30:
        risks.append({"level": "info", "text": f"有已知徽章状态的评论中，验证购买占 {metrics['verified_rate']}%；不能仅凭徽章推断评论真伪。"})
    variants = Counter(r.get("item_id") for r in rows if r.get("item_id"))
    if meta.get("shared_variant_reviews") or len(variants) > 1:
        risks.append({"level": "info", "text": "网站评论包含多个 Item ID / 商品变体；可在评论明细查看对应变体。"})
    if metrics["missing_dates"]:
        risks.append({"level": "info", "text": f"{metrics['missing_dates']} 条评论日期缺失或无法解析，未计入时间趋势。"})
    if not meta.get("filtered_sample") and meta.get("total_text") and meta.get("completion") == "all_pages" and int(meta["total_text"]) != len(rows):
        risks.append({"level": "info", "text": f"已遍历全部分页，但唯一评论数 {len(rows)} 与网站文字评论数 {meta['total_text']} 不一致；请复核动态增删、重复或变体差异。"})
    return {"metrics": metrics, "stars": stars, "trend": trend, "negative": negative,
            "positive": positive, "high_star_complaints": high_star_complaints,
            "dimensions": dimensions, "words": words(rows, excluded), "risks": risks}
