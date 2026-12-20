# Walmart Research v2.3.67

[项目首页](../README.md) · [English](../README.en.md) · [五页产品指南（PDF）](Walmart-Research-Guide.pdf) · [完整功能指南](features.md) · [下载当前源码](https://github.com/CALOS985/walmart-research/archive/refs/heads/main.zip)

[在线申请](https://wmtnb.com/login#register) · [下载正式发布包](https://github.com/CALOS985/walmart-research/releases/tag/v2.3.67)

- **注册与语言**　保留邮箱验证和管理员审批。登录页可切换语言，英文还覆盖工作台导航、关键词总览的主要指标和趋势筛选。业务详情页和导出文件仍以中文为主。
- **本地演示**　Windows x64 可解压双击启动。报告中心内置 Aster 模拟报告，点引用可回查排名与价格。正式站点不提供匿名工作台。
- **自托管**　修正 Docker 构建目标，统一处理配置域名的大小写和默认端口。保留非默认端口校验。现有服务需要更新代码才会生效，浏览器助手仍为 v2.3.15。
- **资料**　双语首页增加三段操作动图和路线图。[调研手记](research-notes.md)收录完整的业务案例。下方的原始表格、PDF 和包装计算仍采用 v2.3.66 的演示样本及估算口径。

## v2.3.66 资料与案例

## 产品全景与开发者故事

[中文首页](../README.md)与[英文首页](../README.en.md)新增[四大模块功能图](images/feature-map.png)，从市场调研、竞品跟踪一直讲到评论、履约、预警和 AI 报告。图中标明了独立部署的 Sorftime 功能。[阅读卡洛斯的开源初衷](../README.md#为什么我要把这个项目开源)

## 新增免安装选品案例

**[50 张沙发，今天订不订？](sofa-case.md)**　从 84 分的候选款出发，查排名、价格和评价，用 Sorftime 缩小价格范围，再试算两套包装。主看板、Sorftime 和包装部分使用独立的模拟样本。

1. [下载案例包](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sofa-lab.zip)，完整解压后用浏览器打开 `sofa-lab.html`。可切换中英文，附 6 份表格和一份可离线搜索的 Cedar 评论报告。
2. 默认数量 50 张，包装加价为零，两套方案预估配送费相差 1,210 美元。每张加价改成 8 美元后，差额为 810 美元。小工具只比较两套既定配送费和改包装加价。
3. 需要改尺寸时，在[本地演示](../README.md#本地演示)打开「WFS 费用计算器 → 批量估算」，导入[包装输入表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-input.xlsx)，与[导出结果](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/wfs-sofa-result.xlsx)核对。实际核价请复测外箱并确认适用费率。

## 复核主看板的三个结果

| 打开什么 | 去哪里看 | 应当看到什么 |
| --- | --- | --- |
| [竞品对比表](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/comparison.xlsx) | 「历史趋势」中的 Aster，Item ID `100001` | 展示排名升到第 4 时仍售 329.99 美元，下一次观测才降至 299.99 美元 |
| [选品清单](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/opportunities.xlsx) | 「评分依据」中的 Studio Haven，Item ID `100037` | 五项分数加总为 84，但 14 次快照只出现 3 次，可信度低 |
| [离线评论报告（ZIP）](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/walmart-research-samples.zip) | 解压样例包，用浏览器打开 `cedar-reviews.html`，查看 144 条模拟评论 | 31 条为 1–2 星，可以从主题回查具体反馈 |

这些文件来自虚构的沙发调研样本。用[本地演示](../README.md#本地演示)可重新生成相同案例，日期会随启动时间移动。更多操作见[五步图文导览](tour.md)。

## 版本能力

- **数据积累**　导入关键词、网页、评论或兼容备份。Chrome / Edge 助手支持即时任务和本机定时采集。可以批量排期，查看队列和任务进度。
- **市场与竞品**　比较完整快照，保存历史筛选视图，追踪一个商品在多个关键词下的位置，记录改价、主图和广告调整。TOP100 支持自定义榜单、批量导出和按需补库存。
- **上架与销量估算**　按最早已见评论和可调滞后天数估算上架时间，按文字评论量和留评率测算销量。可用多组假设复核，结果无法代表实际订单。
- **选品与口碑**　从关键词或榜单中筛选潜力商品，分别查看评分和样本可信度。单品 VOC 支持变体筛选、高星抱怨和新增问题复盘，多竞品 VOC 可对照差评趋势和改良优先级。
- **履约与广告**　WFS 支持单件和批量估算。广告工具区分实际核算与投放假设，拆分归因口径，比较不同 CPC 下的预计贡献利润。
- **运营与复盘**　按关注组设置五类预警，查看日周简报，按需订阅邮件。全局搜索、收藏、最近访问和表格批量操作可跨页面使用。
- **AI 与报告**　选择个人模型，预览引用，检查来源和图表，保存回答与报告，导出 Word、Excel 或打印为 PDF。
- **团队使用**　按账号隔离数据。支持管理员开通与停用、邮箱验证、自助重置密码和管理操作记录。

## 在线配套服务

[**Sorftime 工作台 v1.0.21**](sorftime.md) 使用 wmtnb.com 主看板账号登录，入口在「WFS 费用计算器」下方。支持类目和商品调研、竞品反查词、批量查询、专利初筛、市场报告和主看板联动。Walmart 数据使用「AI 智能分析」，本版新增的「AI 助手」用于 Amazon 商品和类目。

本次补充了 [Sorftime 重点功能图解](sorftime.md#先选一个调研问题)和 [8 份演示表格（ZIP）](https://github.com/CALOS985/walmart-research/raw/refs/heads/main/docs/samples/sorftime-examples.zip)。解压后可以直接核对以下案例。

- **选品**　对比 02 和 03，查看售价上限设为 300 美元后，样本中位数和候选名单如何改变。
- **竞品**　打开 05，按指标筛选同款充电宝的[预估月销量与两个类目的排名](sorftime.md#竞品销量与类目排名)。
- **关键词**　打开 07，核对同一个词的[广告位与自然位](sorftime.md#沿着商品找到流量词)，再看 08 的搜索量和首页竞争情况。

示例均为虚构数据，下载无需登录。Sorftime 服务单独部署和版本管理，未打包进主看板源码或本地演示。

## 选择运行方式

| 场景 | 如何开始 | 使用条件 |
| --- | --- | --- |
| 先体验 | [本机运行演示](../README.md#本地演示) | Python 3.12，无需注册、扩展或 API Key，退出后清除临时数据 |
| 保存自己的项目 | [本地运行](self-hosting.md#本地运行) | 创建管理员并启动 Web 和 worker，默认使用 SQLite |
| 团队部署 | [服务器部署](self-hosting.md#服务器部署) | Docker Compose、PostgreSQL 和独立域名 |
| 使用作者的站点 | [在线工作台](https://wmtnb.com/) | 新账号需管理员审批，请用自己的账号登录 |

演示模式关闭新采集、发信和在线模型。正式使用时，应先核对授权范围、配送地区和数据来源。仅在需要时配置 SMTP 或个人模型。提交问题请使用虚构数据或脱敏截图。

[开发和测试](../CONTRIBUTING.md) · [反馈问题](https://github.com/CALOS985/walmart-research/issues/new) · [联系卡洛斯](../README.md#联系作者)
