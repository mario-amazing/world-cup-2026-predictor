#!/usr/bin/env python3
"""Send one sample pre-match and one sample post-match digest to Telegram (a preview)."""
import datetime
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals
from td_wc.digest import format_prematch, format_postmatch
from td_wc.notify import notify

ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={k}&regions=eu&markets=h2h,totals&oddsFormat=decimal")


def main():
    sb = Supabase()
    sb.login()
    teams = sb.select("teams", "select=id,code,name,group_name")
    matches = sb.select("matches", "select=*")
    mypreds = {p["match_id"]: p for p in sb.my("predictions")}
    code = {t["id"]: t["code"] for t in teams}
    name = {t["id"]: t["name"] for t in teams}
    now = datetime.datetime.now(datetime.timezone.utc)

    with urllib.request.urlopen(ODDS_URL.format(k=os.environ["TDWC_ODDS_KEY"]), timeout=30) as r:
        odds = json.loads(r.read().decode())
    open_m = [m for m in matches if m["status"] == "SCHEDULED"]
    props = {p["match_id"]: p for p in compute_proposals(teams, open_m, mypreds, odds)}

    upcoming = sorted(
        [m for m in open_m if m["team_home_id"] and m["team_away_id"]
         and datetime.datetime.fromisoformat(m["match_date"]) > now],
        key=lambda m: m["match_date"])
    finished = sorted(
        [m for m in matches if m["status"] == "FINISHED" and m.get("score_home") is not None
         and m["id"] in mypreds],
        key=lambda m: m["match_date"], reverse=True)

    if upcoming:
        m = upcoming[0]
        prop = props.get(m["id"])
        pick = (f"{prop['optimal'][0]}-{prop['optimal'][1]}" if prop else
                f"{mypreds[m['id']]['predicted_score_home']}-{mypreds[m['id']]['predicted_score_away']}"
                if m["id"] in mypreds else "не проставлен")
        notify("ПРИМЕР · уведомление перед матчем", format_prematch(m, code, name, pick, prop))
        print("sent pre-match sample:", code[m["team_home_id"]], "vs", code[m["team_away_id"]])
    if finished:
        m = finished[0]
        notify("ПРИМЕР · итог после матча", format_postmatch(m, code, mypreds[m["id"]]))
        print("sent post-match sample:", code[m["team_home_id"]], "vs", code[m["team_away_id"]])


if __name__ == "__main__":
    main()
