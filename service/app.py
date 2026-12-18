import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import BackgroundTasks, Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from . import VERSION, auth, browser, database as db, email_auth, imports, research as r, scheduling, top100, top100_batch, voc, voc_models, voc_reports
from .voc_engine import ai as voc_ai, extract as voc_extract
from . import keyword_batch, watch, workspace

STATIC = Path(__file__).resolve().parents[1] / "static"


def create_app(database_url=None, public_url=None, registration=None):
    engine = db.make_engine(database_url or db.DATABASE_URL)
    public_url = (public_url or os.getenv("PUBLIC_URL", "http://127.0.0.1:4200")).rstrip("/")
    address = urlsplit(public_url)
    if address.scheme not in ["http", "https"] or not address.netloc or address.path or address.username:
        raise RuntimeError("PUBLIC_URL 须为网站的完整根地址。")
    if address.scheme != "https" and address.hostname not in ["127.0.0.1", "localhost", "testserver"]:
        raise RuntimeError("公网部署必须使用 HTTPS PUBLIC_URL。")
    registration = registration if registration is not None else os.getenv("REGISTRATION_ENABLED", "true").lower() == "true"
    smtp = email_auth.SMTPConfig.from_env()

    @asynccontextmanager
    async def lifespan(app):
        from . import brief_mail
        db.initialize(engine)
        stop = brief_mail.start(engine, smtp, public_url)
        try:
            yield
        finally:
            stop.set()
            engine.dispose()

    app = FastAPI(title="Walmart Research Server", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine

    @app.middleware("http")
    async def security(request, call_next):
        if request.headers.get("host", "").lower() != address.netloc.lower():
            return JSONResponse({"detail": "访问域名不匹配。"}, status_code=400)
        if request.method not in ["GET", "HEAD", "OPTIONS"]:
            if request.headers.get("origin") != public_url or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "请求来源不匹配，请从网站页面操作。"}, status_code=403)
            if "application/json" not in request.headers.get("content-type", ""):
                return JSONResponse({"detail": "请使用 JSON 提交。"}, status_code=415)
            # Bounded streaming read also covers chunked requests without Content-Length.
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 20_000_000:
                    return JSONResponse({"detail": "提交内容超过 20 MB，请分批导入。"}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        account_id = getattr(request.state, "account_id", None)
        if account_id:
            response.headers["X-Account-ID"] = account_id
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https://i5.walmartimages.com https://i5.walmart.com; "
                "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"})
        if address.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(IntegrityError)
    async def conflict(request, exc):
        return JSONResponse({"detail": "记录已存在或数据关联无效，请刷新后重试。"}, status_code=409)

    @app.get("/health")
    def health():
        with engine.connect() as c:
            c.execute(select(db.revisions.c.version)).scalar_one()
            heartbeat = c.execute(select(db.worker_state.c.heartbeat)).scalar() or 0
        return dict(ok=True, version=VERSION, worker_online=time.time()-heartbeat < 180,
                    collector_mode="browser_tab", headless_enabled=False)

    @app.get("/api/auth/config")
    def config():
        return dict(registration_enabled=registration, email_verification_enabled=smtp is not None,
                    email_domains=sorted(email_auth.DOMAINS))

    def signed_in_user(c, user):
        return dict(auth.public_user(user), email=email_auth.address_for(c, user["id"]),
                    email_verification_enabled=smtp is not None)

    @app.post("/api/auth/register/code")
    def send_registration_code(request: Request, payload: dict = Body(...)):
        if not registration:
            raise HTTPException(403, "注册已关闭，请联系管理员。")
        name = auth.new_username(payload.get("username"))
        address = email_auth.allowed_address(payload.get("email"))
        email_auth.require_smtp(smtp)
        challenge = email_auth.challenge_key("register", name, address)
        with engine.begin() as c:
            email_auth.check_available(c, address)
            if c.execute(select(db.users.c.id).where(db.users.c.username == name)).scalar():
                raise HTTPException(409, "此用户名已被使用，请更换用户名。")
            code, hashed = email_auth.issue(c, smtp, challenge, address, request.client.host)
        email_auth.deliver(engine, smtp, challenge, address, code, hashed)
        return dict(resend_after=email_auth.RESEND_SECONDS)

    @app.post("/api/auth/register")
    def register(request: Request, payload: dict = Body(...)):
        if not registration:
            raise HTTPException(403, "注册已关闭，请联系管理员。")
        name = auth.new_username(payload.get("username"))
        address = email_auth.allowed_address(payload.get("email"))
        email_auth.require_smtp(smtp)
        password = payload.get("password")
        auth.validate_password(password)
        with engine.begin() as c:
            auth.throttle(c, "register:"+auth.token_hash(request.client.host), 30, 3600)
        uid = str(uuid.uuid4())
        with engine.begin() as c:
            email_auth.check_available(c, address)
            challenge = email_auth.challenge_key("register", name, address)
            valid = email_auth.consume(c, smtp, challenge, payload.get("code"))
            if valid:
                c.execute(db.users.insert().values(id=uid, username=name, password_hash=auth.hash_password(password),
                    role="user", enabled=False, created_at=auth.now(), settings=r.DEFAULTS))
                email_auth.bind(c, uid, address)
                auth.record(c, uid, uid, "registered_pending")
        if not valid:
            raise HTTPException(400, "验证码不正确或已失效，请重新输入或获取验证码。")
        return dict(message="注册成功，请等待管理员开通后登录。")

    @app.post("/api/auth/password/reset/code")
    def request_password_reset(request: Request, background: BackgroundTasks, payload: dict = Body(...)):
        email_auth.require_smtp(smtp)
        address = email_auth.parse_address(payload.get("email"))
        with engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            email_auth.limit_send(c, address, request.client.host)
        background.add_task(email_auth.send_reset_code, engine, smtp, address)
        return dict(resend_after=email_auth.RESEND_SECONDS)

    @app.post("/api/auth/password/reset")
    def reset_password(request: Request, background: BackgroundTasks, payload: dict = Body(...)):
        email_auth.require_smtp(smtp)
        address = email_auth.parse_address(payload.get("email"))
        password = payload.get("password")
        auth.validate_password(password)
        with engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            auth.throttle(c, "password-reset-ip:" + auth.token_hash(request.client.host), 60, 3600)
            uid, challenge = email_auth.reset_target(c, address)
            valid = uid and email_auth.consume(c, smtp, challenge, payload.get("code"))
            if valid:
                c.execute(update(db.users).where(db.users.c.id == uid).values(password_hash=auth.hash_password(password)))
                c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))
                auth.record(c, uid, uid, "password_reset_email")
        # Commit failed attempts and rate limits too.
        if not valid:
            raise HTTPException(400, "验证码不正确或已失效，请重新输入或获取验证码。")
        background.add_task(email_auth.notify_password_reset, smtp, address)
        return dict(ok=True)

    @app.post("/api/auth/login")
    def login(request: Request, payload: dict = Body(...)):
        identifier = payload.get("username")
        try:
            name = auth.username(identifier)
        except ValueError:
            name = email_auth.parse_address(identifier)
        remember = payload.get("remember_device", False)
        if type(remember) is not bool:
            raise ValueError("请确认是否在此设备保持登录。")
        lifetime = auth.LOCAL_SESSION_SECONDS if remember else auth.SESSION_SECONDS
        with engine.begin() as c:
            auth.throttle(c, "login-ip:"+auth.token_hash(request.client.host), 30, 900)
        with engine.begin() as c:
            auth.throttle(c, "login-user:"+auth.token_hash(name), 12, 900)
        with engine.begin() as c:
            # Serialize password verification and session creation with password resets.
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            users, emails = db.users, db.account_emails
            lookup = select(users).outerjoin(emails).where(or_(users.c.username == name, emails.c.address == name))
            u = c.execute(lookup.order_by((users.c.username == name).desc()).with_for_update(of=users)).mappings().first()
            # Use the same expensive operation for unknown users.
            dummy = "scrypt$"+"00"*16+"$"+"00"*64
            if not auth.verify(payload.get("password"), u["password_hash"] if u else dummy) or not u:
                raise HTTPException(401, "账号或密码错误。")
            if not u["enabled"]:
                raise HTTPException(403, "账号尚未开通或已停用，请联系管理员。")
            old = request.cookies.get(auth.COOKIE)
            if old:
                c.execute(delete(db.sessions).where(db.sessions.c.token_hash == auth.token_hash(old)))
            token, csrf = auth.issue_session(c, u, seconds=lifetime)
            auth.record(c, u["id"], u["id"], "login")
            user = signed_in_user(c, u)
        response = JSONResponse(dict(user=user, csrf=csrf))
        response.set_cookie(auth.COOKIE, token, max_age=lifetime, httponly=True,
                            secure=address.scheme == "https", samesite="lax", path="/")
        return response

    @app.get("/api/auth/me")
    def me(request: Request):
        with engine.begin() as c:
            u, session = auth.authenticate(c, request)
            return dict(user=signed_in_user(c, u), csrf=session["csrf"])

    @app.post("/api/auth/email/code")
    def send_binding_code(request: Request, payload: dict = Body(...)):
        with engine.begin() as c:
            user, _ = auth.authenticate(c, request, mutate=True)
            uid = user["id"]
            address = email_auth.allowed_address(payload.get("email"))
            email_auth.require_smtp(smtp)
            if email_auth.address_for(c, uid):
                raise HTTPException(409, "此账号已绑定邮箱。")
            email_auth.check_available(c, address, uid)
            challenge = email_auth.challenge_key("bind", uid, address)
            code, hashed = email_auth.issue(c, smtp, challenge, address, request.client.host)
        email_auth.deliver(engine, smtp, challenge, address, code, hashed)
        return dict(resend_after=email_auth.RESEND_SECONDS)

    @app.post("/api/auth/email/bind")
    def bind_email(request: Request, payload: dict = Body(...)):
        with engine.begin() as c:
            user, _ = auth.authenticate(c, request, mutate=True)
            uid = user["id"]
            address = email_auth.allowed_address(payload.get("email"))
            email_auth.require_smtp(smtp)
            existing = email_auth.address_for(c, uid)
            if existing == address:
                return dict(email=address)
            if existing:
                raise HTTPException(409, "此账号已绑定邮箱。")
            email_auth.check_available(c, address, uid)
            challenge = email_auth.challenge_key("bind", uid, address)
            valid = email_auth.consume(c, smtp, challenge, payload.get("code"))
            if valid:
                email_auth.bind(c, uid, address)
                auth.record(c, uid, uid, "email_bound")
        if not valid:
            raise HTTPException(400, "验证码不正确或已失效，请重新输入或获取验证码。")
        return dict(email=address)

    @app.post("/api/auth/logout")
    def logout(request: Request, payload: dict = Body(default={})):
        with engine.begin() as c:
            _, session = auth.authenticate(c, request, mutate=True)
            c.execute(delete(db.sessions).where(db.sessions.c.token_hash == session["token_hash"]))
        response = JSONResponse(dict(ok=True))
        response.delete_cookie(auth.COOKIE, path="/")
        return response

    @app.post("/api/auth/password")
    def change_password(request: Request, payload: dict = Body(...)):
        with engine.begin() as c:
            u, _ = auth.authenticate(c, request, mutate=True)
            if not auth.verify(payload.get("old_password"), u["password_hash"]):
                raise HTTPException(400, "原密码错误。")
            encoded = auth.hash_password(payload.get("password"))
            c.execute(update(db.users).where(db.users.c.id == u["id"]).values(password_hash=encoded))
            c.execute(delete(db.sessions).where(db.sessions.c.user_id == u["id"]))
            auth.record(c, u["id"], u["id"], "password_changed")
        return dict(message="密码已更新，请重新登录。")

    @app.api_route("/api/admin/{path:path}", methods=["GET", "POST"])
    def admin_api(path: str, request: Request, payload: dict | None = Body(default=None)):
        mutate = request.method == "POST"
        with engine.begin() as c:
            u, _ = auth.authenticate(c, request, mutate=mutate, admin=True)
            if path == "users" and not mutate:
                users, emails = db.users, db.account_emails
                listing = select(users, emails.c.address.label("email")).outerjoin(emails).order_by(users.c.created_at.desc())
                rows = [dict(auth.public_user(row), email=row["email"]) for row in c.execute(listing).mappings()]
                keyword_counts = dict(c.execute(select(db.keywords.c.owner_id, func.count())
                    .where(db.keywords.c.schedule_kind != r.ARCHIVED).group_by(db.keywords.c.owner_id)).all())
                run_counts = dict(c.execute(select(db.runs.c.owner_id, func.count()).group_by(db.runs.c.owner_id)).all())
                for row in rows:
                    row["keyword_count"] = keyword_counts.get(row["id"], 0)
                    row["run_count"] = run_counts.get(row["id"], 0)
                return dict(users=rows, worker_heartbeat=c.execute(select(db.worker_state.c.heartbeat)).scalar())
            if path == "audit" and not mutate:
                names = {row["id"]: row["username"] for row in c.execute(select(db.users.c.id, db.users.c.username)).mappings()}
                return [dict(row, actor=names.get(row["actor_id"], "系统"),
                             target=names.get(row["target_id"], "已删除账号" if row["action"] == "user_deleted" else "—"))
                        for row in c.execute(select(db.audit).order_by(db.audit.c.id.desc()).limit(200)).mappings()]
            if path == "users" and mutate:
                p = payload or {}
                uid = str(uuid.uuid4())
                c.execute(db.users.insert().values(id=uid, username=auth.new_username(p.get("username")),
                    password_hash=auth.hash_password(p.get("password")), role="user", enabled=bool(p.get("enabled", True)),
                    created_at=auth.now(), settings=r.DEFAULTS))
                auth.record(c, u["id"], uid, "user_created")
                return dict(ok=True)
            if path.startswith("users/") and path.count("/") == 1 and mutate:
                uid = path.split("/")[-1]
                p = payload or {}
                user_action = p.get("action")
                destructive = user_action in ("clear_data", "delete_user")
                lookup = select(db.users).where(db.users.c.id == uid)
                if destructive:
                    lookup = lookup.where(db.users.c.role == "user")
                target = c.execute(lookup.with_for_update()).mappings().first()
                if not target:
                    raise HTTPException(404, "找不到可操作的访客账号。" if destructive else "用户不存在。")
                if destructive:
                    if p.get("confirm_username") != target["username"]:
                        raise ValueError("请输入目标用户名确认操作。")
                    db.clear_research_data(c, uid)
                    c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))
                    if user_action == "delete_user":
                        c.execute(delete(db.users).where(db.users.c.id == uid))
                        auth.record(c, u["id"], uid, "user_deleted")
                    else:
                        c.execute(update(db.users).where(db.users.c.id == uid).values(settings=r.DEFAULTS))
                        auth.record(c, u["id"], uid, "user_data_cleared")
                elif "enabled" in p:
                    if type(p["enabled"]) is not bool:
                        raise ValueError("使用权开关须为布尔值。")
                    if target["role"] == "admin":
                        raise ValueError("管理员账号不能在网页中停用；请使用服务器管理命令维护。")
                    c.execute(update(db.users).where(db.users.c.id == uid).values(enabled=p["enabled"]))
                    # A new login is required even after the account is subsequently re-enabled.
                    c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))
                    if not p["enabled"]:
                        for job in c.execute(select(db.runs).where(db.runs.c.owner_id == uid, db.runs.c.status.in_(r.ACTIVE))).mappings():
                            r.finish(c, uid, r.run_data(job), "cancelled", "管理员已停用账号，任务取消，已有数据保留。")
                    if not p["enabled"]:
                        keyword_batch.disable(c, uid)
                    if not p["enabled"] and (top_id := top100.active_id(c, uid)):
                        top100.control(c, uid, top_id, "stop")
                    if not p["enabled"] and (voc_id := voc.active_id(c, uid)):
                        voc.control(c, uid, voc_id, {"action": "stop"})
                    auth.record(c, u["id"], uid, "user_enabled" if p["enabled"] else "user_disabled")
                elif "password" in p:
                    c.execute(update(db.users).where(db.users.c.id == uid).values(password_hash=auth.hash_password(p["password"])))
                    c.execute(delete(db.sessions).where(db.sessions.c.user_id == uid))
                    auth.record(c, u["id"], uid, "password_reset")
                else:
                    raise ValueError("请选择要执行的账号管理操作。")
                return dict(ok=True)
        raise HTTPException(404, "接口不存在。")

    @app.post("/api/voc/model/test")
    def test_voc_model(request: Request, payload: dict = Body(...)):
        try:
            with engine.begin() as c:
                user, _ = auth.authenticate(c, request, mutate=True)
                uid = user["id"]
                credentials = voc_models.credentials(c, uid, payload.get("config_revision"))
                if credentials is None:
                    raise ValueError("请先保存个人模型配置。")
                auth.throttle(c, f"voc-model-test:{uid}", 5, 60)
            voc_ai.test_model(credentials)
        except (ValueError, voc_extract.SourceError) as exc:
            raise HTTPException(400, str(exc)) from None
        return {"message": "连接成功，模型已返回有效 JSON。"}

    @app.post("/api/agent/channels/test")
    @app.post("/api/agent/channels/models")
    def probe_channel(request: Request, payload: dict = Body(...)):
        from . import agent_channels
        with engine.begin() as c:
            u, _ = auth.authenticate(c, request, mutate=True)
            auth.throttle(c, "agent-test:"+u["id"], 10, 60)
            config = agent_channels.prepare(c, u["id"], payload)
        return agent_channels.models(config) if request.url.path.endswith("/models") else agent_channels.test(config)

    @app.post("/api/reports/generate")
    def generate_report(request: Request, payload: dict = Body(...)):
        from . import reports
        return reports.generate(engine, request, payload)

    @app.post("/api/agent/send")
    def agent_send(request: Request, payload: dict = Body(...)):
        from . import agent
        return agent.send(engine, request, payload)

    @app.post("/api/agent/stream")
    def agent_stream(request: Request, payload: dict = Body(...)):
        from . import agent
        return agent.stream(engine, request, payload)

    @app.api_route("/api/{path:path}", methods=["GET", "POST"])
    def api(path: str, request: Request, background: BackgroundTasks, payload: dict | None = Body(default=None)):
        mutate, p, q = request.method == "POST", payload or {}, request.query_params
        with engine.begin() as c:
            u, session = auth.authenticate(c, request, mutate=mutate)
            uid = u["id"]
            if path == "agent/channels":
                from . import agent_channels
                return agent_channels.change(c, uid, p) if mutate else agent_channels.settings(c, uid)
            if path == "agent/sources" and not mutate:
                from . import agent_context
                return agent_context.choices(c, uid, q)
            if path.startswith("agent/"):
                from . import agent
                return agent.route(c, uid, path, mutate, p, q)
            if path == "lookup":
                from . import lookup
                return lookup.route(c, uid, mutate, p, q)
            if path == "reports":
                from . import reports
                return reports.route(c, uid, mutate, p, q)
            if path == "briefing":
                from . import briefing
                return briefing.route(c, uid, mutate, p, q)
            if path == "briefing/unread" and not mutate:
                from . import briefing
                return {"unread": briefing.unread(c, uid)}
            if path == "brief-mail":
                from . import brief_mail
                return brief_mail.route(c, uid, mutate, p, smtp)
            if path == "voc-compare" and not mutate:
                from . import voc_compare
                return voc_compare.analyze(c, uid, q)
            if path == "compare":
                from . import compare
                return compare.route(c, uid, mutate, p, q)
            if path == "opportunities" and not mutate:
                from . import opportunities
                return opportunities.analyze(c, uid, q)
            if path == "workspace":
                return workspace.change(c, uid, p) if mutate else workspace.list_entries(c, uid, q)
            if path == "watch":
                return watch.mutate(c, uid, p) if mutate else watch.summary(c, uid)
            if not mutate and path == "watch/items":
                return watch.items(c, uid)
            if not mutate and path == "watch/product":
                return watch.matrix(c, uid, q)
            if not mutate and path == "watch/observation":
                o = db.observations.c
                result = c.execute(select(o.rank, o.organic_rank, o.page, o.position, o.sponsored, o.price,
                    o.snapshot_meta["name"].as_string().label("name")).where(o.owner_id == uid,
                    o.item_id == r.item_id(q.get("item_id")), o.run_id == q.get("run_id"))).mappings().first()
                if not result:
                    raise HTTPException(404, "当前账号下未找到该快照。")
                return dict(result)
            if mutate and path == "collect/batch":
                return keyword_batch.control(c, u, p)
            if path == "voc/jobs":
                if mutate:
                    return voc.public(voc.new_job(c, uid, p))
                return {"jobs": voc.recent(c, uid, q.get("item_id"), q.get("host")), "ai": voc_models.public(c, uid)}
            if path == "voc/model":
                try:
                    return voc_models.configure(c, uid, p) if mutate else voc_models.settings(c, uid)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from None
            if path == "voc/import" and mutate:
                return voc.import_files(c, uid, p)
            if path.startswith("voc/jobs/"):
                parts = path.split("/")
                rid, operation = parts[2], "/".join(parts[3:])
                if not mutate:
                    if operation == "status":
                        return voc.public(voc.get(c, uid, rid))
                    if operation == "reviews":
                        return voc.review_page(c, uid, rid, q)
                    if operation == "changes":
                        return voc.changes(c, uid, rid, q)
                    if operation == "export":
                        fmt = q.get("format", "csv")
                        data, media = voc_reports.export(c, uid, rid, fmt, q)
                        iid = voc.get(c, uid, rid)["item_id"]
                        return Response(data, media_type=media, headers={
                            "Content-Disposition": f'attachment; filename="walmart-{iid}-voc.{fmt}"'})
                    if not operation:
                        return voc.report(c, uid, rid, q)
                elif operation == "review-topic":
                    return voc.review_topic(c, uid, rid, p)
                elif operation == "ai":
                    try:
                        result, token, ids, credentials = voc_reports.queue_ai(c, uid, rid, p)
                    except ValueError as exc:
                        raise HTTPException(400, str(exc)) from None
                    background.add_task(voc_reports.run_ai, engine, uid, rid, token, ids, credentials)
                    return result
                elif operation == "ai-stop":
                    return voc_reports.stop_ai(c, uid, rid)
                elif not operation:
                    return voc.control(c, uid, rid, p)
            if not mutate:
                if path == "browser/config":
                    return dict(browser.configuration(public_url), collector_mode=r.settings(u["settings"])["collector_mode"])
                if path == "browser/release":
                    return browser.release_notice(public_url)
                if path == "browser/local-status":
                    return browser.local_status(c, uid)
                if path == "browser/download":
                    return Response(browser.archive(public_url), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="walmart-server-collector.zip"'})
                if path == "state":
                    return r.state(c, u, compact=q.get("compact", ""))
                if path == "top100/jobs":
                    return {"default_url": top100.DEFAULT_URL, "presets": top100.PRESETS,
                            "personal_presets": top100.personal_presets(c, uid), "runs": top100.recent(c, uid)}
                if path == "top100/batch":
                    return top100_batch.view(c, uid)
                if path == "top100/preview":
                    listing = top100.listing_url(q.get("url"))
                    return {"url": listing, "name": top100.preset_name(c, uid, listing)}
                if path.startswith("top100/jobs/"):
                    return top100.view(c, uid, path.rsplit("/", 1)[1], summary_only=q.get("summary") == "1")
                if path == "dashboard":
                    iid = r.item_id(q["item_id"]) if q.get("item_id") else None
                    selected = [r.item_id(i) for i in q["items"].split(",")] if q.get("items") else None
                    return r.dashboard(c, u, int(q.get("keyword_id", "0")), q.get("period", "7d"), iid, selected,
                        scope=q.get("scope", ""), snapshot=q.get("snapshot", ""), history_page=int(q.get("history_page", "1")))
                if path == "export":
                    return Response(r.export_csv(c, u, int(q.get("keyword_id", "0")), q.get("period", "7d"),
                        scope=q.get("scope", ""), snapshot=q.get("snapshot", "")),
                        media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="walmart-research.csv"'})
                if path == "backup":
                    return imports.backup(c, u)
                if path == "template":
                    return Response("\ufeffkeyword\nsofa\nsectional sofa\n", media_type="text/csv; charset=utf-8")
                if path.startswith("runs/"):
                    return r.load_run(c, uid, path.split("/")[-1])
            else:
                if path == "browser/local-session":
                    enabled = p.get("enabled")
                    if type(enabled) is not bool:
                        raise ValueError("本机定时采集开关无效。")
                    lifetime = auth.LOCAL_SESSION_SECONDS if enabled else auth.SESSION_SECONDS
                    c.execute(update(db.sessions).where(db.sessions.c.token_hash == session["token_hash"]).values(
                        expires=time.time() + lifetime))
                    response = JSONResponse({"ok": True})
                    response.set_cookie(auth.COOKIE, request.cookies[auth.COOKIE], max_age=lifetime, httponly=True,
                                        secure=address.scheme == "https", samesite="lax", path="/")
                    return response
                if path == "browser/next":
                    if p.get("scheduled_only") is True:
                        if top100.active_id(c, uid, ("running",)):
                            return {"action": "busy", "progress": "等待本账号的 TOP100 采集完成。"}
                        if voc.active_id(c, uid, ("running", "verifying")):
                            return {"action": "busy", "progress": "等待本账号的 VOC 采集完成。"}
                        r.enqueue_local_schedules(c, u)
                        return browser.next_page(c, u, p, scheduled_only=True)
                    if top100.active_id(c, uid, ("running",)):
                        if p.get("inventory") is True:
                            inventory = browser.next_page(c, u, p, inventory_only=True)
                            if inventory["action"] != "idle":
                                return inventory
                        if p.get("top100") is True:
                            return top100.next_job(c, uid, p)
                        return {"action": "busy", "progress": "TOP100 任务正在等待兼容的采集助手。"}
                    if voc.active_id(c, uid, ("running", "verifying")):
                        if p.get("voc") is True:
                            return voc.next_job(c, uid, p)
                        return {"action": "busy", "progress": "VOC 任务正在等待兼容的采集助手。"}
                    job = browser.next_page(c, u, p)
                    if job["action"] == "idle" and p.get("voc") is True and voc.active_id(c, uid):
                        return voc.next_job(c, uid, p)
                    if job["action"] == "idle" and p.get("top100") is True:
                        return top100.next_job(c, uid, p)
                    return job
                if path == "browser/top100-results":
                    return top100.submit(c, uid, p)
                if path == "browser/voc-result":
                    return voc.submit(c, uid, p)
                if path == "browser/top100-resume":
                    return top100.resume(c, uid, p)
                if path == "top100/jobs":
                    return top100.start(c, uid, p)
                if path == "top100/presets" or path.startswith("top100/presets/"):
                    preset_id = path.removeprefix("top100/presets/") if path != "top100/presets" else None
                    if preset_id is not None:
                        top100_batch.identifier(preset_id)
                    return {"personal_presets": top100.save_preset(c, uid, p, preset_id)}
                if path == "top100/batch":
                    return top100_batch.command(c, uid, p)
                if path.startswith("top100/jobs/"):
                    return top100.control(c, uid, path.rsplit("/", 1)[1], p.get("action"),
                                          scope=p.get("scope", "all"), inventory=p)
                if path == "browser/page":
                    return browser.save_page(c, u, p)
                if path in ["browser/pause", "browser/resume"]:
                    return browser.control(c, u, p, resume=path.endswith("resume"))
                if path == "dashboard/preferences":
                    return r.dashboard_preferences(c, u, p)
                if path == "inventory/refresh":
                    return browser.queue_inventory(c, u, p.get("snapshot_id"), p.get("item_ids"),
                                                   refresh_existing=p.get("refresh_existing", False))
                if path == "settings":
                    if p.get("collector_mode", "extension") != "extension":
                        raise ValueError("服务器无头采集已停用，请刷新看板并连接当前浏览器的采集助手。")
                    s = r.settings({**u["settings"], **p})
                    stored = {**s, "dashboard_preferences": u["settings"].get("dashboard_preferences", {})}
                    c.execute(update(db.users).where(db.users.c.id == uid).values(settings=stored))
                    return s
                if path == "schedule/preview":
                    _, slots = scheduling.requested_plan(p)
                    return dict(upcoming=slots)
                if path == "keywords/schedule":
                    return r.batch_schedule(c, uid, p)
                if path in ["keywords", "keywords/import"]:
                    words = p.get("words") if path.endswith("import") else p.get("keywords")
                    if isinstance(words, str):
                        words = [w for w in words.splitlines() if w.strip()]
                    if not isinstance(words, list) or not 1 <= len(words) <= 1000:
                        raise ValueError("每次可添加 1–1000 个关键词。")
                    added = sum(r.ensure_keyword(c, uid, w)[1] for w in words)
                    return dict(added=added, duplicates=len(words)-added)
                if path in ["search", "collect"]:
                    if path == "search":
                        key, _ = r.ensure_keyword(c, uid, p.get("keyword"))
                        keys = [key]
                    elif p.get("keyword_ids") is None:
                        return keyword_batch.start(c, u)
                    else:
                        ids = p["keyword_ids"]
                        if not isinstance(ids, list) or not 1 <= len(ids) <= 5:
                            raise ValueError("一次请选择 1–5 个关键词。")
                        keys = [r.monitored_keyword(c, uid, int(i)) for i in ids]
                    if not keys:
                        raise ValueError("请先添加或启用关键词。")
                    s = r.settings(u["settings"])
                    ids = r.enqueue(c, uid, keys, s)
                    result = dict(run_ids=ids, message="已加入当前浏览器标签页采集队列，请保持看板网页打开。")
                    if path == "search":
                        result["keyword"] = {k:v for k,v in keys[0].items() if k not in ["owner_id", "normalized"]}
                    return result
                if path.startswith("keywords/") and path.count("/") == 1:
                    kid = int(path.split("/")[-1])
                    if p.get("action") == "delete":
                        r.remove_keyword(c, uid, kid, created_at=p.get("created_at"))
                        return dict(ok=True)
                    k = r.monitored_keyword(c, uid, kid)
                    enabled = p.get("enabled", k["enabled"])
                    if type(enabled) is not bool:
                        raise ValueError("关键词开关无效。")
                    if any(field in p for field in ("schedule_kind", "schedule_value", "schedule_options")):
                        data, slots = scheduling.requested_plan(p, k)
                        next_at = slots[0] if slots else None
                    elif enabled and not k["enabled"]:
                        # Paused dates are skipped. Completed dates remain editable.
                        data = {}
                        next_at = r.due(k["schedule_kind"], k["schedule_value"], k["schedule_options"])
                    else:
                        data, next_at = {}, k["next_run_at"]
                    data.update(enabled=enabled, next_run_at=next_at if enabled else None)
                    c.execute(update(db.keywords).where(db.keywords.c.owner_id == uid, db.keywords.c.id == kid).values(**data))
                    return dict(ok=True, next_run_at=data["next_run_at"])
                if path.startswith("runs/"):
                    run = r.load_run(c, uid, path.split("/")[-1], for_update=True)
                    if p.get("action") == "delete_record":
                        r.delete_run_record(c, uid, run)
                        return dict(ok=True)
                    if p.get("action") != "cancel" or run["status"] not in r.ACTIVE:
                        raise ValueError("只能取消未结束的任务；重新搜索可创建新快照。")
                    r.finish(c, uid, run, "cancelled", "已取消，已有数据保留。")
                    return dict(ok=True)
                if path == "pages/import":
                    return imports.import_pages(c, u, p)
                if path == "restore":
                    return imports.restore(c, u, p)
        raise HTTPException(404, "接口不存在。")

    def login_redirect(request):
        # Called only for the registered pages below. Never forward search
        # parameters (including a caller-provided next) into the login URL.
        path = request.url.path
        query = "" if path in ("/", "/dashboard.html") else "?" + urlencode({"next": path})
        return RedirectResponse("/login" + query, status_code=303)

    @app.get("/")
    @app.get("/dashboard.html")
    @app.get("/overview")
    @app.get("/agent")
    @app.get("/product")
    @app.get("/reports")
    @app.get("/briefing")
    @app.get("/voc-compare")
    @app.get("/compare")
    @app.get("/opportunities")
    @app.get("/top100")
    @app.get("/voc")
    @app.get("/ads")
    @app.get("/wfs")
    @app.get("/keywords")
    @app.get("/jobs")
    @app.get("/settings")
    @app.get("/help")
    def dashboard_page(request: Request):
        try:
            with engine.begin() as c:
                auth.authenticate(c, request)
        except HTTPException:
            return login_redirect(request)
        return FileResponse(STATIC / "dashboard.html")

    @app.get("/product/{item_id}")
    def product_page(request: Request, item_id: str):
        try:
            r.item_id(item_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from None
        return dashboard_page(request)

    @app.get("/login")
    def login_page():
        return FileResponse(STATIC / "login.html")

    @app.get("/register/pending")
    def registration_pending_page():
        return FileResponse(STATIC / "registration-pending.html")

    @app.get("/local-collector")
    def local_collector_page(request: Request):
        try:
            with engine.begin() as c:
                auth.authenticate(c, request)
        except HTTPException:
            return RedirectResponse("/login", status_code=303)
        return FileResponse(STATIC / "local-collector.html")

    @app.get("/admin")
    @app.get("/admin/logs")
    def admin_page(request: Request):
        try:
            with engine.begin() as c:
                auth.authenticate(c, request, admin=True)
        except HTTPException as exc:
            if exc.status_code == 401:
                return login_redirect(request)
            raise
        return FileResponse(STATIC / "admin.html")

    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
    return app


app = create_app()
