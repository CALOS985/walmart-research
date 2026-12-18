import io
import json
import zipfile

import pytest

from service.browser import archive, configuration


@pytest.mark.parametrize("origin,pattern", [
    ("https://research.example.com", "https://research.example.com/*"),
    ("http://127.0.0.1:4200", "http://127.0.0.1/*"),
    ("http://localhost:8100", "http://localhost/*"),
])
def test_helper_binds_to_own_server(origin, pattern):
    with zipfile.ZipFile(io.BytesIO(archive(origin))) as z:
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
        assert configuration(origin)["supported_origin"] == origin


@pytest.mark.parametrize("origin", ["https://*.example.com", "http://research.example.com",
                                    "https://test@example.org", 'https://example.org/"', "https://example.com#foo"])
def test_helper_refuses_invalid_origin(origin):
    with pytest.raises(ValueError):
        archive(origin)
