#!/usr/bin/env python3
"""Print the EV-optimal proposal table from cached data and dump proposals.json.

  TDWC_DATA=/path/to/json python bin/propose.py
Expects teams.json, matches.json, mypreds.json, odds_matches.json in TDWC_DATA.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.engine import compute_proposals

DATA = os.environ.get("TDWC_DATA", os.path.join(os.path.dirname(__file__), "..", "data"))


def load(n):
    return json.load(open(os.path.join(DATA, n)))


def main():
    teams = load("teams.json")
    matches = load("matches.json")
    mypreds = {p["match_id"]: p for p in load("mypreds.json")}
    odds = load("odds_matches.json")
    proposals = compute_proposals(teams, matches, mypreds, odds)

    print(f"{'MATCH':11} {'STAGE':12} {'mkt H/D/A':12} {'xG':9} {'OPT':4} {'EV':5} "
          f"{'p5/p3':9} {'CUR':5} {'curEV':5} ACTION")
    print("-" * 92)
    for p in proposals:
        pH, pD, pA, _ = p["market"]
        lh, la = p["lambdas"]
        cur = "/".join(map(str, p["current"])) if p["current"] else "NONE"
        o = p["optimal"]
        print(f"{p['label']:11} {p['stage']:12} {pH*100:3.0f}/{pD*100:2.0f}/{pA*100:2.0f}%    "
              f"{lh:.2f}-{la:.2f} {o[0]}-{o[1]}  {p['opt_ev']:.2f}  "
              f"{p['p5']*100:2.0f}/{p['p3']*100:2.0f}%   {cur:5} {p['cur_ev']:.2f}  {p['action']}")

    out = os.path.join(DATA, "proposals.json")
    json.dump(proposals, open(out, "w"), indent=1)
    n_change = sum(1 for p in proposals if p["action"] != "keep")
    print(f"\n{len(proposals)} matches, {n_change} change(s). Written -> {out}")


if __name__ == "__main__":
    main()
