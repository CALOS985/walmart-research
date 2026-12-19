<div align="center">

# Walmart Research

[English](README.en.md) · [免安装案例](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [本地演示](#本地演示) · [关于作者](#为什么我要把这个项目开源)

</div>

做亚马逊选品，我会想到卖家精灵、Helium 10、Jungle Scout。转到沃尔玛美国站，每到周一，我最怕打开的反倒是自己做的那张 Excel。

上周我在表里记了一句「第 6 名，重点关注」。可哪个词下面的第 6 名？算上广告位了吗？对手是先降价才冲上来的，还是早就排在前面了？

几十个商品页，价格、排名、库存、评论数，今天抄一遍，明天再抄一遍。等到选品会，哪款销量在涨、哪个新品值得跟，还是得从头查。**这周只有一次打样机会，该把它给谁？**

**我们花了大量时间收集数据，真正留给分析和决策的时间却越来越少。**

我一直没找到一款完全合用的沃尔玛选品工具，干脆自己做一个。我希望下周再点开「第 6 名」，能找回当时的搜索结果，还能看清这七天到底变了什么。

## 沃尔玛智能选品与市场调研工作台

**[🌐 wmtnb.com](https://wmtnb.com/)** · [Sorftime 工作台](#sorftime-工作台) · [产品指南 PDF](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf)

[![网站全景。左侧为调研工具，主区域显示关键词、竞品趋势和当前商品的价格与库存](docs/images/overview.png)](docs/images/overview.png)

这是工作台的「关键词总览」。沿着绿色曲线看，同一款商品的展示排名从第 11 升到第 1。切换到「价格」，就能核对第一次观察到降价的日期。图中与下文的商品、排名和评论均为演示样本。

[![四大模块和 20 项功能。市场调研、竞品分析、智能运营与 AI 分析，金色菱形标出在线 Sorftime 功能](docs/images/feature-map.png)](docs/images/feature-map.png)

[市场调研](#市场调研) · [竞品分析](#竞品分析) · [Sorftime](#sorftime-工作台) · [买家评论](#voc-评论分析) · [利润与成本](#利润与成本测算) · [自动化运营](#自动化运营) · [AI 分析](#ai-智能分析) · [选品实战](#完整选品实战) · [完整指南](docs/features.md)

> 主看板源码采用 MIT 许可，支持本地演示和自托管。图中金色菱形标注的功能由单独部署的 Sorftime 提供。在线版新账号需管理员审批。想先看看结果，可以直接[下载离线案例](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip)。

## 市场调研

**昨天还没见过的商品，今天突然进了前十。是新机会，还是昨天根本没采到它？**

我先从品类里挑一批商品，再缩小到买家会搜的词。榜单帮我挑出对手，连续的搜索记录帮我看清它是偶尔露面，还是每天都排在前面。

1. **用 [TOP100 榜单](docs/features.md#top100-榜单)找候选。** 从 20 个预设榜单里多选，也能保存自己的榜单地址。按页面角标、详情和库存缺失情况筛选，导出带主图的 Excel。[看榜单界面](docs/images/top100.png)
2. **用 [关键词总览](docs/features.md#关键词总览)看变化。** 固定站点、排序和邮编，对比最近两次完整快照。先找新进榜、跌出榜和改价商品，再把同一款放到几个关键词下看。
3. **用 [智能选品](docs/features.md#智能选品)排调研顺序。** 看当前位次、排名动量、低评论高排名、新晋上榜和高价稳位。点「查看依据」，能看到每一项加了几分，以及这件商品到底出现过几次。

[![智能选品同时列出机会分、样本可信度、评论和排名走势](docs/images/opportunities.png)](docs/images/sofa-score.png)

我会把机会分和样本量放在一起读。第一次进入我的观察范围，可能只是因为它刚刚挤进前几页。要判断它上架了多久，还可以去追踪页查最早见到的评论。

## 竞品分析

**对手便宜 65 美元，先看一眼它少了什么。** 在「竞品对比」里并排选 2–5 件商品，标出自家款，保存组合。示例里的 Aster 卖 299.99 美元，Meadow 卖 234.99 美元。翻开规格才发现，一个是三座，一个是双人款。

![五款商品的售价、自然排名、展示排名与库存观测时间](docs/images/comparison.png)

**对手降价以后，排名真的涨了吗？** 打开[竞品历史表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx)，在「历史趋势」里找 Aster（`100001`）。这里看的是包含广告位的展示排名，表中另有自然排名。

| 第几次观察 | 价格 | 展示排名 |
| --- | ---: | ---: |
| 第 1 次 | $329.99 | 11 |
| 第 10 次 | $329.99 | 4 |
| 第 11 次 | $299.99 | 5 |
| 第 14 次 | $299.99 | 1 |

第 10 次价格还没变，它已经上升了 7 位。第一次观察到降价时，反而退了一位。只看首尾两个数，很容易高估这 30 美元折扣的作用。

在「产品追踪」里输入 Item ID 或链接，可以跨关键词查看排名、价格和最后出现时间。把促销、换主图、调广告的日期记在[商品时间线](docs/images/product-timeline.png)上，下次复盘就有了对照。

### 库存少了 12 件，能当作卖了 12 件吗？

库存参考会受配送邮编、限购和履约方式影响。先看两次的观测时间与地区，再决定是否要补查。直接把库存差当成订单量，容易误判补货节奏。

主看板还可以用最早已见评论推算上架时间，用文字评论数和假设留评率估算销量。以 Aster 的 242 条文字评论为例，留评率设为 1% 得到 24,200 件，改为 2% 就变成 12,100 件。**这个估算对留评率很敏感，不能当成真实订单或月销。**

[![上架时间和销量估算，标明计算假设和数据来源](docs/images/listing-estimates.png)](docs/features.md#上架时间与销量估算)

## Sorftime 工作台

如果我手里只有一个品类和目标价，通常会先打开 [Sorftime](https://wmtnb.com/sorftime/)。登录 [wmtnb.com](https://wmtnb.com/) 后，入口就在左侧「WFS 费用计算器」下方。选定对手和搜索词后，再回主看板持续观察。

### 同一件商品，销量增加了，为什么排名却掉了？

一款充电宝售价一直是 25.99 美元，预估月销量从 1,680 件增至 1,840 件。打开「商品趋势 → 类目排名」就能看到，它在 Power Banks 从第 21 升到第 14，在 Portable Chargers 却从第 48 降到了第 53。

[![同一款充电宝的两条类目排名，一条上升 7 位，另一条下降 5 位](docs/images/sorftime-rank.png)](docs/sorftime.md#竞品销量与类目排名)

如果要进入 Portable Chargers，我会先看这个类目里排在它前面的商品，再按容量、颜色等具体变体查[子体日销量](docs/images/sorftime-sales.png)。只看整款商品的月销量，很难判断该先做哪个规格。

### 竞品排第 2，靠的是哪个词、哪种位置？

用 Item ID 进入「竞品反查词」。同一款充电宝在 `portable charger` 下的广告位是第 2，自然位是第 8。换成 `power bank`，自然位才是第 2。

[![竞品流量关键词反查，左侧看流量占比，右侧区分自然曝光位与广告曝光位](docs/images/sorftime-positions.png)](docs/sorftime.md#沿着商品找到流量词)

下一步，我会查这两个词的近 30 天搜索量、相关商品和首页竞争情况。确认跟自己的规格匹配，再把真实候选词加入主看板监控，给对应商品分组，安排采集。

### 从类目到选品会，还能查什么？

| 手里有的线索 | 在 Sorftime 里怎么查 |
| --- | --- |
| 品类和目标售价 | [查热销榜与价格带](docs/sorftime.md#类目热销榜与价格带)，看品牌分布，再按售价、预估销量、评分和评论数筛选。点「生成筛选报告」重算当前样本的中位数 |
| 几条竞品链接 | [最多对比 10 款](docs/sorftime.md#竞品销量与类目排名)，并排查月度价格、销量趋势和类目排名，再查具体变体 |
| 一张产品图 | [做外观专利初筛](docs/sorftime.md#用图片和关键词查专利)，按图、关键词或申请人查线索，保留公开号供进一步复核 |
| 一批重复查询 | [批量处理与预算](docs/sorftime.md#批量专利与费用控制)，每批最多 20 项，先查历史、预览积分，再决定哪些数据需要更新 |
| 准备开会的候选清单 | [导出市场报告](docs/sorftime.md#先选平台再选-ai-入口)，写调研备注、保存 Excel 或打印为 PDF。Walmart 提供 7 种 AI 分析模板，另有覆盖 9 个站点的 Amazon AI Agent |
| 决定长期追踪的对手 | [主看板联动](docs/sorftime.md#把真实候选带回主看板)，添加关键词、分组关注商品、核对已有评论，也能发起评论采集任务 |

**[看 Sorftime 完整图解](docs/sorftime.md) · [下载 8 份 Excel 示例](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)**

示例无需登录或积分。Sorftime v1.0.21 与主看板共用登录，单独部署，未包含在仓库和 `demo.py` 中。正式查询需自备 Sorftime Account-SK，可能消耗积分。销量、销售额均为估算值。

## VOC 评论分析

**一条「坐起来比预期浅」的差评，能改变你发给工厂的验收要求。**

在「多竞品 VOC」里，我选了 3 款产品、90 天，把每款最初和最后 15 天的低星评价放在一起。每个时间段各有 24 条有效评分。

| 商品 | 最初 15 天的 1–2 星评价 | 最后 15 天 | 变化 |
| --- | ---: | ---: | --- |
| Aster | 6 / 24 | 1 / 24 | 少了 5 条 |
| Cedar | 3 / 24 | 8 / 24 | 多了 5 条 |
| Nord | 7 / 24 | 3 / 24 | 少了 4 条 |

[![多竞品 VOC 对比各时段的有效评分数和差评率，点击查看原文](docs/images/voc-analysis.png)](docs/images/cedar-feedback.png)

点开 Cedar 的 [8 / 24](docs/images/cedar-feedback.png)，其中一条写着 *The seat depth is smaller than expected.* 我会请工厂把靠包放好，从靠包前沿量到坐垫前沿，拍一张带卷尺的照片。外深和实际坐深，买家很容易混淆。

回到[单品评论报告](docs/images/single-voc.png)，还能按变体筛选、查高星评价里的抱怨、比较两次导入新增的问题。低星评价给了我一个验收方向。要不要改结构，还得核对相同规格的其他评论并实测样品。

[下载离线评论报告](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) · 解压后打开 `cedar-reviews.html`，搜索 `seat depth`，在 144 条模拟评论里查原话。

## 利润与成本测算

### 包装变小，哪一项费用跟着变？

在「WFS 费用计算器」输入含包装的尺寸、重量、售价和类目。展开[单件明细](docs/images/wfs.png)，分开看计费重量、配送费、预处理、佣金和月仓储。支持英寸与磅，也支持厘米与千克。

[![同一商品两套外箱的 WFS 配送费、附加费和仓储估算](docs/images/wfs-sofa.png)](docs/sofa-case.md#五装箱少两英寸差额有多大)

[下载两套包装输入表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx)，进入「批量估算 → 选择文件」，与[导出明细](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx)对照。再把第 5 行箱高从 14 改回 16 英寸，重新导入。两行配送费应当都变成 74.75 美元。给整批 SKU 核价时，可以改用[空白模板](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/static/wfs-cost-template.xlsx)。

### 点击贵了两成，利润还能剩多少？

「广告情景测算」里的独立示例花了 1,440 美元，获得 2,400 次点击和 180 笔广告商品订单。平均每次点击 0.60 美元，每单广告成本 8 美元。[查看实际核算](docs/images/ads.png)

切换到「情景测算」，保持预算使用率、转化和其他成本假设不变。**平均点击成本从 0.60 升到 0.72 美元，预计贡献利润就从 447.66 降到 123.05 美元。**

[![广告情景测算对比三档平均点击成本下的贡献利润](docs/images/ads-profit.png)](docs/features.md#广告情景测算)

把采购、头程、关税、退货和仓储成本填全，再看保本点击成本。若已经单列佣金，别把含佣金的 WFS 合计再填进配送费。

## 自动化运营

到了下周一，我会先打开经营简报。哪些商品跌出自然排名前十？哪个对手降了价？点开一条提醒，就能核对触发它的两次记录。

- **排好采集时间。** 给一组词[批量设置计划](docs/images/schedule.png)，按工作日、月末、指定日期或间隔运行。保存前能预览接下来三次采集时间。
- **让提醒带上证据。** 分开关注自家款、竞品和候选款。按组设置[五类预警](docs/images/alert-rules.png)，覆盖自然排名、竞品降价、库存下降、近期差评和低评论高排名。
- **从提醒回到原始记录。** 在经营简报里按风险、机会或未读筛选，打开触发条件和前后数值。支持导出日报、周报，配置邮件服务后可订阅到已验证邮箱。

[![经营简报展示风险、机会和通知中心，点击通知可核对变化](docs/images/briefing.png)](docs/features.md#经营简报)

正式采集需要[连接 Chrome 或 Edge 助手](docs/self-hosting.md#连接采集助手)。开启本机定时采集后可以关闭看板标签页，但电脑要保持唤醒、浏览器运行、助手启用且账号已登录。手动批量任务需要保留看板标签页。[查看连接排查步骤](docs/features.md#采集助手连接与排查)

## AI 智能分析

**周报里写着「本周竞品表现强劲」，我会追问两件事。具体是哪款商品？哪几次记录能证明？**

在主看板的 AI 助手里，按关键词、Item ID 或日期选择最多 5 份摘要，发送前先看[引用预览](docs/images/ai-preview.png)。下面是我会保存的选品会提问。

> 把候选款分成先要样、继续观察和暂缓三组。每款写明 Item ID、出现次数和一个支持判断的数字。把评论问题分成能靠详情页说清的、需要工厂改样的两类。缺少尺寸、评论原文或成本时，请列出下一步要补的资料。

[![报告中心可选择市场选品、竞品复盘、评论洞察和经营周报，支持检索和导出](docs/images/reports.png)](docs/features.md#报告中心)

从回答里的来源编号能回看摘要和图表。确认后可存为市场选品、竞品复盘、评论洞察、经营周报或自定义报告，导出 Word、Excel 或打印为 PDF。

主看板 AI 需[配置个人模型](docs/self-hosting.md#接入个人模型)。问题、摘要与相关对话可能发送到所选服务商，请先核对内容和费用。本地演示关闭了在线模型调用。


## 完整选品实战

### 50 张沙发，今天订不订？

> 工厂问，米白和浅灰各做 25 张行不行？今天定下来，还能赶上这批面料。

一旦开始分颜色，我就在心里买下了 50 张沙发。我会先拿出三份记录，再回工厂。

[![我做了一个沃尔玛选品网站，点击阅读卡洛斯的完整选品案例](docs/images/walmart-research.jpg)](docs/sofa-case.md)

**第一份，84 分的选品清单。** Studio Haven 只有 28 条文字评论，自然排名从第 14 升到第 11，再升到第 6。但 14 次快照里只出现了 3 次，可信度仍低。我会先询价，下周复查它能不能留在前十。[核对这 84 分](docs/tour.md#第三步决定下一周多看哪一款)

**第二份，300 美元以内的对手名单。** 在 Sorftime 的沙发示例里把最高售价改成 300 美元，8 件样品剩 4 件。重新生成筛选报告后，预估月销量中位数为 685 件，评论数中位数为 121.5 条。

[![229 美元款的预估月销量为 810 件、评论 46 条，同组另有 3 款可对照](docs/images/sofa-shortlist.png)](docs/sorftime.md#不用积分先做一次选品)

229 美元那款预估月销 810 件，评论 46 条。249 美元那款预估月销 730 件，评论 138 条。两款销量估算都高于中位数，前一款的评论门槛更低。我会先拿它做规格参照，再把实际坐深列入打样验收单。

**第三份，两种包装的报价。** 这次假设零售价 229 美元，毛重同为 65 磅，外箱长 48 英寸、宽 26 英寸，只把箱高从 16 英寸改成 14 英寸。

| 每张沙发 | A 箱 | B 箱 |
| --- | ---: | ---: |
| 计费重量 | 144 磅 | 126 磅 |
| 基础配送费 | $54.75 | $47.55 |
| 超尺寸附加费 | $20.00 | $3.00 |
| 配送费合计 | **$74.75** | **$50.55** |

箱高少两英寸，计费重量和尺寸档位一起变了。每张少 24.20 美元，**50 张的预估配送费相差 1,210 美元**。如果工厂每张加收 8 美元改包装，还差 810 美元。如果加收 25 美元，B 箱反而多花 40 美元。

所以我会这样回工厂。

> 先报一张样品到手的费用，大货价单列。请把靠包放好，拍一下实际坐深。同一张样品试装两种箱子，量封箱后最鼓的地方，再拍拆箱后的靠包回弹和面料压痕。两种包装各要多少钱？

**[下载免安装案例包](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip)**　完整解压后打开 `sofa-lab.html`，可以调整订货数量和每张的包装加价。附 6 份 Excel 和 1 份可搜索的评论报告。

[阅读全文 · 我做了一个沃尔玛选品网站，终于不用拿着亚马逊的工具研究沃尔玛了](docs/sofa-case.md)

主看板、Sorftime 和包装试算使用独立模拟样本。以上差额只计配送费和改包装加价，未计仓储、损耗与退货。报价前请按实测外箱、合同与适用费率复核。

## 开源与使用方式

[![版本](https://img.shields.io/badge/version-2.3.66-086f68)](docs/release-notes.md)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![MIT](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![界面](https://img.shields.io/badge/UI-简体中文-193b4a)](docs/tour.md)

| 想做什么 | 怎样开始 |
| --- | --- |
| 不装软件，先试一个案例 | [离线互动试算](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [五页产品指南](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf) · [Sorftime 的 8 份样表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip) |
| 跟着截图操作 | [本地演示](#本地演示)内置关键词 `sofa`，14 次快照，每次 36 件商品，另有 432 条模拟评论。[跟做五步调研](docs/tour.md) |
| 保存自己的调研记录 | [使用在线版](https://wmtnb.com/)或[在自己电脑上运行](docs/self-hosting.md#本地运行)。支持导入关键词表、已保存网页、评论文件和兼容备份 |
| 部署给团队 | [服务器部署](docs/self-hosting.md#服务器部署)使用 Docker Compose 和 PostgreSQL，按账号隔离数据。管理员可管理账号、邮箱和操作记录 |
| 阅读源码或参与改进 | [GitHub 仓库](https://github.com/CALOS985/walmart-research) · [架构与测试](CONTRIBUTING.md) · [功能指南](docs/features.md) · [版本说明](docs/release-notes.md) |

<details>
<summary><strong>只想下载某一份表格或评论报告？</strong></summary>

| 文件 | 打开后先看哪里 |
| --- | --- |
| [竞品对比.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx) | 「历史趋势」里找 Aster（100001），对照第 10 和第 11 次的价格与展示排名 |
| [选品清单.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/opportunities.xlsx) | 「评分依据」和「历史趋势」里找 Studio Haven（100037），核对 84 分和 3 次出现记录 |
| [主看板样例 ZIP](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) | 含以上两张表。解压打开 `cedar-reviews.html`，在 144 条模拟评论里搜索 `seat depth` |
| [两套包装输入.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx) · [批量估算结果.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx) | 把输入表导入「WFS 费用计算器 → 批量估算」，逐列核对计费重、附加费和配送费 |

</details>

### 本地演示

**无需账号、浏览器扩展或 API Key。** 安装 Python 3.12 后，[下载源码 ZIP](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip)，解压，在能看到 `demo.py` 和 `requirements.txt` 的目录打开终端。使用 Git 也可以执行下面两行。

```bash
git clone https://github.com/CALOS985/walmart-research.git
cd walmart-research
```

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

打开终端打印的**一次性本机链接**，请勿转发。进入「关键词总览」，选 `sofa`，勾选 Aster，切换「排名」和「价格」。[跟着 14 次记录看第一次降价](docs/tour.md#第一步确认排名变化发生的先后顺序)。

若 4210 端口被占用，在启动命令末尾加 `--port 0`。演示关闭了在线采集、发信和模型调用，按 `Ctrl+C` 退出后会清除临时数据库。要长期保存数据，请用[自托管版](docs/self-hosting.md)或[在线工作台](https://wmtnb.com/)，在线新账号需管理员审批。

<details>
<summary>开发环境、数据存储和常用操作</summary>

主看板使用 Python 3.12、FastAPI、SQLAlchemy 和原生 JavaScript，前端无需 Node 构建。本地可使用 SQLite，服务器部署支持 PostgreSQL。采集助手基于 Manifest V3。

在页面按 `Ctrl+K` 可以[搜索或收藏](docs/images/search.png)商品、关键词、榜单和报告。关键词和榜单支持保存筛选视图。正式采集前，请确认自己有权访问并使用相关内容。

</details>

## 为什么我要把这个项目开源？

**我是卡洛斯，卡洛研究所主理人。** 我平时关注互联网、跨境电商、人工智能和 OPC（一人公司）。我一直想弄清楚，一个人借助 AI 和软件，能独立完成多少过去需要团队分工的事？这个沃尔玛调研网站，就是我在这个方向上的一次实践。

做跨境电商，有时上午在选品，下午跟工厂核尺寸，晚上还要看广告。隔两周再翻表格，我很容易忘记当初为什么看好一款商品。一个人也需要给未来的自己做好交接。

这也是我愿意把主看板源码公开的原因。你可以打开[评分代码](service/opportunities.py)，看看这 84 分是怎么来的。也可以把数据留在自己的电脑上，用自己的类目经验调整判断方法。做家居的人在意外箱和退货，做配件的人可能更关心兼容性。大家愿意拿出一组脱敏样本，就能一起讨论哪种方法更合理。

接下来，我最想继续解决两个问题。同一张榜单里混着不同规格，怎样更快找到真正可比的对手？AI 给出建议时，怎样让人更快找到支持它的那条评论、那次改价或那笔成本？

如果你也在做沃尔玛，欢迎[告诉我你每周还在手抄的那一列数据](https://github.com/CALOS985/walmart-research/issues/new)。写下它会影响哪个决定就好，请隐去店铺和订单信息。

如果这个项目帮你少整理了一张表，欢迎点一下仓库右上角的 **Star**，下次选品时也方便找回来。

### 联系作者

**卡洛斯 · 卡洛研究所**　[GitHub @CALOS985](https://github.com/CALOS985) · [产品网站](https://wmtnb.com/)

欢迎交流跨境电商、AI 工具与独立开发。商务合作可扫描下方联系卡，点击查看原图。

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="卡洛研究所商务合作联系卡，扫码联系卡洛斯 CALOS"></a>

### 许可与说明

本项目独立开发，与 Walmart、Amazon 均无官方隶属或背书关系。请仅处理你有权访问、且平台允许使用的内容。测算与模型建议供调研参考。

自有代码采用 [MIT 许可证](LICENSE)。商务联系卡及其中的人物形象、标识和二维码由作者保留权利。第三方组件保留各自的[许可与署名](NOTICE.md)。
