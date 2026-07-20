"""Telegram match digests: ~1h before kickoff, and a short recap after the match."""
import datetime

from .scoring import match_points
from .model import score_matrix

STAGE_RU = {
    "GROUP_STAGE": "группа", "ROUND_32": "1/16", "LAST_32": "1/16", "ROUND_OF_32": "1/16",
    "ROUND_16": "1/8", "ROUND_OF_16": "1/8", "QUARTER_FINAL": "1/4", "SEMI_FINAL": "1/2",
    "THIRD_PLACE": "матч за 3-е место", "FINAL": "ФИНАЛ",
}
POINTS_RU = {5: "точный счёт 🎯", 3: "победитель + счёт одной команды ✅",
             2: "угадан исход ✅", 0: "мимо ❌"}


def _hours_to(match_date, now):
    return (datetime.datetime.fromisoformat(match_date) - now).total_seconds() / 3600


def _stage(m):
    return STAGE_RU.get(m["stage"], m["stage"])


def format_postmatch(m, code, pred):
    ah, aa = m["score_home"], m["score_away"]
    ph, pa = pred["predicted_score_home"], pred["predicted_score_away"]
    pts = match_points((ph, pa), (ah, aa))
    return (f"🏁 {code[m['team_home_id']]} {ah}-{aa} {code[m['team_away_id']]} ({_stage(m)})\n"
            f"наш прогноз {ph}-{pa} → {pts} очк. ({POINTS_RU[pts]})")


def format_prematch(m, code, name, pick, prop, p_exact=None):
    h, a = m["team_home_id"], m["team_away_id"]
    lines = [
        f"⏰ Через ~1ч: {code[h]} ({name[h]}) vs {code[a]} ({name[a]})",
        f"{_stage(m)} · {m['match_date'][:16].replace('T', ' ')} UTC",
    ]
    if prop:
        pH, pD, pA, nb = prop["market"]
        lh, la = prop["lambdas"]
        lines.append(f"📊 {code[h]} {pH*100:.0f}% / ничья {pD*100:.0f}% / {code[a]} {pA*100:.0f}% "
                     f"· ожид. голы {lh:.1f}-{la:.1f} · {nb} букмекеров")
        chance = f" (шанс точного {p_exact*100:.0f}%)" if p_exact is not None else ""
        lines.append(f"🎯 наш прогноз: {pick}{chance}")
    else:
        lines.append(f"🎯 наш прогноз: {pick}")
    return "\n".join(lines)


def run_digests(teams, matches, mypreds, proposals_by_mid, state, notify, send=True, now=None,
                prematch_hours=1.25):
    """Send pre-match and post-match Telegram digests. Returns list of (kind, match_id, text)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    code = {t["id"]: t["code"] for t in teams}
    name = {t["id"]: t["name"] for t in teams}
    pre_sent = set(state.get("prematch_sent", []))
    post_sent = set(state.get("postmatch_sent", []))
    out = []

    # first run: mark all history as already-handled so we don't blast retroactive digests
    if not state.get("digests_initialized"):
        for m in matches:
            if m["status"] == "FINISHED":
                post_sent.add(m["id"])
            elif m["team_home_id"] and m["team_away_id"] and _hours_to(m["match_date"], now) <= prematch_hours:
                pre_sent.add(m["id"])
        state["digests_initialized"] = True
        state["prematch_sent"] = sorted(pre_sent)
        state["postmatch_sent"] = sorted(post_sent)
        return out

    for m in matches:
        if m["status"] == "FINISHED" and m.get("score_home") is not None:
            p = mypreds.get(m["id"])
            if p and m["id"] not in post_sent:
                text = format_postmatch(m, code, p)
                if send:
                    notify("Матч сыгран", text)
                    post_sent.add(m["id"])
                out.append(("post", m["id"], text))
        elif m["status"] == "SCHEDULED" and m["team_home_id"] and m["team_away_id"]:
            if m["id"] in pre_sent or not (0 < _hours_to(m["match_date"], now) <= prematch_hours):
                continue
            prop = proposals_by_mid.get(m["id"])
            pp = mypreds.get(m["id"])  # our ACTUAL stored prediction (respects manual pins), not the optimal
            pick = f"{pp['predicted_score_home']}-{pp['predicted_score_away']}" if pp else "не проставлен"
            p_exact = None
            if prop and pp:
                p_exact = score_matrix(*prop["lambdas"]).get(
                    (pp["predicted_score_home"], pp["predicted_score_away"]), 0.0)
            text = format_prematch(m, code, name, pick, prop, p_exact)
            if send:
                notify("Скоро матч", text)
                pre_sent.add(m["id"])
            out.append(("pre", m["id"], text))

    state["prematch_sent"] = sorted(pre_sent)
    state["postmatch_sent"] = sorted(post_sent)
    return out
