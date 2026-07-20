#!/usr/bin/env python3
"""Watch the market and re-optimize open predictions when it moves.

Polls the odds API on an interval; when the EV-optimal scoreline for an open match
differs from what's currently stored (by more than --min-gain EV), it updates it
(with --commit) or just reports the drift. Realizes "correct the prediction when
the market moves".

  TDWC_EMAIL=.. TDWC_PASSWORD=.. TDWC_ODDS_KEY=.. \
    python bin/monitor.py --interval 1800 --commit --min-gain 0.10 --max-hours 12
"""
import argparse
import json
import os
import sys
import time
import datetime
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals

ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={key}&regions=eu,uk&markets=h2h,totals&oddsFormat=decimal")


def fetch_odds(key):
    with urllib.request.urlopen(ODDS_URL.format(key=key), timeout=30) as r:
        return json.loads(r.read().decode())


def sweep(sb, key, args):
    teams = sb.select("teams", "select=*")
    matches = sb.select("matches", "select=*&status=eq.SCHEDULED")
    mypreds = {p["match_id"]: p for p in sb.my("predictions")}
    odds = fetch_odds(key)
    proposals = compute_proposals(teams, matches, mypreds, odds)
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M")
    moved = 0
    for p in proposals:
        if args.max_hours is not None:
            hrs = (datetime.datetime.fromisoformat(p["match_date"]) - now).total_seconds() / 3600
            if hrs < 0.25 or hrs > args.max_hours:  # already locked or too far out
                continue
        gain = p["opt_ev"] - p["cur_ev"]
        if p["action"] == "keep" or gain < args.min_gain:
            continue
        moved += 1
        cur = "/".join(map(str, p["current"])) if p["current"] else "NONE"
        print(f"[{stamp}] {p['label']:10} {cur} -> {p['optimal'][0]}-{p['optimal'][1]} "
              f"(+{gain:.2f} EV) {p['action']}")
        if args.commit:
            if p["existing_pred_id"]:
                sb.update_prediction(p["existing_pred_id"], *p["optimal"])
            else:
                sb.insert_prediction(p["match_id"], *p["optimal"])
    if not moved:
        print(f"[{stamp}] no market moves past threshold")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=0, help="seconds between sweeps (0 = once)")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--min-gain", type=float, default=0.08, help="min EV gain to act on")
    ap.add_argument("--max-hours", type=float, default=24.0)
    args = ap.parse_args()
    key = os.environ["TDWC_ODDS_KEY"]
    sb = Supabase()
    sb.login()
    while True:
        try:
            sweep(sb, key, args)
        except Exception as exc:
            print("sweep error:", exc)
        if args.interval <= 0:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
