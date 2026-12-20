# 自托管指南

[返回项目首页](../README.md) · [本地运行](#本地运行) · [服务器部署](#服务器部署) · [连接采集助手](#连接采集助手) · [邮箱与账号](#邮箱与账号) · [接入个人模型](#接入个人模型)

**第一次体验，先用 SQLite。** 创建管理员就能登录，无需邮箱、模型密钥或浏览器扩展。手头没有快照时，可以先打开「广告情景测算」或「WFS 费用计算器」。团队共用时，可直接选择 Docker Compose 和 PostgreSQL。

两种方式使用独立的数据库，本地账号和快照不会自动迁移到服务器。

## 本地运行

准备 Python 3.12 和 Git。已下载源码 ZIP 的用户解压后直接进入含有 `requirements.txt` 的目录，跳过克隆步骤。

```bash
git clone https://github.com/CALOS985/walmart-research.git
cd walmart-research
```

### Windows PowerShell

在项目根目录依次运行。这里直接调用虚拟环境里的 Python，无需修改 PowerShell 执行策略。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m service.manage create-admin --username demo_admin
.\.venv\Scripts\python.exe -m uvicorn service.app:app --host 127.0.0.1 --port 4200
```

保持第一个窗口运行，再从同一项目目录打开第二个 PowerShell 窗口。

```powershell
.\.venv\Scripts\python.exe -m service.worker
```

### macOS 或 Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m service.manage create-admin --username demo_admin
.venv/bin/python -m uvicorn service.app:app --host 127.0.0.1 --port 4200
```

在同一项目目录的第二个终端启动后台任务。

```bash
.venv/bin/python -m service.worker
```

### 首次登录

1. `create-admin` 会自动建表。用自己的用户名替换 `demo_admin`，按提示输入两次 12–128 个字符的密码。输入时终端不会回显密码。
2. 打开 [本地登录页](http://127.0.0.1:4200/login)，用刚创建的账号登录。管理员可以在 [管理后台](http://127.0.0.1:4200/admin) 创建访客账号。
3. 打开 [健康检查](http://127.0.0.1:4200/health)。`ok` 和 `worker_online` 均为 `true` 时，网页和任务调度都已运行。每个数据库只运行一个 worker。

按 `Ctrl+C` 分别停止两个进程。下次只需启动网页和 worker。默认数据保存在 `data/research-server.sqlite3`。备份时先停掉两个进程，妥善保存整个 `data/` 目录。

> 网页地址必须和 `PUBLIC_URL` 完全一致。默认使用 `http://127.0.0.1:4200`，请勿混用 `localhost`。要改为 4300 端口，请先在网页进程所在终端设置 `PUBLIC_URL=http://127.0.0.1:4300`，同时把启动命令改为 `--port 4300`。PowerShell 用 `$env:PUBLIC_URL = "http://127.0.0.1:4300"`，Bash 用 `export PUBLIC_URL=http://127.0.0.1:4300`。

## 服务器部署

此方案使用项目自带的 Caddy 提供 HTTPS。准备安装了 Docker 和 Compose 的 Linux 服务器，将一个独立域名指向服务器，确保 80 和 443 端口可用。若已有宝塔或 Nginx 占用这些端口，请先规划反向代理，避免端口冲突。

将下方域名和管理员名替换为你自己的值。进入项目根目录执行。

```bash
python3 configure.py --domain research.example.com
docker compose config --quiet
docker compose build init
docker compose up -d
docker compose ps -a
docker compose exec web python -m service.manage create-admin --username demo_admin
```

- `configure.py` 仅首次运行，生成私有 `.env`，包含域名、随机数据库密码和模型加密密钥。已有 `.env` 时直接复用。请单独备份此文件，丢失加密密钥会影响已保存模型渠道的读取。
- `init`、`web` 和 `worker` 共用同一个应用镜像，构建配置写在 `init` 下。启动后，`init` 建表并退出，状态应为 `Exited (0)`。待 `web`、`worker`、`db`、`proxy` 启动后，打开自己域名下的 `/health` 和 `/login`。排查问题可运行 `docker compose logs --tail=80 web worker`。
- 手动配置 `PUBLIC_URL` 时，请用浏览器访问的完整根地址，公网使用 HTTPS，不带路径、账号、查询参数或片段。服务会把 `https://Research.Example.com:443/` 统一为 `https://research.example.com`。若使用 `:8443` 等非默认端口，请在地址和反向代理转发的 `Host` 中都保留端口。
- 数据库存放在 Docker 的 `sql_data` 命名卷中。停机可用 `docker compose stop`，重新启动用 `docker compose up -d`。不要用 `docker compose down -v` 停机，该命令会删除数据卷。升级前应另做数据库备份。

## 连接采集助手

只有读取 Walmart 网页时才需要扩展。导入已有数据、查看趋势和使用测算工具均可独立运行。

1. 用 Chrome 120 或更新版本，或对应版本的 Edge，登录**自己部署的看板**，点击「下载采集助手」。
2. 将 ZIP 解压到固定目录。下载包会包含当前站点地址和页面解析器，请直接使用下载包，仓库中的 `companion/` 目录缺少打包时加入的文件。
3. 打开 `chrome://extensions` 或 `edge://extensions`，启用开发者模式，选择「加载已解压的扩展程序」，选中包含 `manifest.json` 的文件夹。
4. 首次安装或升级后，在成功页点「打开沃尔玛调研看板」，或刷新已有看板，再点「连接插件」。可先在「关键词总览」输入 `sofa`，通过「采集记录」检查进度。仅在你有权访问且站点允许的范围内操作。

![从看板的采集连接区下载 ZIP、查看版本并连接插件](images/collector-setup.png)

要升级助手，可将新 ZIP 解压到原扩展目录，在扩展管理页点「重新加载」。回到看板展开「版本与安装说明」，核对检测结果。[连接与排查](features.md#采集助手连接与排查)

手动采集时保持看板打开。定时采集还需在「关键词与定时任务」启用本机定时采集，保持浏览器运行和账号登录。worker 负责任务调度，网页由本机浏览器读取。遇到验证时可点「显示采集标签页」，人工处理后再继续。

**更换域名、协议或端口后**，从新地址重新下载、解压并重新加载扩展，再刷新网页。

**同时使用在线版和自托管版时**，请为两个站点各建一个 Chrome 或 Edge 个人资料，分别登录对应站点并安装该站点提供的助手。两份助手的扩展 ID 相同，但绑定的工作台地址不同。在同一份浏览器个人资料里切换助手，可能导致另一个站点无法连接。

## 邮箱与账号

个人使用可以跳过 SMTP。需要开放邮箱注册、绑定邮箱、自助重置密码或邮件简报时，在服务器私有 `.env` 中填写发信服务商提供的参数。

| 配置项 | 用途 |
| --- | --- |
| `AUTH_SMTP_HOST` | SMTP 服务器域名 |
| `AUTH_SMTP_SECURITY`、`AUTH_SMTP_PORT` | 按服务商要求填写，支持 `ssl` 和 `starttls`，默认端口分别为 465 和 587 |
| `AUTH_SMTP_USERNAME`、`AUTH_SMTP_PASSWORD` | SMTP 用户名和专用授权密码 |
| `AUTH_SMTP_FROM` | 已获准发信的邮箱地址 |

修改后执行 `docker compose up -d --no-deps web`。本地直接用 Python 运行时，请在启动 Web 前通过进程环境注入相同变量，Uvicorn 以上述命令启动时不会自动加载 `.env`。

- 访问 `/api/auth/config`，确认 `email_verification_enabled` 为 `true`，再用自己控制的测试邮箱验证收件。
- 新用户验证邮箱并注册后，需要管理员审批。已有账号可点击右上角用户名绑定邮箱。
- 已启用且已验证绑定邮箱的账号可在登录页点「忘记密码？」。重置后该账号的旧会话失效。未绑定邮箱时，请联系管理员。

## 接入个人模型

Docker 初次部署已生成 `VOC_MODEL_SECRET`。本地需要保存个人模型渠道时，请自行生成并妥善保存至少 32 个字符的随机值，通过同名环境变量传给 Web 进程。每次启动使用相同值。

打开「AI 助手 → 模型设置 → 添加渠道」，选择服务商，填写个人 API Key。点击「获取模型列表」，选择模型并测试连接，确认后保存。自定义渠道使用公网 HTTPS 域名和 443 端口。

发给模型的问题、选中的调研摘要和相关对话会提交给所选服务商。提交前请核对内容、服务商数据政策及费用。普通趋势查询、手动对比和测算无需模型密钥。

**发布或提交问题时**，请勿上传 `.env`、`.voc.env`、数据库、备份、验证码、API Key 或含真实用户信息的截图。
