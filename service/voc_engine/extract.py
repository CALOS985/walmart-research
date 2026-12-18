"""Parse Walmart's public server-rendered page data without private APIs."""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urlparse


class SourceError(ValueError):
    pass


def item_id(value: Any) -> str:
    value = str(value or "").strip().rstrip("，,。")
    if value.startswith(("https://", "http://")):
        parsed = urlparse(value)
        if parsed.hostname not in {"business.walmart.com", "www.walmart.com", "walmart.com"}:
            raise SourceError("请输入沃尔玛商品链接或数字 Item ID。")
        value = parsed.path.rstrip("/").split("/")[-1]
    if not re.fullmatch(r"[0-9]{1,20}", value):
        raise SourceError("Item ID 必须为 1–20 位数字。")
    return value


class Scripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.active = False
        self.attrs: dict[str, str] = {}
        self.chunks: list[str] = []
        self.scripts: list[tuple[dict, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = True
            self.attrs = dict(attrs)
            self.chunks = []

    def handle_data(self, data):
        if self.active:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.active = False
            self.scripts.append((self.attrs, "".join(self.chunks)))


def plain(value: Any) -> str:
    if value is None:
        return ""
    return html.unescape(re.sub(r"<[^>]*>", " ", str(value))).strip()


def page_data(source: str) -> dict:
    parser = Scripts()
    parser.feed(source)
    for attrs, body in parser.scripts:
        if attrs.get("id") == "report-data" and attrs.get("type") == "application/json":
            try:
                report = json.loads(body)
                if not isinstance(report, dict) or not isinstance(report.get("reviews"), list):
                    raise ValueError
                return report
            except ValueError as exc:
                raise SourceError("离线报告中的评论数据无法读取。") from exc
        if attrs.get("id") == "__NEXT_DATA__":
            try:
                data = json.loads(body)
                return embedded_data(data)
            except (ValueError, KeyError, TypeError) as exc:
                raise SourceError("页面嵌入数据结构已变化。请保存源码并导入，或更新解析器。") from exc
    if re.search(r"robot or human|verify you are|press.*hold|access denied|captcha", source, re.I):
        raise SourceError("沃尔玛要求人工验证。请切换浏览器采集，完成验证后继续。")
    raise SourceError("页面没有 __NEXT_DATA__ 商品/评论数据；可能为验证页或页面结构发生变化。")


def embedded_data(data: dict) -> dict:
    try:
        initial = data["props"]["pageProps"]["initialData"]
        result = initial.get("data", initial)
        if not isinstance(result, dict):
            raise TypeError
        return result
    except (KeyError, TypeError, AttributeError) as exc:
        raise SourceError("无法识别 Walmart 嵌入数据结构。") from exc


def date_iso(value: Any) -> str:
    value = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return ""


def boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    if str(value).lower().strip() in {"true", "1", "yes", "是", "verified purchase"}:
        return True
    if str(value).lower().strip() in {"false", "0", "no", "否"}:
        return False
    return None


def normalize_review(raw: dict, page: int = 0) -> dict:
    def get(*keys, default=""):
        return next((raw[k] for k in keys if raw.get(k) is not None and raw.get(k) != ""), default)

    text = plain(get("reviewText", "text", "review_content", "review", "content", "body", "评论内容", "评论", "内容"))
    title = plain(get("reviewTitle", "title", "标题"))
    try:
        rating = float(get("rating", "stars", "评分", "星级", default=0))
        rating = int(rating) if rating.is_integer() and 1 <= rating <= 5 else 0
    except (TypeError, ValueError):
        rating = 0
    date = date_iso(get("reviewSubmissionTime", "date", "日期", "评论日期"))
    author = plain(get("userNickname", "author", "nickname", "用户"))
    identifier = str(get("reviewId", "review_id", "id", "评论ID"))
    if not identifier:
        identifier = "hash-" + hashlib.sha256(json.dumps([title, text, rating, date, author], ensure_ascii=False).encode()).hexdigest()[:24]
    badge_text = json.dumps(raw.get("badges", []))
    verified = boolean(get("verified", "verified_purchase", "验证购买", default=None))
    if verified is None and "badges" in raw:
        verified = bool(re.search(r"VerifiedPurchaser|Verified Purchase", badge_text, re.I))
    media = raw.get("media") or raw.get("photos") or []
    has_media = boolean(get("has_media", "有图视频", default=None))
    if has_media is None and any(k in raw for k in ("media", "photos")):
        has_media = bool(media)
    return {
        "id": identifier, "title": title, "text": text, "rating": rating, "date": date,
        "author": author, "verified": verified, "has_media": has_media,
        "helpful": get("positiveFeedback", "helpful", default=0),
        "variant": raw.get("features") or raw.get("variant") or [],
        "item_id": str(raw.get("itemId") or raw.get("item_id") or ""),
        "item_id_source": raw.get("item_id_source"),
        "source_page": page or raw.get("source_page", 0), "raw": raw.get("raw") or raw,
    }


def parse_reviews(source: str, expected_page: int | None = None) -> dict:
    return parse_review_data(page_data(source), expected_page)


def parse_review_data(data: dict, expected_page: int | None = None) -> dict:
    reviews = data.get("reviews")
    if not isinstance(reviews, dict) or not isinstance(reviews.get("customerReviews"), list):
        raise SourceError("页面未返回 customerReviews 评论列表，不能视为采集完成。")
    pagination = reviews.get("pagination") or {}
    active = next((p.get("num") for p in pagination.get("pages", []) if p.get("active")), None)
    if expected_page and active and int(active) != expected_page:
        raise SourceError(f"请求第 {expected_page} 页，但网站返回第 {active} 页；已停止以防重复采集。")
    next_url = (pagination.get("next") or {}).get("url")
    next_page = None
    if next_url:
        q = parse_qs(str(next_url).lstrip("?"))
        if not q.get("page"):
            q = parse_qs(urlparse(next_url).query)
        try:
            next_page = int(q["page"][0])
        except (KeyError, ValueError, TypeError):
            raise SourceError("网站下一页参数无法解析，已保存当前数据。")
    rows = [normalize_review(r, int(active or expected_page or 1)) for r in reviews["customerReviews"] if isinstance(r, dict)]
    total_text = reviews.get("reviewsWithTextCount")
    total_rating = reviews.get("totalReviewCount")
    page_count = max([int(p.get("num") or 0) for p in pagination.get("pages", [])] +
                     [int(pagination.get("totalPages") or 1), int(pagination.get("maxPage") or 1), next_page or 1])
    current_page = int(active or expected_page or 1)
    # Walmart can omit pagination.next on the penultimate page while still
    # advertising a final page in pagination.pages. Follow that public index.
    if next_page is None and current_page < page_count:
        next_page = current_page + 1
    return {"rows": rows, "next_page": next_page, "pages": page_count,
            "total_text": total_text, "total_rating": total_rating,
            "site_average": reviews.get("averageOverallRating"),
            "site_stars": {str(i): reviews.get("ratingValue" + word + "Count") for i, word in enumerate(["One", "Two", "Three", "Four", "Five"], 1)},
            "product": extract_product(data), "sort": reviews.get("activeSort"),
            "current_span": pagination.get("currentSpan")}


def extract_product(data: dict) -> dict:
    p = data.get("product") or {}
    idml = data.get("idml") or {}
    highlights = idml.get("productHighlights") or []
    description = p.get("shortDescription") or idml.get("shortDescription") or ""
    specs = []
    for s in idml.get("specifications") or []:
        if isinstance(s, dict):
            specs.append({"name": plain(s.get("name")), "value": plain(s.get("value") or s.get("values"))})
    if not specs:
        for key, value in re.findall(r"<strong[^>]*>(.*?)</strong>\s*:?\s*(.*?)(?=</p>|<strong|$)", description, re.I | re.S):
            specs.append({"name": plain(key).rstrip(":"), "value": plain(value)})
    images = (p.get("imageInfo") or {}).get("allImages") or []
    price = ((p.get("priceInfo") or {}).get("currentPrice") or {})
    return {"item_id": str(p.get("usItemId") or ""), "name": plain(p.get("name")),
            "brand": plain(p.get("brand")), "price": price.get("priceString") or price.get("price"),
            "currency": price.get("currencyUnit") or "USD", "seller": plain(p.get("sellerDisplayName") or p.get("sellerName")),
            "stock": p.get("availabilityStatus"), "site_average": p.get("averageRating"),
            "site_rating_count": p.get("numberOfReviews"), "image_count": len(images) or None,
            "image": (images[0].get("url") if images else (p.get("imageInfo") or {}).get("thumbnailUrl")),
            "highlights": [{"name": plain(h.get("name")), "value": plain(h.get("value"))} for h in highlights if isinstance(h, dict)],
            "selling_points": [plain(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", idml.get("longDescription") or "", re.S | re.I)],
            "specifications": specs, "description": plain(description)}


def merge_product(old: dict, new: dict) -> dict:
    return {**old, **{k: v for k, v in new.items() if v is not None and v != "" and v != []}}
