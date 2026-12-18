"""Direct entry, login return paths and access control for dashboard pages."""
from urllib.parse import parse_qs, urlsplit

from test_server import create_user, env, login


MODULES = ("/overview", "/product", "/product/0", "/product/00123456789012345678",
           "/top100", "/voc", "/ads", "/wfs", "/keywords", "/jobs", "/settings", "/help")
LEGACY = ("/", "/dashboard.html")
ADMIN = ("/admin", "/admin/logs")


def test_signed_out_links_keep_only_the_module_path(env):
    client, _ = env
    for path in (*MODULES, *ADMIN, *LEGACY):
        reply = client.get(path, params={"next": "/jobs", "q": "unrelated"}, follow_redirects=False)
        assert reply.status_code == 303, path
        login_url = urlsplit(reply.headers["location"])
        assert not login_url.scheme and not login_url.netloc
        assert login_url.path == "/login"
        assert parse_qs(login_url.query) == ({} if path in LEGACY else {"next": [path]})
        assert reply.headers["referrer-policy"] == "same-origin"
        assert reply.headers["cache-control"] == "no-store"


def test_module_pages_serve_same_shell_and_admin_stays_restricted(env):
    client, _ = env
    csrf = login(client)
    create_user(client, csrf, "visitor")
    admin = client.get("/admin")
    assert admin.status_code == 200
    logs = client.get("/admin/logs")
    assert logs.status_code == 200 and logs.content == admin.content
    login(client, "visitor")
    shell = client.get("/")
    assert shell.status_code == 200 and shell.content != admin.content
    for path in (*MODULES, *LEGACY):
        reply = client.get(path, follow_redirects=False)
        assert reply.status_code == 200 and reply.content == shell.content, path
        assert reply.headers["referrer-policy"] == "same-origin"
        assert reply.headers["cache-control"] == "no-store"
        assert reply.headers["x-account-id"] == shell.headers["x-account-id"]
    for path in ADMIN:
        assert client.get(path, follow_redirects=False).status_code == 403


def test_unknown_paths_and_invalid_products_do_not_mount_the_dashboard(env):
    client, _ = env
    for anonymous in (True, False):
        if not anonymous:
            login(client)
        for path in ("/missing", "/sorftime/", "/overview/missing", "/admin/missing",
                     "/product/123/456", "/product/12ab", "/product/１２３",
                     "/product/123456789012345678901", "/product/-1"):
            reply = client.get(path, follow_redirects=False)
            assert reply.status_code == 404, path
