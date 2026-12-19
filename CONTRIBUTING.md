# 参与 Walmart Research

[产品介绍](README.md) · [演示导览](docs/tour.md) · [安装与部署](docs/self-hosting.md)

最容易上手的方式是先运行 `python demo.py`。如果你有不同的判断方法，可以用相同的虚构样本展示现有结果与预期结果的差异。

## 代码地图

| 目录 | 职责 | 从哪里开始看 |
| --- | --- | --- |
| `service/` | HTTP 接口、会话和 SQL 读写 | [app.py](service/app.py)、[database.py](service/database.py) |
| `service/` | 关键词与快照、对比、选品 | [research.py](service/research.py)、[compare.py](service/compare.py)、[opportunities.py](service/opportunities.py) |
| `service/voc_engine/` | 评论抽取、主题规则和报告 | [analysis.py](service/voc_engine/analysis.py)、[多竞品 VOC](service/voc_compare.py) |
| `service/` | 引用摘要、模型请求与报告 | [agent_context.py](service/agent_context.py)、[agent.py](service/agent.py)、[reports.py](service/reports.py) |
| `static/` | 原生 HTML、CSS、JavaScript | [路由](static/routes.js)、[工作台](static/app.js)、[登录](static/login.js) |
| `companion/` | Chrome / Edge 的 Manifest V3 助手模板 | [后台脚本](companion/background.js)、[组装下载包](service/browser.py) |
| `examples/` | 只在本地演示时使用的虚构数据 | [demo_seed.py](examples/demo_seed.py) |

服务器负责鉴权、保存快照和任务调度。采集助手在用户授权的浏览器标签页读取页面。导入文件也可以建立快照。比较前请留意站点、排序、采集日期、邮编和商品变体。

## 开发与测试

使用 Python 3.12，在项目根目录创建并进入虚拟环境。Windows 可执行 `.\.venv\Scripts\Activate.ps1`，macOS 和 Linux 可用 `source .venv/bin/activate`。也可以直接使用[安装指南](docs/self-hosting.md)中的虚拟环境 Python 路径，避免修改终端策略。

```bash
python -m venv .venv
```

激活环境后，安装依赖并运行一组快速测试。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_server.py tests/test_password_reset.py tests/test_portal_archive.py
```

运行包括浏览器交互的完整测试。

```bash
python -m playwright install chromium
python -m pytest -q
```

测试默认使用临时 SQLite 数据库。选用 PostgreSQL 时，`TEST_DATABASE_URL` 只能指向专用测试库，测试会创建并删除独立 schema。请清空真实邮箱与模型配置，使用模拟服务。前端资源直接由应用提供，无需 Node 构建。

### 单独验证浏览器扩展

[Chromium extension checks](https://github.com/CALOS985/walmart-research/actions/workflows/extension-checks.yml) 覆盖六个场景，包括扩展安装和更新、暂停恢复与同步、关闭看板后的本机定时任务、TOP100 采集与导出、评论证据回查，以及内容过滤器开启时的广告测算。测试使用临时 SQLite 数据库和模拟页面，无需提供工作台账号。

有仓库写权限的维护者可在 Actions 页面选择 **Run workflow** 手动运行。推送到主分支时，只有修改该工作流文件才会自动触发这组检查。要在本机复现，按上文安装完整 Chromium，具体用例见[工作流文件](.github/workflows/extension-checks.yml)。

## 反馈与提交

- [报告问题](https://github.com/CALOS985/walmart-research/issues/new)时，附上版本、操作系统、浏览器、最短复现步骤、期望结果和实际结果。尽可能使用演示数据复现。
- 讨论新功能时，先描述你要做的业务决策，再说明希望补充的指标、筛选条件或导出字段。
- 修改指标时，请写明分母、时间区间、空值处理和样本范围。修改权限或数据访问时，请增加跨账号隔离测试。
- 提交前检查 `git diff --cached`。请勿提交密钥、用户资料、原始订单、浏览器配置、数据库、备份或未脱敏的截图。涉及安全和隐私的问题，请通过[作者联系方式](README.md#联系作者)私下沟通。
