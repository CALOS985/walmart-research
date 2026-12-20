"""Synthetic sofa dataset. No network calls or private data."""
import json
import random
from datetime import datetime, timedelta, timezone

from service import agent, auth, imports, reports, voc


def thumbnail(i):
    light, base, shadow = [
        ('a4c7bb', '538b80', '21433e'),
        ('f2cc87', 'cb934b', '92592d'),
        ('b4c4dc', '6080a3', '2a4162'),
        ('efbaa3', 'c18269', '904b41'),
        ('c9d4a3', '83936b', '435538'),
        ('ddd7ca', 'aca396', '756e66'),
    ][i % 6]
    blocks = []
    count = 2 if i % 2 else 3
    for j in range(count):
        width = 240 / count
        x = 40 + width * j
        blocks += [f'<rect x="{x}" y="46" width="{width-1}" height="79" rx="12" fill="url(#back)"/>',
                   f'<path d="M{x+8} 55 q{width/2-9} -6 {width-17} 0" fill="none" stroke="#{light}" stroke-width="1.5"/>',
                   f'<rect x="{x}" y="109" width="{width-1}" height="26" rx="7" fill="url(#seat)"/>']
    return f"""<svg width="640" height="420" viewBox="0 0 320 210" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="back" x2="0" y2="1"><stop stop-color="#{light}"/><stop offset=".2" stop-color="#{base}"/><stop offset=".75" stop-color="#{base}"/><stop offset="1" stop-color="#{shadow}"/></linearGradient>
        <linearGradient id="seat" x2="0" y2="1"><stop stop-color="#{base}"/><stop offset=".35" stop-color="#{light}"/><stop offset=".5" stop-color="#{base}"/><stop offset=".95" stop-color="#{base}"/><stop offset="1" stop-color="#{shadow}"/></linearGradient>
        <radialGradient id="floor"><stop stop-color="#1c363a" stop-opacity=".38"/><stop offset="1" stop-color="#293734" stop-opacity="0"/></radialGradient>
        <linearGradient id="pillow" x2=".7" y2=".9"><stop stop-color="#fff9ed"/><stop offset=".57" stop-color="#ecd8b5"/><stop offset="1" stop-color="#ba9476"/></linearGradient>
      </defs>
      <ellipse cx="160" cy="175" rx="158" ry="15" fill="url(#floor)"/>
      <path fill="#634534" d="M36 147h15l-9 29h-7z M283 147h-15l9 29h7z"/>
      <rect x="27" y="49" width="266" height="100" rx="12" fill="#{shadow}"/>
      <rect x="19" y="128" width="282" height="28" rx="7" fill="url(#back)"/>
      {''.join(blocks)}
      <rect x="51" y="78" width="36" height="36" rx="5" fill="url(#pillow)" transform="rotate(-20 69 96)"/>
      <rect x="232" y="77" width="36" height="36" rx="5" fill="url(#pillow)" transform="rotate(21 250 95)"/>
      <rect x="15" y="84" width="30" height="69" rx="9" fill="url(#back)"/>
      <rect x="275" y="84" width="30" height="69" rx="9" fill="url(#back)"/>
    </svg>"""


TITLES = [
    "Aster Modular Sofa · 3-Seat Linen Couch, Sage Green",
    "Cedar Compact Loveseat · 2-Seat Sofa, Honey",
    "Nord Loft Sofa · Deep Seat Couch, Indigo Blue",
    "Meadow Studio Loveseat · Rose Clay",
    "Brookline Linen Sofa · Olive Green",
]

# One observed search position per day for each of the five featured products.
RANKINGS = [
    [11, 10, 9, 10, 8, 7, 6, 7, 5, 4, 5, 3, 2, 1],
    [3, 2, 3, 2, 1, 2, 2, 3, 4, 3, 2, 1, 1, 2],
    [5, 6, 5, 4, 5, 6, 4, 5, 6, 5, 4, 5, 4, 3],
    [1, 1, 2, 1, 2, 3, 5, 4, 3, 2, 1, 2, 3, 4],
    [8, 7, 8, 7, 6, 5, 7, 8, 9, 8, 7, 6, 6, 5],
]


def item_id(i):
    return str(100001 + i)


def listing(i, day):
    variant = i % 6
    if i < 5:
        name = TITLES[i]
    elif i >= 36:
        name = ["Studio Haven Compact Sofa", "Willow Modular Loveseat", "Mira Linen Couch"][i - 36]
    else:
        brand = ["Harbor", "Adler", "Lark", "Pearl", "Haven", "Luna"][variant]
        name = f"{brand} {60 + i} inch Apartment Sofa"
    price = [329.99, 279.99, 369.99, 249.99, 309.99, 429.99][variant]
    if i == 0 and day >= 10:
        price -= 30
    elif i == 3 and day >= 6:
        price -= 15
    elif i in (4, 6, 9, 11, 12, 18) and day == 13:
        price -= 10
    row = dict(
        item_id=item_id(i), name=name, brand=name.split()[0], sponsored=i in (8, 11, 18),
        image=f"/demo-assets/{i}.svg", price=price,
        rating=[4.8, 4.4, 4.6, 4.5, 4.7, 4.1][variant],
        rating_count=[632, 2235, 1307, 1089, 512, 321][variant] + day * (7 - variant),
        review_count=[164, 368, 273, 308, 251, 97][variant] + day * (6 - variant),
        order_limit=[203, 584, 697, 458, 789, 652][variant] - day * (12 - variant),
    )
    if i >= 36:
        row.update(review_count=20 + (day - 11) * 4 + 5 * (i - 36),
                   rating_count=74 + day, price=269.99 + 10 * (i - 36))
    if i in (13, 15):
        row.update(review_count=46 + day)
    return row


def daily_pages(day, today):
    by_rank = {ranks[day]: i for i, ranks in enumerate(RANKINGS)}
    # Three new entrants in the final days make it possible to explore opportunities.
    if day >= 11:
        by_rank[[16, 11, 6][day - 11]] = 36
    if day >= 12:
        by_rank[[19, 15][day - 12]] = 37
    if day == 13:
        by_rank[21] = 38
    rng = random.Random(day + 1)
    others = iter(sorted(range(5, 36), key=lambda i: i + rng.random() * 5))
    rows = [listing(by_rank[rank] if rank in by_rank else next(others), day) for rank in range(1, 37)]
    pages = [
        dict(kind="search", site_host="www.walmart.com", keyword="sofa", page=j + 1, max_page=3,
             sort="best_seller", zip_code="10001", rows=rows[j * 12:(j + 1) * 12])
        for j in range(3)
    ]
    if day == 13:
        earliest = (today - timedelta(days=164)).isoformat()
        for row in rows[:5]:
            pages.append(dict(kind="reviews", site_host="www.walmart.com", page=1, max_page=1,
                              row=row, dates=[dict(key="review1", date=earliest)]))
    return pages


def review_sample(i):
    complaints = [
        "The seat depth is smaller than expected.", "The leg broke in the first month.",
        "The instructions were difficult to follow.", "The box arrived in two pieces.",
        "The fabric is hard to clean.", "The cushions were not soft enough.",
    ]
    praise = ["Stylish and comfortable.", "Love the color.", "Fits our apartment.",
              "Easy to assemble.", "Good value for the money."]
    negatives = [[6, 5, 6, 4, 2, 1], [3, 4, 3, 6, 7, 8], [7, 5, 4, 5, 2, 3]][i]
    today = voc.label_date()
    samples = []
    for slot, count in enumerate(negatives):
        for j in range(24):
            low_rating = j < count
            samples.append(dict(
                id=f"{item_id(i)}-{slot}-{j}", item_id=item_id(i),
                rating=(1 + j % 2) if low_rating else 5 - int(j % 4 == 0),
                date=(today - timedelta(days=89 - slot * 15 - j % 12)).isoformat(),
                text=complaints[(j + i + slot // 3) % 6] if low_rating else praise[j % 5],
            ))
    return {"product": {"name": TITLES[i], "item_id": item_id(i)}, "reviews": samples}


def _sample_report(c, uid):
    """Save a worked example with a real citation to the imported fixture. No model calls."""
    source = agent.preview(c, uid, {"kind": "product", "id": item_id(0), "site_host": "www.walmart.com"})
    rows = "\n".join(
        f"| 第 {day + 1} 次 | ${listing(0, day)['price']:.2f} | 第 {RANKINGS[0][day]} 名 |"
        for day in (0, 9, 10, 13)
    )
    answer = f"""## 先看降价之前
首次看到降价前，Aster 的展示排名已从第 11 升到第 4，提升了 7 位。[1]

| 观测次序 | 页面价格 | 展示排名 |
| --- | --- | --- |
{rows}

## 下一步
首次观察到降价时，展示排名反而回落了 1 位。仅凭这组记录，不能判断降价带来了多少提升。[1]
- 暂缓跟价，继续跟踪自然排名，单独检查广告位的变化。
- 按同一邮编和排序复查价格，记录下一次促销时间。"""
    reports._save(
        c, uid, reports._key(uid, "demo/aster"), "Aster 沙发的排名提升发生在降价前吗？", "competition",
        "对照 14 次观测，说明排名和价格变化的先后顺序，列出下一步行动。",
        answer, auth.now(), "模拟报告 · 未调用模型", [source],
    )


def seed(c, user):
    """Import 14 complete snapshots and 432 fictional reviews, then link a sample report."""
    now = datetime.now(timezone(timedelta(hours=8)))
    for day in range(14):
        timestamp = now - timedelta(days=13 - day)
        imports.import_pages(c, user, dict(pages=daily_pages(day, now.date()), collected_at=timestamp.isoformat()))
    for i in range(3):
        data = json.dumps(review_sample(i))
        voc.import_files(c, user["id"], {
            "item_id": item_id(i), "files": [{"name": "review.json", "content": data}],
        })
    _sample_report(c, user["id"])
