<div align="center">

# Walmart Research · 沃尔玛调研工作台

**竞品降了 30 美元，排名从第 11 升到第 1。你的商品也该降价吗？**

把 Walmart 美国站的搜索排名、竞品价格、买家评论和投放成本放在一起，决定下周跟哪款、改什么、出价多少。

[![版本](https://img.shields.io/badge/version-2.3.66-086f68)](docs/release-notes.md)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![MIT](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![界面](https://img.shields.io/badge/UI-简体中文-193b4a)](docs/tour.md)

[五页产品指南（PDF）](docs/Walmart-Research-Guide.pdf) · [本地演示](#本地演示) · [完整功能指南](docs/features.md) · [图文案例](docs/tour.md) · [在线主看板](https://wmtnb.com/) · [Sorftime 重点功能](#sorftime-工作台) · [部署指南](docs/self-hosting.md) · [English](README.en.md) · [联系作者](#联系作者)

</div>

看绿色曲线。第 10 次观察时，Aster 仍卖 329.99 美元，展示排名已经升到第 4。第 11 次才观察到降价，排名反而回落一位。**这 14 次记录里，前 7 位的提升发生在降价之前。** 如果你只看首尾两天，很可能跟着对手白白让出利润。

![关键词总览中五款沙发的展示排名走势，Aster 从第 11 名升到第 1 名](docs/images/overview.png)

> 图中是工作台实拍，商品和评论均为虚构。内置的 `sofa` 案例包含 **14 次快照，每次 36 件商品，另有 432 条模拟评论**。下面的测算工具使用各自独立的示例。

**[下载五页产品指南（PDF）](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/Walmart-Research-Guide.pdf)**　适合带到选品会。第 2 页查排名与价格的先后，第 3 页看差评，第 4 页比较广告出价。下载后可直接点图表查原图或打开配套文件。

**[下载主看板样例包（ZIP）](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip)**　无需安装工作台。解压后用浏览器打开 `cedar-reviews.html`，或用表格软件查看两份 Excel。

| 下载样例 | 打开后可以核对什么 |
| --- | --- |
| [五款沙发竞品对比.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx) | 三张表并排看商品指标、历史趋势和数据说明，核对哪天开始降价 |
| [选品机会清单.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/opportunities.xlsx) | 从候选商品追溯到每一项评分、观测历史和样本口径 |
| [含 Cedar 离线报告的样例包.zip](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) | 解压后用浏览器离线打开，筛选 144 条模拟评论，查看差评原文 |

## 从你的工作开始

| 你正在做什么 | 工作台能帮你完成什么 |
| --- | --- |
| **选品** | [看 TOP100 榜单](docs/features.md#top100-榜单)，对照关键词趋势，筛出新晋上榜、低评论高排名和高价稳位的候选款 |
| **查市场和流量词** | 在 [Sorftime 工作台](docs/sorftime.md)按价位筛选商品，反查竞品曝光词，把值得追踪的商品和搜索词带回主看板 |
| **估算上架时间与销量** | 用[最早已见评论和留评率](docs/features.md#上架时间与销量估算)做测算，对照不同假设，再决定哪些商品值得继续查证 |
| **盯竞品** | [追踪一个 Item ID](docs/features.md#产品追踪)，同时看它在哪些搜索词下出现、何时改价、库存信号怎样变化 |
| **改产品和 Listing** | [分析单品与多竞品评论](docs/features.md#商品评论-voc)，按变体拆开反馈，查高星评价中的抱怨，把问题分给产品或运营 |
| **算利润** | [复盘广告投入](docs/features.md#广告情景测算)，比较不同 CPC 和转化假设，再[批量估算 WFS 费用](docs/features.md#wfs-费用计算器) |
| **做日常运营** | [批量安排关键词采集](docs/features.md#关键词与定时任务)，保存筛选视图，按关注组设置五类预警，订阅日报或周报 |
| **交付调研** | [预览 AI 引用](docs/features.md#ai-助手)，保存问题、回答与来源，导出 Word、Excel 或打印为 PDF |

## Sorftime 工作台

还没确定跟哪个对手？用在线版的 Sorftime 查类目热销榜、预估销量和竞品流量词。选好商品和词，再回到主看板跟踪排名变化和买家反馈。

**竞品的预估月销量多了 160 件，为什么排名反而下降了？** 在「商品趋势」里切换到「类目排名」。同一款充电宝，10 月到 11 月售价保持 $25.99，预估月销量从 1,680 件增至 1,840 件。它在 Power Banks 从第 21 升到第 14，在 Portable Chargers 却从第 48 降到第 53。选定你要进入的类目，再看那里的对手和流量词。

[![Sorftime 商品趋势演示，同一件商品在两个类目分别上升 7 位和下降 5 位](docs/images/sorftime-rank.png)](docs/sorftime.md#竞品销量与类目排名)

| 重点功能 | 卖家可以用它做什么 |
| --- | --- |
| [类目热销榜与选品机会](docs/sorftime.md#类目热销榜与价格带) | 看品牌和价格带分布，按售价、销量、评分和评论数筛选。在 [8 款沙发示例](docs/sorftime.md#不用积分先做一次选品)里，把售价上限设为 300 美元，看看为什么优先选中 229 美元那款。 |
| [竞品对比与子体日销量](docs/sorftime.md#竞品销量与类目排名) | 最多并排对比 10 件商品，按月看价格、预估销量、评论和类目排名，再查具体变体哪天卖得多。 |
| [竞品反查词与关键词研究](docs/sorftime.md#沿着商品找到流量词) | 从 Item ID 找流量词，分开看自然位与广告位。再从词查相关商品、近 30 天搜索量和竞品数量，挑出值得跟踪的词。 |
| [专利初筛](docs/sorftime.md#用图片和关键词查专利) | 用商品图找相似外观，按关键词或申请人查专利，带着公开号回查类型、地区和状态。 |
| [市场报告与 AI 解读](docs/sorftime.md#先选平台再选-ai-入口) | 导出 Excel 或打印为 PDF。Walmart 提供 7 种分析模板，Amazon AI Agent 支持 9 个站点的商品与子类目解读。 |
| [主看板联动](docs/sorftime.md#把真实候选带回主看板) | 把候选词加入监控，按组关注商品，回看快照和买家原话，验证调研时的判断。 |
| [批量查询与预算](docs/sorftime.md#批量专利与费用控制) | 每批最多 20 项，先复用历史结果、预览积分，再决定哪些数据需要更新。 |

**[看 Sorftime 图文实操](docs/sorftime.md)** · **[下载 8 份 Excel 示例（ZIP）](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)** · **[打开在线工作台](https://wmtnb.com/sorftime/)**

> 在 [wmtnb.com](https://wmtnb.com/) 登录后，点击左栏「WFS 费用计算器」下方的「Sorftime 工作台」。Sorftime v1.0.21 单独部署，本仓库的本地演示不包含该服务。图表和下载包使用虚构数据，可免费查看。正式查询需自备 Sorftime Account-SK，可能消耗积分。销量与销售额均为估算值。

## 本地演示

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

打开终端打印的**一次性本机链接**，请勿转发。若 4210 端口被占用，在启动命令末尾加 `--port 0`。演示关闭了在线采集、发信和模型调用，按 `Ctrl+C` 退出后会清除临时数据库。要长期保存数据，请用[自托管版](docs/self-hosting.md)或[在线工作台](https://wmtnb.com/)，在线新账号需管理员审批。

## 跟着一组商品走完一次调研

### 01　竞品更便宜，先确认它和你卖的是不是同一种产品

在「竞品对比」里勾选 2–5 件商品，标记自家款，保存组合。样本中，Aster 售价 299.99 美元，自然排名第一。Meadow 便宜 65 美元，自然排名第四，较期初下降了 3 位。翻看标题还能发现，Aster 是三座沙发，Meadow 是双人款。用它的价格做跟价目标，得先解释座位数和规格的差异。

![五款沙发的价格、自然排名、展示排名与库存观测时间](docs/images/comparison.png)

进入「产品追踪」，按 Item ID 或链接打开商品，查看多关键词排名和最后出现时间。把换主图、改广告、做促销的日期记到时间线，再从价格和排名图上的标记回看。[查看商品时间线](docs/images/product-timeline.png)

**还能估算对手卖了多少吗？** 打开「产品追踪」底部的估算区。Aster 有 242 条文字评论，把留评率设为 1%，模型给出 24,200 件。改为 2%，结果就减半到 12,100 件。留评率、合并变体和激励评论都会影响结果。这个数只能用来比较假设，不能当作实销或月销。

![用最早已见评论估算上架日期，并按文字评论与留评率推算销量，两项均为模型值](docs/images/listing-estimates.png)

### 02　84 分的新品，为什么只值得先关注

「智能选品」可以从关键词或 TOP100 快照开始。点「查看依据」，分别核对当前位次、排名动量、低评高排、新晋上榜和高价稳位。

Studio Haven 只有 28 条文字评论，自然排名从第 14 到第 11，再到第 6。它得到 **84 分**，但只在 14 次快照中出现过 3 次，可信度仍低。把它加入候选组，下周复查能否留在前十。[逐项复算这 84 分](docs/tour.md#第三步决定下一周多看哪一款)

![智能选品同时显示机会分、样本可信度与首次观测记录](docs/images/opportunities.png)

想扩大候选池，可以从 [TOP100 的 20 个预设榜单](docs/images/top100.png)多选，或保存个人榜单地址。支持批量保存带主图的 Excel、按需补采库存、筛选缺失项和恢复队列。页面角标保留原始文字，实际销量需另找依据。

### 03　差评率从 12.5% 升到 33.3%，到底该改哪里

打开「多竞品 VOC」，选择三份报告和 90 天，把每款的首末两个 15 天摆在一起。点表格里的数字可回到买家原话。

| 样本 | 最初 15 天的差评数 / 有效评分数 | 最后 15 天 | 值得追问 |
| --- | ---: | ---: | --- |
| Aster | 6 / 24 | 1 / 24 | 哪些反馈减少了？ |
| Cedar | 3 / 24 | 8 / 24 | 最近是否集中出现某种问题？ |
| Nord | 7 / 24 | 3 / 24 | 同类抱怨在其他款上还多吗？ |

![多竞品 VOC 的分段趋势、共同痛点和改良优先级](docs/images/voc-analysis.png)

三款商品里共有 17 条差评涉及使用或清洁。打开 [Cedar 单品报告](docs/images/single-voc.png)，可按当前变体、其他变体或归属未知筛选，还能核对高星评价里的抱怨。买家看不懂安装说明，交给运营补一张装配图。面料难清理，交给产品同事用同样的污渍做对照测试。下一次导入后，用「看新增问题」区分刚采到的旧评和新发布的评论。

### 04　同样的广告预算，点击贵两成还剩多少利润

打开「广告情景测算」并点「试用示例」。在这个独立的 Sponsored Products 示例中，广告花费 1,440 美元，广告商品归因销售额为 6,477.84 美元。2,400 次点击带来 180 笔广告商品订单，平均 CPC 为 0.60 美元，CPA 为 8 美元。

![广告实际核算拆分归因销售、花费、ROAS、点击、售出件数与订单](docs/images/ads.png)

切到「情景测算」，保持预算使用率、转化和成本假设不变。**平均 CPC 从 0.60 升到 0.72 美元时，预计贡献利润从 447.66 降到 123.05 美元。** 先把采购、头程、佣金、履约和退货等成本填全，再拿保本 CPC 去评估投放空间。[看三档 CPC 与利润明细](docs/images/ads-profit.png)

### 05　一批 SKU 的履约成本，先把仓储费单列

「WFS 费用计算器」支持英寸 / 磅和厘米 / 千克。点「填写示例」，售价 29.99 美元的商品，配送费为 7.75 美元，佣金为 4.50 美元，预处理费为 0，合计 12.25 美元。仓储按件、按月另列，售价扣完这几项后的余额还要覆盖采购和投放等成本。

![WFS 单件估算区分配送、预处理、佣金和不同库龄的月仓储费](docs/images/wfs.png)

整批报价时，可[下载原版 Excel 模板](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/static/wfs-cost-template.xlsx)，填好包装尺寸、重量、售价和类目后回到「批量估算」，筛出异常行，导出明细。费率以适用合同和最新平台规则为准。

### 06　把下周要追的问题交给提醒和报告

- **每天看变化。** 关注自家、竞品和候选商品，设置[自然排名、竞品降价、库存下降、近期差评、低评高排](docs/images/alert-rules.png)五类提醒。在通知中心点开变化依据，按需导出日报、周报或订阅邮件。
- **每周看同一批商品。** [批量设置计划](docs/images/schedule.png)，保存关键词和榜单视图。按 `Ctrl+K` [搜索或收藏](docs/images/search.png)商品、关键词、榜单与报告。
- **开会时带上证据。** 用 AI 助手预览最多 5 份引用摘要，再交给个人模型。可以保存常用提问，回看来源和图表，或把回答存进[报告中心](docs/images/reports.png)。

![经营简报中的风险、机会和可回看的依据](docs/images/briefing.png)

可以把下面的问题存成周会模板。

> 对比三款沙发首末两个 15 天的差评数和有效评分数。分别写出能先改详情页的问题、需要打样验证的问题，以及下周要复查的指标。每条建议列出依据。摘要里没有买家原话时，请标出需要回查的评论。

[查看发送前预览](docs/images/ai-preview.png) · [查看提问草稿](docs/images/assistant.png) · [阅读全部功能与导出说明](docs/features.md)

## 换成自己的数据

| 使用方式 | 需要准备什么 | 数据和限制 |
| --- | --- | --- |
| 导入资料 | 关键词表、已保存的网页、评论文件或兼容的 JSON 备份 | 先保存两次可比快照再看变化，历史从实际观测开始 |
| 获取新快照 | 在自己的工作台[下载并连接 Chrome / Edge 采集助手](docs/self-hosting.md#连接采集助手) | 由本机浏览器读取获准访问的页面。定时任务需要保持浏览器运行和账号登录，站点验证需人工处理 |
| 自己或团队长期使用 | 本机 SQLite，或 Docker Compose + PostgreSQL | 按账号隔离数据，管理员负责开通、停用和操作记录，邮箱与模型按需配置 |
| 生成 AI 报告 | 个人模型渠道和密钥 | 问题、引用摘要和相关对话可能交给所选服务商，发送前检查内容与费用 |

**看板关了还能按时采集吗？** 在「关键词与定时任务」中开启本机定时采集后，可以关闭看板标签页。请保持电脑唤醒、浏览器运行、助手启用且账号已登录。手动批量任务需要保留看板标签页。[查看下载入口和连接排查](docs/features.md#采集助手连接与排查)

**三个常见误读。** 展示排名含广告位置，自然排名单列。库存参考受邮编、配送和限购影响，两次差值不能直接换算成销量。评论统计只覆盖实际样本，机会评分只帮助安排调研顺序。

## 开发与参与

Python 3.12、FastAPI、SQLAlchemy、原生 JavaScript 和 Manifest V3 浏览器助手。前端无需 Node 构建。

[版本说明](docs/release-notes.md) · [系统结构与测试](CONTRIBUTING.md) · [自托管与账号设置](docs/self-hosting.md) · [提交问题或建议](https://github.com/CALOS985/walmart-research/issues/new)

如果你想给选品评分加一个信号，欢迎带上**观察到的变化、需要的指标、它会影响的决定**来讨论。请用模拟数据或脱敏截图。如果这套工作台帮你少整理了一张周报，欢迎在页面右上角点 **Star**，下次调研时也方便找回来。

## 联系作者

**卡洛斯 · 卡洛研究所**　[GitHub @CALOS985](https://github.com/CALOS985)

欢迎交流 Walmart 运营、跨境电商调研和 AI 应用，或扫码联系商务合作。点击卡片可查看高清原图。

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="卡洛研究所商务合作联系卡，扫码联系卡洛斯 CALOS"></a>

## 许可与说明

本项目由第三方独立开发，与 Walmart 无官方隶属或背书关系。请仅处理你有权访问、且平台允许使用的内容。测算与模型建议供调研参考。

自有代码采用 [MIT 许可证](LICENSE)。商务联系卡及其中的人物形象、标识和二维码由作者保留权利。第三方组件保留各自的[许可与署名](NOTICE.md)。
