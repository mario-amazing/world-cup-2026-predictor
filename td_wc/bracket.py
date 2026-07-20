"""Knockout bonus picks: set each editable slot's winner to the market favorite.

Slot N of a round = the Nth actual match of that round by kickoff date (confirmed against the
live bracket UI). Favorite = de-vigged 1X2 consensus if odds are available, else the winner of
our own score prediction (so a round is never missed just because we didn't fetch odds).

User overrides are respected: once we've set a baseline for a slot, if that pick later changes
to a different valid team (i.e. the user edited it on the site), we pin the slot and never touch
it again. Locked rounds (past their first kickoff) are skipped.
"""
import datetime

from .teams import build_lookup, resolve

STAGE_DB = {
    "R32": ["ROUND_32", "ROUND_OF_32", "LAST_32"],
    "R16": ["ROUND_16", "ROUND_OF_16", "LAST_16"],
    "QF": ["QUARTER_FINAL", "QUARTER_FINALS", "QF"],
    "SF": ["SEMI_FINAL", "SEMI_FINALS", "SF"],
    "TP": ["THIRD_PLACE", "THIRD_PLACE_PLAYOFF", "TP"],
    "FINAL": ["FINAL"],
}
ROUND_ORDER = ["R32", "R16", "QF", "SF", "TP", "FINAL"]
LOCK_LEAD = datetime.timedelta(minutes=15)


def favorites_from_odds(odds_events, teams):
    """frozenset(team_id, team_id) -> favorite team_id, from de-vigged 1X2 consensus."""
    by_name, by_code = build_lookup(teams)
    fav = {}
    for e in odds_events:
        th = resolve(e["home_team"], by_name, by_code)
        ta = resolve(e["away_team"], by_name, by_code)
        if not th or not ta:
            continue
        ph = pa = 0.0
        n = 0
        for bk in e.get("bookmakers", []):
            mk = next((x for x in bk["markets"] if x["key"] == "h2h"), None)
            if not mk:
                continue
            o = {oc["name"]: oc["price"] for oc in mk["outcomes"]}
            if e["home_team"] in o and e["away_team"] in o:
                ph += 1.0 / o[e["home_team"]]
                pa += 1.0 / o[e["away_team"]]
                n += 1
        if n:
            fav[frozenset([th["id"], ta["id"]])] = th["id"] if ph >= pa else ta["id"]
    return fav


def _pred_winner(m, mypreds):
    p = mypreds.get(m["id"])
    if not p or p["predicted_score_home"] == p["predicted_score_away"]:
        return None
    return m["team_home_id"] if p["predicted_score_home"] > p["predicted_score_away"] else m["team_away_id"]


def round_locked(round_matches, now):
    dates = [datetime.datetime.fromisoformat(m["match_date"]) for m in round_matches if m.get("match_date")]
    return bool(dates) and now >= (min(dates) - LOCK_LEAD)


def set_bonus_picks(sb, teams, all_matches, mypreds, odds_events, state, commit=False, now=None):
    """Set favorite winners for editable knockout slots. Returns list of change dicts."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    odds_fav = favorites_from_odds(odds_events, teams)
    code = {t["id"]: t["code"] for t in teams}
    latest = {}
    for r in sb.knockout_predictions():
        key = (r["stage"], r["slot"])
        if key not in latest or r["prediction_version"] > latest[key]["prediction_version"]:
            latest[key] = r
    bot_bonus = state.setdefault("bot_bonus", {})
    pins = set(state.get("bracket_pins", []))
    changes = []
    for stage in ROUND_ORDER:
        rmatches = [m for m in all_matches
                    if m["stage"] in STAGE_DB[stage] and m["team_home_id"] and m["team_away_id"]]
        rmatches.sort(key=lambda m: m["match_date"])
        if not rmatches or round_locked(rmatches, now):
            continue
        for i, m in enumerate(rmatches):
            slot = i + 1
            skey = f"{stage}_{slot}"
            cur_forced = state.get("bracket_force", {}).get(skey)
            if cur_forced:
                # hard-held pick: the site's bulk re-save can silently revert a slot to a stale row,
                # which already cost us the SF bonus. Re-assert every sweep until the round locks.
                cur_row = latest.get((stage, slot))
                if (cur_row or {}).get("predicted_winner_team_id") != cur_forced:
                    if commit:
                        sb.save_knockout_pick(stage, slot, cur_forced, cur_row)
                    changes.append({"stage": stage, "slot": slot,
                                    "old": code.get((cur_row or {}).get("predicted_winner_team_id")),
                                    "new": code.get(cur_forced), "home": code.get(m["team_home_id"]),
                                    "away": code.get(m["team_away_id"]), "new_round": False,
                                    "lock": rmatches[0]["match_date"]})
                bot_bonus[skey] = cur_forced
                continue
            if skey in pins:
                continue
            h, a = m["team_home_id"], m["team_away_id"]
            # who-advances must agree with our score prediction (respects pinned/contrarian scores);
            # fall back to the odds favorite only when we have no score yet.
            favid = _pred_winner(m, mypreds) or odds_fav.get(frozenset([h, a]))
            if not favid:
                continue
            cur = latest.get((stage, slot))
            curid = cur["predicted_winner_team_id"] if cur else None
            base = bot_bonus.get(skey)
            # user edited our baseline to another valid team -> pin and never touch again
            if base is not None and curid in (h, a) and curid != base:
                pins.add(skey)
                continue
            if curid == favid:
                bot_bonus[skey] = favid
                continue
            if commit:
                sb.save_knockout_pick(stage, slot, favid, cur)
            changes.append({"stage": stage, "slot": slot, "old": code.get(curid),
                            "new": code.get(favid), "home": code.get(h), "away": code.get(a),
                            "new_round": base is None, "lock": rmatches[0]["match_date"]})
            bot_bonus[skey] = favid
    state["bracket_pins"] = sorted(pins)
    return changes
