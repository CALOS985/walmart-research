"""Account-owned VOC collection, resumable checkpoints, and review analysis."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, update

from . import browser, database as db, research
from .auth import now
from .voc_engine import analysis, extract

JOBS, REVIEWS = db.voc_jobs, db.voc_reviews
ACTIVE = ("queued", "running", "verifying")
RESUMABLE = ("paused", "verifying", "stopped", "failed", "limited")
SORTS = ("submission-desc", "relevancy")
MAX_REVIEWS = 20000
MAX_PAGES = 10000
LEASE = 120
VARIANTS = {"all": "全部评论", "current": "仅当前变体", "other": "其他变体", "unknown": "归属未知"}
RATINGS = {"bad": (1, 2), "good": (4, 5), "complaints": (1, 2, 4, 5),
           "none": (0,), **{str(i): (i,) for i in range(1, 6)}}


def label_date():
    return datetime.now(timezone(timedelta(hours=8))).date()


def source(value, host=None):
    if not isinstance(value, str) or len(value) > 1000:
        raise ValueError("请输入 Item ID 或 Walmart 商品链接。")
    value = value.strip()
    if "://" in value:
        url = urlsplit(value)
        match = re.fullmatch(r"/(?:ip/(?:[^/]+/)?|reviews/product/)([0-9]{1,20})/?", url.path)
        if url.scheme != "https" or url.netloc not in [*research.HOSTS, "walmart.com"] or not match:
            raise ValueError("请输入 Walmart 的 HTTPS 商品或评论链接。")
        return match[1], "www.walmart.com" if url.netloc == "walmart.com" else url.netloc
    if host not in research.HOSTS:
        raise ValueError("请选择 Walmart 商业站或消费者站。")
    return research.item_id(value), host


def unpack(row):
    return {**row["data"], "id": row["id"], "status": row["status"], "created_at": row["created_at"]}


def get(c, uid, rid):
    return unpack(research.owned(c, JOBS, uid, JOBS.c.id == rid))


def save(c, uid, run):
    data = {k: v for k, v in run.items() if k not in {"id", "status", "created_at"}}
    c.execute(update(JOBS).where(JOBS.c.id == run["id"], JOBS.c.owner_id == uid)
              .values(status=run["status"], data=data))


def public(run):
    result = {k: v for k, v in run.items() if k not in
              {"client", "lease_until", "fingerprints", "segment_start", "ai_token", "ai_until", "topic_checks"}}
    if result.get("ai_status") == "running" and run.get("ai_until", 0) < time.time():
        result.update(ai_status="failed", ai_message="上一轮 AI 分析已中断。可继续分析剩余评论。")
    return result


def recent(c, uid, item_id=None, host=None):
    history = (select(JOBS).where(JOBS.c.owner_id == uid)
               .order_by(JOBS.c.created_at.desc(), JOBS.c.id.desc()))
    jobs = [public(unpack(row)) for row in c.execute(history.limit(60)).mappings()]
    if item_id is not None:
        item_id, host = source(item_id, host)
        if not any(j["item_id"] == item_id and j["host"] == host and j["count"] for j in jobs):
            data = JOBS.c.data
            older = c.execute(history.where(data["item_id"].as_string() == item_id,
                data["host"].as_string() == host, data["count"].as_integer() > 0).limit(1)).mappings().first()
            if older:
                jobs.append(public(unpack(older)))
    return jobs


def rows(c, run):
    stored = c.execute(select(REVIEWS.c.data).where(REVIEWS.c.job_id == run["id"])
                       .order_by(REVIEWS.c.ordinal)).scalars()
    return analysis.annotated([review_origin(row, run["item_id"], legacy=True) for row in stored])


def review_origin(row, item_id, legacy=False):
    observed = str(row.get("item_id") or "")
    origin = row.get("item_id_source")
    if origin not in ("reported", "unknown", "legacy"):
        origin = "legacy" if legacy and observed == item_id else "reported"
    if origin == "reported" and not re.fullmatch(r"[0-9]{1,20}", observed):
        origin = "unknown"
    return {**row, "item_id": observed if origin == "reported" else "", "item_id_source": origin}


def variant_group(row, item_id):
    if not row["item_id"]:
        return "unknown"
    return "current" if row["item_id"] == item_id else "other"


def variant_scope(query):
    variant = query.get("variant") or "all"
    if not isinstance(variant, str) or variant not in VARIANTS:
        raise ValueError("评论变体筛选无效。")
    return variant


def select_reviews(reviews, item_id, query):
    variant = variant_scope(query)
    star = query.get("star", "")
    if star and star not in RATINGS:
        raise ValueError("评分筛选无效。")
    text = query.get("q", "").strip().casefold()[:160]
    tag = query.get("tag", "")[:80]
    sentiment = query.get("sentiment", "")
    if sentiment and sentiment not in ("positive", "negative", "neutral"):
        raise ValueError("评论情感筛选无效。")
    method = query.get("method", "")
    if method not in ("", "rule", "ai"):
        raise ValueError("请选择有效的标签来源。")
    verified = query.get("verified", "")
    start, end = query.get("from", ""), query.get("to", "")
    return [
        row for row in reviews
        if (variant == "all" or variant_group(row, item_id) == variant)
        and (not star or row["rating"] in RATINGS[star])
        and (not method or row["analysis"]["method"] == method)
        and (not verified or {"yes": True, "no": False, "unknown": None}.get(verified) is row["verified"])
        and (not start or row["date"] >= start)
        and (not end or 0 < len(row["date"]) and row["date"] <= end)
        and (not text or text in (row["title"] + " " + row["text"] + " " + row["author"]).casefold())
        and (not (tag or sentiment) or any(analysis.matching_tags(row, tag, sentiment)))
    ]


def topic_revisions(reviews):
    """Only invalidate the checks whose supporting comments or labels have changed."""
    digests = {}
    for row in reviews:
        if row["rating"] not in RATINGS["complaints"]:
            continue
        for tag in analysis.matching_tags(row, sentiment="negative"):
            label = tag["label"]
            if label not in digests:
                digests[label] = hashlib.sha256()
            evidence = [row["id"], row["rating"], row["analysis"]["method"], tag["evidence"]]
            digests[label].update(json.dumps(evidence, ensure_ascii=False).encode("utf-8"))
    return {label: digest.hexdigest() for label, digest in digests.items()}


def reviewed_topics(run, variant, revisions):
    checks = run.get("topic_checks", {}).get(variant, {})
    return [label for label, revision in revisions.items() if checks.get(label) == revision]


def review_topic(c, uid, rid, payload):
    run = get(c, uid, rid)
    variant = variant_scope(payload)
    label, reviewed = payload.get("label"), payload.get("reviewed")
    if not isinstance(label, str) or not label or type(reviewed) is not bool:
        raise ValueError("请选择要复核的问题。")
    items = select_reviews(rows(c, run), run["item_id"], {"variant": variant})
    revisions = topic_revisions(items)
    if label not in revisions or payload.get("revision") != revisions[label]:
        raise HTTPException(409, "评论证据已变化，请刷新报告后重新复核。")
    checks = set(reviewed_topics(run, variant, revisions))
    if reviewed:
        checks.add(label)
    else:
        checks.discard(label)
    run.setdefault("topic_checks", {})[variant] = {key: revisions[key] for key in sorted(checks)}
    save(c, uid, run)
    return {"reviewed_topics": sorted(checks)}


def report(c, uid, rid, query=None):
    run = get(c, uid, rid)
    reviews = rows(c, run)
    variant = variant_scope(query or {})
    counts = dict(all=len(reviews), current=0, other=0, unknown=0)
    for row in reviews:
        counts[variant_group(row, run["item_id"])] += 1
    filtered = select_reviews(reviews, run["item_id"], {"variant": variant})
    revisions = topic_revisions(filtered)
    meta = {**run, "filtered_sample": variant != "all"}
    return {**public(run), "variant_counts": counts, "variant_scope": variant,
            "topic_revisions": revisions, "reviewed_topics": reviewed_topics(run, variant, revisions),
            "analysis": analysis.summary(filtered, meta, run["stopwords"], today=label_date())}


CHANGE_MINIMUM = 10
CHANGE_PAGE_SIZE = 5
BEIJING = timezone(timedelta(hours=8))


def _report_date(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(BEIJING).date()


def _earlier_reviews(c, uid, run, variant):
    """Find the last collection and the IDs seen in *any* matching prior job.

    Read keys, times and variant metadata only. An old job resumed tomorrow
    must not change what was first seen in a report opened today.
    """
    j, v = JOBS.c, REVIEWS.c
    observed = func.coalesce(v.data["observed_at"].as_string(), j.created_at)
    filters = [j.owner_id == uid, j.data["host"].as_string() == run["host"],
               j.data["item_id"].as_string() == run["item_id"],
               j.created_at < run["created_at"], observed < run["created_at"]]
    if variant != "all":
        # Same legacy convention as review_origin(): a legacy copy of the
        # queried Item ID cannot prove that the reviewer saw that variant.
        item = func.coalesce(v.data["item_id"].as_string(), "")
        origin = func.coalesce(v.data["item_id_source"].as_string(), "")
        reported = and_(item != "", or_(origin == "reported",
            and_(origin.not_in(("legacy", "unknown")), item != run["item_id"])))
        filters.append({"current": and_(reported, item == run["item_id"]),
                        "other": and_(reported, item != run["item_id"]), "unknown": ~reported}[variant])
    joined = JOBS.join(REVIEWS, j.id == v.job_id)
    last = c.scalar(select(func.max(observed)).select_from(joined).where(*filters))
    if not last:
        return None, set()
    current = REVIEWS.alias("current_reviews")
    # Bound the result to the current job, even for long account histories.
    ids = select(current.c.review_id).where(current.c.job_id == run["id"]).correlate(None)
    query = select(v.review_id).select_from(joined).where(*filters, v.review_id.in_(ids)).distinct()
    return last, set(c.scalars(query))


def _low_stars(items):
    return [row for row in items if row["rating"] in RATINGS["bad"]]


def _change_sample(items, method):
    bad = _low_stars(items)
    ai = sum(row["analysis"]["method"] == "ai" for row in bad)
    analyzed = [row for row in bad if row["analysis"]["method"] == method]
    labels = {}
    for row in analyzed:
        # A review can mention multiple aspects but is counted only once per aspect.
        for label in {tag["label"] for tag in analysis.matching_tags(row, sentiment="negative")}:
            labels[label] = labels.get(label, 0) + 1
    stats = dict(total=len(items), bad=len(bad), ai=ai, rule=len(bad)-ai,
                 coverage=analysis.percentage(ai, len(bad)), analyzed=len(analyzed))
    return stats, labels, analyzed


def changes(c, uid, rid, query):
    """On-demand review comparison. Uses only labels already saved in this account."""
    run = get(c, uid, rid)
    variant = variant_scope(query)
    window, method = query.get("window", ""), query.get("method", "")
    topic, side = query.get("topic", ""), query.get("side", "current")
    if window not in ("", "fresh", "published", "all", "compare") or method not in ("", "ai", "rule"):
        raise ValueError("请选择有效的复盘范围和标签来源。")
    if len(topic) > 100 or side not in ("current", "peer") or (side == "peer" and window != "compare"):
        raise ValueError("请选择有效的复盘主题和商品。")
    try:
        page = max(1, int(query.get("page", "1")))
    except ValueError as exc:
        raise ValueError("原文页码无效。") from exc
    peer = None
    if window == "compare":
        peer = get(c, uid, query.get("compare", ""))
        if (peer["item_id"] == run["item_id"] or peer["status"] in ACTIVE or not peer["count"]
                or public(peer).get("ai_status") == "running"
                or any(run[key] != peer[key] for key in ("host", "sort", "source"))):
            raise ValueError("请选择同站点、同排序、同采集方式的其他商品报告。")

    items = select_reviews(rows(c, run), run["item_id"], {"variant": variant})
    last, known = _earlier_reviews(c, uid, run, variant)
    end = _report_date(run.get("last_reviews_at") or run["created_at"])
    since = _report_date(last).isoformat() if last else ""
    fresh = [row for row in items if row["id"] not in known] if last else []
    # Review dates are day-resolution only. A same-day review cannot be
    # classified as published after the earlier capture with confidence.
    published = [row for row in fresh if since < row["date"] <= end.isoformat()]
    counts = {key: dict(total=len(subset), bad=len(_low_stars(subset)))
              for key, subset in (("all", items), ("fresh", fresh), ("published", published))}
    if not window or (not last and window in ("fresh", "published")):
        window = "fresh" if last else "all"
    start_day, end_day = "", end.isoformat()
    peer_items, shared = [], set()
    if peer:
        end = min(end, _report_date(peer.get("last_reviews_at") or peer["created_at"]))
        start_day, end_day = (end - timedelta(days=29)).isoformat(), end.isoformat()
        scope = {"variant": variant, "from": start_day, "to": end_day}
        subset = select_reviews(items, run["item_id"], scope)
        peer_items = select_reviews(rows(c, peer), peer["item_id"], scope)
        # Some listings share reviews across multiple Item IDs. Exclude those
        # observations symmetrically instead of counting them as independent.
        shared = {row["id"] for row in subset}.intersection(row["id"] for row in peer_items)
        if shared:
            subset = [row for row in subset if row["id"] not in shared]
            peer_items = [row for row in peer_items if row["id"] not in shared]
    else:
        subset = {"all": items, "fresh": fresh, "published": published}[window]
    if not method:
        method = "ai" if any(row["analysis"]["method"] == "ai" for row in _low_stars(subset)) else "rule"
    current, labels, evidence = _change_sample(subset, method)
    other, other_labels, other_evidence = _change_sample(peer_items, method)
    small = current["analyzed"] < CHANGE_MINIMUM or bool(peer and other["analyzed"] < CHANGE_MINIMUM)
    topics = []
    for label in sorted(labels.keys() | other_labels.keys(),
                        key=lambda k: (-labels.get(k, 0), -other_labels.get(k, 0), k)):
        count, peer_count = labels.get(label, 0), other_labels.get(label, 0)
        topics.append(dict(label=label, count=count, peer_count=peer_count,
            percent=None if small else analysis.percentage(count, current["analyzed"]),
            peer_percent=None if small else analysis.percentage(peer_count, other["analyzed"])))
    if side == "peer":
        evidence = other_evidence
    if topic:
        evidence = [row for row in evidence if any(analysis.matching_tags(row, topic, "negative"))]
    evidence.sort(key=lambda row: row["date"], reverse=True)
    pages = max(1, (len(evidence) + CHANGE_PAGE_SIZE - 1) // CHANGE_PAGE_SIZE)
    page = min(page, pages)
    return dict(previous_at=last, since=since, start=start_day, end=end_day, variant=variant, window=window,
                counts=counts, method=method, current=current, peer=other if peer else None,
                peer_item=peer["item_id"] if peer else "", shared=len(shared), topics=topics, side=side, topic=topic,
                small=small, minimum=CHANGE_MINIMUM, pages=pages, page=page, total=len(evidence),
                rows=evidence[(page-1)*CHANGE_PAGE_SIZE:page*CHANGE_PAGE_SIZE])


def review_page(c, uid, rid, query):
    run = get(c, uid, rid)
    try:
        page = max(int(query.get("page", 1)), 1)
    except ValueError as exc:
        raise ValueError("评论筛选条件无效。") from exc
    items = select_reviews(rows(c, run), run["item_id"], query)
    page = min(page, max(1, (len(items) + 19) // 20))
    offset = (page - 1) * 20
    return {"page": page, "total": len(items), "rows": items[offset:offset + 20]}


def active_id(c, uid, statuses=ACTIVE):
    return c.execute(select(JOBS.c.id).where(JOBS.c.owner_id == uid, JOBS.c.status.in_(statuses))
                     .order_by(JOBS.c.created_at).limit(1)).scalar()


def new_job(c, uid, payload, imported=False):
    item_id, host = source(payload.get("item_id"), payload.get("host", research.DEFAULT_SITE_HOST))
    sort = payload.get("sort", SORTS[0])
    limit, delay = payload.get("page_limit", 20), payload.get("delay_seconds", 5)
    if sort not in SORTS or type(limit) is not int or not 1 <= limit <= 200 or type(delay) is not int or not 3 <= delay <= 60:
        raise ValueError("每轮页数须为 1–200，采集间隔须为 3–60 秒。")
    if not imported and active_id(c, uid):
        raise ValueError("已有 VOC 采集任务。请先完成、暂停或停止当前任务。")
    rid, stamp = str(uuid.uuid4()), now()
    progress = "正在整理导入文件。" if imported else "已加入浏览器采集队列。"
    data = dict(item_id=item_id, host=host, source="import" if imported else "browser", mode="browser",
                sort=sort, page_limit=limit, delay_seconds=delay, phase="product", seq=1,
                next_page=1, pages_completed=[], total_pages=None, total_text=None, total_rating=None,
                count=0, raw_count=0, duplicates=0, stopwords="", product={}, fingerprints={},
                completion="sample" if imported else "partial", progress=progress,
                saved_at=stamp, segment_start=0, logs=[{"time": stamp, "text": progress}])
    status = "imported" if imported else "queued"
    c.execute(JOBS.insert().values(id=rid, owner_id=uid, created_at=stamp, status=status, data=data))
    return {**data, "id": rid, "created_at": stamp, "status": status}


def record(run, message):
    stamp = now()
    run.update(progress=message, saved_at=stamp)
    run["logs"] = [*run["logs"][-59:], {"time": stamp, "text": message}]


def finish(run, status, message):
    run["status"] = status
    run.pop("client", None)
    run.pop("lease_until", None)
    record(run, message)


def target(run):
    base = f"https://{run['host']}"
    if run["phase"] == "product":
        return f"{base}/ip/{run['item_id']}"
    return f"{base}/reviews/product/{run['item_id']}?" + urlencode(
        {"sort": run["sort"], "page": run["next_page"]})


def reply(run):
    result = dict(tool="voc", run_id=run["id"], progress=run["progress"], seq=run["seq"],
                  status=run["status"], delay_seconds=run["delay_seconds"])
    if run["status"] not in ACTIVE:
        return {**result, "action": "finished"}
    return {**result, "action": "paused" if run["status"] == "verifying" else "read",
            "mode": f"voc-{run['phase']}", "url": target(run)}


def next_job(c, uid, payload):
    rid = active_id(c, uid, ("running", "verifying")) or active_id(c, uid, ("queued",))
    if not rid:
        return {"action": "idle"}
    run = get(c, uid, rid)
    client = browser.client_id(payload)
    stamp = time.time()
    if run.get("lease_until", 0) > stamp and run.get("client") != client:
        return {"action": "busy", "progress": "此 VOC 任务正在另一看板中运行。"}
    run.update(client=client, lease_until=stamp + LEASE)
    if run["status"] == "queued":
        run["status"] = "running"
        record(run, "正在读取商品资料。" if run["phase"] == "product" else f"正在读取第 {run['next_page']} 页评论。")
    save(c, uid, run)
    return reply(run)


def control(c, uid, rid, payload):
    run = get(c, uid, rid)
    action = payload.get("action")
    if action in ("pause", "stop") and run["status"] in (*ACTIVE, "paused"):
        finish(run, "paused" if action == "pause" else "stopped", "进度已保存，可从断点继续。")
    elif action == "resume" and run["status"] in RESUMABLE:
        if public(run).get("ai_status") == "running":
            raise ValueError("请先结束此任务的 AI 分析。")
        other = active_id(c, uid)
        if other and other != rid:
            raise ValueError("请先暂停当前采集任务。")
        if run["completion"] == "all_pages":
            raise ValueError("此任务已遍历全部分页。")
        if run["count"] >= MAX_REVIEWS or run["next_page"] > MAX_PAGES:
            raise ValueError("单任务已达到存储上限，可导出已保存的评论。")
        requested = payload.get("next_page")
        if requested is not None:
            if run["status"] == "verifying" or type(requested) is not int or not 1 <= requested <= MAX_PAGES:
                raise ValueError("下一页须为 1–10000 的整数。")
            run.update(next_page=requested, phase="reviews", seq=run["seq"] + 1)
        if run["status"] != "verifying":
            run["segment_start"] = len(run["pages_completed"])
        finish(run, "queued", f"已恢复任务，下一评论页为第 {run['next_page']} 页。")
    elif action == "words":
        excluded = payload.get("words")
        if not isinstance(excluded, str) or len(excluded) > 1000:
            raise ValueError("排除词最多 1000 个字符。")
        run["stopwords"] = excluded.strip()
    else:
        raise ValueError("当前任务状态不支持此操作。")
    save(c, uid, run)
    return public(run)


def clean_image(value):
    if not isinstance(value, str) or len(value) > 1600:
        return None
    try:
        image = urlsplit(value)
        return value if image.scheme == "https" and image.netloc in {"i5.walmartimages.com", "i5.walmart.com"} else None
    except ValueError:
        return None


def clean_product(product):
    result = {}
    for key in ("item_id", "name", "brand", "price", "currency", "seller", "stock",
                "site_average", "site_rating_count", "image_count", "description"):
        value = product.get(key)
        if isinstance(value, str):
            result[key] = value.replace("\x00", "")[:10000 if key == "description" else 1200]
        elif isinstance(value, (int, float)) and abs(value) < 1e10:
            result[key] = value
    for key in ("highlights", "specifications"):
        values = product.get(key)
        if isinstance(values, list):
            result[key] = [{"name": str(part.get("name") or "")[:160], "value": str(part.get("value") or "")[:1200]}
                           for part in values[:100] if isinstance(part, dict)]
    if isinstance(product.get("selling_points"), list):
        result["selling_points"] = [str(part)[:1000] for part in product["selling_points"][:80]]
    if image := clean_image(product.get("image")):
        result["image"] = image
    return result


def clean_review(row, item_id):
    result = {k: v for k, v in row.items() if k not in ("raw", "_legacy_report")}
    for key, size in {"title": 800, "text": 12000, "author": 160, "id": 180}.items():
        result[key] = str(result[key]).replace("\x00", "")[:size]
    result = review_origin(result, item_id, legacy=row.get("_legacy_report", False))
    variant = result["variant"]
    result["variant"] = ([str(v)[:160] for v in variant[:20]] if isinstance(variant, list)
                         else str(variant)[:800])
    result["source_page"] = result["source_page"] if type(result["source_page"]) is int else 0
    result["helpful"] = result["helpful"] if type(result["helpful"]) is int else 0
    result["analysis"] = analysis.classify(result)
    return result


def add_rows(c, run, items):
    stamp = now()
    ids = [str(row["id"]).replace("\x00", "")[:180] for row in items]
    existing = set()
    for offset in range(0, len(ids), 500):
        existing.update(c.execute(select(REVIEWS.c.review_id).where(
            REVIEWS.c.job_id == run["id"], REVIEWS.c.review_id.in_(ids[offset:offset + 500]))).scalars())
    data = []
    for row, rid in zip(items, ids):
        if rid in existing:
            run["duplicates"] += 1
            continue
        if run["count"] >= MAX_REVIEWS:
            break
        existing.add(rid)
        run["count"] += 1
        review = clean_review(row, run["item_id"])
        review["id"] = rid
        review["observed_at"] = stamp
        data.append(dict(job_id=run["id"], review_id=rid, ordinal=run["count"], data=review))
    run["raw_count"] += len(items)
    if data:
        run["last_reviews_at"] = stamp
        c.execute(REVIEWS.insert(), data)


def read_reviews(c, run, data):
    number = run["next_page"]
    parsed = extract.parse_review_data(data, number)
    items = [row for row in parsed["rows"] if row["text"] or row["title"] or row["rating"]]
    if len(items) > 300 or not items and not (number == 1 and parsed["total_text"] == 0):
        raise ValueError("评论页未返回可识别的记录，已保留采集断点。")
    fingerprint = hashlib.sha256(json.dumps(sorted(row["id"] for row in items)).encode()).hexdigest()
    if any(fp == fingerprint and p != str(number) for p, fp in run["fingerprints"].items()):
        raise ValueError("网站返回重复评论页，已保留采集断点。")
    if parsed["next_page"] is not None and parsed["next_page"] != number + 1:
        raise ValueError("网站返回的下一页不连续，已保留采集断点。")
    if data.get("shared_variant_reviews") is True or any(
        re.fullmatch(r"[0-9]{1,20}", row["item_id"]) and row["item_id"] != run["item_id"] for row in items
    ):
        run["shared_variant_reviews"] = True
    run["product"] = extract.merge_product(clean_product(parsed["product"]), run["product"])
    add_rows(c, run, items)
    run["fingerprints"][str(number)] = fingerprint
    if number not in run["pages_completed"]:
        run["pages_completed"].append(number)
    run.update(total_pages=max(number, parsed["pages"], run["total_pages"] or 0),
               total_text=parsed["total_text"] if type(parsed["total_text"]) is int else run["total_text"],
               total_rating=parsed["total_rating"] if type(parsed["total_rating"]) is int else run["total_rating"],
               next_page=number + 1, seq=run["seq"] + 1)
    if run["count"] >= MAX_REVIEWS or number >= MAX_PAGES:
        finish(run, "limited", "达到单任务存储上限，可查看并导出已保存评论。")
    elif number >= run["total_pages"] and parsed["next_page"] is None:
        completed = len(run["pages_completed"]) == number
        run["completion"] = "all_pages" if completed else "partial"
        finish(run, "completed" if completed else "limited",
               "已读完网站列出的评论分页。" if completed else "已到末页，部分页尚未采集。可指定下一页继续。")
    elif len(run["pages_completed"]) - run["segment_start"] >= run["page_limit"]:
        finish(run, "limited", f"已达到本轮页数上限。继续后从第 {run['next_page']} 页开始。")
    else:
        record(run, f"第 {number} 页已保存，继续采集第 {run['next_page']} 页。")


def submit(c, uid, payload):
    run = get(c, uid, payload.get("run_id"))
    if run["status"] != "running" or payload.get("seq") != run["seq"]:
        return reply(run)
    if run.get("client") != browser.client_id(payload) or run.get("lease_until", 0) < time.time():
        raise ValueError("此 VOC 任务已由其他看板接管。")
    status = payload.get("status")
    if status == "blocked":
        run["status"] = "verifying"
        record(run, "Walmart 要求人工验证。打开采集标签页，验证后继续。")
    elif status == "error" and run["phase"] == "product":
        run.update(phase="reviews", seq=run["seq"] + 1)
        record(run, "商品资料页读取失败，继续采集评论。")
    elif status == "error":
        finish(run, "failed", clean_message(payload.get("message"), "评论页读取超时，已保留采集断点。"))
    elif status == "ready":
        actual = payload.get("url", "")
        data = payload.get("data")
        if not isinstance(actual, str) or not isinstance(data, dict):
            raise ValueError("VOC 采集响应无效。")
        if run["phase"] == "product":
            identifier, host = source(actual)
            if identifier != run["item_id"] or host != run["host"] or not urlsplit(actual).path.startswith("/ip/"):
                raise ValueError("返回的商品地址与请求不一致。")
            run.update(product=clean_product(extract.extract_product(data)), phase="reviews", seq=run["seq"] + 1)
            record(run, f"商品资料已保存，开始读取第 {run['next_page']} 页评论。")
        else:
            if not browser.valid_source(actual, target(run)) or data.get("observed_page") != run["next_page"]:
                raise ValueError("返回的评论地址或页码与请求不一致。")
            read_reviews(c, run, data)
    else:
        raise ValueError("VOC 采集状态无效。")
    save(c, uid, run)
    return reply(run)


def clean_message(value, default):
    return value.strip()[:300] if isinstance(value, str) and value.strip() else default


def import_files(c, uid, payload):
    files = payload.get("files")
    if not isinstance(files, list) or not 1 <= len(files) <= 100:
        raise ValueError("请选择 1–100 个 HTML、JSON 或 CSV 文件。")
    product, reviews, product_ids = {}, [], set()
    for file in files:
        if not isinstance(file, dict) or not isinstance(file.get("name"), str) or not isinstance(file.get("content"), str):
            raise ValueError("导入文件格式无效。")
        name, content = file["name"].lower(), file["content"].lstrip("\ufeff").replace("\x00", "")
        legacy_report = False
        try:
            if name.endswith((".htm", ".html")):
                data = extract.page_data(content)
            elif name.endswith(".json"):
                data = json.loads(content)
                if isinstance(data, dict) and "props" in data:
                    data = extract.embedded_data(data)
            elif name.endswith(".csv"):
                try:
                    dialect = csv.Sniffer().sniff(content[:10000], delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
                reader = csv.DictReader(io.StringIO(content), dialect=dialect)
                fields = set(reader.fieldnames or [])
                legacy_report = {"id", "item_id", "analysis_method", "source_page", "tags", "evidence"} <= fields and "item_id_source" not in fields
                data = list(reader)
            else:
                raise ValueError("仅支持 HTML、JSON 和 CSV。")
            if isinstance(data, dict):
                report_item = str(data.get("item_id") or "")
                legacy_report = data.get("mode") == "browser" and data.get("source") in ("browser", "import")
                if re.fullmatch(r"[0-9]{1,20}", report_item):
                    product_ids.add(report_item)
                if isinstance(data.get("reviews"), dict):
                    current = extract.extract_product(data)
                    data = data["reviews"].get("customerReviews")
                else:
                    raw = data.get("product") or {}
                    current = extract.extract_product(data) if "usItemId" in raw else raw
                    data = data.get("reviews", [])
                product = extract.merge_product(product, clean_product(current))
                current_id = str(current.get("item_id") or "")
                if re.fullmatch(r"[0-9]{1,20}", current_id):
                    product_ids.add(current_id)
            if not isinstance(data, list):
                raise ValueError("评论须为列表。")
            reviews.extend({**extract.normalize_review(row), "_legacy_report": legacy_report}
                           for row in data if isinstance(row, dict))
        except (ValueError, TypeError, AttributeError, KeyError, csv.Error) as exc:
            raise ValueError(f"无法识别导入文件 {file['name'][:100]}：{str(exc)[:160]}") from exc
        if len(reviews) > MAX_REVIEWS:
            raise ValueError("单次导入最多 20000 条评论。")
    reviews = [row for row in reviews if row["text"] or row["title"] or row["rating"]]
    if not reviews:
        raise ValueError("文件中没有可识别的评论。")
    if len(product_ids) > 1:
        raise ValueError("导入文件包含多个商品。请按商品分开导入。")
    known_id = next(iter(product_ids), "")
    item_input = payload.get("item_id") or known_id
    if not item_input:
        row_ids = {row["item_id"] for row in reviews if re.fullmatch(r"[0-9]{1,20}", row["item_id"])}
        if len(row_ids) == 1:
            item_input = row_ids.pop()
        else:
            raise ValueError("请填写评论所属商品的 Item ID 或 Walmart 链接。")
    if known_id and source(item_input, payload.get("host", research.DEFAULT_SITE_HOST))[0] != known_id:
        raise ValueError("输入的 Item ID 与导入文件中的商品不一致。")
    run = new_job(c, uid, {**payload, "item_id": item_input}, imported=True)
    run["product"] = product
    add_rows(c, run, reviews)
    record(run, f"已导入 {run['count']} 条唯一评论。")
    save(c, uid, run)
    return public(run)
