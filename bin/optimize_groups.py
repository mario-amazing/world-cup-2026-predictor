#!/usr/bin/env python3
"""Re-optimize group-advancer picks to predicted FINAL standings (unlocked groups only).

Uses finished results + my committed score predictions to project each group's final
top-2, then PATCHes any unlocked (points_earned == 0) advancer rows that disagree.
Dry-run by default; --commit to write.

  TDWC_EMAIL=.. TDWC_PASSWORD=.. python bin/optimize_groups.py --commit
"""
import argparse
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase


def projected_standings(group, matches, preds):
    tbl = defaultdict(lambda: [0, 0, 0])  # team -> [pts, gd, gf]
    for m in matches:
        if m["group_name"] != group:
            continue
        h, a = m["team_home_id"], m["team_away_id"]
        if m["status"] == "FINISHED" and m["score_home"] is not None:
            sh, sa = m["score_home"], m["score_away"]
        elif m["id"] in preds:
            p = preds[m["id"]]
            sh, sa = p["predicted_score_home"], p["predicted_score_away"]
        else:
            continue
        tbl[h][1] += sh - sa; tbl[a][1] += sa - sh; tbl[h][2] += sh; tbl[a][2] += sa
        if sh > sa:
            tbl[h][0] += 3
        elif sh < sa:
            tbl[a][0] += 3
        else:
            tbl[h][0] += 1; tbl[a][0] += 1
    return [t for t, _ in sorted(tbl.items(), key=lambda kv: (-kv[1][0], -kv[1][1], -kv[1][2]))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--include-decided", action="store_true",
                    help="also edit groups with no matches left (a finished-group is a known "
                         "result, not a prediction -- off by default on fairness grounds)")
    args = ap.parse_args()
    sb = Supabase()
    sb.login()
    teams = {t["id"]: t for t in sb.select("teams", "select=id,code")}
    code = lambda i: teams.get(i, {}).get("code", "?") if i else "?"
    matches = sb.select("matches", "select=id,group_name,team_home_id,team_away_id,score_home,score_away,status&stage=eq.GROUP_STAGE")
    preds = {p["match_id"]: p for p in sb.my("predictions")}
    bgp = sb.my("bracket_group_predictions")

    rows = defaultdict(dict)
    for b in bgp:
        rows[b["group_name"]][b["predicted_position"]] = b

    n = 0
    for group in sorted(rows):
        remaining = sum(1 for m in matches if m["group_name"] == group and m["status"] != "FINISHED")
        if remaining == 0 and not args.include_decided:
            continue  # finished group: editing to the known result would be exploitation
        top = projected_standings(group, matches, preds)
        if len(top) < 2:
            continue
        want = {1: top[0], 2: top[1]}
        for pos in (1, 2):
            row = rows[group].get(pos)
            if not row or row["team_id"] == want[pos]:
                continue
            if row.get("points_earned"):  # locked
                print(f"  {group} pos{pos}: LOCKED, skip ({code(row['team_id'])})")
                continue
            print(f"  {group} pos{pos}: {code(row['team_id'])} -> {code(want[pos])}")
            n += 1
            if args.commit:
                sb.update_group_pick(row["id"], want[pos])
    print(f"\n{n} change(s){' written' if args.commit else ' (dry-run)'}")


if __name__ == "__main__":
    main()
