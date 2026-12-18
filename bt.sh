#!/bin/sh
# Always select the Baota composition; it has no 80/443 listener.
set -eu
cd "$(dirname "$0")"
exec docker compose -f compose.baota.yaml "$@"
