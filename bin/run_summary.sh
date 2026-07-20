#!/bin/bash
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1
set -a
[ -f .env ] && . ./.env
set +a
PY="${TDWC_PYTHON:-$(command -v python3 || echo /usr/bin/python3)}"
exec "$PY" bin/daily_summary.py
