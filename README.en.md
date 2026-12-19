<div align="center">

# Walmart Research

**Open-source product research for Walmart US sellers. Check organic rankings, competitor prices, reviews and fulfillment costs before you place a purchase order.**

[**Download the offline case**](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [Try the demo](#try-the-demo) · [Hosted dashboard](https://wmtnb.com/) · [Sorftime](#sorftime-workspace) · [中文](README.md)

[![Version](https://img.shields.io/badge/version-2.3.66-086f68)](docs/release-notes.md)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![License](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![Interface](https://img.shields.io/badge/UI-Simplified_Chinese-193b4a)](#try-the-demo)

</div>

## Would you order 50 sofas today?

In the sample data, a competitor has just **28 written reviews**, but its organic rank jumped from 14th to 6th. The opportunity score is **84/100**. Open the evidence and you’ll see that the listing appeared in just **3 of 14 snapshots**. That’s enough to ask for a quote. Before committing to inventory, check whether the listing stays in the top ten.

[![Walmart Research dashboard showing 14 search snapshots for five competing sofas](docs/images/overview.png)](docs/sofa-case.md)

**Now compare two cartons for a different, $229 sofa.** Both weigh 65 lb. Reducing carton height by two inches changes the estimated fulfillment fee from $74.75 to $50.55. That’s **$1,210 across 50 units**. If the supplier charges $8 extra per unit to repack, the difference falls to **$810**.

**[Download the offline case (ZIP)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip)**, extract the entire folder and open `sofa-lab.html`. Select **English** and change the quantity or packing charge. Six spreadsheets and a searchable review report are included. No account, installation or API key is required.

> The case uses separate fictional datasets. The calculator compares two fixed fulfillment estimates and the repacking surcharge only. Storage, damage and returns are excluded. Check actual dimensions and applicable rates before quoting.

## Choose a starting point

| Goal | Where to start |
| --- | --- |
| Review the case with your team | [Illustrated case study (中文)](docs/sofa-case.md) · [Five-page PDF (中文)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf) |
| Explore the dashboard locally | [Run the demo](#try-the-demo) with 14 snapshots for `sofa`, 36 listings per snapshot and 432 simulated reviews |
| Explore sales and traffic keywords | [Sorftime walkthrough (中文)](docs/sorftime.md) · [Eight sample exports](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip) |
| Track your own products | [Self-hosting guide (中文)](docs/self-hosting.md) · [Hosted dashboard](https://wmtnb.com/) with approval for new accounts |

<details>
<summary><strong>Download individual examples</strong></summary>

| Download | What to look for |
| --- | --- |
| [Competitor workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx) | Follow Aster (100001) through the comparison, historical observations, and methodology sheets. |
| [Opportunity workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/opportunities.xlsx) | Trace each candidate’s score to its components, past observations, and sample size. |
| [Offline review report (in ZIP)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) | Open `cedar-reviews.html` in a browser to filter 144 simulated Cedar reviews and read the original comments. |
| [Carton inputs](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx) · [WFS results](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx) | Import the inputs in the local demo and compare billable weight, surcharges and fulfillment fees. |

</details>

[Feature guide (中文)](docs/features.md) · [Workflow](#follow-the-evidence) · [Contributing](CONTRIBUTING.md) · [Contact](#contact)

## Try the demo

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

## Sorftime workspace

**Which sofa would you research first at a $300 price ceiling?** Open **选品机会**, load the sofa example and enter `300` as the maximum price. Four of eight listings remain. Select **生成筛选报告** to recalculate the medians on that smaller group.

[![Filtered Sorftime shortlist with four sofas priced at or below $300](docs/images/sofa-shortlist.png)](docs/sorftime.md#不用积分先做一次选品)

The $229 loveseat has 810 estimated monthly sales and 46 reviews. Its estimated sales exceed the median of 685 units, and its review count falls below the median of 121.5. The $249 sofa has 730 estimated sales but 138 reviews. Use the two Sorftime spreadsheets in the offline case to check the figures.

**Is the competitor really second in organic search?** In a separate power bank example, the product ranks second in ads for `portable charger` but eighth organically. For `power bank`, it ranks second organically. Track both terms and keep sponsored and organic positions separate.

[![Traffic shares and sponsored and organic positions for a power bank across three keywords](docs/images/sorftime-positions.png)](docs/sorftime.md#沿着商品找到流量词)

| Feature | What to try |
| --- | --- |
| [Category research and shortlisting](docs/sorftime.md#类目热销榜与价格带) | Compare price bands and brand mix. Set a $300 ceiling in the [eight-sofa exercise](docs/sorftime.md#不用积分先做一次选品) and see why the $229 two-seater makes the shortlist. |
| [Competitors and variant sales](docs/sorftime.md#竞品销量与类目排名) | Compare up to 10 listings and inspect daily variant estimates. See why [higher sales coincided with a lower rank in one category](docs/images/sorftime-rank.png). |
| [Traffic keywords](docs/sorftime.md#沿着商品找到流量词) | Look up an Item ID, separate organic from sponsored positions, and check the competing listings and 30-day search volume for each term. |
| [Patent search](docs/sorftime.md#用图片和关键词查专利) | Start with a product image, keyword or applicant. Use a publication number to review jurisdiction, patent type and status. |
| [Reports and AI](docs/sorftime.md#先选平台再选-ai-入口) | Export to Excel or print to PDF. Choose from seven Walmart analysis templates. The separate Amazon AI Agent covers products and subcategories in nine marketplaces. |
| [Dashboard integration](docs/sorftime.md#把真实候选带回主看板) | Monitor terms, group products on a watchlist and check the search snapshots and customer reviews behind a decision. |
| [Batch queries and budgets](docs/sorftime.md#批量专利与费用控制) | Check up to 20 inputs per batch. Reuse saved results and preview credit costs before refreshing. |

**[Illustrated guide (中文)](docs/sorftime.md)** · **[Download eight Excel examples (ZIP)](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)** · **[Open the workspace](https://wmtnb.com/sorftime/)**

> Sign in to [wmtnb.com](https://wmtnb.com/) and select **Sorftime 工作台** below the WFS calculator. Sorftime v1.0.21 shares the dashboard login and is deployed separately. The repository and local demo do not include the service. The free examples use fictional data. Live queries require your own Sorftime Account-SK and may cost credits. Sales and revenue figures are estimates.

## Follow the evidence

**A competing sofa climbed from #11 to #1 and dropped $30 in price. Would you match the discount?**

Follow the green line in the [ranking overview](docs/images/overview.png). By day 10, the sofa was already at #4. Switch from rank (排名) to price (价格) and you'll see the first discount on day 11, when it actually slipped to #5. Comparing only the first and last snapshots would hide that sequence.

[Check the four observations in the workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx). Matching the discount on 50 units would cost $1,500 in revenue at the same volume. Start by checking whether the two products compete for the same customer.

### 1. Compare the listings before changing your price

Open **竞品对比** to compare two to five listings side by side. Mark your own listing and save the group for your next review.

Aster costs **$299.99** and ranks first organically. Meadow costs **$65 less** but has slipped three positions to fourth. Before matching Meadow's price, check the differences in style, reviews, and delivery. Then use **广告情景测算** to see how a price cut would affect your break-even cost per click.

![Five fictional sofas compared by price, organic rank, displayed position, and timestamped inventory signals](docs/images/comparison.png)

**How sensitive is the sales estimate?** The tracking page (产品追踪) divides written reviews by an assumed review rate. Aster has 242 written reviews. At 1% the model gives 24,200 units, and at 2% it gives 12,100. Neither figure measures actual orders or monthly sales. A separate estimate subtracts an assumed review lag from the earliest observed review date. Missing reviews, merged variants and incentives can change both estimates. [See the two estimates](docs/images/listing-estimates.png).

### 2. Check how often a promising newcomer appeared

In **智能选品**, look for new entrants, sustained rank gains, or highly ranked listings with few reviews. Select **查看依据** to inspect the evidence behind a score.

Studio Haven has only 28 written reviews and already ranks sixth organically. Its opportunity score is **84**, but it appears in just **3 of 14 snapshots**. Add it to your watchlist and see whether it holds that position.

![Opportunity screen showing Studio Haven's score alongside a separate low-confidence indicator](docs/images/opportunities.png)

### 3. Read the reviews behind the trend

Open **多竞品 VOC** to compare customer feedback across products. Cedar had **3 negative reviews out of 24** in the first 15-day window and **8 out of 24** in the last. The other two products moved in the opposite direction.

Select a cell to read the underlying comments. Across all three sofas, 17 negative reviews mention use or cleaning. Confusing instructions might call for better assembly diagrams. Stains that won't come out warrant a fabric test.

![Voice of the customer analysis with review sample sizes, negative review trends, and improvement priorities](docs/images/voc-analysis.png)

For a closer look, use **商品评论 VOC**. Filter by product variant, inspect complaints in four- and five-star feedback, and distinguish newly collected comments from newly published ones. Check whether each label came from a local rule or a configured model. Export filtered rows as CSV or JSON, save a searchable offline HTML report, or download the word cloud as a PNG.

![Single-item review dashboard with issue priorities and the supporting comments](docs/images/single-voc.png)

### 4. Test the cost of a higher bid

Open **广告情景测算** and select **试用示例**. This independent Sponsored Products example has $1,440 in ad spend, 2,400 clicks and 180 direct orders. That works out to $0.60 per click and $8 per order. Check the attribution window and include purchasing, inbound freight, fulfillment, commission and return costs before interpreting profit.

Switch from **实际核算** (actuals) to **情景测算** (planning). Hold budget utilization, conversion and cost assumptions steady. When average CPC rises from $0.60 to $0.72, the example’s projected contribution profit falls from **$447.66 to $123.05**. Compare this with the break-even CPC before changing a bid. You can export the assumptions as a CSV or JSON backup. The calculator does not place bids.

![US ad calculator showing spend, attributed sales, ROAS, orders and contribution profit](docs/images/ads.png)

### 5. Check fulfillment costs across a catalog

In **WFS 费用计算器 → 批量估算**, import the [two-carton workbook](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx). Compare the [exported rows](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx). Reducing carton height from 16 to 14 inches lowers billable weight from 144 to 126 lb. The base fee drops by $7.20 and the oversize surcharge by $17.00. Change the height in row 5 back to 16 inches and reimport. Both fulfillment fees should now read $74.75.

[![WFS estimates for two cartons weighing 65 lb each](docs/images/wfs-sofa.png)](docs/sofa-case.md#五装箱少两英寸差额有多大)

<details>
<summary>Single-item fees, storage and blank template</summary>

In **WFS 费用计算器**, select **填写示例**. The example shows $7.75 in fulfillment fees and $4.50 in commission on an item priced at $29.99. The $12.25 subtotal excludes the separate monthly storage estimate. Review billable weight, dimensions, category and prep options before comparing packages.

![WFS single-item estimator with a separate storage breakdown](docs/images/wfs.png)

For a batch, [download the Excel template](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/static/wfs-cost-template.xlsx), fill in the original columns, select **批量估算**, and check flagged rows before exporting. Use either inches and pounds or centimeters and kilograms. Verify current contract terms and rates before quoting a price.

</details>

### 6. Take the findings to your weekly meeting

Use [经营简报](docs/images/briefing.png) to revisit changes and follow alerts back to the original records. In a full installation, you can [preview the data](docs/images/ai-preview.png) before asking the [AI assistant](docs/images/assistant.png) for a second opinion. Export reports to Word or Excel, or print to PDF.

> Compare the first and last 15-day review windows for all three sofas. Show negative review counts and total rated reviews for each. Separate product changes from listing improvements. Cite the comments behind each recommendation and flag gaps in the evidence.

**报告中心** includes market selection, competitor reviews, customer feedback, weekly briefs and custom topics. Save a conversation as a report with its source summaries, or assemble a new report after reviewing the material. [See the report center](docs/images/reports.png).

## Working with your own data

| Task | How it works |
| --- | --- |
| Import research | Upload keyword lists (XLSX, CSV, TSV or TXT), saved pages (HTML or ZIP), review files (HTML, JSON or CSV), or a compatible keyword history backup. |
| Monitor a search term | **关键词总览** compares complete snapshots. Filter rank gains, drops, entrants, exits or price changes. Save filters, columns and sort order for the next snapshot. |
| Track an item across keywords | In **产品追踪**, enter an Item ID or link. Compare observed positions, postal codes and dates, then [annotate the timeline](docs/images/product-timeline.png) with ad, price, image or promotion changes. |
| Review bestseller lists | **TOP100 榜单** includes [20 presets and personal lists](docs/images/top100.png). Queue exports with images, resume a batch, and refresh missing, selected or stale inventory readings. Download Excel, CSV, JSON or product images as a ZIP. |
| Schedule repeat checks | **关键词与定时任务** lets you [schedule a group](docs/images/schedule.png) by weekday, month, specific dates or intervals. Preview upcoming runs in Beijing time. Check **采集记录** for progress or failed jobs. |
| Triage changes | Group watched items as your own, competitors or candidates. [Set thresholds](docs/images/alert-rules.png) for falling organic rank, discounts, inventory declines, negative reviews and high rank with few reviews. Open the underlying observations or export a daily or weekly brief. |
| Find past work | **Ctrl+K** opens [search, favorites and recent items](docs/images/search.png). Saved table views and watchlists serve different purposes. Watching an item does not initiate collection. |
| Ask a model | **AI 助手** supports personal providers, reusable prompts, streaming and up to five source summaries per question. Reopen the cited observations and charts before acting on an answer. |
| Run a team workspace | Accounts have separate data. Administrators approve sign-ups, enable or disable access and review management logs. With mail configured, verified users can reset passwords and subscribe to briefs. |

[Full illustrated guide (Chinese)](docs/features.md) · [Deployment](docs/self-hosting.md) · [Version notes](docs/release-notes.md) · [Contributing and tests](CONTRIBUTING.md)

**Collection.** Use **下载采集助手** in your workspace to download the [Chrome or Edge helper](docs/images/collector-setup.png). Load the extracted folder containing `manifest.json`, refresh your dashboard, then select **连接插件**. With local scheduling enabled, you can close the dashboard tab. Keep the computer awake, the browser open, the extension enabled, and the account signed in. Leave the dashboard tab open during manual batches. Complete any site verification yourself. Only process content you have permission to access and use under the relevant platform's terms.

**Interpretation.** Displayed rank includes sponsored placements. Organic rank is reported separately. Inventory signals reflect what the page allows a buyer to order and can vary with ZIP code, purchase limits, and fulfillment options. A change in the displayed quantity cannot establish sales volume. Review metrics cover the available sample.

**Optional AI.** Questions, selected summaries, and recent conversation context may be sent to the provider you configure. Check the preview and your provider's pricing before sending. Verify recommendations against the underlying records.

## Contribute

The dashboard uses FastAPI, SQLAlchemy, and vanilla JavaScript. You can run it locally with SQLite or deploy it with PostgreSQL and Docker Compose. The companion extension uses Manifest V3.

Have a better way to spot a rising product? [Open an issue](https://github.com/CALOS985/walmart-research/issues/new) with the change you observed, the metric you'd compare, and the decision it would affect. Please use synthetic data or redacted screenshots. If this saves you a weekly spreadsheet exercise, consider giving [Walmart Research](https://github.com/CALOS985/walmart-research) a **Star** so you can find it again.

## Contact

**CALOS · 卡洛研究所** · [@CALOS985 on GitHub](https://github.com/CALOS985)

For product conversations or business inquiries, scan the QR code below. Click the card for the full-resolution image.

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="CALOS business contact card with a QR code"></a>

## License and attribution

Walmart Research is an independent project. Neither Walmart nor Amazon sponsors or endorses it.

The project's original code is available under the [MIT License](LICENSE). The author reserves all rights to the contact card, including the portrait, logo, and QR code. The MIT license does not cover those assets. Third-party components retain their own [licenses and attribution](NOTICE.md).
