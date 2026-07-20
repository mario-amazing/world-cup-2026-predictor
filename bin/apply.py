#!/usr/bin/env python3
"""Apply EV-optimal score predictions to the live prode.

Dry-run by default. Pass --commit to actually write. Writes mirror the app:
existing row -> UPDATE by id; missing -> INSERT.

  TDWC_EMAIL=.. TDWC_PASSWORD=.. python bin/apply.py            # dry-run, live odds
  python bin/apply.py --odds-file data/odds_matches.json        # dry-run, cached odds
  python bin/apply.py --commit --only NOR-FRA,SEN-IRQ           # write a subset
  python bin/apply.py --commit --skip ALG-AUT --max-hours 48    # write all but one, near-term
"""
import argparse
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals

ODDS_KEY = os.environ.get("TDWC_ODDS_KEY", "")
ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={key}&regions=eu,uk&markets=h2h,totals&oddsFormat=decimal")


def fetch_live_odds():
    with urllib.request.urlopen(ODDS_URL.format(key=ODDS_KEY), timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="actually write (default: dry-run)")
    ap.add_argument("--odds-file", help="use cached odds json instead of the live API")
    ap.add_argument("--only", help="comma-separated match labels to include")
    ap.add_argument("--skip", help="comma-separated match labels to exclude")
    ap.add_argument("--max-hours", type=float, help="only matches kicking off within N hours")
    ap.add_argument("--include-keep", action="store_true", help="also rewrite already-optimal picks")
    args = ap.parse_args()

    sb = Supabase()
    sb.login()
    teams = sb.select("teams", "select=*")
    matches = sb.select("matches", "select=*&status=eq.SCHEDULED")
    mypreds = {p["match_id"]: p for p in sb.my("predictions")}
    odds = json.load(open(args.odds_file)) if args.odds_file else fetch_live_odds()

    proposals = compute_proposals(teams, matches, mypreds, odds)
    only = set(args.only.split(",")) if args.only else None
    skip = set(args.skip.split(",")) if args.skip else set()

    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)

    todo = []
    for p in proposals:
        if p["action"] == "keep" and not args.include_keep:
            continue
        if only and p["label"] not in only:
            continue
        if p["label"] in skip:
            continue
        if args.max_hours is not None:
            hrs = (datetime.datetime.fromisoformat(p["match_date"]) - now).total_seconds() / 3600
            if hrs > args.max_hours:
                continue
        todo.append(p)

    mode = "COMMIT" if args.commit else "DRY-RUN"
    print(f"[{mode}] {len(todo)} prediction(s) to write\n")
    gain = 0.0
    for p in todo:
        h, a = p["optimal"]
        cur = "/".join(map(str, p["current"])) if p["current"] else "NONE"
        act = p["action"].upper()
        print(f"  {act:6} {p['label']:10} {p['stage']:12} {cur:5} -> {h}-{a}  "
              f"(EV {p['cur_ev']:.2f}->{p['opt_ev']:.2f}, p5 {p['p5']*100:.0f}%)")
        gain += p["opt_ev"] - p["cur_ev"]
        if args.commit:
            if p["existing_pred_id"]:
                sb.update_prediction(p["existing_pred_id"], h, a)
            else:
                sb.insert_prediction(p["match_id"], h, a)
    print(f"\n  total EV gain: +{gain:.2f} points")
    if not args.commit:
        print("  (dry-run, nothing written. add --commit to apply)")


if __name__ == "__main__":
    main()
