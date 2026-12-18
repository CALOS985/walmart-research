"""Personal research reports. Only verified source snapshots or saved assistant turns are archived."""
import uuid

from fastapi import HTTPException
from sqlalchemy import select, update, delete, func

from . import agent, agent_channels, auth, database as db

T = db.workspace_entries
LIMIT = 100
KINDS = ("market", "competition", "voice", "weekly", "custom")
SYSTEM = (
    "生成一份可独立阅读的中文电商调研报告。使用 Markdown 二级标题、短段落和简洁表格。"
    "先列出关键结论，再给数据与样本日期、风险及局限，最后列出按优先级排序的行动建议及验证方法。"
    "每个有数据依据的结论必须标注相应来源编号。不得编造数值、评论原文或趋势，证据不足时明确指出。"
)


def _owned(uid):
    return (T.c.owner_id == uid, T.c.section == "reports", T.c.scope == "agent")


def _key(uid, origin):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "wm-reports/" + uid + "/" + origin))


def _title(value):
    name = agent.field(value, 50, "请填写 1 到 50 个字符的报告标题。")
    if not name.isprintable():
        raise ValueError("标题不能包含换行或控制字符。")
    return name


def _row(c, uid, rid, required=True):
    key = agent.field(rid, 36, "请选择报告。")
    row = c.execute(select(T).where(*_owned(uid), T.c.id == key)).mappings().first()
    if row:
        return dict(id=key, title=row.name, updated_at=row.updated_at, **row.data)
    if required:
        raise HTTPException(404, "这份报告不存在或已删除。")


def _room(c, uid):
    if c.scalar(select(func.count()).select_from(T).where(*_owned(uid))) >= LIMIT:
        raise ValueError(f"最多保留 {LIMIT} 份报告，请先导出并删除不再需要的报告。")


def _save(c, uid, rid, title, kind, question, answer, at, model, sources):
    _room(c, uid)
    now = auth.now()
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("没有可保存的回答。")
    # The report remains readable even when its original chat or collection is removed.
    data = dict(category=kind, question=question, answer=answer, answered_at=at, model=model,
                sources=sources, source_count=len(sources), created_at=now, revision=str(uuid.uuid4()))
    c.execute(T.insert().values(owner_id=uid, section="reports", scope="agent", id=rid,
                                name=title, updated_at=now, data=data))
    return dict(id=rid, title=title, updated_at=now, **data)


def route(c, uid, mutate, p, q):
    if not mutate:
        if "id" in q:
            return _row(c, uid, q["id"])
        # Do not return private source bodies or answers when loading the index.
        t = T.c
        stmt = select(t.id, t.name.label("title"), t.updated_at,
                      t.data["category"].as_string().label("category"),
                      t.data["created_at"].as_string().label("created_at"),
                      t.data["source_count"].as_integer().label("source_count"),
                      t.data["model"].as_string().label("model")).where(*_owned(uid)).order_by(
                          t.updated_at.desc(), t.id).limit(LIMIT)
        return dict(items=[dict(r) for r in c.execute(stmt).mappings()], limit=LIMIT)
    action = p.get("action")
    if action == "archive":
        thread = agent.get(c, uid, p.get("thread_id"))
        index = p.get("turn")
        if type(index) is not int or not 0 <= index < len(thread["turns"]):
            raise ValueError("请先选择已完成的回答。")
        turn = thread["turns"][index]
        rid = _key(uid, f"chat/{thread['id']}/{index}")
        existing = _row(c, uid, rid, False)
        if existing:
            return dict(existing, existing=True)
        return _save(c, uid, rid, _title(p.get("title")), "chat", turn["question"], turn["text"],
                     turn.get("at") or thread["updated_at"], thread["model"],
                     turn.get("sources") or ([turn["source"]] if turn.get("source") else []))
    if action not in ("delete", "rename"):
        raise ValueError("请选择有效的报告操作。")
    item = _row(c, uid, p.get("id"))
    if p.get("revision") != item["revision"]:
        raise HTTPException(409, "报告已在其他窗口更新，请刷新后再试。")
    where = (*_owned(uid), T.c.id == item["id"])
    if action == "delete":
        c.execute(delete(T).where(*where))
        return {"deleted": True}
    data = {k: v for k, v in item.items() if k not in ("id", "title", "updated_at")}
    data["revision"] = str(uuid.uuid4())
    c.execute(update(T).where(*where).values(name=_title(p.get("title")), data=data, updated_at=auth.now()))
    return _row(c, uid, item["id"])


def validate(c, uid, p):
    _title(p.get("title"))
    if p.get("category") not in KINDS or p.get("thread_id") or p.get("source") is not None:
        raise ValueError("请选择报告类型并单独生成。")
    if not p.get("sources"):
        raise ValueError("请预览并引用至少一份调研数据。")
    if _row(c, uid, _key(uid, "draft/"+p["token"].strip()), False):
        raise HTTPException(409, "这份报告已生成，请刷新报告中心查看。")
    _room(c, uid)


def generate(engine, request, p):
    # Reuse the assistant's digest checks, account lock, channel revision and per-user lease.
    job = agent.prepare(engine, request, p, report=True)
    try:
        prompt = job.prompt()
        prompt[0]["content"] += "\n" + SYSTEM
        result = agent_channels.complete(job.config, prompt)
        with engine.begin() as c:
            user, _ = auth.authenticate(c, request, mutate=True)
            if user["id"] != job.uid or not agent.release(c, job.uid, job.token, job.lease):
                raise HTTPException(409, "已停止生成，本次报告未保存。")
            return _save(c, job.uid, _key(job.uid, "draft/"+job.token), _title(p["title"]),
                         p["category"], job.question, result["text"], auth.now(), job.config["model"], job.sources)
    except Exception:
        job.discard(engine)
        raise
