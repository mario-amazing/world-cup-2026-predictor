"""Notifications via Telegram (TG_BOT_TOKEN + ADMIN_TG_ID). Logs to stderr if unsent."""
import json
import os
import sys
import urllib.request


def notify(title, message):
    if _telegram(title, message):
        return
    print(f"[notify] {title}: {message}", file=sys.stderr, flush=True)


def _telegram(title, message):
    token = os.environ.get("TG_BOT_TOKEN")
    chat = os.environ.get("ADMIN_TG_ID")
    if not token or not chat:
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        body = json.dumps({"chat_id": chat, "text": f"⚽ {title}\n{message}"}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False
