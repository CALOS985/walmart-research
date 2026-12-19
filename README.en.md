<div align="center">

# Walmart Research

[中文](README.md) · [Offline case](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [Demo](#try-the-demo) · [Contact](#contact)

</div>

When I think of Amazon product research, tools like SellerSprite, Helium 10 and Jungle Scout come to mind. When I sat down to research Walmart US, the hardest part was opening last week’s spreadsheet.

One cell said **“Ranked sixth. Watch closely.”** Sixth for which search? Did that include sponsored results? Did the seller cut the price before or after the listing climbed?

I could spend another morning opening product pages, checking prices and copying review counts. That still left the question I needed to answer at the product meeting. **If I can order just one sample this week, which one should it be?**

I built Walmart Research so I could open that same listing a week later, see the search results behind my note and check what had changed.

## A product research dashboard for Walmart US

**[Open wmtnb.com](https://wmtnb.com/)** · [Sorftime workspace](#sorftime-workspace) · [Five-page product guide (中文)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf)

[![The dashboard with keyword history, competing listings and the selected item’s price and inventory observations](docs/images/overview.png)](docs/images/overview.png)

Follow the green line. One listing climbed from 11th to first in the displayed results. Switch to the price view to see when the discount appeared. The screenshots show the working dashboard with fictional listings, rankings and reviews.

[![Market research, competitors, operations and AI analysis. Gold diamonds mark tools provided by the separate Sorftime service.](docs/images/feature-map.en.png)](docs/images/feature-map.en.png)

[Market research](#market-research) · [Competitors](#competitor-analysis) · [Sorftime](#sorftime-workspace) · [Reviews](#customer-reviews) · [Costs](#costs-and-profit) · [Operations](#scheduled-collection-and-alerts) · [AI](#ai-analysis) · [Case study](#would-you-order-50-sofas)

> The dashboard is MIT-licensed and self-hostable. The hosted site requires account approval. Sorftime runs separately. The [offline exercise](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) needs no account or installation.

## Market research

**A listing just entered the top ten. Is it new, or did it just enter your sample?**

1. **Find candidates in TOP100 榜单.** Choose from [20 preset lists](docs/images/top100.png) or save your own Walmart list URL. Filter missing details, queue exports with product images and refresh selected inventory observations.
2. **Compare searches in 关键词总览.** Keep the marketplace, sort order and ZIP code consistent. Compare the last two complete snapshots to see new arrivals, exits, rank changes and price moves. Save filters for the next review.
3. **Inspect scores in 智能选品.** Open **查看依据** to see the points for current position, momentum, high rank with few reviews, recent entry and premium-price stability. Check the number of observations alongside the score.

[![The opportunity shortlist shows scores, sample coverage, review counts and rank history](docs/images/opportunities.png)](docs/images/sofa-score.png)

The first time you see a listing in a search gives you a starting date for your own records. The product may have been available much earlier.

## Competitor analysis

**A competing sofa costs $65 less. Would you match it?** Open **竞品对比**, choose two to five listings, mark your own product and save the group. Aster sells for $299.99 and Meadow for $234.99. Check the titles and you’ll find a three-seater and a two-seater.

![Five products compared by price, organic rank, displayed rank and inventory observation time](docs/images/comparison.png)

For Aster, look up Item ID `100001` on the **历史趋势** sheet in the [competitor workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx). Displayed rank includes sponsored placements. Organic rank has its own column.

| Snapshot | Price | Displayed rank |
| --- | ---: | ---: |
| 1 | $329.99 | 11 |
| 10 | $329.99 | 4 |
| 11 | $299.99 | 5 |
| 14 | $299.99 | 1 |

The listing had climbed seven places by the tenth snapshot. The first time the lower price appeared, it slipped one position. The endpoints alone make it easy to give the discount too much credit.

Use **产品追踪** to follow one Item ID across terms. Add image changes, promotions and advertising adjustments to the [product timeline](docs/images/product-timeline.png). Before interpreting a stock change, check the observation time, ZIP code, fulfillment options and purchase limits. A drop of 12 units cannot establish 12 sales.

**How sensitive is a sales estimate to the review rate?** Aster has 242 written reviews. A 1% review rate implies 24,200 units, while 2% gives 12,100. Neither estimate measures actual orders or monthly volume. An assumed review lag also affects the estimated launch date.

[![Launch date and unit estimates with assumptions and source fields](docs/images/listing-estimates.png)](docs/features.md#上架时间与销量估算)

## Sorftime workspace

Start with the [hosted Sorftime workspace](https://wmtnb.com/sorftime/) when you have a category and price range in mind. After signing in, look below the WFS calculator for **Sorftime 工作台**. Take your shortlist back to the main dashboard to track it over time.

### Did higher sales mean a stronger position?

One power bank held its price at $25.99 as estimated monthly sales rose from 1,680 to 1,840 units. In **商品趋势 → 类目排名**, it moved from 21st to 14th in Power Banks but from 48th to 53rd in Portable Chargers.

[![One product moving in opposite directions in two categories](docs/images/sorftime-rank.png)](docs/sorftime.md#竞品销量与类目排名)

If Portable Chargers is your target, check the listings ahead of it there. Then look at [daily estimates for individual variants](docs/images/sorftime-sales.png) to compare specific capacities or colors.

### Was that second position paid or organic?

In **竞品反查词**, enter an Item ID. The sample listing ranks second in ads for `portable charger` but eighth organically. For `power bank`, it ranks second organically. Check the 30-day search volume and competing listings before adding either term to monitoring.

[![Traffic share by keyword and separate sponsored and organic positions](docs/images/sorftime-positions.png)](docs/sorftime.md#沿着商品找到流量词)

| Research task | What to try |
| --- | --- |
| [Explore a category](docs/sorftime.md#类目热销榜与价格带) | Check brands and price bands, filter by price, estimated sales, rating or reviews, then regenerate the report to update the medians. |
| [Compare competitors](docs/sorftime.md#竞品销量与类目排名) | Compare up to 10 products by price, estimated sales and category rank. Drill down to daily variant estimates. |
| [Screen a design](docs/sorftime.md#用图片和关键词查专利) | Look up images, keywords or applicants and keep publication numbers for further review. |
| [Control query costs](docs/sorftime.md#批量专利与费用控制) | Check up to 20 inputs per batch, reuse previous results and preview credit costs. |
| [Prepare a market report](docs/sorftime.md#先选平台再选-ai-入口) | Add notes and export to Excel or PDF. There are seven Walmart analysis templates. The separate Amazon AI Agent supports nine marketplaces. |
| [Follow real candidates](docs/sorftime.md#把真实候选带回主看板) | Monitor search terms, group watched items, review existing feedback and request a review collection task. |

**[Illustrated Sorftime guide (中文)](docs/sorftime.md) · [Eight sample spreadsheets](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)**

The examples require no credits or login. Sorftime v1.0.21 shares the hosted login and runs separately from the repository and local demo. Live data queries require your own Sorftime Account-SK and may use credits. Sales and revenue are estimates.

## Customer reviews

**One line about seat depth changed the photo I wanted from the factory.**

In **多竞品 VOC**, compare three products across 90 days. Cedar went from 3 low ratings out of 24 in the first 15 days to 8 out of 24 in the last 15. Aster went from 6 to 1 and Nord from 7 to 3, also with 24 ratings in each period.

[![Review trends for competing products with the number of ratings behind each percentage](docs/images/voc-analysis.png)](docs/images/cedar-feedback.png)

Open [Cedar’s last eight low ratings](docs/images/cedar-feedback.png). One buyer wrote, *“The seat depth is smaller than expected.”* I’d ask for a photo of a tape measure from the front of the back cushion to the front edge of the seat, with the cushions in place.

In [商品评论 VOC](docs/images/single-voc.png), filter by variant, check complaints in high ratings and separate newly collected reviews from newly published ones. Export filtered rows as CSV or JSON, save a searchable HTML report or download the word cloud.

[Download the sample reports](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip), extract them and open `cedar-reviews.html`. Search for `seat depth` among 144 simulated reviews.

## Costs and profit

### What changes when a carton gets smaller?

Use **WFS 费用计算器** to check packaged dimensions, weight, category and selling price. The [single-item view](docs/images/wfs.png) separates fulfillment, prep, commission and monthly storage. Both imperial and metric units are supported.

[![Fulfillment costs for two cartons with equal gross weight and different heights](docs/images/wfs-sofa.png)](docs/sofa-case.md#五装箱少两英寸差额有多大)

In **批量估算**, import the [two-carton workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx) and compare the [exported rows](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx). Change the height in row 5 from 14 to 16 inches and reimport. Both fulfillment fees should read $74.75. Use the [blank template](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/static/wfs-cost-template.xlsx) for your own catalog.

### What if clicks cost 20% more?

Open **广告情景测算** and select **试用示例**. In this separate [Sponsored Products example](docs/images/ads.png), $1,440 in spend buys 2,400 clicks and generates 180 direct orders. That works out to $0.60 per click and $8 per order.

Hold budget utilization, conversion and other costs steady. **When CPC rises from $0.60 to $0.72, estimated contribution profit falls from $447.66 to $123.05.**

[![Estimated contribution profit at three cost-per-click levels](docs/images/ads-profit.png)](docs/features.md#广告情景测算)

Include purchasing, inbound freight, duties, storage and returns when estimating break-even CPC. Check that referral fees have only been counted once.

## Scheduled collection and alerts

- **Schedule checks.** [Set a plan for a group of terms](docs/images/schedule.png) by weekday, month, selected dates or intervals. Preview the next three runs in Beijing time.
- **Watch for changes.** Group your own products, competitors and candidates. [Five alert types](docs/images/alert-rules.png) cover falling organic rank, price cuts, inventory declines, recent negative reviews and high rankings with few reviews.
- **Trace each alert.** Open **经营简报** to compare the previous and current readings. Export daily or weekly briefs. With mail configured, subscribe through a verified email address.

[![An operating brief showing risks, opportunities and the records behind notifications](docs/images/briefing.png)](docs/features.md#经营简报)

Connect the [Chrome or Edge helper](docs/self-hosting.md#连接采集助手) for live collection. With local scheduling enabled, the dashboard tab can close. Keep the computer awake, browser running, extension enabled and account signed in. Manual batches need the dashboard tab to stay open. Complete site verification yourself.

## AI analysis

When a weekly report says a competitor had a strong week, I want the listing and the observations behind that claim. Select up to five source summaries in **AI 助手**, [preview them](docs/images/ai-preview.png) and save a question like this for your next meeting.

> Group each product under “order a sample,” “keep watching” or “hold.” For each, cite the Item ID, number of observations and one supporting figure. Separate issues a listing edit could address from those that require a sample inspection. List missing dimensions, review text or costs.

[![Report center with product, competitor, review and weekly report templates](docs/images/reports.png)](docs/features.md#报告中心)

Follow citations back to the summaries and charts. Save an answer as a product selection report, competitor review, customer insight report, weekly brief or custom report. Export to Word or Excel, or print to PDF.

The dashboard requires a [configured model provider](docs/self-hosting.md#接入个人模型) for AI generation. Questions, selected summaries and conversation context may be sent to that provider. Check the preview and costs before sending. Online model calls are disabled in the demo.

## Would you order 50 sofas?

The supplier asks if I want 25 in ivory and 25 in gray. Once I start choosing colors, I’ve already decided to buy all 50. Here’s what I check first.

**1. The score.** Studio Haven has just 28 written reviews. Its organic rank moved from 14th to 11th to 6th. It scored 84/100 but appeared in only 3 of 14 snapshots. I’d request a quote and watch for another week. [Inspect the evidence](docs/images/sofa-score.png).

**2. The price range.** In Sorftime’s sofa example, cap the price at $300 and select **生成筛选报告**. Four of eight listings remain. The median estimated monthly volume is 685 units, and the median review count is 121.5.

[![Filtered shortlist with the $229 loveseat marked for review](docs/images/sofa-shortlist.png)](docs/sorftime.md#不用积分先做一次选品)

At $229, one listing has 810 estimated monthly sales and 46 reviews. The $249 listing has 730 estimated sales and 138 reviews. Both clear the sales threshold, but the first has fewer reviews than the group median. I’d start with its dimensions and ask the supplier to measure usable seat depth.

**3. The packaging quote.** For this exercise, assume a $229 sofa ships in one 65 lb carton. Keep length and width at 48 and 26 inches. Change only the height.

| Per unit | 16-inch carton | 14-inch carton |
| --- | ---: | ---: |
| Billable weight | 144 lb | 126 lb |
| Base fee | $54.75 | $47.55 |
| Oversize fee | $20.00 | $3.00 |
| Fulfillment fee | **$74.75** | **$50.55** |

The estimated difference is **$1,210 across 50 units**. At an $8 repacking charge per unit, the difference falls to $810. At $25, the smaller carton costs $40 more for the batch.

I’d request one sample packed both ways, with photos of the sealed cartons and of the cushions after unpacking. The bulk order can wait until I know what the smaller package does to the product.

**[Download the offline exercise](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip)**, extract the entire folder and open `sofa-lab.html`. Choose **English** to change the quantity and surcharge. Six spreadsheets and a searchable review report are included. The exports use Chinese labels.

The dashboard, Sorftime and packaging examples use separate fictional datasets. The exercise compares fulfillment and repacking only. Storage, damage and returns are excluded. Check actual dimensions and applicable rates for real quotes. [Read the full story in Chinese](docs/sofa-case.md).

## Open source and getting started

[![Version](https://img.shields.io/badge/version-2.3.66-086f68)](docs/release-notes.md)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![License](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![Interface](https://img.shields.io/badge/UI-Simplified_Chinese-193b4a)](#try-the-demo)

| Goal | Starting point |
| --- | --- |
| Explore the sample without installing | [Offline exercise](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [Five-page guide (中文)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf) · [Sorftime workbooks](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip) |
| Explore the dashboard locally | [Demo](#try-the-demo) with 14 snapshots for `sofa`, 36 products per snapshot and 432 simulated reviews. [Guided tour (中文)](docs/tour.md) |
| Keep your research | Use the [hosted site](https://wmtnb.com/) or [run locally](docs/self-hosting.md#本地运行). Import keyword lists, saved pages, review files or compatible backups. |
| Run a team workspace | [Deploy with Docker Compose and PostgreSQL](docs/self-hosting.md#服务器部署). Accounts have separate data. Administrators manage access, mail and activity records. |
| Inspect the implementation | [Source](https://github.com/CALOS985/walmart-research) · [Architecture and tests](CONTRIBUTING.md) · [Features](docs/features.md) · [Version notes](docs/release-notes.md) |

<details>
<summary><strong>Download individual examples</strong></summary>

| Download | What to look for |
| --- | --- |
| [Competitor workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx) | Follow Aster (100001) through the comparison, historical observations, and methodology sheets. |
| [Opportunity workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/opportunities.xlsx) | Trace each candidate’s score to its components, past observations, and sample size. |
| [Offline review report (in ZIP)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) | Open `cedar-reviews.html` in a browser to filter 144 simulated Cedar reviews and read the original comments. |
| [Carton inputs](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx) · [WFS results](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx) | Import the inputs in the local demo and compare billable weight, surcharges and fulfillment fees. |

</details>

### Try the demo

The **interface is in Simplified Chinese**. This guide includes the Chinese menu labels so you can follow along. The local demo requires Python 3.12. You can explore the sample without an account, browser extension, or API key.

```bash
git clone https://github.com/CALOS985/walmart-research.git
cd walmart-research
```

You can also [download the ZIP](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip) and open a terminal in the extracted folder.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe demo.py
```

**macOS / Linux**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python demo.py
```

Open the **one-time local link** printed in your terminal. Keep the link private. If port 4210 is busy, add `--port 0` to the last command. Press `Ctrl+C` to stop the demo and remove the temporary database.

Live collection, email, and online AI are disabled in the demo. For persistent data, follow the [self-hosting guide in Chinese](docs/self-hosting.md). New accounts on the hosted site require administrator approval.

<details>
<summary>Stack and everyday shortcuts</summary>

The dashboard uses FastAPI, SQLAlchemy and vanilla JavaScript. Local deployments can use SQLite. The browser companion uses Manifest V3. Use `Ctrl+K` to [search and save favorites](docs/images/search.png) across products, keywords, lists and reports. Monitoring views can retain your preferred filters and sort order. Only collect content you are authorized to access and use under the applicable platform terms.

</details>

## Why I open-sourced the dashboard

I’m CALOS, the person behind 卡洛研究所. I work on internet products, cross-border e-commerce, AI and one-person companies. I built Walmart Research to explore a question I keep coming back to. How much of a team’s research can one person handle with good software?

A seller can spend the morning picking products, the afternoon checking dimensions with a factory and the evening looking at ad spend. Two weeks later, the spreadsheet still has the score. The reason for shortlisting the product is much harder to recover.

That’s why I made the dashboard code public. You can [inspect how those 84 points were awarded](service/opportunities.py), keep records on your own machine and adapt the method to your category.

I’d like to make it easier to find genuinely comparable products when a list mixes sizes and variants. I also want a shorter path from an AI recommendation to the review, price observation or cost behind it.

[What number do you still copy into a spreadsheet every week?](https://github.com/CALOS985/walmart-research/issues/new) Share the decision it would change, using fictional data or redacted screenshots. If the project helped you skip a spreadsheet chore, a **Star** makes it easier to find next time.

### Contact

**CALOS · 卡洛研究所** · [GitHub @CALOS985](https://github.com/CALOS985) · [wmtnb.com](https://wmtnb.com/)

For conversations about independent development, cross-border e-commerce, AI tools or business collaboration, scan the card below.

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="CALOS business contact card with a QR code"></a>

### License and attribution

Walmart Research is an independent project. Neither Walmart nor Amazon sponsors or endorses it.

The project's original code is available under the [MIT License](LICENSE). The author reserves all rights to the contact card, including the portrait, logo, and QR code. The MIT license does not cover those assets. Third-party components retain their own [licenses and attribution](NOTICE.md).
