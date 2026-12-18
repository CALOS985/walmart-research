#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
mkdir -p backups
dest="backups/research-$(date -u +%Y%m%dT%H%M%SZ).sql"
tmp="${dest}.tmp"
trap 'rm -f "$tmp"' EXIT HUP INT TERM
docker compose exec -T db pg_dump -U research -d research --no-owner --no-privileges > "$tmp"
test -s "$tmp"
mv "$tmp" "$dest"
printf 'SQL 备份已保存：%s\n' "$dest"
