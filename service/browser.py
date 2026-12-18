"""Authenticated, leased page-by-page collection through the visitor's extension.

The website performs every SQL request with its existing session and CSRF token.
The extension receives only a Walmart URL and returns parsed public page data.
"""
import copy
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import zipfile

from sqlalchemy import func, select, update

from . import VERSION
from . import database as db, keyword_batch, research as r
from .auth import now

COMPANION = Path(__file__).resolve().parents[1] / "companion"
LEASE_SECONDS = 120
PAGE_WAIT_SECONDS = 90
# Advance the public notice only when publishing dashboard changes to users.
PUBLIC_NOTICE_VERSION = "2.3.64"
MINIMUM_ASSISTANTS = {"keywords": "2.2.2", "top100": "2.3.4", "schedule": "2.3.5", "voc": "2.3.8",
                      "inventory": "2.3.12", "keyword_parallel": "2.3.13", "keyword_recheck": "2.3.14",
                      "inventory_zip": "2.3.15"}


def configuration(public_url):
    manifest = json.loads((COMPANION / "manifest.json").read_text(encoding="utf-8"))
    import base64
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    extension_id = "".join(chr(ord("a") + int(char, 16)) for char in digest)
    return dict(extension_id=extension_id, version=manifest["version"], server_version=VERSION,
                supported_origin=public_url, public_url=public_url,
                minimum_versions=MINIMUM_ASSISTANTS)


def release_notice(public_url):
    return {
        "server_version": VERSION,
        "notice_version": PUBLIC_NOTICE_VERSION,
        "assistant_version": configuration(public_url)["version"],
        "changes": [
            {"title": "全局搜索与收藏", "detail": "用 Ctrl + K 查找关键词、商品、榜单、报告或页面，收藏常用内容，快速返回最近访问的记录。"},
            {"title": "表格操作", "detail": "调整常用表格列宽，横向浏览时保留关键列，勾选商品后可直接批量操作。"},
            {"title": "报告中心", "detail": "按主题生成 AI 调研报告，也可保存已有回答和引用摘要，导出 Word、Excel 或打印为 PDF。"},
            {"title": "经营简报与预警", "detail": "按日或按周查看风险和机会，自定义提醒条件，从通知中心回看变化依据。"},
            {"title": "订阅简报", "detail": "可向本人已验证的邮箱订阅日报或周报，发送时间按北京时间设置。"},
            {"title": "多竞品 VOC", "detail": "对比多款商品的差评趋势和买家反馈，核对原文，梳理产品改良和详情页优化的优先级。"},
            {"title": "竞品对比", "detail": "选择 2–5 件商品，标记自家产品，保存对比组合，叠加查看历史趋势并导出 Excel 报告。"},
            {"title": "智能选品", "detail": "从关键词或 TOP100 快照筛选潜力商品，查看机会评分依据和首次入榜后的增长表现。"},
            {"title": "用 AI 复盘", "detail": "从竞品对比或智能选品页预览调研摘要，确认后交给自己的 AI 渠道分析。"},
            {"title": "随时打开 AI 侧栏", "detail": "在调研页面右上角打开助手，保留当前筛选和浏览位置。可切换流式回答。"},
            {"title": "自动查找和对比数据", "detail": "用关键词、商品编号或时间范围提问，预览后可一次引用最多 5 份数据。"},
            {"title": "核对来源与图表", "detail": "点击回答中的来源编号查看当时的摘要和观测图表。"},
            {"title": "保存常用提问", "detail": "在模板库使用预设问题，或保存自己的提示词供下次使用。"},
            {"title": "AI 助手", "detail": "可新建、查找和继续调研对话，复制分析结论。"},
            {"title": "管理个人模型渠道", "detail": "支持保存多个渠道，获取模型列表并测试连接。"},
            {"title": "引用调研数据", "detail": "先预览关键词、商品、TOP100、评论或关注数据，再选择引用。"},
            {"title": "TOP100 库存按需刷新", "detail": "可补缺失、刷新选中商品或刷新过期库存。读数旁可查看时间、邮编和较上次的变化。"},
            {"title": "VOC 看新增问题", "detail": "从 AI 分析结果进入差评复盘，区分新采到和新发布的评论，查看分析覆盖和评论原文。"},
            {"title": "保存个人筛选视图", "detail": "关键词总览和 TOP100 可保存常用筛选、排序和展示列，同一账号可以在新快照上再次使用。"},
            {"title": "商品时间线", "detail": "在产品追踪记录改价、主图、广告或促销调整，对照已有的价格观测和排名曲线复盘。"},
            {"title": "趋势图标记变化", "detail": "点按排名和价格图上的标记可查看备注和观测依据。配送邮编切换会单独标明。"},
            {"title": "关注商品与今日提醒", "detail": "在商品列表、产品追踪和 TOP100 中关注商品，按自家、竞品或候选分组。关键词总览会汇总排名变化、价格线索和需要检查的采集记录。"},
            {"title": "一次查看商品在多个关键词下的排名", "detail": "产品追踪按关键词和地区列出展示排名、自然排名和最后出现时间，可定位已有观测。"},
            {"title": "全部采集支持自动续排", "detail": "启用词超过 5 个时分批加入队列，保持浏览器和看板运行即可。可暂停续排、取消批次或重试失败项。每日采集额度按北京时间零点重置。"},
            {"title": "广告测算区分示例和自己的数据", "detail": "缺少成本时会提示补充或确认零成本，避免把示例或未填的费用当作真实结果。"},
            {"title": "任务列表更轻便", "detail": "采集记录支持按状态筛选和翻页。空闲时减少刷新，采集期间继续及时更新。"},
            {"title": "每个功能都有独立链接", "detail": "刷新后保留当前页面，支持浏览器前进、后退和在新标签页打开。可复制产品追踪链接，打开后仅显示自己账号的数据。"},
            {"title": "按自定义日期查看历史", "detail": "在「关键词总览」或「产品追踪」点击「自定义时间」，可按北京时间选择单日或一段日期。两个页面共用所选范围，导出 CSV 也会按该范围筛选。"},
            {"title": "关键词可批量设置采集计划", "detail": "全选或勾选部分关键词，即可统一设置采集日期和时间。已暂停的关键词默认保持暂停，也可以在保存时一起恢复。"},
            {"title": "采集计划支持多选日期和时刻", "detail": "可选择每周几、每月几号或在日历中指定日期。每天最多设 4 个时刻，保存前可预览接下来 3 次采集时间。"},
            {"title": "支持逐个删除监测关键词", "detail": "在「关键词与定时任务」中点击删除并确认，即可移除该关键词和定时计划。已有快照仍可在「关键词总览」查看。"},
            {"title": "点击空白处即可收起下拉菜单", "detail": "TOP100 多选预设榜单显示已选数量，收起后保留选择。榜单菜单和广告测算的导出菜单都可以按 Esc 关闭。"},
            {"title": "商品评论 VOC 优先展示分析结果", "detail": "先看 AI 分析覆盖和重点反馈，再按标签来源查看评论原文。可逐项标记复核，相关证据更新后重新提醒。"},
            {"title": "关键词总览可直接筛选排名变化", "detail": "查看今日快照摘要，点击排名升降、新进、跌出或价格变化筛选商品，查看最近最多 7 次可比排名。"},
            {"title": "从榜单和产品追踪直达评论报告", "detail": "点击评论分析，优先查看同站点、同一 Item ID 的已有报告。没有报告时可手动采集或导入。"},
            {"title": "关键词库存显示采集时间与差值", "detail": "库存补采可刷新已有数值。榜单显示实际读取时间和上次差值，库存趋势保留历史观测。"},
            {"title": "邮箱注册与绑定", "detail": "邮件服务启用后，新用户须验证邮箱。已有账号可在账号设置绑定邮箱，并使用邮箱或原用户名登录。"},
            {"title": "TOP100 库存参考改为单独补采", "detail": "榜单采集完成后，可在榜单商品区按前 100 件或页面全量补采库存参考，直接更新所选快照。"},
            {"title": "TOP100 支持个人预设榜单", "detail": "可保存自定义榜单名称和 Walmart 列表页地址，个人预设仅当前账号可见，可用于单个或批量采集。"},
            {"title": "趋势合并全部邮编并显示库存差值", "detail": "关键词总览和产品追踪汇总各地区的观测。库存参考标出最近两次差值，观测点保留采集邮编。"},
            {"title": "库存补采支持不同配送邮编", "detail": "补采按商品页实际配送邮编记录库存参考，遇到邮编变化时继续读取其他商品。"},
            {"title": "VOC 可直接选择推荐模型", "detail": "选择厂商后自动带出推荐模型。填写 API Key 即可保存并测试，也可手动指定模型 ID。"},
            {"title": "VOC 支持个人 AI 模型配置", "detail": "可按账号选择模型厂商，填写模型 ID 和 API Key，测试连接并打开各厂商密钥控制台。"},
            {"title": "新增库存参考趋势", "detail": "关键词总览可对比商品库存参考，产品追踪新增库存摘要和变化折线图。补采值按实际读取时间绘制。"},
            {"title": "修复库存补采配送邮编识别", "detail": "采集助手优先读取商品配送区域。地区确实不符时显示两个邮编，切换商品页的配送地址后从原进度继续。"},
            {"title": "关键词可单独控制库存采集", "detail": "采集设置新增库存参考开关。默认只采搜索结果，开启后补读缺少库存参考的商品页。也可在排名采完后单独补采。"},
            {"title": "库存补采恢复多标签页并行", "detail": "连接支持并行的助手后，进行中的单页任务会按采集设置恢复到最多 3 个标签页，并显示当前并行页数。"},
            {"title": "修复关键词采集长时间无进度", "detail": "页面验证、连接中断和读取超时会明确显示为待检查。原页恢复后可从当前页继续。"},
            {"title": "采集记录支持删除", "detail": "已结束的任务可从采集记录中删除，已保存的快照、排名和库存继续用于看板及导出。"},
            {"title": "关键词总览支持多标签页并行采集", "detail": "最多同时加载 3 个搜索、商品或评论页，库存补采也可并行。搜索结果按原页序保存，采集设置可调整标签页数量。"},
            {"title": "修复库存补采卡在排队", "detail": "有 TOP100 任务时，库存补采可先打开商品页。榜单保留当前采集位置，库存任务按商品件数显示进度。"},
            {"title": "快照对比显示商品主图", "detail": "关键词总览新增商品主图列。旧快照可使用同站点已保存的商品图和名称。"},
            {"title": "快照保留当次商品标题和指标来源", "detail": "同批导入可合并匹配的商品页。详情邮编不符时保留搜索页数据，历史导出附带字段来源。"},
            {"title": "关键词总览支持完整快照对比", "detail": "对照同组的两次完整采集，筛选排名升降、新进、跌出和价格变化，可切换自然排名。"},
            {"title": "TOP100 增加榜单范围和库存覆盖率", "detail": "切换前 100 件或页面全量，查看实采页数、详情进度和库存缺失原因。相同条件下显示上次排名变化。"},
            {"title": "修复关键词榜单库存参考空白", "detail": "新采集会读取缺少库存参考的商品页。已保存榜单可点击「补采库存参考」，只读取缺失商品并记录实际补采时间。"},
            {"title": "关键词总览和 TOP100 增加库存参考", "detail": "更新采集助手至 v2.3.11 后，采集 Walmart 页面可下单量，随快照保存并可导出。商品页数据需要开启详情采集。"},
            {"title": "流量与转化链路新增 CPA", "detail": "以广告花费除以广告商品订单数，查看每单广告成本。"},
            {"title": "广告测算售价联动与图表", "detail": "可用共用售价测算销售及利润，并查看流量与转化链路和每一笔销售的去向。"},
            {"title": "广告情景测算显示修复", "detail": "开启广告拦截时，测算参数、利润明细和 CPC 对比可以正常显示。"},
            {"title": "看板侧栏图标更新", "detail": "各功能使用独立的线形图标，当前菜单的图标以金色显示。"},
            {"title": "新增 Walmart Connect 广告情景测算", "detail": "核算美国站 Sponsored Products 的归因与利润，校准平均 CPC，比较预算情景和保本表现。"},
            {"title": "新增 WFS 费用计算器", "detail": "支持单件估算、原模板批量计算和 Excel 导出。配送、佣金、预处理与仓储费分别展示。"},
            {"title": "VOC 离线报告新版布局", "detail": "商品摘要、评分和主要反馈集中展示。下载的 HTML 可直接离线打开，支持筛选评论和查看证据原文。"},
            {"title": "VOC 变体筛选和高星抱怨", "detail": "可区分当前变体、其他变体和归属未知。原因榜、评论明细和导出共用筛选条件，并可查看 4–5 星评论里的负面反馈。"},
            {"title": "连接结果和默认采集站点", "detail": "连接插件按钮显示绿色对勾或红叉，新账号的采集站点默认为消费者站，商品评论 VOC 跟随账号的采集设置。已安装 v2.3.10 的助手可继续使用。"},
            {"title": "修复多变体商品的评论采集", "detail": "校验实际请求商品和评论页码，识别 Walmart 的共用评论并保留评论所属变体。更新助手后可继续已有任务。"},
            {"title": "安装采集助手后自动确认", "detail": "首次安装或升级到新版后，会打开成功页，显示实际版本和看板入口。"},
            {"title": "新增商品评论 VOC", "detail": "采集或导入评论，查看评分趋势、好差评原因和证据，并导出 CSV、JSON 或离线报告。浏览器采集需要新版助手。"},
            {"title": "TOP100 超时后可继续保存", "detail": "恢复队列时可直接选回文件夹。新批量默认仅采榜单并导出含主图的 Excel，剩余榜单可按需切换详情模式。"},
            {"title": "关键词每天在本机采集", "detail": "可按北京时间设定计划。开启本机定时采集后，Chrome 或 Edge 保持运行即可，主看板可以关闭。"},
            {"title": "TOP100 批量导出与续跑", "detail": "支持全选 20 个预设榜单，依次保存含主图的 Excel。重新登录后选回原文件夹即可继续已启动的队列。"},
            {"title": "快照校验与历史趋势", "detail": "榜单显示已采页数、页面排序和配送邮编。关键词默认趋势采用完整快照。"},
        ],
    }


def archive(public_url="https://wmtnb.com"):
    """Bind the downloadable helper to the configured site, never a request header."""
    origin = urlsplit(public_url)
    host = origin.hostname or ""
    if (not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", host)
            or origin.scheme not in ("http", "https")
            or (origin.scheme == "http" and host not in ("localhost", "127.0.0.1", "testserver"))
            or public_url != f"{origin.scheme}://{host}" + (f":{origin.port}" if origin.port else "")):
        raise ValueError("请检查 PUBLIC_URL 的协议、域名和端口。")
    # Chrome host patterns omit the port. The worker checks the full sender origin.
    pattern = f"{origin.scheme}://{host}/*"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ["manifest.json", "background.js", "local-schedule.js", "README.md", "top100-parser.js",
                     "icon.png", "installed.html", "installed.css", "installed.js"]:
            content = (COMPANION / name).read_bytes()
            if name == "manifest.json":
                manifest = json.loads(content)
                manifest["host_permissions"] = [
                    pattern if value == "https://wmtnb.com/*" else value
                    for value in manifest["host_permissions"]
                ]
                manifest["externally_connectable"]["matches"] = [pattern]
                content = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
            elif name in ("background.js", "README.md", "installed.html"):
                content = content.replace(b"https://wmtnb.com", public_url.encode())
            z.writestr("walmart-server-collector/" + name, content)
        z.write(Path(__file__).resolve().parents[1] / "static/page-parser.js",
                "walmart-server-collector/page-parser.js")
    return out.getvalue()


def client_id(payload):
    value = payload.get("client_id")
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,80}", value):
        raise ValueError("浏览器连接标识无效，请刷新看板。")
    return value


def is_extension(run):
    return run["options"].get("collector_mode") == "extension"


def owned_active(c, uid, rid, client):
    run = r.load_run(c, uid, rid, for_update=True)
    if not is_extension(run) or run["status"] not in r.ACTIVE:
        raise ValueError("插件任务已结束或已取消。")
    b = run.get("browser", {})
    if b.get("client_id") != client or b.get("lease_until", 0) < time.time():
        raise ValueError("此任务已由其他看板接管，请刷新页面。")
    return run, b


def target(run, *, phase=None, page=None, index=None):
    b, host = run["browser"], run["site_host"]
    phase = phase or b["phase"]
    page = page if page is not None else b["page"]
    if phase == "search":
        return f'https://{host}/search?' + urlencode(dict(q=run["keyword"], sort=run["sort"], page=page))
    iid = b["items"][b["item_index"] if index is None else index]
    if phase == "product":
        return f"https://{host}/ip/{iid}"
    return f"https://{host}/reviews/product/{iid}?sort=submission-desc&page={page}"


def lookahead(run):
    b, opts = run["browser"], run["options"]
    width = max(1, min(b["tabs"], int(os.getenv("MAX_JOB_PAGES", "600")) - b["seq"]))

    def read(phase, index, page):
        return {"key": f"{phase}:{index}:{page}", "url": target(run, phase=phase, page=page, index=index)}

    index = b["item_index"]
    reads = [read(b["phase"], index, b["page"])]
    if b["phase"] == "search":
        # The first page establishes the real range and delivery context.
        if run["page_count"]:
            reads.extend(read("search", index, page) for page in range(b["page"]+1, run["expected_pages"]+1))
        return reads[:width]
    if b["phase"] == "reviews":
        end = min(b.get("review_max_page", b["page"]), opts["review_page_limit"], b["page"]+width-1)
        reads.extend(read("reviews", index, page) for page in range(b["page"]+1, end+1))
    elif opts["fetch_reviews"]:
        reads.append(read("reviews", index, 1))
    phase = "product" if opts["fetch_details"] or opts.get("fetch_inventory") else "reviews"
    for later in range(index+1, min(len(b["items"]), index+width)):
        reads.append(read(phase, later, 1))
    return reads[:width]


def reply(run):
    b = run.get("browser", {})
    out = dict(run_id=run["id"], status=run["status"], progress=run["progress"],
               keyword=run["keyword"], seq=b.get("seq", 0))
    if run["source"] == "inventory":
        out["source"] = "inventory"
    if run["status"] not in r.ACTIVE:
        return dict(out, action="finished")
    out["url"] = target(run)
    out["delay_seconds"] = run["options"]["delay_seconds"]
    if b.get("tabs", 1) > 1:
        out["parallel_reads"] = lookahead(run)
    if b.get("paused"):
        return dict(out, action="paused")
    delay = max(0, b.get("not_before", 0) - time.time())
    if delay > 0 and "parallel_reads" not in out:
        return dict(out, action="wait", wait_seconds=round(delay, 2))
    return dict(out, action="read")


def pause_run(c, uid, run, message):
    b = run["browser"]
    if not b.get("paused"):
        b["paused_at"] = time.time()
    b["paused"] = True
    run["progress"] = str(message)[:500] or "请查看 Walmart 采集标签页，处理后点击继续。"
    if b["phase"] == "product":
        obs = db.observations.c
        conditions = (obs.owner_id == uid, obs.run_id == (run.get("inventory_target") or run["id"]),
                      obs.item_id == b["items"][b["item_index"]], obs.order_limit.is_(None))
        record = c.execute(select(obs.snapshot_meta).where(*conditions).with_for_update()).first()
        if record:
            meta = dict(record.snapshot_meta or {}, detail_status="read_interrupted",
                        detail_source="product", detail_at=now(), detail_zip=None,
                        detail_error=run["progress"])
            if run["options"].get("fetch_inventory"):
                meta["order_limit_status"] = "read_interrupted"
            c.execute(update(db.observations).where(*conditions).values(snapshot_meta=meta))
    run["logs"].append(dict(time=now(), text=run["progress"]))
    # Bound operational logs while preserving every captured page in SQL.
    run["logs"] = run["logs"][-1000:]
    r.save_run(c, uid, run)
    return reply(run)


def pause_if_stalled(c, uid, run, stamp):
    b = run.get("browser")
    if run["status"] != "running" or not b or b.get("paused"):
        return None
    lease = b.get("lease_until", 0)
    if lease and lease < stamp:
        if run["source"] == "scheduled":
            return None
        return pause_run(c, uid, run, "采集助手连接已中断。请重新连接，并检查当前 Walmart 标签页。")
    started = b.get("page_started_at")
    if started is None:
        # A run started before the upgrade may have a saved page or a previous resume time.
        started = max(datetime.fromisoformat((run.get("started_at") or run["collected_at"]).replace("Z", "+00:00")).timestamp(),
                      b.get("not_before", 0), b.get("paused_at", 0))
    wait = max(PAGE_WAIT_SECONDS, run["options"]["delay_seconds"] + 75)
    if stamp - started >= wait:
        return pause_run(c, uid, run, "当前 Walmart 页面读取超时。请显示采集标签页，检查页面加载或验证状态。")
    return None


def check_stalled_runs(c):
    stamp = time.time()
    runs = db.runs.c
    state = runs.data["browser"]
    candidates = c.execute(select(db.runs).where(runs.status == "running",
        runs.data["options"]["collector_mode"].as_string() == "extension",
        state["paused"].as_boolean().is_not(True)).with_for_update(skip_locked=True)).mappings().all()
    for row in candidates:
        pause_if_stalled(c, row["owner_id"], r.run_data(row), stamp)


def local_status(c, uid):
    due_at = c.execute(select(func.min(db.keywords.c.next_run_at)).where(*r.scheduled_keywords(uid))).scalar()
    pending = c.execute(select(db.runs.c.id).where(db.runs.c.owner_id == uid, db.runs.c.status.in_(r.ACTIVE),
        db.runs.c.data["source"].as_string() == "scheduled").limit(1)).scalar()
    return dict(account_id=uid, next_run_at=due_at, ready=bool(pending or due_at and due_at <= now()))


def queue_inventory(c, user, snapshot_id, item_ids=None, *, refresh_existing=False):
    if type(refresh_existing) is not bool:
        raise ValueError("库存刷新选项无效。")
    uid = user["id"]
    c.execute(select(db.users.c.id).where(db.users.c.id == uid).with_for_update()).first()
    snapshot = r.load_run(c, uid, snapshot_id)
    if snapshot["status"] in r.ACTIVE or not snapshot["page_count"]:
        raise ValueError("请在已保存的榜单上补采库存参考。")
    observations = db.observations.c
    query = select(observations.item_id).where(
        observations.owner_id == uid, observations.run_id == snapshot_id)
    if not refresh_existing:
        query = query.where(observations.order_limit.is_(None))
    if item_ids is not None:
        if not isinstance(item_ids, list) or not 1 <= len(item_ids) <= 900:
            raise ValueError("请选择 1–900 件待补采商品。")
        query = query.where(observations.item_id.in_([r.item_id(iid) for iid in item_ids]))
    items = list(c.execute(query.order_by(observations.rank)).scalars())
    if not items:
        return {"run_ids": [], "missing": 0}
    key = r.owned(c, db.keywords, uid, db.keywords.c.id == snapshot["keyword_id"])
    options = {**user["settings"], "site_host": snapshot["site_host"], "sort": snapshot["sort"],
               "fetch_details": False, "fetch_reviews": False, "fetch_inventory": True}
    ids = r.enqueue(c, uid, [key], options, source="inventory")
    if not ids:
        raise ValueError("该关键词已有采集任务，请在任务结束后再补采。")
    job = r.load_run(c, uid, ids[0])
    job.update(inventory_target=snapshot_id, inventory_items=items, inventory_saved=0,
               inventory_refresh_existing=refresh_existing,
               context_zip=snapshot["context_zip"], progress=f"等待补采 {len(items)} 件商品的库存参考")
    r.save_run(c, uid, job)
    return {"run_ids": ids, "missing": len(items)}


def next_page(c, user, payload, *, scheduled_only=False, inventory_only=False):
    uid, client = user["id"], client_id(payload)
    inventory_supported = payload.get("inventory") is not False
    r.migrate_browser_jobs(c, uid)
    queue_query = select(db.runs).where(db.runs.c.owner_id == uid,
        db.runs.c.status.in_(r.ACTIVE)).order_by(db.runs.c.collected_at, db.runs.c.keyword_id, db.runs.c.id)
    rows = c.execute(queue_query).mappings().all()
    if (not scheduled_only and not inventory_only and len(rows) < r.QUEUE_LIMIT
            and keyword_batch.advance(c, user, rows)):
        rows = c.execute(queue_query).mappings().all()
    jobs = [job for job in map(r.run_data, rows) if is_extension(job)]
    running = next((job for job in jobs if job["status"] == "running"), None)
    if inventory_only and running and running["source"] != "inventory":
        return dict(action="idle")
    if scheduled_only and running and running["source"] != "scheduled":
        return dict(action="busy", progress="等待本账号的手动采集完成。")
    if running and running["source"] == "inventory" and not inventory_supported:
        return dict(action="busy", source="inventory",
                    progress=f"库存补采需要采集助手 v{MINIMUM_ASSISTANTS['inventory']} 或更新版本。")
    queue = (job for job in jobs if
             (not scheduled_only or job["source"] == "scheduled") and
             (not inventory_only or job["source"] == "inventory") and
             (inventory_supported or job["source"] != "inventory"))
    run = running or next(queue, None)
    if not run:
        return dict(action="idle")
    b = run.get("browser")
    stamp = time.time()
    if b and b.get("client_id") != client and b.get("lease_until", 0) > stamp:
        if run["source"] == "inventory":
            return dict(action="busy", source="inventory", progress="本账号的库存补采正在另一看板运行。")
        return dict(action="busy", progress="另一看板正在采集此账号的任务。")
    tabs = run["options"].get("keyword_tabs", r.DEFAULTS["keyword_tabs"]) if payload.get("keyword_parallel") is True else 1
    if not b:
        items = run.get("inventory_items", [])
        b = run["browser"] = dict(phase="product" if items else "search", page=run["page_count"] + 1, items=items, item_index=0,
            seq=0, paused=False, deadline=stamp + int(os.getenv("MAX_JOB_SECONDS", "1200")), not_before=0,
            page_started_at=stamp, tabs=tabs)
        run.update(status="running", started_at=now(), progress="本地插件正在读取 Walmart 页面")
        if items:
            run["progress"] = f"正在打开 Walmart 商品页，等待补采 {len(items)} 件库存参考。"
    elif run["source"] == "inventory" and b.pop("inventory_zip_mismatch", False):
        if b.get("paused"):
            b["deadline"] += max(0, stamp - b.get("paused_at", stamp))
        b.update(paused=False, not_before=0, page_started_at=stamp)
        run["progress"] = "继续补采库存参考，按商品页配送邮编保存。"
    elif run["source"] == "scheduled" and not b.get("paused") and 0 < b.get("lease_until", 0) < stamp:
        b["deadline"] += stamp - b["lease_until"]
        b["page_started_at"] = stamp
    else:
        pause_if_stalled(c, uid, run, stamp)
    b.update(client_id=client, lease_until=stamp + LEASE_SECONDS)
    # Keep the original tab for verification. After resuming it, negotiate the
    # tab count again so a run started with an older assistant can widen.
    if tabs == 1 or not b.get("paused"):
        b["tabs"] = tabs
    if not b.get("paused") and stamp > b["deadline"]:
        r.finish(c, uid, run, "partial" if run["page_count"] or run.get("inventory_saved") else "failed",
                 "达到插件任务时长上限，已采数据保留。")
    elif not b.get("paused") and b["seq"] >= int(os.getenv("MAX_JOB_PAGES", "600")):
        r.finish(c, uid, run, "completed_with_warnings" if run["search_complete"] else "partial",
                 "达到单任务页数上限，已采数据保留。")
    else:
        r.save_run(c, uid, run)
    return reply(run)


def valid_source(source, expected):
    if not isinstance(source, str) or len(source) > 4000:
        return False
    a, b = urlsplit(source), urlsplit(expected)
    if a.scheme != "https" or a.netloc != b.netloc:
        return False
    # Walmart redirects /ip/ID to /ip/product-name/ID.
    target_item = re.fullmatch(r"/ip/(\d{1,20})/?", b.path)
    if target_item:
        returned_item = re.fullmatch(r"/ip/(?:[^/]+/)?(\d{1,20})/?", a.path)
        return bool(returned_item and returned_item[1] == target_item[1])
    if a.path.rstrip("/") != b.path.rstrip("/"):
        return False
    qa, qb = parse_qs(a.query), parse_qs(b.query)
    return all(qa.get(k, ["1"] if k == "page" else ["best_match"] if k == "sort" and b.path == "/search" else [""])[0] == v[0]
               for k, v in qb.items())


def move_item(run):
    b, opts = run["browser"], run["options"]
    b["item_index"] += 1
    b.update(page=1, review_fingerprints=[])
    b.pop("review_max_page", None)
    if b["item_index"] >= len(b["items"]):
        return True
    b["phase"] = "product" if opts["fetch_details"] or opts.get("fetch_inventory") else "reviews"
    return False


def save_page(c, user, payload):
    uid, client = user["id"], client_id(payload)
    run = r.load_run(c, uid, payload.get("run_id"), for_update=True)
    b = run.get("browser", {})
    seq = payload.get("seq")
    if type(seq) is not int:
        raise ValueError("页面序号无效。")
    raw = payload.get("page")
    digest = hashlib.sha256(json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if is_extension(run) and b.get("client_id") == client and seq == b.get("seq", 0) - 1 and digest == b.get("last_digest"):
        return reply(run)  # Lost acknowledgements may replay a page; SQL is never duplicated.
    run, b = owned_active(c, uid, payload.get("run_id"), client)
    recovering = b.get("paused") and payload.get("resume") is True
    if seq != b["seq"] or (b.get("paused") and not recovering):
        raise ValueError("页面已过期或任务正在等待人工操作，请重新检查任务。")
    if not valid_source(payload.get("url"), target(run)):
        return pause_run(c, uid, run, "采集标签页地址与任务不一致，请检查标签页后继续。")
    try:
        p = r.validate_page(copy.deepcopy(raw))
    except ValueError as exc:
        if not recovering:
            raise
        return pause_run(c, uid, run, str(exc))
    expected_kind = b["phase"]
    if p["site_host"] != run["site_host"] or p["kind"] != expected_kind or (
        expected_kind in ["search", "reviews"] and p["page"] != b["page"]):
        return pause_run(c, uid, run, "页面类型、站点或页码与任务不一致，请等待正确页面加载后继续。")
    if expected_kind != "search" and p["row"]["item_id"] != b["items"][b["item_index"]]:
        return pause_run(c, uid, run, "商品编号与任务不同，请检查 Walmart 页面后继续。")
    opts = run["options"]
    done = False
    # A savepoint keeps a rejected/partial page from leaving product rows behind.
    try:
        with c.begin_nested():
            if expected_kind == "search":
                if p["keyword"].casefold().strip() != run["keyword"].casefold().strip() or p["sort"] != run["sort"]:
                    raise ValueError("网页关键词或排序与任务不一致。")
                updated = r.save_search(c, uid, run["id"], p, include_inventory=opts.get("fetch_inventory", False))
                updated["browser"] = b
                run = updated
                if run["search_complete"]:
                    observations = db.observations.c
                    needs_product = opts["fetch_details"] or opts.get("fetch_inventory")
                    query = select(observations.item_id).where(observations.owner_id == uid, observations.run_id == run["id"])
                    if opts.get("fetch_inventory") and not (opts["fetch_details"] or opts["fetch_reviews"]):
                        query = query.where(observations.order_limit.is_(None))
                    b["items"] = list(c.execute(query.order_by(observations.rank)).scalars())
                    done = not b["items"] or not (needs_product or opts["fetch_reviews"])
                    b.update(phase="product" if needs_product else "reviews", page=1,
                             review_fingerprints=[])
                else:
                    b["page"] += 1
            elif expected_kind == "product":
                if opts["fetch_details"]:
                    r.enrich(c, uid, run["id"], p, include_inventory=opts.get("fetch_inventory", False))
                else:
                    fills_existing = bool(run.get("inventory_target"))
                    saved = r.save_observation_detail(c, uid, run.get("inventory_target") or run["id"],
                        run["context_zip"], p, inventory_backfill=fills_existing,
                        refresh_existing=run.get("inventory_refresh_existing", False))
                    if fills_existing:
                        run["inventory_saved"] += saved
                if opts["fetch_reviews"]:
                    b.update(phase="reviews", page=1, review_fingerprints=[])
                else:
                    done = move_item(run)
            else:
                fingerprint = hashlib.sha256(",".join(sorted(d["key"] for d in p.get("dates", []))).encode()).hexdigest()
                if p.get("dates") and fingerprint in b.get("review_fingerprints", []):
                    raise ValueError("评论页内容重复，请检查分页后继续；最早评论仍为暂估。")
                complete = p["page"] >= p["max_page"] and bool(p.get("dates") or p["row"].get("review_count") == 0)
                r.enrich(c, uid, run["id"], p, complete=complete, page_count=p["page"])
                b.setdefault("review_fingerprints", []).append(fingerprint)
                if p["page"] >= p["max_page"] or p["page"] >= run["options"]["review_page_limit"]:
                    if not complete:
                        run["warnings"].append(f"{p['row']['item_id']} 评论达到页数上限，最早已见日期仍为暂估。")
                    done = move_item(run)
                else:
                    b["page"] += 1
                    b["review_max_page"] = p["max_page"]
    except ValueError as exc:
        # Reload after savepoint rollback rather than retaining partially advanced JSON.
        return pause_run(c, uid, r.load_run(c, uid, run["id"]), str(exc))
    stamp = time.time()
    if recovering:
        b["deadline"] += max(0, stamp - b.get("paused_at", stamp))
        b["paused"] = False
    b.pop("inventory_zip_mismatch", None)
    b.update(seq=b["seq"] + 1, last_digest=digest, lease_until=stamp + LEASE_SECONDS,
             page_started_at=stamp, not_before=stamp + max(2, run["options"]["delay_seconds"]))
    if done:
        r.finish(c, uid, run, "completed_with_warnings" if run["warnings"] else "completed")
        if run.get("inventory_target"):
            run["progress"] = f"已读取 {len(b['items'])} 件商品页，已更新 {run['inventory_saved']} 件库存参考"
            r.save_run(c, uid, run)
    else:
        run["progress"] = (f"库存补采 {b['item_index']}/{len(b['items'])} 件 · 已更新 {run['inventory_saved']} 件"
                           if run.get("inventory_target") else f"已同步 {b['seq']} 个页面 · {run['keyword']}")
        r.save_run(c, uid, run)
    return reply(run)


def control(c, user, payload, resume=False):
    uid, client = user["id"], client_id(payload)
    run, b = owned_active(c, uid, payload.get("run_id"), client)
    if resume:
        if b.get("paused"):
            b["deadline"] += max(0, time.time() - b.get("paused_at", time.time()))
            b["page_started_at"] = time.time()
        b.update(paused=False, not_before=0, lease_until=time.time() + LEASE_SECONDS)
        run["progress"] = "继续读取当前 Walmart 页面"
        r.save_run(c, uid, run)
        return reply(run)
    return pause_run(c, uid, run, payload.get("message") or "请在采集标签页完成验证，然后返回看板点击继续。")
