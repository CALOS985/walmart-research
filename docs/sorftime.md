# Sorftime 工作台 · 从市场初筛到竞品追踪

[打开在线工作台](https://wmtnb.com/sorftime/) · [下载完整样本](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-sofa-all.xlsx) · [下载筛选报告](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-sofa-max-300.xlsx) · [返回沃尔玛调研首页](../README.md)

**如果只做售价 300 美元以内的双人沙发，哪一款值得先拆解？** 在 Sorftime 看同价位的需求、竞争和品牌分布，再回沃尔玛主看板核对自然排名、改价记录和买家原话。两边的数据能帮你回答不同的问题。

在 [wmtnb.com](https://wmtnb.com/) 登录后，点左侧「WFS 费用计算器」下方的 **Sorftime 工作台**。手机上进入工作台后点「切换功能」。第一次用可以打开「调研操作指南」，搜索“选品”“专利”或“报告”。

> 本文按工作台 **v1.0.21** 演示。它与主看板共用登录，在线新账号需管理员审批。此仓库提供主看板源码及下方的工作台截图、样例和指南。Sorftime 服务单独部署，运行 `demo.py` 或自托管主看板不会自动安装它。

## 不用积分，先做一次选品

进入 [选品机会](https://wmtnb.com/sorftime/opportunities)，点「查看沙发示例」。下面 8 件商品是工作台内置的虚构样本，与主看板的 `sofa` 排名演示分开。没有账号也可以下载表格复算。

![Sorftime 市场报告展示 8 件商品的售价、预估月销量、评论数中位数及价位和品牌分布](images/sorftime-report.png)

1. **看全组。** 点「查看原样本报告」。小户型双人沙发和模块组合沙发都被标为「值得复核」，但后者售价 499 美元，超出了目标价位。
2. **限定售价。** 返回「筛选机会」，在「最高售价（$）」填 `300`。列表剩 4 件，此时顶部指标仍以原来的 8 件为基准。
3. **重算基准。** 点「生成筛选报告」。确认报告顶部写着「选取 4 / 8 条」，再对照下表。可以加调研备注、导出 Excel，或通过「打印 / PDF」保存。刷新前先导出要保留的结果。

| 报告与下载 | 商品数 | 售价中位数 | 预估月销量中位数 | 评论数中位数 | 值得复核 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [完整样本.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-sofa-all.xlsx) | 8 | $299 | 482.5 | 101.5 | 2 件 |
| [售价不超过 300 美元.xlsx](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-sofa-max-300.xlsx) | 4 | $209 | 685 | 121.5 | 1 件 |

![最高售价设为 300 美元，候选列表显示 4 / 8，原样本中位数仍保留，点生成筛选报告后才重算](images/sorftime-opportunities.png)

**为什么是 229 美元的小户型双人沙发？** 它的预估月销量为 810 件，高于筛选后的 685 件，46 条评论也低于 121.5 条。另一款 249 美元的双人布艺沙发预估月销量也有 730 件，但已有 138 条评论，没通过第二个条件。翻到 Excel 的「商品」行可以核对两款的原始数值。

工作台把需求达到样本中位数且大于零、竞争指标不高于中位数的记录标为「值得复核」。商品用预估月销量和评论数，关键词用近 30 天搜索量和竞品数。两项同时有值的记录少于 3 条时不打标。

这里还有一把单人休闲椅和一张可折叠沙发床。若准备给双人沙发定价，下一步应先统一座位数、尺寸和功能。只剩两款可比时，直接逐款核对。**Sorftime 销量和销售额均为估算，不能当作商家后台订单。**

## 沿着商品找到流量词

下面换用工作台内置的充电宝示例。页面中的品牌、位置和数值仅展示操作方法。

| 想查什么 | 从哪里开始 | 怎样用结果 |
| --- | --- | --- |
| 哪些品类值得看 | [类目树](https://wmtnb.com/sorftime/category-tree) · [类目热销榜](https://wmtnb.com/sorftime/bestsellers) | 核对类目完整路径，再看价格带、品牌和评论门槛 |
| 哪几款真正可比 | [商品搜索](https://wmtnb.com/sorftime/products) · [竞品对比](https://wmtnb.com/sorftime/compare) | 一次最多对比 10 件，勾选「只看差异」，对照规格、售价、评分和卖家，导出 Excel |
| 是哪款变体在变化 | [商品趋势](https://wmtnb.com/sorftime/trend) · [子体日销量](https://wmtnb.com/sorftime/sales) | 同一时间段核对价格、排名和评论变化，单独查对应变体，缺失日期保留为空 |
| 买家还会搜什么 | [热门关键词](https://wmtnb.com/sorftime/keywords) · [关键词搜索](https://wmtnb.com/sorftime/discover) · [延伸关键词](https://wmtnb.com/sorftime/related) | 从品名拓展到材质、尺寸和使用场景，对照周排名、搜索量和竞品数，将目标词存入[我的词库](https://wmtnb.com/sorftime/favorites) |
| 竞品靠哪些词曝光 | [竞品反查词](https://wmtnb.com/sorftime/exposure) · [关键词商品](https://wmtnb.com/sorftime/keyword-products) | 用 Item ID 查流量占比和曝光位，再从关键词回查商品，核对两边的规格和定位 |

在「竞品反查词」点「载入演示」。示例里的 `portable charger` 占流量的 18.39%，广告曝光在第 1 页第 2 位，自然曝光在第 1 页第 8 位。只看广告位置，会高估它的自然排名。值得追踪的是，下次观察时自然位置有没有跟着变化。

![竞品反查词将流量占比、最近曝光位、自然曝光位和广告曝光位分开显示](images/sorftime-exposure.png)

[看四款商品的差异对比](images/sorftime-compare.png) · [看五个候选词的搜索量与周排名](images/sorftime-keywords.png)

**收藏和监控有什么区别？** 在「收藏关键词」里按产品线建收藏夹，方便以后找回候选词。要积累排名历史，还需要在主看板里加入监控，并安排采集。

## 把真实候选带回主看板

在同一账号下打开 [主看板联动](https://wmtnb.com/sorftime/dashboard)。以下操作针对自己的真实记录。内置示例只供练习。

| 工作台入口 | 读取已有记录 | 确认后可执行的操作 |
| --- | --- | --- |
| 关键词与历史 | 查看主看板的监控词、快照与商品排名，预填 Sorftime 查询 | 将选中的词加入监控。新增词默认手动采集，可在主看板设置[定时计划](features.md#关键词与定时任务) |
| 产品追踪 | 用名称、Item ID 或 Walmart 商品链接找到对应商品 | 每次最多关注 20 件，归入候选、竞品或自家商品，回看[商品时间线](features.md#产品追踪) |
| 评论 VOC | 按 Item ID 查已有报告和评论摘要 | 确认创建评论采集任务，保持主看板和采集助手在线，再按[变体和原文](features.md#商品评论-voc)复核问题 |

读取已有记录、预填条件不扣 Sorftime 积分。正式查询单独计费。加入监控也不会自动补齐过去的历史。若目标款主要靠广告曝光，可以先观察一周自然排名，再把报价、履约和退货成本填入[广告情景测算](features.md#广告情景测算)。

## 先选平台，再选 AI 入口

| 入口 | 适用数据 | 使用条件 |
| --- | --- | --- |
| [市场报告](https://wmtnb.com/sorftime/report) | 已载入的商品、关键词或主看板摘要 | 可直接生成、写备注、导出，无需模型 |
| [AI 智能分析](https://wmtnb.com/sorftime/insights) | Walmart 真实调研结果、竞品或评论摘要 | 在[主看板 AI 助手](https://wmtnb.com/agent)配置个人模型渠道。先预览问题和摘要，确认后创建对话，可能产生模型费用 |
| [AI 助手（AI Agent）](https://wmtnb.com/sorftime/agent) | Amazon 商品或子类目 | 选择站点，填写 ASIN 或子类目 Node ID，使用 Sorftime Account-SK。这里不接受 Walmart Item ID |

**分析 Walmart 数据**时，可以从市场概览、选品机会、竞品对比、评论痛点、价格带、关键词机会和竞品报告 7 个模板开始。演示数据不能发给模型。下面是一个可用于真实资料的问题。

> 把自然曝光位和广告曝光位分列。找出两款售价相近、评论门槛不同的商品，列出支持判断的记录。如果缺少尺寸、变体或时间范围，就写出下一步需要补查什么。

**解读 Amazon 商品**时，v1.0.21 提供美国、英国、德国、法国、加拿大、日本、西班牙、意大利和墨西哥 9 个站点。先核对页面上的商品或类目适用条件。提交后保留任务 ID，回到同一站点读取结果，避免重复提交。

![Sorftime AI Agent 的 Amazon 站点、ASIN 输入、文字与图文解读，以及凭任务 ID 读取报告](images/sorftime-agent.png)

按此版本页面预估，文字解读 125 积分，图文解读 375 积分，查询任务 5 积分，凭已有任务 ID 读取报告 0 积分。以提交页和 Sorftime 实际账单为准。

## 批量、专利与费用控制

- **先预览，再执行。** 正式数据查询需要自己的 Sorftime Account-SK。先点「预览请求」检查参数和预计积分。同一密钥当天再次调用已确认的接口时，可能直接扣费。请勿把密钥发到 GitHub。
- **先回看，再刷新。** [查询历史](https://wmtnb.com/sorftime/history)可以免费回看已保存的结果，刷新会重新查询。每日预算按北京时间计算，填 0 表示不限，达到 80% 会提醒。删除历史不会重置消耗。图片专利、收藏、账户与流水查询不保存到历史。
- **批量前核对清单。** [批量查询](https://wmtnb.com/sorftime/batch)每批选一种查询，去重后最多 20 项。默认优先复用相同条件的历史，核对需付费的项目后再确认。保持页面打开，停止操作只能取消未发出的请求。
- **专利初筛。** 支持[关键词检索](https://wmtnb.com/sorftime/patent-search)、[图片查外观](https://wmtnb.com/sorftime/patent-image)和[按公开号查详情](https://wmtnb.com/sorftime/patent)。需要已开通 Sorftime MCP 的密钥，每次正式专利查询均需确认。核对标题、申请人、状态及原始文件后再评估相似结果。
- **会前导出。** 对比列表刷新或更换密钥后会清空。可导出 Excel、CSV，或按页面支持的范围批量下载主图。主图 ZIP 每批最多处理 100 件，若图片下载失败，查看包内的链接清单。

[打开 Sorftime 工作台](https://wmtnb.com/sorftime/) · [主看板完整功能](features.md) · [联系卡洛斯](../README.md#联系作者)
