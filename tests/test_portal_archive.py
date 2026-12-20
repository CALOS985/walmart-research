import io
import json
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient

from service import auth, database as db, research
from service.app import create_app
from service.browser import archive, configuration


@pytest.mark.parametrize("configured,origin,pattern", [
    ("https://research.example.com", "https://research.example.com", "https://research.example.com/*"),
    ("http://127.0.0.1:4200", "http://127.0.0.1:4200", "http://127.0.0.1/*"),
    ("http://localhost:8100", "http://localhost:8100", "http://localhost/*"),
    ("https://Research.Example.com:443/", "https://research.example.com", "https://research.example.com/*"),
    ("http://LOCALHOST:80", "http://localhost", "http://localhost/*"),
    ("https://Research.Example.com:8443", "https://research.example.com:8443", "https://research.example.com/*"),
    ("https://example.com:80", "https://example.com:80", "https://example.com/*"),
    ("http://localhost:443", "http://localhost:443", "http://localhost/*"),
])
def test_helper_binds_to_own_server(configured, origin, pattern):
    with zipfile.ZipFile(io.BytesIO(archive(configured))) as z:
        def read(name):
            return z.read("walmart-server-collector/" + name).decode()
        m = json.loads(read("manifest.json"))
        assert m["externally_connectable"]["matches"] == [pattern]
        assert pattern in m["host_permissions"]
        assert "https://www.walmart.com/*" in m["host_permissions"]
        assert f'PORTAL="{origin}"' in read("background.js")
        assert "new URL(sender.url).origin!==PORTAL" in read("background.js")
        assert f'href="{origin}/"' in read("installed.html")
        assert all("wmtnb.com" not in read(f) for f in ("manifest.json", "background.js", "README.md", "installed.html"))
        config = configuration(configured)
        assert config["supported_origin"] == config["public_url"] == origin


@pytest.mark.parametrize("origin", [
    "", "https://*.example.com", "http://research.example.com", "https://test@example.org",
    'https://example.org/"', "https://example.com#foo", "https://example.com?", "https://example.com/path",
    "https://@example.com", "https://example.com:0", "https://example.com:65536", "https://example.com:",
    "https://example.com:port", "https://exam\nple.com", "https://example..com", "https://127.1",
])
def test_app_and_helper_refuse_invalid_origin(origin):
    with pytest.raises(ValueError, match="PUBLIC_URL"):
        archive(origin)
    with pytest.raises(ValueError, match="PUBLIC_URL"):
        configuration(origin)
    with pytest.raises(RuntimeError, match="PUBLIC_URL"):
        create_app("sqlite://", public_url=origin)


@pytest.mark.parametrize("port,expected", [("443", ""), ("8443", ":8443")])
def test_configured_origin_for_login_and_helper(test_database_url, monkeypatch, port, expected):
    monkeypatch.setenv("PUBLIC_URL", f"https://Research.Example.com:{port}/")
    origin = "https://research.example.com" + expected
    app = create_app(test_database_url)
    with TestClient(app, base_url=origin) as client:
        credentials = {"username": "visitor", "password": "local-helper-test-password!"}
        with app.state.engine.begin() as c:
            c.execute(db.users.insert().values(
                id=str(uuid.uuid4()), username="visitor", role="user", enabled=True,
                password_hash=auth.hash_password(credentials["password"]), created_at=auth.now(),
                settings=research.DEFAULTS))
        assert client.get("/login").status_code == 200
        login = client.post("/api/auth/login", json=credentials, headers={"Origin": origin})
        assert login.status_code == 200
        assert client.get("/api/browser/config").json()["public_url"] == origin
        other = "research.example.com" + ("" if expected else ":8443")
        assert client.get("/login", headers={"Host": other}).status_code == 400
        for headers in ({"Origin": f"https://{other}"}, {"Origin": origin, "Sec-Fetch-Site": "cross-site"}, {}):
            assert client.post("/api/auth/login", json=credentials, headers=headers).status_code == 403
