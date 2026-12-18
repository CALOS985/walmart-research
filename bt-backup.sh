#!/bin/sh
set -eu
cd "$(dirname "$0")"
export COMPOSE_FILE=compose.baota.yaml
exec sh backup.sh
