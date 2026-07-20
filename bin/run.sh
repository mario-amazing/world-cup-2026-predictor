#!/bin/bash
# scheduler wrapper: load secrets from .env and run one autonomous sweep.
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1
set -a
[ -f .env ] && . ./.env
set +a
PY="${TDWC_PYTHON:-$(command -v python3 || echo /usr/bin/python3)}"
"$PY" bin/auto.py --once --commit --daily-fetch-cap 10
code=$?
if [ "$code" -ne 0 ]; then
  msg="auto.py exited with code $code (see data/auto.log)"
  if [ -n "$TG_BOT_TOKEN" ] && [ -n "$ADMIN_TG_ID" ]; then
    curl -s --max-time 10 "https://api.telegram.org/bot$TG_BOT_TOKEN/sendMessage" \
      --data-urlencode "chat_id=$ADMIN_TG_ID" \
      --data-urlencode "text=⚽ TaxDome FC '26 ERROR: $msg" >/dev/null 2>&1
  else
    echo "ERROR: $msg" >&2
  fi
fi
exit $code
