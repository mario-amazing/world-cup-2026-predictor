#!/usr/bin/env python3
"""Morning summary of today's matches (grouped by the tournament/ET game-day) -> Telegram.

Runs ~09:00 in the user's timezone (GMT+4 = 05:00 UTC). "Today" = the game-day in ET (the
tournament's schedule), not the user's calendar day. Kickoff times are shown in the user's zone.
"""
import datetime
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals
from td_wc.model import score_matrix

ET = ZoneInfo("America/New_York")
USER = datetime.timezone(datetime.timedelta(hours=4))  # GMT+4 (Batumi)
ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={k}&regions=eu&markets=h2h,totals&oddsFormat=decimal")


def goal_stats(lh, la):
    """From expected goals -> (total, P(over 2.5), P(both teams score))."""
    m = score_matrix(lh, la)
    p_over = sum(p for (i, j), p in m.items() if i + j >= 3)
    p_btts = sum(p for (i, j), p in m.items() if i >= 1 and j >= 1)
    return lh + la, p_over, p_btts
STAGE_RU = {"GROUP_STAGE": "группа", "ROUND_32": "1/16 финала", "LAST_32": "1/16 финала",
            "ROUND_OF_32": "1/16 финала", "ROUND_16": "1/8 финала", "QUARTER_FINAL": "1/4 финала",
            "SEMI_FINAL": "полуфинал", "THIRD_PLACE": "матч за 3-е место", "FINAL": "ФИНАЛ"}
STARS = {"France", "Spain", "Argentina", "England", "Brazil", "Portugal", "Netherlands", "Germany", "Italy"}


# home nations have no ISO-2 flag emoji -> use the subdivision flags
CODE_FLAG = {
    "ENG": "\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F",
    "SCO": "\U0001F3F4\U000E0067\U000E0062\U000E0073\U000E0063\U000E0074\U000E007F",
    "WAL": "\U0001F3F4\U000E0067\U000E0062\U000E0077\U000E006C\U000E0073\U000E007F",
}


def flag(team):
    if team["code"] in CODE_FLAG:
        return CODE_FLAG[team["code"]]
    try:
        iso = (team.get("flag_url") or "").rsplit("/", 1)[-1].split(".")[0]
        if len(iso) == 2 and iso.isalpha():
            return chr(0x1F1E6 + ord(iso[0].lower()) - 97) + chr(0x1F1E6 + ord(iso[1].lower()) - 97)
    except Exception:
        pass
    return "🏳️"


def verdict(favpct, hn, an, ko):
    if hn in STARS and an in STARS:
        return "топ-матч, точно смотреть 🍿"
    if favpct is None:
        return "котировок пока нет"
    if favpct <= 57:
        return "равный, интересный" + (" (на вылет)" if ko else "")
    if favpct <= 71:
        return "фаворит есть, но живой"
    return "фаворит явный, скорее формальность"


def send(text):
    tok, chat = os.environ["TG_BOT_TOKEN"], os.environ["ADMIN_TG_ID"]
    body = json.dumps({"chat_id": chat, "text": text, "disable_web_page_preview": True}).encode()
    urllib.request.urlopen(urllib.request.Request(
        f"https://api.telegram.org/bot{tok}/sendMessage", data=body,
        headers={"Content-Type": "application/json"}), timeout=15)


def main():
    sb = Supabase()
    sb.login()
    teams = sb.select("teams", "select=id,code,name,group_name,flag_url")
    tid = {t["id"]: t for t in teams}
    matches = sb.select("matches", "select=id,stage,match_date,team_home_id,team_away_id,status")
    mypreds = {p["match_id"]: p for p in sb.my("predictions")}

    now = datetime.datetime.now(datetime.timezone.utc)
    game_day = now.astimezone(ET).date()
    today = [m for m in matches
             if m["team_home_id"] and m["team_away_id"] and m["status"] == "SCHEDULED"
             and datetime.datetime.fromisoformat(m["match_date"]).astimezone(ET).date() == game_day]
    today.sort(key=lambda m: m["match_date"])

    props = {}
    try:
        odds = json.loads(urllib.request.urlopen(ODDS_URL.format(k=os.environ["TDWC_ODDS_KEY"]), timeout=30).read())
        props = {p["match_id"]: p for p in compute_proposals(teams, today, mypreds, odds)}
    except Exception:
        pass

    if not today:
        send(f"☀️ Сводка ({game_day.strftime('%d.%m')}): сегодня матчей нет.")
        return

    lines = [f"☀️ Матчи на сегодня — {game_day.strftime('%d.%m')} (игровой день) · {len(today)} шт.\n"]
    for m in today:
        h, a = tid[m["team_home_id"]], tid[m["team_away_id"]]
        loc = datetime.datetime.fromisoformat(m["match_date"]).astimezone(USER)
        ko = m["stage"] != "GROUP_STAGE"
        pr = mypreds.get(m["id"])
        pick = f"{pr['predicted_score_home']}-{pr['predicted_score_away']}" if pr else "—"
        prop = props.get(m["id"])
        mkt, goals, favpct, watch = "", "", None, "⭐"
        if prop:
            pH, pD, pA, nb = prop["market"]
            lh, la = prop["lambdas"]
            favpct = round(max(pH, pA) * 100)
            favname = h["name"] if pH >= pA else a["name"]
            mkt = f" · рынок {round(pH*100)}/{round(pD*100)}/{round(pA*100)}% (фаворит {favname})"
            tot, p_over, p_btts = goal_stats(lh, la)
            goals = (f"    ⚽ ожид. голы {lh:.1f}-{la:.1f} (тотал ~{tot:.1f}) · "
                     f"больше 2.5: {round(p_over*100)}% · обе забьют: {round(p_btts*100)}%")
            watch = "🔥" if favpct <= 57 else ("😴" if favpct >= 72 else "⭐")
        if h["name"] in STARS and a["name"] in STARS:
            watch = "🔥"
        lines.append(f"{watch} {loc.strftime('%H:%M')} · {STAGE_RU.get(m['stage'], m['stage'])}")
        lines.append(f"{flag(h)} {h['name']} ({h['code']}) — {a['name']} ({a['code']}) {flag(a)}")
        lines.append(f"    наш прогноз {pick}{mkt}")
        if goals:
            lines.append(goals)
        lines.append(f"    {verdict(favpct, h['name'], a['name'], ko)}")
        lines.append("")
    lines.append("🔥 близкий/топовый · ⭐ норм · 😴 предсказуемый  ·  время твоё (GMT+4)")
    lines.append("https://td-worldcup-2026.lovable.app/picks/matches")
    send("\n".join(lines))


if __name__ == "__main__":
    main()
