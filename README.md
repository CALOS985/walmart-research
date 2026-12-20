<div align="center">

# Walmart Research

**给沃尔玛美国站卖家的开源选品与市场调研工作台**

[![版本](https://img.shields.io/badge/v2.3.67-Release-086f68)](https://github.com/CALOS985/walmart-research/releases/tag/v2.3.67)
[![MIT](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![Docker](https://img.shields.io/badge/Docker-Compose-225194)](docs/self-hosting.md#服务器部署)

**[申请使用在线工作台 →](https://wmtnb.com/login#register)**　·　[已有账号登录](https://wmtnb.com/login)　·　[选品实战](#完整选品实战)　·　[产品指南 PDF](docs/Walmart-Research-Guide.pdf)　·　[English](README.en.md)

</div>

**对手从第 11 名升到第 1 名，是因为降了 30 美元吗？** 把同一款沙发的 14 次搜索结果按时间排开。降价前它已排到第 4，首次看到降价时反而退到第 5。只看首尾两张表，很容易误判这次促销。

[![在关键词总览勾选对手，切换展示排名和价格，查看同一商品的变化](docs/images/keyword-demo.gif)](docs/tour.md)

> 在 [wmtnb.com 申请注册](https://wmtnb.com/login#register)，用邮箱验证码提交申请，管理员开通后即可登录。若看到登录页，点「还没有账号？申请注册」。在自己的工作台里，你可以持续保存关键词、追踪竞品、设置预警并导出报告。

动图、下文数字和下载样表均来自虚构样本。[看工作台全景](docs/images/overview.png) · [跟着做一次调研](docs/tour.md) · [下载本地演示](#本地演示) · [自己部署](docs/self-hosting.md)

## 为什么做这个工具

做亚马逊选品，我会想到卖家精灵、Helium 10、Jungle Scout。转到沃尔玛美国站，每到周一，我最怕打开的反倒是自己做的那张 Excel。

上周我在表里记了一句「第 6 名，重点关注」。可哪个词下面的第 6 名？算上广告位了吗？对手是先降价才冲上来的，还是早就排在前面了？

几十个商品页，价格、排名、库存、评论数，今天抄一遍，明天再抄一遍。等到选品会，哪款销量在涨、哪个新品值得跟，还是得从头查。**这周只有一次打样机会，该把它给谁？**

我一直没找到一款完全合用的沃尔玛选品工具，干脆自己做一个。我希望下周再点开「第 6 名」，能找回当时的搜索结果，还能看清这七天到底变了什么。

## 从一条关键词到一份选品报告

| 要做的决定 | 在工作台里怎么看 |
| --- | --- |
| 哪个新品值得跟踪 | 从 [TOP100 榜单](docs/features.md#top100-榜单)选出候选，核对[历史排名](docs/features.md#关键词总览)和样本次数 |
| 对手为什么便宜 | 把 2–5 款放进[竞品对比](docs/features.md#竞品对比)，先对齐规格，再看价格和促销时间 |
| 买家抱怨什么 | 在[多竞品 VOC](docs/features.md#多竞品-voc)里筛选低星评论，点回原文与具体变体 |
| 值不值得改包装或加预算 | 用 [WFS 计算器](docs/features.md#wfs-费用计算器)和[广告情景测算](docs/features.md#广告情景测算)复算每件成本和利润 |
| 明天先看哪些变化 | [批量排计划](docs/features.md#关键词与定时任务)，从[经营简报](docs/features.md#经营简报)回查触发提醒的两次记录 |
| 选品会上怎么解释结论 | 在 [AI 助手](docs/features.md#ai-助手)预览引用，保存到[报告中心](docs/features.md#报告中心)，导出 Word、Excel 或打印为 PDF |

<details>
<summary>展开四大模块与 20 项功能全景图</summary>

[![四大模块和 20 项功能。市场调研、竞品分析、智能运营与 AI 分析，金色菱形标出在线 Sorftime 功能](docs/images/feature-map.png)](docs/images/feature-map.png)

金色菱形标注的 Sorftime 功能由在线版单独提供。[查看完整功能指南](docs/features.md)

</details>

## 完整选品实战

### 50 张沙发，今天订不订？

> 工厂问，米白和浅灰各做 25 张行不行？今天定下来，还能赶上这批面料。

一旦开始分颜色，我就在心里买下了 50 张沙发。我会先拿出三份记录，再回工厂。

**第一份，84 分的选品清单。** Studio Haven 的自然排名从第 14 升到第 11，再升到第 6。但它在 14 次快照里只出现了 3 次。点开「查看依据」，先核对这个高分有没有足够的样本支撑。

[![筛选候选商品，查看机会分和样本记录](docs/images/selection-demo.gif)](docs/tour.md#第三步决定下一周多看哪一款)

**第二份，买家原话。** 在三款沙发的 432 条模拟评论里，我对比了最初和最后 15 天。Cedar 的低星评价从 3/24 增至 8/24。点开[差评原文](docs/images/cedar-feedback.png)，有买家说坐深比预期浅。我会请工厂放好靠包，拍一张带卷尺的实测照片。

**第三份，两套包装报价。** 假设售价 229 美元、毛重 65 磅，外箱长宽都不变。箱高从 16 英寸降到 14 英寸，会同时影响计费重量和超尺寸附加费。

| 每张沙发 | A 箱 | B 箱 |
| --- | ---: | ---: |
| 计费重量 | 144 磅 | 126 磅 |
| 基础配送费 | $54.75 | $47.55 |
| 超尺寸附加费 | $20.00 | $3.00 |
| 配送费合计 | **$74.75** | **$50.55** |

每张配送费少 24.20 美元，**50 张相差 1,210 美元**。工厂每张加收 8 美元，预计仍少花 810 美元。若加收 25 美元，整批会多花 40 美元。这里只比较配送费和包装加价，报价前还要核对实测外箱、适用费率、损耗和退货。

> 先报一张样品到手的费用，大货价单列。请把靠包放好，拍一下实际坐深。同一张样品试装两种箱子，量封箱后最鼓的地方，再拍拆箱后的靠包回弹和面料压痕。两种包装各要多少钱？

[读完整选品手记](docs/sofa-case.md) · [下载互动试算 ZIP](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip) · [查看样表目录](docs/release-notes.md)

完整解压后双击 `sofa-lab.html`，修改订货数量和工厂加价。包内附 6 份 Excel 和 1 份可检索的评论报告。不同练习使用独立的模拟样本。

### 从结论回到证据

打开「报告中心」里的 Aster 示例报告，点引用编号，检查价格第一次下降时的排名。示例预先写好，不调用模型。正式生成报告前，请[配置个人模型](docs/self-hosting.md#接入个人模型)，核对将发送给服务商的问题、摘要、相关对话和费用。

[![打开模拟报告并查看引用的商品数据和图表](docs/images/report-demo.gif)](docs/features.md#报告中心)

还可以打开「广告情景测算」→「试用示例」→「情景测算」。保持其他假设不变，当平均点击成本从 $0.60 增至 $0.72，预计贡献利润从 $447.66 降至 $123.05。[查看三档对比](docs/images/ads-profit.png)

**[注册并建立自己的调研记录 →](https://wmtnb.com/login#register)**

## 选择使用方式

| 方式 | 适合谁 | 使用条件 |
| --- | --- | --- |
| [在线工作台](https://wmtnb.com/login#register) | 想长期跟踪商品的卖家 | 邮箱验证、管理员开通。正式采集需[连接浏览器助手](docs/self-hosting.md#连接采集助手) |
| [本地演示](#本地演示) | 想复现上面案例的人 | 临时模拟库，退出后清除，关闭在线采集、发信和模型调用 |
| [自托管](docs/self-hosting.md) | 希望自行管理数据的团队 | 本机 SQLite 或 Docker Compose + PostgreSQL，自行管理账号与邮件服务 |

正式采集使用 Chrome 或 Edge。定时采集需要电脑保持唤醒、浏览器运行、助手启用且账号已登录。库存参考可能随邮编、履约方式和限购变化，库存差值不能直接当成订单量。

### 本地演示

**Windows x64**　从 [正式发布页](https://github.com/CALOS985/walmart-research/releases/tag/v2.3.67) 下载 Windows 演示包，完整解压后双击 `WalmartResearchDemo.exe`。程序会在本机启动，回到控制台按回车退出。该包未做代码签名，发布页提供 SHA-256 校验值及源码。

**从源码运行**　安装 Python 3.12 后，[下载源码](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip)并解压，在包含 `demo.py` 的目录打开终端。

<details>
<summary>展开 Windows PowerShell、macOS 和 Linux 命令</summary>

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

打开终端打印的一次性本机链接，请勿转发。如果 4210 端口已占用，在启动命令末尾加 `--port 0`。按 `Ctrl+C` 退出。在「关键词总览」选择 `sofa`，或[跟着五步导览操作](docs/tour.md)。

### Sorftime 工作台

[在线版 Sorftime](https://wmtnb.com/sorftime/) 共用主站账号，单独部署，未包含在开源主看板或本地演示中。正式查询需要自备 Account-SK，可能消耗积分。销量和销售额均为估算值。

从品类和目标价出发，先看价格带、类目排名与流量关键词，再把候选带回主看板观察。[完整图解](docs/sorftime.md) · [下载 8 份示例表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)

## 开发路线图

- [x] 关键词快照、竞品追踪、多竞品 VOC、WFS 批量估算和可回查的调研报告
- [x] Windows 本地演示、英文注册登录、工作台导航和关键词趋势读图
- [ ] 让不同尺寸和变体的商品更容易配对比较
- [ ] 缩短从 AI 建议到评论原文和成本明细的路径
- [ ] 扩展英文覆盖到更多业务页面及导出文件

[版本说明](docs/release-notes.md) · [代码结构与测试](CONTRIBUTING.md) · [报告问题或提出需求](https://github.com/CALOS985/walmart-research/issues/new/choose) · [更多调研手记](docs/research-notes.md)

## 为什么我要把这个项目开源？

**我是卡洛斯，卡洛研究所主理人。** 我平时关注互联网、跨境电商、人工智能和 OPC（一人公司）。我一直想弄清楚，一个人借助 AI 和软件，能独立完成多少过去需要团队分工的事？这个沃尔玛调研网站，就是我在这个方向上的一次实践。

做跨境电商，有时上午在选品，下午跟工厂核尺寸，晚上还要看广告。隔两周再翻表格，我很容易忘记当初为什么看好一款商品。一个人也需要给未来的自己做好交接。

这也是我愿意把主看板源码公开的原因。你可以打开[评分代码](service/opportunities.py)，看看这 84 分是怎么来的。也可以把数据留在自己的电脑上，用自己的类目经验调整判断方法。做家居的人在意外箱和退货，做配件的人可能更关心兼容性。大家愿意拿出一组脱敏样本，就能一起讨论哪种方法更合理。

如果你也在做沃尔玛，欢迎[告诉我你每周还在手抄的那一列数据](https://github.com/CALOS985/walmart-research/issues/new)。写下它会影响哪个决定就好，请隐去店铺和订单信息。

如果这个项目帮你少整理了一张表，欢迎点一下仓库右上角的 **Star**，下次选品时也方便找回来。

### 联系作者

**卡洛斯 · 卡洛研究所**　[GitHub @CALOS985](https://github.com/CALOS985) · [产品网站](https://wmtnb.com/)

欢迎交流跨境电商、AI 工具与独立开发。商务合作可扫描下方联系卡，点击查看原图。

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="卡洛研究所商务合作联系卡，扫码联系卡洛斯 CALOS"></a>

### 许可与说明

本项目独立开发，与 Walmart、Amazon 均无官方隶属或背书关系。请仅处理你有权访问、且平台允许使用的内容。测算与模型建议供调研参考。

自有代码采用 [MIT 许可证](LICENSE)。商务联系卡及其中的人物形象、标识和二维码由作者保留权利。第三方组件保留各自的[许可与署名](NOTICE.md)。
