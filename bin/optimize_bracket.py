#!/usr/bin/env python3
"""Set knockout-bracket advancer picks to market favorites for every known, unlocked slot.

R32 maps via the seeding template; later rounds map as each feeder round finishes. Only
acts on matchups that are actually known and not yet locked, so it's safe to run any time.
Dry-run by default; --commit to write.

  TDWC_EMAIL=.. TDWC_PASSWORD=.. TDWC_ODDS_KEY=.. python bin/optimize_bracket.py --commit
"""
import argparse
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.bracket import optimize_bracket

ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={k}&regions=eu&markets=h2h&oddsFormat=decimal")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()
    sb = Supabase()
    sb.login()
    teams = sb.select("teams", "select=id,code,name,group_name")
    matches = sb.select("matches", "select=*")
    with urllib.request.urlopen(ODDS_URL.format(k=os.environ["TDWC_ODDS_KEY"]), timeout=30) as r:
        odds = json.loads(r.read().decode())
    changes = optimize_bracket(sb, teams, matches, odds, commit=args.commit)
    if changes:
        for c in changes:
            print(" ", c)
    else:
        print("  no bracket changes (all known slots already on the favorite)")
    print(f"\n{len(changes)} change(s){' written' if args.commit else ' (dry-run)'}")


if __name__ == "__main__":
    main()
