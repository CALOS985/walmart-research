"""VOC export formats and optional asynchronous analysis."""
from __future__ import annotations

import csv
import io
import json
import time
import uuid
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, update

from . import database as db, voc, voc_models
from .voc_engine import ai, analysis, extract

ASSETS = Path(__file__).with_name("voc_engine") / "report"


def safe_cell(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def csv_export(reviews):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    fields = ("id", "item_id", "rating", "date", "author", "title", "text", "verified", "has_media", "source_page", "variant")
    writer.writerow([*fields, "analysis_method", "tags", "evidence", "item_id_source"])
    for review in reviews:
        result = review["analysis"]
        tags = result["tags"]
        writer.writerow([safe_cell(value) for value in (
            *(review[field] for field in fields), result["method"],
            "; ".join(f"{tag['dimension']}:{tag['label']}:{tag['sentiment']}" for tag in tags),
            "; ".join(tag["evidence"] for tag in tags), review["item_id_source"])])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def html_export(report):
    serial = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    css = (ASSETS / "style.css").read_text(encoding="utf-8")
    js = (ASSETS / "app.js").read_text(encoding="utf-8")
    html = html.replace("<!-- report-style -->", f"<style>{css}</style>", 1)
    html = html.replace("<!-- report-script -->", f"<script>{js}</script>", 1)
    return html.replace("<!-- report-data -->",
                        f'<script type="application/json" id="report-data">{serial}</script>', 1).encode("utf-8")


def export(c, uid, rid, format, query=None):
    run = voc.get(c, uid, rid)
    query = query or {}
    reviews = voc.select_reviews(voc.rows(c, run), run["item_id"], query)
    if format == "csv":
        return csv_export(reviews), "text/csv; charset=utf-8"
    scope = voc.variant_scope(query)
    filtered = scope != "all" or any(query.get(key) for key in (
        "star", "tag", "sentiment", "method", "q", "verified", "from", "to"))
    meta = {**run, "filtered_sample": filtered}
    state = {**voc.public(run), "reviews": reviews, "count": len(reviews),
             "filtered_sample": filtered, "variant_scope": scope,
             "analysis": analysis.summary(reviews, meta, run["stopwords"], today=voc.label_date())}
    if format == "json":
        return json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"), "application/json"
    if format == "html":
        fields = ("item_id", "host", "source", "mode", "completion", "filtered_sample", "variant_scope",
                  "shared_variant_reviews", "total_text", "total_rating", "count", "analysis", "reviews")
        report = {key: state[key] for key in fields if key in state}
        report["product"] = {key: value for key, value in state["product"].items() if key != "image"}
        return html_export(report), "text/html; charset=utf-8"
    raise ValueError("请选择 CSV、JSON 或 HTML 报告。")


def queue_ai(c, uid, rid, payload):
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).first()
    run = voc.get(c, uid, rid)
    if payload.get("confirm") is not True:
        raise ValueError("请先确认发送评论用于 AI 分析。")
    if run["status"] in voc.ACTIVE or voc.public(run).get("ai_status") == "running":
        raise ValueError("请等待或暂停当前任务。")
    credentials = voc_models.credentials(c, uid, payload.get("config_revision"))
    if credentials is None and not ai.public_config()["configured"]:
        raise ValueError("请先在「配置 AI 模型」中保存个人模型和 API Key。")
    limit = payload.get("limit", 8)
    if type(limit) is not int or not 1 <= limit <= 80:
        raise ValueError("每轮 AI 分析范围为 1–80 条评论。")
    reviews = voc.select_reviews(voc.rows(c, run), run["item_id"], {"variant": payload.get("variant")})
    candidates = [item["id"] for item in reviews
                  if item["analysis"]["method"] != "ai" and (item["text"] or item["title"])][:limit]
    if not candidates:
        raise ValueError("当前样本没有待分析的评论。")
    token = str(uuid.uuid4())
    run.update(ai_token=token, ai_until=time.time() + 180, ai_status="running",
               ai_done=0, ai_total=len(candidates), ai_message="正在初始化 AI 分析。")
    voc.save(c, uid, run)
    return voc.public(run), token, candidates, credentials


def stop_ai(c, uid, rid):
    run = voc.get(c, uid, rid)
    if voc.public(run).get("ai_status") != "running":
        raise ValueError("当前没有 AI 分析任务。")
    run.update(ai_token=None, ai_until=0, ai_status="stopped", ai_message="AI 分析已停止，已保存标签可继续使用。")
    voc.save(c, uid, run)
    return voc.public(run)


def ai_owner(c, uid, rid, token):
    enabled = c.execute(select(db.users.c.enabled).where(db.users.c.id == uid).with_for_update()).scalar()
    if not enabled:
        return None
    try:
        run = voc.get(c, uid, rid)
    except HTTPException:
        return None
    return run if run.get("ai_token") == token else None


def run_ai(engine, uid, rid, token, ids, credentials=None):
    try:
        for offset in range(0, len(ids), 8):
            where = (voc.REVIEWS.c.job_id == rid, voc.REVIEWS.c.review_id.in_(ids[offset:offset + 8]))
            with engine.begin() as c:
                if not (run := ai_owner(c, uid, rid, token)):
                    return
                if credentials:
                    current = voc_models.profile(c, uid)
                    if not current or current["revision"] != credentials["revision"]:
                        raise extract.SourceError("个人模型配置已变更，本轮分析已停止，现有标签已保留。")
                run["ai_until"] = time.time() + 180
                voc.save(c, uid, run)
                batch = list(c.execute(select(voc.REVIEWS.c.data).where(*where)).scalars())
            labels = ai.analyze_batch(batch, credentials) if credentials else ai.analyze_batch(batch)
            with engine.begin() as c:
                if not (run := ai_owner(c, uid, rid, token)):
                    return
                for row in batch:
                    if row["id"] in labels:
                        c.execute(update(voc.REVIEWS).where(voc.REVIEWS.c.job_id == rid,
                            voc.REVIEWS.c.review_id == row["id"]).values(data={**row, "analysis": labels[row["id"]]}))
                        run["ai_done"] += 1
                run["ai_message"] = f"已保存 {run['ai_done']} 条 AI 标签。"
                voc.save(c, uid, run)
        message, state = "本轮 AI 分析已结束。", "completed"
    except extract.SourceError as exc:
        message, state = str(exc)[:350], "failed"
    except Exception:
        message, state = "AI 分析中断，已保存的分析可继续使用。", "failed"
    with engine.begin() as c:
        if run := ai_owner(c, uid, rid, token):
            run.update(ai_token=None, ai_until=0, ai_status=state, ai_message=message)
            voc.save(c, uid, run)
