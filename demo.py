"""Run a local, disposable dashboard with synthetic listings. Start with python demo.py."""
import argparse
import os
from pathlib import Path
import secrets
import socket
from tempfile import TemporaryDirectory
import uuid

import uvicorn
from fastapi import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import select


# The demo never loads the extension bridge or prompts users to install it.
OFFLINE_COLLECTOR = """
(() => {
  const notice = document.createElement("p");
  notice.className = "notice";
  notice.textContent = "本地演示 · 14 天沙发行情与 432 条评论均为虚构数据。采集、发信和在线 AI 已关闭，退出程序后数据清除。";
  document.querySelector(".page-heading").after(notice);
  const offline = async () => { throw Error("演示模式已关闭在线采集，请浏览现有样本。"); };
  globalThis.browserCollector = {
    requireForQuery: offline, top100Image: offline, wake() {}, scheduleChanged() {},
    supportsInventory: () => false, assistantStatus: () => ({current: false}),
    mountSchedule(panel) { panel.textContent = "本地演示不运行采集计划。"; }
  };
})();
"""


def prepare(directory, origin, port):
    # Configure this process before importing the server, which creates its app on import.
    for key in list(os.environ):
        if key.startswith(("AUTH_SMTP_", "VOC_")):
            del os.environ[key]
    database_url = "sqlite:///" + (directory / "demo.sqlite3").as_posix()
    os.environ.update(DATABASE_URL=database_url, PUBLIC_URL=origin, REGISTRATION_ENABLED="false")
    from service import auth, database as db, research, top100
    from service.app import create_app, voc_ai
    from examples.demo_seed import seed, thumbnail

    # Never read a private model config or replace a real local installation's login cookie.
    app = create_app(database_url=database_url, public_url=origin, registration=False)
    voc_ai.CONFIG_FILE = directory / ".voc.env"
    auth.COOKIE = f"research_demo_{port}"
    # The comparison and opportunities APIs normally restrict images to Walmart's CDN.
    images = {f"/demo-assets/{i}.svg": i for i in range(39)}
    top100.image_url = lambda value: value if isinstance(value, str) and value in images else ""
    engine = app.state.engine
    db.initialize(engine)
    user = dict(id=str(uuid.uuid4()), username="demo", role="user", enabled=True,
                created_at=auth.now(), password_hash=auth.hash_password(secrets.token_urlsafe(32)),
                settings={**research.DEFAULTS, "zip_code": "10001", "fetch_inventory": True})
    with engine.begin() as c:
        c.execute(db.users.insert().values(**user))
        seed(c, user)
        kid = c.scalar(select(db.keywords.c.id).where(db.keywords.c.owner_id == user["id"]))
        research.dashboard_preferences(c, user, {"keyword_id": kid, "period": "15d"})

    ticket = secrets.token_urlsafe(24)

    @app.get("/demo/open/{code}")
    async def open_demo(code: str):
        nonlocal ticket
        # No await between checking and consuming this single-use ticket.
        if not ticket or not secrets.compare_digest(code.encode(), ticket.encode()):
            raise HTTPException(410, "演示链接已使用或失效。请重新启动 demo.py 获取新链接。")
        ticket = None
        with engine.begin() as c:
            token, _ = auth.issue_session(c, user)
        response = RedirectResponse("/overview", status_code=303)
        response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax")
        return response

    @app.get("/demo-assets/{i}.svg")
    def demo_asset(i: int):
        if f"/demo-assets/{i}.svg" not in images:
            raise HTTPException(404)
        return Response(thumbnail(i), media_type="image/svg+xml")

    @app.middleware("http")
    async def offline(request, call_next):
        path = request.url.path.rstrip("/")
        if path in ("/assets/browser-collector.js", "/assets/release-notice.js"):
            script = OFFLINE_COLLECTOR if path.endswith("browser-collector.js") else ""
            return Response(script, media_type="application/javascript", headers={"Cache-Control": "no-store"})
        if (path.startswith("/api/browser/") or request.method == "POST" and (
                path.startswith(("/api/agent/channels", "/api/voc/model", "/api/auth/email/"))
                or path in ("/api/agent/send", "/api/agent/stream", "/api/reports/generate", "/api/brief-mail")
                or path.endswith("/ai"))):
            return JSONResponse({"detail": "本地演示已关闭采集、发信和在线 AI。"}, status_code=403)
        response = await call_next(request)
        # Keep the app's regular policy and restrict the demo's images to local data.
        response.headers.append("Content-Security-Policy", "img-src 'self' data:")
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return app, f"{origin}/demo/open/{ticket}"


def main():
    parser = argparse.ArgumentParser(description="临时沙发调研演示，仅在本机运行。")
    parser.add_argument("--port", type=int, default=4210, help="默认 4210，传 0 自动分配空闲端口")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("端口应在 0 到 65535 之间。")
    with socket.socket() as sock, TemporaryDirectory(prefix="walmart-demo-") as work:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            parser.error("无法绑定当前端口，请使用 python demo.py --port 0 自动选择空闲端口。")
        host, port = sock.getsockname()
        origin = f"http://{host}" if port == 80 else f"http://{host}:{port}"
        app, url = prepare(Path(work), origin, port)
        config = uvicorn.Config(app, host=host, port=port, proxy_headers=False, access_log=False)
        print("\n打开以下一次性链接进入沙发调研演示，无需注册或输入密码。")
        print(url, flush=True)
        print("请勿分享此链接。按 Ctrl+C 停止演示并清除临时数据。\n", flush=True)
        try:
            uvicorn.Server(config).run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            app.state.engine.dispose()


if __name__ == "__main__":
    main()
