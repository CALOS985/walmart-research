<div align="center">

# Walmart Research

**An open-source product research dashboard for Walmart US sellers**

[![Release](https://img.shields.io/badge/v2.3.67-Release-086f68)](https://github.com/CALOS985/walmart-research/releases/tag/v2.3.67)
[![MIT](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](#try-the-demo)
[![Docker](https://img.shields.io/badge/Docker-Compose-225194)](docs/self-hosting.md#服务器部署)

**[Request a hosted account →](https://wmtnb.com/login?lang=en#register)** · [Sign in](https://wmtnb.com/login?lang=en) · [Case study](#would-you-order-50-sofas) · [Local demo](#try-the-demo) · [中文](README.md)

</div>

**A competitor cut its price by $30 and rose from #11 to #1. Did the discount do the work?** By the tenth snapshot, this sofa was already fourth at full price. When the lower price first appeared, it actually slipped to fifth.

[![Select competitors and switch between rank and price for the same keyword](docs/images/keyword-demo.gif)](docs/tour.md)

> [Apply for access](https://wmtnb.com/login?lang=en#register) with an email verification code. If you see the login screen, select **Request an account** (申请注册). An administrator approves new accounts. Once approved, you can save research over time, schedule checks and export reports.

Examples use fictional products and observations. English is available for sign-in, registration, password recovery, dashboard navigation and key trend controls. Many detail screens, sample exports and the [illustrated guide](docs/Walmart-Research-Guide.pdf) are in Simplified Chinese.

## Why I built this

When I think of Amazon product research, tools like SellerSprite, Helium 10 and Jungle Scout come to mind. When I sat down to research Walmart US, the hardest part was opening last week’s spreadsheet.

One cell said **“Ranked sixth. Watch closely.”** Sixth for which search? Did that include sponsored results? Did the seller cut the price before or after the listing climbed?

I could spend another morning opening product pages, checking prices and copying review counts. That still left the question I needed to answer at the product meeting. **If I can order just one sample this week, which one should it be?**

I built Walmart Research so I could open that same listing a week later, see the search results behind my note and check what had changed.

## What you can investigate

| Seller question | Where to look |
| --- | --- |
| Is a new listing worth following? | Start with a [Top 100 list](docs/images/top100.png), then check search rank, appearances and review count in [opportunities](docs/images/opportunities.png). |
| Why is a competing product cheaper? | [Compare 2–5 items](docs/images/comparison.png) side by side. Check sizes, variants and pricing history first. |
| Which complaints are getting worse? | Compare low ratings in matching time windows and [open the underlying comments](docs/images/cedar-feedback.png). |
| Can I afford a higher ad bid? | Compare [click cost scenarios](docs/images/ads-profit.png) after accounting for fulfillment, overhead and returns. |
| What changed while I was away? | [Schedule checks](docs/images/schedule.png) and trace alerts in the [daily brief](docs/images/briefing.png) to the observations that triggered them. |
| How can I check an AI recommendation? | [Preview the data](docs/images/ai-preview.png), then inspect the citations in a saved report before exporting. |

<details>
<summary>See all 20 features</summary>

![Four research areas. Gold diamonds indicate the separate hosted Sorftime service.](docs/images/feature-map.en.png)

[Feature reference in Chinese](docs/features.md) · [Dashboard screenshot](docs/images/overview.png)

</details>

## Would you order 50 sofas?

A supplier has room for 25 cream and 25 gray sofas in this production run. What would you check before committing?

**1. Check the sample behind the score.** Studio Haven earned 84 points. Its organic rank went from 14 to 11 to 6, but it appeared in just three of 14 snapshots. Ask for a quote and watch for another week before ordering.

[![Filter the shortlist and open the scoring breakdown](docs/images/selection-demo.gif)](docs/images/sofa-score.png)

**2. Ask the factory a better question.** Across 432 simulated reviews for three products, Cedar’s one- and two-star ratings rose from 3 of 24 to 8 of 24 in comparable 15-day windows. One buyer complained about shallow seating. Ask for a photo showing the usable depth with the back cushion in place.

**3. Check the packed dimensions.** The sample weighs 65 lb in either carton. Cutting the height by two inches changes both the billable weight and the oversize fee in this example.

| Per sofa | 48 × 26 × 16 in | 48 × 26 × 14 in |
| --- | ---: | ---: |
| Billable weight | 144 lb | 126 lb |
| Base fulfillment | $54.75 | $47.55 |
| Oversize fee | $20.00 | $3.00 |
| Total fulfillment | **$74.75** | **$50.55** |

**The difference on 50 units is $1,210.** If the factory charges $8 extra per unit to repack, the saving falls to $810. At $25 extra, the smaller carton costs $40 more for the batch.

[Download the exercise ZIP](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip), extract all files, open `sofa-lab.html` and select **English**. The bundle includes six spreadsheets and a searchable review report. The exercises use independent fictional samples. Confirm the packed measurements and applicable rates before quoting. The calculation excludes storage, damage and returns.

### Check the evidence in a report

Open the sample Aster report in **Reports** and select its citation to see the price and ranking series. This report comes with the demo. No model is called. To generate new reports, configure your own model and review what questions, summaries and recent messages will be sent to your provider.

[![Open the simulated Aster report and follow its source reference](docs/images/report-demo.gif)](docs/images/reports.png)

For a second exercise, open the ad calculator and select **试用示例** (load sample), then **情景测算** (scenario). With the other assumptions fixed, raising cost per click from $0.60 to $0.72 cuts projected contribution profit from $447.66 to $123.05.

**[Start tracking your own category →](https://wmtnb.com/login?lang=en#register)**

## Run the dashboard

| Option | What you need |
| --- | --- |
| [Hosted workspace](https://wmtnb.com/login?lang=en#register) | Verified email and administrator approval. Connect the browser companion to collect live observations. |
| [Local demo](#try-the-demo) | Windows x64 bundle or Python 3.12. The temporary database is removed on exit. Live collection, email and online AI are disabled. |
| [Self-hosting](docs/self-hosting.md) | SQLite for a local deployment or Docker Compose and PostgreSQL for a team. You manage accounts and email delivery. |

Scheduled collection requires an awake computer, a running Chrome or Edge browser, the enabled extension and an active login. Inventory readings can vary by delivery area, purchase limits and fulfillment method. A drop in available units cannot establish sales.

### Try the demo

**Windows x64** · Download the Windows ZIP from [Releases](https://github.com/CALOS985/walmart-research/releases/tag/v2.3.67), extract it in full and run `WalmartResearchDemo.exe`. Press Enter in its console to stop. The executable is unsigned. Checksums and source are provided with the release.

**From source** · Install Python 3.12 and [download the source ZIP](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip). Open a terminal in the directory containing `demo.py`.

<details>
<summary>Show Windows, macOS and Linux commands</summary>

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

</details>

Open the **one-time local link** printed in your terminal. Keep the link private. If port 4210 is busy, add `--port 0` to the last command. Press `Ctrl+C` to stop the demo and remove the temporary database.

Choose **English** in the top bar and open the keyword `sofa`. [Compare the observations](docs/samples/comparison.xlsx) for Aster (Item ID 100001) on snapshots 10 and 11.

### Sorftime workspace

[Sorftime](https://wmtnb.com/sorftime/) is a separately deployed service that shares the hosted account. It is excluded from this repository and the demo. Live queries require your own Account-SK and may consume points. Treat sales and revenue figures as estimates.

[Illustrated guide in Chinese](docs/sorftime.md) · [Eight sample exports](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)

## Roadmap

- [x] Rank and price history, competitor comparisons, multi-product review analysis, WFS scenarios and traceable reports
- [x] Windows demo, English account forms and key dashboard navigation
- [ ] Improve comparisons across sizes and variants
- [ ] Link recommendations more directly to original reviews and cost details
- [ ] Expand English coverage across analysis pages and exports

[Release notes](docs/release-notes.md) · [Contributing](CONTRIBUTING.md) · [Report an issue or request a feature](https://github.com/CALOS985/walmart-research/issues/new/choose)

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
