"""One canonical dashboard origin for the server and downloadable extension."""
from ipaddress import IPv4Address
import re


def normalize_public_url(value):
    """Validate the configured root URL, never an incoming request header."""
    match = re.fullmatch(r"(https?)://([a-z0-9.-]{1,253})(?::([0-9]{1,5}))?/?",
                         value, re.ASCII | re.IGNORECASE) if isinstance(value, str) else None
    if not match:
        raise ValueError("PUBLIC_URL 须为网站的完整根地址。")
    scheme, host, port = match.groups()
    scheme, host = scheme.lower(), host.lower()
    labels = host.split(".")
    if any(len(label) > 63 or not label or label.startswith("-") or label.endswith("-") for label in labels):
        raise ValueError("请检查 PUBLIC_URL 的域名。")
    # Browsers rewrite abbreviated or non-decimal IPv4 forms, breaking origin checks.
    if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", labels[-1]):
        try:
            IPv4Address(host)
        except ValueError:
            raise ValueError("PUBLIC_URL 的 IPv4 地址须使用完整的点分十进制格式。") from None
    if scheme == "http" and host not in ("127.0.0.1", "localhost", "testserver"):
        raise ValueError("公网部署必须使用 HTTPS PUBLIC_URL。")
    origin = f"{scheme}://{host}"
    if port is None:
        return origin
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError("请检查 PUBLIC_URL 的端口。")
    return origin if port == (443 if scheme == "https" else 80) else f"{origin}:{port}"
