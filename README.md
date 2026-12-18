<div align="center">

# Walmart Research · 沃尔玛调研工作台

**追踪关键词排名，比较竞品价格，从买家评论里找到产品改进方向。**

面向 Walmart 美国站卖家、运营与产品团队的开源调研工具，可在本机或自己的服务器运行。

[![版本](https://img.shields.io/badge/version-2.3.66-086f68)](https://github.com/CALOS985/walmart-research/releases)
[![Python](https://img.shields.io/badge/Python-3.12-35648d)](docs/self-hosting.md)
[![MIT](https://img.shields.io/badge/license-MIT-23845e)](LICENSE)
[![界面](https://img.shields.io/badge/UI-简体中文-193b4a)](docs/tour.md)

[在线工作台](https://wmtnb.com/) · [本地演示](#本地演示) · [图文导览](docs/tour.md) · [部署指南](docs/self-hosting.md) · [English](README.en.md) · [联系作者](#联系作者)

</div>

**一款沙发从第 11 名升到第 1 名，恰好降价 30 美元。你会跟价吗？**

先看下面的绿色曲线。它在第 10 次观察时已经升到了第 4 名。切换到价格走势，才会发现降价发生在第 11 次观察。只看起点和终点，很容易把前面的上升也归功于降价。

![关键词总览，14 天内 5 款沙发的展示排名变化，右侧显示选中商品的价格、库存参考和差值](docs/images/overview.png)

> 本文使用工作台实拍界面和虚构的 `sofa` 样本。14 次关键词快照、每次 36 件商品，另有 3 款商品的 432 条模拟评论。你可以在本机复现这次调研。

## 本地演示

准备 Python 3.12 和 Git。演示会创建临时数据库，启动时无需注册、安装采集助手或填写 API Key。打开终端打印的一次性本机链接即可体验。请勿分享该链接，按 `Ctrl+C` 退出后演示数据会清除。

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

端口 4210 被占用时，请在启动命令末尾加上 `--port 0` 自动选择空闲端口。

没有 Git 也可以[直接下载 ZIP](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip)，解压后从创建虚拟环境开始。要保留自己的数据，请按[自托管指南](docs/self-hosting.md)创建正式账号。在线站点的新账号需要管理员审批。

## 跟着一组商品走完一次调研

### 01　先看竞争对手，再决定要不要跟价

在「竞品对比」里选 2–5 件商品，标记自己的款式，保存这组对手。下次复盘时，直接打开同一组的价格、自然排名、展示排名、库存参考和历史趋势。

样本中 Aster 售价 **$299.99**，自然排名第一。对手 Meadow 便宜 **$65**，自然排名第四，较期初还下降了 3 位。仅凭低价，很难解释这组商品的排位。下一步可以检查款式、评价和配送条件，再用「广告情景测算」估算降价后还能承担多少点击成本。

![五款沙发并排比较，区分自然排名、展示排名和库存参考时间](docs/images/comparison.png)

### 02　发现新面孔，也看它出现了几次

在「智能选品」筛选**低评论高排名、新晋上榜、连续上升**等信号，点「查看依据」核对评分。机会分与样本可信度分开展示。

例如 Studio Haven 只有 28 条文字评论，自然排名已经升到第 6，机会评分 84 分。但它只在 14 次快照中出现了 3 次。更稳妥的下一步是加入关注，等下一轮快照再看它能否站稳。

![智能选品展示 84 分候选商品及低可信度提示，可勾选后直接进入对比](docs/images/opportunities.png)

### 03　把差评率还原成买家说过的话

打开「多竞品 VOC」，先比较同一时期的差评数与有效评分数，再点单元格查原文。样本中的 Cedar 从首个 15 天的 **3/24** 变成末个 15 天的 **8/24**。另两款的趋势则向下。

三款商品共有 17 条差评涉及使用或清洁。打开原文后，可以把“安装说明看不懂”和“面料难清理”分开处理。前者适合先补装配图，后者值得安排实物清洁测试。

![三款沙发的评论样本、分段差评趋势和改良优先级，支持查看原始评论](docs/images/voc-analysis.png)

### 04　把调研结果带进周会

「经营简报」汇总变化，点击提醒回到对应记录。接入个人模型后，可以把选中的调研摘要交给 AI 助手，保留问题与数据来源，并在「报告中心」导出 Word、Excel，或打印为 PDF。

可以从这个问题开始。

> 对比三款沙发最近两个 15 天的差评。列出每款的差评数、有效评分数和变化。把需要改产品的问题，与可以先改详情页的问题分开。每条建议附评论依据，证据不足时请标明。

[查看经营简报](docs/images/briefing.png) · [查看发送前的数据预览](docs/images/ai-preview.png) · [查看 AI 提问示例](docs/images/assistant.png)

## 还能用它做什么

| 工作场景 | 在哪里操作 | 可以得到什么 |
| --- | --- | --- |
| 跟踪重点搜索词 | 关键词与定时任务 | 批量选词，按每天、每周、每月、指定日期或小时间隔设置计划 |
| 追踪单个商品 | 产品追踪 | 用 Item ID 或商品链接回看排名、价格、库存参考和口碑 |
| 寻找榜单新品 | TOP100 榜单 | 保存个人榜单地址，批量查询并导出带主图的 Excel，库存按需补采 |
| 给变化设提醒 | 经营简报、通知中心 | 自定义预警条件，回看依据，可选邮件日报或周报 |
| 计算广告承受能力 | 广告情景测算 | 改变售价、点击成本和转化假设，对比利润与保本 CPC |
| 核算履约费用 | WFS 费用计算器 | 按尺寸、重量等条件试算，支持批量模板 |
| 团队共用 | 账号与管理后台 | 按账号隔离数据，管理员审批，已验证邮箱可自助重置密码 |

## 数据从哪里来

- **先用已有资料**。可导入关键词表、已保存的网页和兼容的 JSON 备份。导入已有资料、查看趋势和本地测算均可独立使用。
- **需要新快照时**，从自己的工作台下载 Chrome / Edge 采集助手。它在本机浏览器标签页读取页面，工作台按登录账号保存结果。定时采集依赖浏览器运行和账号登录。遇到站点验证时需人工处理。
- **AI 按需启用**。可以使用个人模型渠道。问题、引用摘要和相关对话可能发送至所选服务商，发送前请检查内容和费用。演示模式无需模型服务。

**读图时留意口径。** 展示排名计入页面中的广告位置，自然排名单列。库存参考来自商品页可下单量等页面信号，可能受邮编、限购和配送条件影响。两次差值不能直接换算为销量。评论统计取决于实际导入或采集的样本。

## 开发与参与

工作台使用 Python、FastAPI、SQLAlchemy 和原生 JavaScript。本地可用 SQLite，服务器版使用 PostgreSQL 和 Docker Compose。浏览器助手基于 Manifest V3。

[系统结构与测试](CONTRIBUTING.md) · [提交问题或建议](https://github.com/CALOS985/walmart-research/issues/new) · [版本发布](https://github.com/CALOS985/walmart-research/releases)

如果你发现了一种更实用的选品信号，欢迎在 Issues 留下**你观察到的变化、希望比较的指标，以及它会影响的决策**。请用虚构样本或脱敏截图。若这套工作台帮你省下了每周整理表格的时间，欢迎点一个 **Star**，也方便下次找到它。

## 联系作者

**卡洛斯 · 卡洛研究所**　[GitHub @CALOS985](https://github.com/CALOS985)

产品交流、跨境电商调研、AI 应用或商务合作，可扫码联系。点击图片可打开高清原图。

<a href="docs/images/calos-contact.png"><img src="docs/images/calos-contact.png" width="460" alt="卡洛研究所商务合作联系卡，扫码联系卡洛斯 CALOS"></a>

## 许可与说明

本项目为独立开发的第三方工具，与 Walmart 无官方隶属或背书关系。请仅处理你有权访问、且相关平台允许使用的内容。测算和 AI 建议供调研参考。

自有代码采用 [MIT 许可证](LICENSE)。商务联系卡及其中的个人形象、标识和二维码由作者保留权利，不包含在代码许可中。第三方组件保留各自的[许可与署名](NOTICE.md)。
