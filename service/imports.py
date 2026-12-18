"""Validated imports are always written into the authenticated account."""
import copy
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select

from . import database as db
from . import research as r
from .auth import now


def import_pages(c, u, payload):
    pages = payload.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= 300:
        raise ValueError("一次可导入 1–300 页。")
    stamp = payload.get("collected_at") or now()
    dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt > datetime.now(timezone.utc):
        raise ValueError("保存时间须包含时区，且不能晚于当前时间。")
    stamp = dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    groups, reviews, details = {}, {}, []
    for page in pages:
        p = r.validate_page(copy.deepcopy(page))
        if p["kind"] == "search":
            if p["page"] <= 3:
                groups.setdefault((p["keyword"].casefold(), p["site_host"], p.get("zip_code"), p["sort"]), []).append(p)
        elif p["kind"] == "reviews":
            reviews.setdefault((p["site_host"], p["row"]["item_id"]), []).append(p)
        else:
            details.append(p)
    if not groups and not reviews and not details:
        raise ValueError("未找到支持的 Walmart 页面。")
    created, product_runs = [], {}
    for group in groups.values():
        group.sort(key=lambda p: p["page"])
        if any(p["page"] != i+1 for i, p in enumerate(group)):
            raise ValueError("搜索页必须从第 1 页连续导入，且不能重复。")
        first = group[0]
        key, _ = r.ensure_keyword(c, u["id"], first["keyword"])
        s = r.settings({**u["settings"], "site_host": first["site_host"], "sort": first["sort"], "zip_mode": "auto"})
        rid = r.enqueue(c, u["id"], [key], s, "import", stamp)
        if not rid:
            raise ValueError("该关键词正在采集，请先完成或取消任务。")
        rid = rid[0]
        for p in group:
            run = r.save_search(c, u["id"], rid, p)
        r.finish(c, u["id"], run, "completed" if run["search_complete"] else "partial")
        created.append(rid)
        for iid in {row["item_id"] for p in group for row in p["rows"]}:
            product_runs.setdefault((run["site_host"], iid), []).append((rid, run["context_zip"]))
    unmatched = []
    for p in details:
        r.enrich(c, u["id"], None, p)
        matches = product_runs.get((p["site_host"], p["row"]["item_id"]), [])
        reason = "没有对应的搜索页"
        if matches:
            reason = "配送地区未知或与搜索页不符"
            matches = [(rid, postal) for rid, postal in matches if postal == (p["zip_code"] or "unknown")]
            if matches:
                for rid, postal in matches:
                    r.save_observation_detail(c, u["id"], rid, postal, p, observed_at=stamp, metrics=True)
                continue
        row = p["row"]
        unmatched.append({"item_id": row["item_id"], "reason": reason})
        product_key = r.product_key(u["id"], p["site_host"], row["item_id"])
        product = c.execute(select(db.products.c.data).where(product_key)).scalar_one()
        if stamp >= (product.get("imported_detail") or {}).get("collected_at", ""):
            detail = {k: row.get(k) for k in ("name", "brand", "price", "rating", "rating_count", "review_count", "order_limit")}
            product["imported_detail"] = {**detail, "collected_at": stamp, "zip_code": p.get("zip_code"), "reason": reason}
            c.execute(db.products.update().where(product_key).values(data=product))
    for group in reviews.values():
        group.sort(key=lambda p: p["page"])
        numbers = [p["page"] for p in group]
        signatures = [tuple(sorted(d["key"] for d in p.get("dates", []))) for p in group if p.get("dates")]
        if len(set(numbers)) != len(numbers) or len(set(signatures)) != len(signatures):
            raise ValueError("评论分页存在重复内容。")
        maximum = max(p["max_page"] for p in group)
        complete = numbers == list(range(1, maximum+1))
        for p in group:
            r.enrich(c, u["id"], None, p, complete=complete, page_count=len(group))
    message = f"已保存 {len(created)} 个搜索快照及 {len(details)+len(reviews)} 组商品／评论数据。"
    if unmatched:
        message += f" {len(unmatched)} 件商品详情单独保存，原因：{'、'.join(sorted({item['reason'] for item in unmatched}))}。"
    return dict(message=message, run_ids=created, unmatched_details=unmatched)


def backup(c, u):
    data = dict(format="walmart-server-backup", version=1, exported_at=now(), settings=u["settings"])
    for name, table in [("keywords", db.keywords), ("runs", db.runs), ("products", db.products),
                        ("pages", db.pages), ("observations", db.observations), ("occurrences", db.occurrences),
                        ("review_dates", db.reviews)]:
        rows = [dict(row) for row in c.execute(select(table).where(table.c.owner_id == u["id"])).mappings()]
        if name == "runs":
            rows = [r.run_data(row) for row in rows]
        elif name == "products":
            rows = [{**row["data"], "site_host": row["site_host"]} for row in rows]
        for row in rows:
            row.pop("owner_id", None)
            row.pop("normalized", None)
        data[name] = rows
    return data


def restore(c, u, data):
    """Merge extension 1.1.3 or server backups, never trusting supplied ownership or IDs."""
    if data.get("format") not in ["walmart-extension-backup", "walmart-server-backup"] or data.get("version") != 1:
        raise ValueError("请选择 v1.1.3 插件或服务器版导出的 JSON 备份。")
    tables = ["keywords", "runs", "products", "pages", "observations", "occurrences", "review_dates"]
    if any(not isinstance(data.get(t), list) or len(data[t]) > 100000 for t in tables) or sum(len(data[t]) for t in tables) > 200000:
        raise ValueError("备份表结构错误或超过 20 万条记录。")
    if c.execute(select(db.runs.c.id).where(db.runs.c.owner_id == u["id"], db.runs.c.status.in_(r.ACTIVE))).first():
        raise ValueError("请先完成或取消该账号的所有采集任务。")
    keys = {}
    backup_run_keys = {run["keyword_id"] for run in data["runs"]}
    for k in data["keywords"]:
        history_only = data["format"] == "walmart-server-backup" and k.get("schedule_kind") == r.ARCHIVED
        if history_only and k["id"] not in backup_run_keys:
            continue
        key, _ = r.ensure_keyword(c, u["id"], k["keyword"], history_only=history_only)
        keys[k["id"]] = key
    products = {(p.get("site_host"), r.item_id(p["item_id"])): p for p in data["products"]}
    def find_product(host, iid):
        return products.get((host, iid)) or products.get((None, iid))
    def merge_product(host, row, stamp):
        row = copy.deepcopy(row)
        existing = c.execute(select(db.products.c.data).where(r.product_key(u["id"], host, row["item_id"]))).scalar()
        if existing:
            for field in ["name", "image", "brand"]:
                row[field] = existing.get(field) or row.get(field)
        return r.upsert_product(c, u["id"], host, row, stamp)
    old_runs = {j["id"]: j for j in data["runs"]}
    if len(old_runs) != len(data["runs"]):
        raise ValueError("备份包含重复任务。")
    count, new = 0, {}
    for old in data["runs"]:
        if old["keyword_id"] not in keys or old.get("site_host") not in r.HOSTS:
            raise ValueError("备份任务关联或站点无效。")
        dt = datetime.fromisoformat(old["collected_at"].replace("Z", "+00:00"))
        if dt.tzinfo is None or dt > datetime.now(timezone.utc):
            raise ValueError("备份采集日期无效。")
        if old.get("sort", "best_seller") not in ["best_seller", "best_match"]:
            raise ValueError("备份排序无效。")
        import re
        if not re.fullmatch(r"\d{5}|unknown|auto", str(old.get("context_zip", "unknown"))):
            raise ValueError("备份地区无效。")
        if c.execute(select(db.runs.c.id).where(db.runs.c.owner_id == u["id"], db.runs.c.id == str(old["id"]))).first():
            continue
        rid = str(uuid.uuid5(uuid.UUID(u["id"]), str(old["id"])))
        if c.execute(select(db.runs.c.id).where(db.runs.c.owner_id == u["id"], db.runs.c.id == rid)).first():
            continue
        key = keys[old["keyword_id"]]
        status = "interrupted" if old.get("status") in [*r.ACTIVE, "waiting"] else old.get("status")
        if status not in ["completed", "completed_with_warnings", "partial", "failed", "cancelled", "interrupted"]:
            raise ValueError("备份任务状态无效。")
        # Rebuild trusted run structure. Browser tab IDs and pending navigation are discarded.
        s = r.settings({**u["settings"], "site_host": old["site_host"], "sort": old.get("sort", "best_seller")})
        run = dict(id=rid, keyword_id=key["id"], keyword=key["keyword"], source="import", status=status,
            collected_at=dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            started_at=None, finished_at=now(), page_count=0, expected_pages=3, search_complete=0,
            context_zip=old.get("context_zip", "unknown"), site_host=old["site_host"], sort=s["sort"], options=s,
            logs=[dict(time=now(), text="从账号备份迁入；计划及浏览器会话不导入。")], warnings=[],
            verification=None, error=None, progress="历史备份已迁入")
        if old.get("record_deleted") is True:
            run["record_deleted"] = True
        saved_pages = sorted([p for p in data["pages"] if p["run_id"] == old["id"]], key=lambda p: p["page"])
        if any(p["page"] != i+1 for i, p in enumerate(saved_pages)) or len(saved_pages) > 3:
            raise ValueError("备份搜索页不连续。")
        run["page_count"] = len(saved_pages)
        run["expected_pages"] = min(3, max(len(saved_pages), int(old.get("expected_pages", 3))))
        run["search_complete"] = int(bool(old.get("search_complete")) and len(saved_pages) == run["expected_pages"])
        c.execute(db.runs.insert().values(id=rid, owner_id=u["id"], keyword_id=key["id"], status=status,
            collected_at=run["collected_at"], context_zip=run["context_zip"], site_host=run["site_host"], sort=run["sort"], data=run))
        for p in saved_pages:
            c.execute(db.pages.insert().values(owner_id=u["id"], run_id=rid, page=p["page"],
                row_count=max(0, min(300, int(p["row_count"]))), fingerprint=str(p.get("fingerprint", ""))[:128],
                actual_zip=p.get("actual_zip") if re.fullmatch(r"\d{5}", str(p.get("actual_zip", ""))) else None))
        new[old["id"]] = run
        count += 1
    for o in data["observations"]:
        source_run = old_runs.get(o["run_id"])
        if not source_run or not find_product(source_run["site_host"], o["item_id"]):
            raise ValueError("备份观测数据缺少任务或商品。")
        run = new.get(o["run_id"])
        if not run:
            continue
        p = find_product(run["site_host"], o["item_id"])
        row = {**p, **o, "name": p["name"]}
        r.validate_page(dict(kind="product", site_host=run["site_host"], row=row))
        for k, hi in [("rank", 900), ("page", 3), ("position", 300)]:
            if type(o.get(k)) is not int or not 1 <= o[k] <= hi:
                raise ValueError("备份排名或位置无效。")
        if o.get("organic_rank") is not None and (type(o["organic_rank"]) is not int or not 1 <= o["organic_rank"] <= 900):
            raise ValueError("备份自然排名无效。")
        merge_product(run["site_host"], row, run["collected_at"])
        values = {k: o.get(k) for k in db.observations.c.keys() if k not in ["owner_id", "run_id"]}
        if values["snapshot_meta"] is not None and not isinstance(values["snapshot_meta"], dict):
            raise ValueError("备份快照来源格式无效。")
        values.update(owner_id=u["id"], run_id=run["id"], sponsored=bool(o.get("sponsored")),
            metric_source="product" if o.get("metric_source") == "product" else "search",
            price_source="product" if o.get("price_source") == "product" else "search")
        c.execute(db.observations.insert().values(**values))
    for o in data["occurrences"]:
        if o["run_id"] not in old_runs:
            raise ValueError("备份展示记录缺少任务。")
        run = new.get(o["run_id"])
        if not run:
            continue
        r.item_id(o["item_id"])
        if any(type(o.get(k)) is not int or not 1 <= o[k] <= hi for k, hi in [("rank",900),("page",3),("position",300)]):
            raise ValueError("备份展示位置无效。")
        c.execute(db.occurrences.insert().values(**{k: o[k] for k in ["page","position","rank","item_id"]},
            owner_id=u["id"], run_id=run["id"], sponsored=bool(o.get("sponsored"))))
    # Include standalone product imports too, and preserve validated review coverage metadata.
    item_hosts = {}
    for (declared_host, iid), product in products.items():
        hosts = {declared_host} if declared_host in r.HOSTS else {
            old_runs[o["run_id"]]["site_host"] for o in data["observations"]
            if o["item_id"] == iid and o["run_id"] in old_runs}
        if not hosts:
            guessed = urlsplit(str(product.get("url", ""))).hostname
            hosts = {guessed if guessed in r.HOSTS else u["settings"].get("site_host", r.DEFAULT_SITE_HOST)}
        item_hosts.setdefault(iid, set()).update(hosts)
        for host in hosts:
            page = r.validate_page(dict(kind="product", site_host=host, row=copy.deepcopy(product)))
            current = merge_product(host, page["row"], now())
            for k in ["review_pages", "review_total_pages"]:
                value = product.get(k)
                if value is not None and (type(value) is not int or not 0 <= value <= 10000):
                    raise ValueError("备份评论页数无效。")
            if product.get("earliest_review"):
                date = product["earliest_review"]
                r.validate_page(dict(kind="product", site_host=host, row=copy.deepcopy(product),
                    dates=[dict(key="backup-earliest-date", date=date)]))
                current["earliest_review"] = min(current["earliest_review"] or date, date)
            current["review_pages"] = max(current.get("review_pages", 0), product.get("review_pages") or 0)
            current["review_total_pages"] = product.get("review_total_pages") or current.get("review_total_pages")
            complete = (bool(product.get("earliest_complete")) and current["review_total_pages"] and
                current["review_pages"] >= current["review_total_pages"])
            current["earliest_complete"] = int(bool(current.get("earliest_complete") or complete))
            c.execute(db.products.update().where(r.product_key(u["id"], host, iid)).values(data=current))
    # Review dates are associated with sites, never another account's products.
    for d in data["review_dates"]:
        iid = r.item_id(d["item_id"])
        hosts = item_hosts.get(iid, set()).copy()
        if d.get("site_host") in r.HOSTS:
            hosts &= {d["site_host"]}
        for host in hosts:
            p = find_product(host, iid)
            if p:
                r.enrich(c, u["id"], None, dict(kind="product", site_host=host, row=p,
                    dates=[dict(key=d["review_key"], date=d["date"])]))
    return dict(message=f"备份已合并，新增 {count} 个快照；已有数据保留，计划需重新开启。")
