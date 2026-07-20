#!/usr/bin/env python3
"""Standing monitor: our rank, the gap to the top 3, and the differentiation we need to overtake.

Core game-theory point: if the players ahead of us use the same site/odds and pick the same
favorites, playing identical chalk keeps the gap frozen forever -> we finish where we are now.
To climb we must DECORRELATE: pick differently from the (assumed-chalk) field on the highest-value
knockout bonus spots. The cheapest-EV, highest-overtake spots are the matches with the closest
odds (favorite nearest 50%). This report finds the editable ones and sizes the swing needed, and
warns when the good spots are already locked.
"""
import datetime
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals
from td_wc.bracket import round_locked

ODDS_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
            "?apiKey={k}&regions=eu&markets=h2h,totals&oddsFormat=decimal")
BONUS = {"ROUND_16": 8, "ROUND_OF_16": 8, "QUARTER_FINAL": 12, "SEMI_FINAL": 18,
         "THIRD_PLACE": 18, "FINAL": 25}
STAGE_RU = {"ROUND_16": "1/8", "ROUND_OF_16": "1/8", "QUARTER_FINAL": "1/4", "SEMI_FINAL": "1/2",
            "THIRD_PLACE": "за 3-е", "FINAL": "финал"}
ME = "672ba1b8-3dab-4431-bc0c-776468899c68"


def send(text):
    tok, chat = os.environ["TG_BOT_TOKEN"], os.environ["ADMIN_TG_ID"]
    body = json.dumps({"chat_id": chat, "text": text, "disable_web_page_preview": True}).encode()
    urllib.request.urlopen(urllib.request.Request(
        f"https://api.telegram.org/bot{tok}/sendMessage", data=body,
        headers={"Content-Type": "application/json"}), timeout=15)


def remaining_rounds(matches):
    """Bonus-bearing rounds not yet played (no FINISHED match), in bracket order."""
    order = [("1/8", 8, {"ROUND_16", "ROUND_OF_16"}), ("1/4", 12, {"QUARTER_FINAL"}),
             ("1/2", 18, {"SEMI_FINAL"}), ("за 3-е", 18, {"THIRD_PLACE"}), ("финал", 25, {"FINAL"})]
    finished = {m["stage"] for m in matches if m["status"] == "FINISHED"}
    return [(ru, b) for ru, b, names in order if not (names & finished)]


def overtake_hint(gap, remaining):
    """Smallest still-open round bonus that can close `gap` in one differentiated hit."""
    for ru, b in remaining:
        if b >= gap:
            return f"хватит 1 контр-пика на {ru} (+{b})"
    if remaining:
        return f"нужно 2+ контр-пика ({' + '.join(ru for ru, _ in remaining)})"
    return "раундов не осталось"


def main():
    sb = Supabase()
    sb.login()
    teams = sb.select("teams", "select=id,code,name")
    tid = {t["id"]: t for t in teams}
    lb = sorted(sb.select("leaderboard", "select=display_name,total_points,exact_scores,user_id"),
                key=lambda r: -r["total_points"])
    ri = next(i for i, r in enumerate(lb) if r["user_id"] == ME)
    me = lb[ri]
    chaser = lb[ri + 1] if len(lb) > ri + 1 else None
    now = datetime.datetime.now(datetime.timezone.utc)

    matches = sb.select("matches", "select=id,stage,match_date,team_home_id,team_away_id,status")
    remaining = remaining_rounds(matches)
    open_ko = [m for m in matches if m["stage"] in BONUS and m["status"] == "SCHEDULED"
               and m["team_home_id"] and m["team_away_id"]]
    # which of these rounds are still editable (bonus window not locked yet)
    locked_round = {}
    for stage in set(m["stage"] for m in open_ko):
        rms = [m for m in matches if m["stage"] == stage and m["team_home_id"] and m["team_away_id"]]
        locked_round[stage] = round_locked(rms, now)

    editable, locked_spots = [], []
    try:
        odds = json.loads(urllib.request.urlopen(ODDS_URL.format(k=os.environ["TDWC_ODDS_KEY"]), timeout=30).read())
        props = {p["match_id"]: p for p in compute_proposals(teams, open_ko, {}, odds)}
        for m in open_ko:
            prop = props.get(m["id"])
            if not prop:
                continue
            pH, pD, pA, nb = prop["market"]
            favp = max(pH, pA)
            dog = tid[m["team_away_id"]]["code"] if pH >= pA else tid[m["team_home_id"]]["code"]
            row = (favp, STAGE_RU.get(m["stage"], m["stage"]), BONUS[m["stage"]],
                   f"{tid[m['team_home_id']]['code']}-{tid[m['team_away_id']]['code']}", dog, round((1 - favp) * 100))
            (locked_spots if locked_round.get(m["stage"]) else editable).append(row)
    except Exception:
        pass
    editable.sort()
    locked_spots.sort()

    lines = [f"📊 Место: #{ri+1} · {me['total_points']} очк · точных {me['exact_scores']}\n",
             "🎯 Все выше нас, разрывы:"]
    for i, r in enumerate(lb[:ri + 1]):
        g = r["total_points"] - me["total_points"]
        if r["user_id"] == ME:
            lines.append(f"  {i+1}. {r['display_name'][:16]:16} {r['total_points']} (мы)")
        else:
            lines.append(f"  {i+1}. {r['display_name'][:16]:16} {r['total_points']} (+{g}) — {overtake_hint(g+1, remaining)}")
    if chaser:
        lines.append(f"  🛡 сзади {chaser['display_name'][:14]} {chaser['total_points']} "
                     f"({chaser['total_points']-me['total_points']}) — контр-пик мимо = падаем к ней")

    lines.append(f"\n⚠️ Одинаковый чалк по тем же коэффициентам = разрыв заморожен, финиш #{ri+1}.")
    lines.append("Обходим только отличаясь на дорогих ставках (контр-пик на близкой паре).")

    if editable:
        good = [s for s in editable if s[0] <= 0.60]
        if good:
            lines.append("\n🎲 Редактируемые близкие пары (бери андердога, чтобы разъехаться с полем):")
            for favp, ru, b, pair, dog, dogp in good[:3]:
                lines.append(f"  {ru} +{b}: {pair} — андердог {dog} {dogp}%")
        else:
            lines.append(f"\nРедактируемо сейчас только {editable[0][1]} ({editable[0][3]}, фаворит {round(editable[0][0]*100)}%) — плохая точка. Жди близких пар 1/4 и 1/2.")
    else:
        waitlist = " и ".join(ru for ru, _ in remaining) or "нет"
        lines.append(f"\nРедактируемых пар пока нет — ждём пары: {waitlist}.")
    if locked_spots and locked_spots[0][0] <= 0.55:
        lines.append(f"(Близкие пары {locked_spots[0][1]} уже залочены — там окно закрыто.)")

    lines.append("\nПлан: до 1/2 чалк (копим, держим место). На 1/2+финале — контр-пик на близкой паре")
    lines.append(f"если позади. Развилка честная: попал → топ-3, мимо → риск упасть к #{ri+2}. Решаем у пар.")
    send("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
