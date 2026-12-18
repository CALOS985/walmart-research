"""Generate a production .env; never overwrite an existing deployment secret."""
import argparse
import os
import re
import secrets
from pathlib import Path

parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group(required=True)
mode.add_argument("--domain", help="例如 research.example.com，不包含 https://")
mode.add_argument("--ensure-voc-model-secret", type=Path, metavar="ENV_FILE", help="为现有部署补充模型加密密钥")
args = parser.parse_args()
if args.ensure_voc_model_secret:
    target = args.ensure_voc_model_secret
    with target.open("r+b") as f:
        content = f.read()
        if not re.search(rb"(?m)^\s*(?:export\s+)?VOC_MODEL_SECRET\s*=", content):
            f.write(f"\nVOC_MODEL_SECRET={secrets.token_urlsafe(32)}\n".encode("ascii"))
    raise SystemExit(0)
if not re.fullmatch(r"(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[A-Za-z]{2,63}", args.domain):
    raise SystemExit("请填写有效域名，例如 research.example.com。")
target = Path(__file__).resolve().parent / ".env"
with target.open("x", encoding="utf-8") as f:
    f.write(f"DOMAIN={args.domain.lower()}\nPOSTGRES_PASSWORD={secrets.token_urlsafe(36)}\n")
    f.write(f"VOC_MODEL_SECRET={secrets.token_urlsafe(32)}\n")
if os.name != "nt":
    target.chmod(0o600)
print("已生成 .env；数据库密码为随机值。请勿公开此文件。")
