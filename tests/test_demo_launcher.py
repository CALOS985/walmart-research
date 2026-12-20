"""Exercise the source and packaged launch paths without opening a desktop browser."""
import asyncio
from io import StringIO
import os
import re
import sys
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest
import uvicorn

import demo
from service import auth, top100
from service.voc_engine import ai


@pytest.mark.parametrize("packaged,no_browser,ready", [
    (False, False, True), (True, True, True), (True, False, False), (True, False, True)
])
def test_demo_opens_only_after_packaged_startup(monkeypatch, packaged, no_browser, ready):
    url = "http://127.0.0.1:4210/demo/open/example"
    server = demo.DemoServer(uvicorn.Config("unused"), url, packaged, no_browser)
    launched = []

    async def start(self, sockets=None):
        self.started = ready

    def open_url(target):
        assert server.started
        launched.append(target)

    monkeypatch.setattr(uvicorn.Server, "startup", start)
    monkeypatch.setattr(os, "startfile", open_url, raising=False)
    monkeypatch.setattr(demo, "Thread", Mock())
    asyncio.run(server.startup())
    assert launched == ([url] if packaged and not no_browser and ready else [])
    if ready and packaged:
        monkeypatch.setattr(sys, "stdin", StringIO("\n"))
        server.wait_for_enter()
        assert server.should_exit


def test_demo_ticket_assets_and_offline_controls(tmp_path, monkeypatch):
    # prepare() normally owns a dedicated interpreter. Restore all process-wide overrides.
    monkeypatch.setattr(os, "environ", dict(os.environ))
    for module, name in ((auth, "COOKIE"), (ai, "CONFIG_FILE"), (top100, "image_url")):
        monkeypatch.setattr(module, name, getattr(module, name))
    origin = "http://127.0.0.1:4210"
    app, url = demo.prepare(tmp_path, origin, 4210)
    with TestClient(app, base_url=origin) as client:
        page = client.get(url)
        assert page.status_code == 200 and page.url.path == "/overview"
        assert client.get(url).status_code == 410
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text)
        assert assets
        for asset in assets:
            assert client.get(asset).status_code == 200, asset
        assert client.get("/api/browser/download").status_code == 403
        for path in ("agent/send", "agent/stream", "auth/email/code", "reports/generate", "brief-mail"):
            response = client.post(f"/api/{path}", headers={"Origin": origin}, json={})
            assert response.status_code == 403 and "本地演示" in response.json()["detail"]
