<div align="center">

# Walmart Research

**Track search rankings, compare competing listings, and turn customer reviews into product decisions.**

A self-hosted research dashboard for Walmart US sellers, analysts, and product teams.

[![Version](https://img.shields.io/badge/version-2.3.66-086f68)](https://github.com/CALOS985/walmart-research/releases)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![License](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![Interface](https://img.shields.io/badge/UI-Simplified_Chinese-193b4a)](#try-the-demo)

[中文版](README.md) · [Run the demo](#try-the-demo) · [See the workflow](#follow-the-evidence) · [Hosted dashboard](https://wmtnb.com/) · [Contact](#contact)

</div>

**A competing sofa climbed from #11 to #1 and dropped $30 in price. Would you match the discount?**

Follow the green line. By day 10, the sofa was already at #4. Switch from rank (排名) to price (价格) and you'll see the first discount on day 11, when it actually slipped to #5. Comparing only the first and last snapshots would hide that sequence.

![Keyword overview with five sofas tracked over 14 days and a detail panel showing the selected listing's price and inventory signal](docs/images/overview.png)

These screenshots show the actual dashboard with fictional data. The [sample dataset](examples/demo_seed.py) includes 14 daily snapshots of the `sofa` search results, 36 listings per snapshot, and 432 simulated reviews across three products.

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

## Follow the evidence

### 1. Compare the listings before changing your price

Open **竞品对比** to compare two to five listings side by side. Mark your own listing and save the group for your next review.

Aster costs **$299.99** and ranks first organically. Meadow costs **$65 less** but has slipped three positions to fourth. Before matching Meadow's price, check the differences in style, reviews, and delivery. Then use **广告情景测算** to see how a price cut would affect your break-even cost per click.

![Five fictional sofas compared by price, organic rank, displayed position, and timestamped inventory signals](docs/images/comparison.png)

### 2. Check how often a promising newcomer appeared

In **智能选品**, look for new entrants, sustained rank gains, or highly ranked listings with few reviews. Select **查看依据** to inspect the evidence behind a score.

Studio Haven has only 28 written reviews and already ranks sixth organically. Its opportunity score is **84**, but it appears in just **3 of 14 snapshots**. Add it to your watchlist and see whether it holds that position.

![Opportunity screen showing Studio Haven's score alongside a separate low-confidence indicator](docs/images/opportunities.png)

### 3. Read the reviews behind the trend

Open **多竞品 VOC** to compare customer feedback across products. Cedar had **3 negative reviews out of 24** in the first 15-day window and **8 out of 24** in the last. The other two products moved in the opposite direction.

Select a cell to read the underlying comments. Across all three sofas, 17 negative reviews mention use or cleaning. Confusing instructions might call for better assembly diagrams. Stains that won't come out warrant a fabric test.

![Voice of the customer analysis with review sample sizes, negative review trends, and improvement priorities](docs/images/voc-analysis.png)

### 4. Take the findings to your weekly meeting

Use [经营简报](docs/images/briefing.png) to revisit changes and follow alerts back to the original records. In a full installation, you can [preview the data](docs/images/ai-preview.png) before asking the [AI assistant](docs/images/assistant.png) for a second opinion. Export reports to Word or Excel, or print to PDF.

> Compare the first and last 15-day review windows for all three sofas. Show negative review counts and total rated reviews for each. Separate product changes from listing improvements. Cite the comments behind each recommendation and flag gaps in the evidence.

## Working with your own data

| Task | Where to start |
| --- | --- |
| Import existing research | Load keyword spreadsheets, saved pages, or compatible JSON backups. |
| Schedule keyword checks | In **关键词与定时任务**, select multiple keywords and choose weekdays, specific dates, daily runs, or intervals. |
| Track one product | In **产品追踪**, enter an Item ID or product URL to review changes over time. |
| Compare bestseller lists | Save personal list URLs in **TOP100 榜单**, export Excel files with images, and refresh inventory signals separately. |
| Estimate fulfillment costs | Use **WFS 费用计算器** for individual items or a batch template. |

**Collection.** Download the Chrome or Edge extension from your own installation. It reads pages in your local browser. Scheduled collection requires a running browser and a signed-in account. Complete any site verification yourself. Only process content you have permission to access and use under the relevant platform's terms.

**Interpretation.** Displayed rank includes sponsored placements. Organic rank is reported separately. Inventory signals reflect what the page allows a buyer to order and can vary with ZIP code, purchase limits, and fulfillment options. A change in the displayed quantity cannot establish sales volume. Review metrics cover the available sample.

**Optional AI.** Questions, selected summaries, and recent conversation context may be sent to the provider you configure. Check the preview and your provider's pricing before sending. Verify recommendations against the underlying records.

## Contribute

The dashboard uses FastAPI, SQLAlchemy, and vanilla JavaScript. You can run it locally with SQLite or deploy it with PostgreSQL and Docker Compose. The companion extension uses Manifest V3.

Have a better way to spot a rising product? [Open an issue](https://github.com/CALOS985/walmart-research/issues/new) with the change you observed, the metric you'd compare, and the decision it would affect. Please use synthetic data or redacted screenshots. If this saves you a weekly spreadsheet exercise, consider starring the repository.

## Contact

**CALOS · 卡洛研究所** · [@CALOS985 on GitHub](https://github.com/CALOS985)

For product conversations or business inquiries, scan the QR code below. Click the card for the full-resolution image.

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="CALOS business contact card with a QR code"></a>

## License and attribution

Walmart Research is an independent project, unaffiliated with and not endorsed by Walmart.

The project's original code is available under the [MIT License](LICENSE). The author reserves all rights to the contact card, including the portrait, logo, and QR code. The MIT license does not cover those assets. Third-party components retain their own [licenses and attribution](NOTICE.md).
