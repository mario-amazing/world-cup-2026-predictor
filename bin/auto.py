#!/usr/bin/env python3
"""Autonomous runner: monitor the market, auto-commit EV-optimal scores, self-detect phases.

Budget-smart: skips the odds API entirely when no resolved match is within the horizon,
so it can be scheduled frequently (launchd) without burning the 500/mo cap. Fires a native
macOS notification on every change. Self-detects group-stage completion -> phase 2.

  # single sweep (for launchd):
  python bin/auto.py --once --commit --horizon-hours 8
  # standing loop:
  python bin/auto.py --interval 1800 --max-runtime-min 120 --commit
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from td_wc.supabase_client import Supabase
from td_wc.engine import compute_proposals
from td_wc.odds import consensus_outrights
from td_wc.teams import build_lookup, resolve
from td_wc.bracket import set_bonus_picks
from td_wc.digest import run_digests
from td_wc.notify import notify

KEY = os.environ.get("TDWC_ODDS_KEY", "")
H2H_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
           "?apiKey={k}&regions=eu&markets=h2h,totals&oddsFormat=decimal")
OUT_URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup_winner/odds/"
           "?apiKey={k}&regions=eu&markets=outrights&oddsFormat=decimal")
HERE = os.path.dirname(__file__)
LOG = os.path.join(HERE, "..", "data", "auto.log")
STATE = os.path.join(HERE, "..", "data", "auto_state.json")


def log(msg):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        rem = r.headers.get("x-requests-remaining")
        return json.loads(r.read().decode()), (int(rem) if rem else None)


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"group_done": False}


def save_state(s):
    try:
        json.dump(s, open(STATE, "w"), indent=1)
    except Exception:
        pass


def hours_to(match_date):
    now = datetime.datetime.now(datetime.timezone.utc)
    return (datetime.datetime.fromisoformat(match_date) - now).total_seconds() / 3600


def phase2_champion(sb, teams, min_edge):
    out, rem = fetch(OUT_URL.format(k=KEY))
    if not out:
        return None
    probs = consensus_outrights(out[0])
    if not probs:
        return None
    by_name, by_code = build_lookup(teams)
    tid = {t["id"]: t for t in teams}
    fav_name, fav_p = max(probs.items(), key=lambda x: x[1])
    fav = resolve(fav_name, by_name, by_code)
    cur = sb.select("bracket_predictions", f"user_id=eq.{sb.user_id}&select=champion_team_id")
    cur_id = cur[0]["champion_team_id"] if cur else None
    cur_name = tid.get(cur_id, {}).get("name") if cur_id else None
    cur_p = probs.get(cur_name, 0.0) if cur_name else 0.0
    log(f"champion: market fav {fav_name} {fav_p:.1%} | current {cur_name} {cur_p:.1%} (quota {rem})")
    if fav and fav["id"] != cur_id and (fav_p - cur_p) > min_edge:
        sb.set_champion(fav["id"])
        log(f"CHAMPION -> {fav['name']} ({fav_p:.1%})")
        return f"Champion -> {fav['name']}"
    return None


def sweep(args, state):
    """One pass. Returns (list of change strings, notes)."""
    sb = Supabase()
    sb.login()
    matches_all = sb.select("matches", "select=*")
    matches_open = [m for m in matches_all if m["status"] == "SCHEDULED"]
    teams = sb.select("teams", "select=*")
    changes, notes = [], []

    # free DB read: group-stage completion
    gs = [m for m in matches_all if m["stage"] == "GROUP_STAGE"]
    group_done = bool(gs) and all(m["status"] == "FINISHED" for m in gs)
    just_completed = group_done and not state.get("group_done")

    # what needs doing (free DB reads)
    mypreds = {p["match_id"]: p for p in sb.my("predictions")}
    open_resolved = [m for m in matches_open if m["team_home_id"] and m["team_away_id"]]
    in_horizon = [m for m in open_resolved if 0.30 < hours_to(m["match_date"]) <= args.horizon_hours]
    unpredicted = [m for m in in_horizon if m["id"] not in mypreds]
    refresh_soon = any(0.30 < hours_to(m["match_date"]) <= args.refine_window_hours for m in open_resolved)
    imminent = any(0 < hours_to(m["match_date"]) <= args.prematch_hours for m in open_resolved)
    last_iso = state.get("last_fetch_iso")
    gap_min = ((datetime.datetime.now(datetime.timezone.utc)
                - datetime.datetime.fromisoformat(last_iso)).total_seconds() / 60) if last_iso else 1e9
    due = gap_min >= args.refine_gap_min

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if state.get("fetch_day") != today:
        state["fetch_day"], state["fetch_count"] = today, 0
    capped = state.get("fetch_count", 0) >= args.daily_fetch_cap
    want_fetch = unpredicted or just_completed or imminent or (refresh_soon and due)

    proposals_by_mid = {}
    odds_events = []
    if want_fetch and not capped:
        odds, rem = fetch(H2H_URL.format(k=KEY))
        odds_events = odds
        state["fetch_count"] = state.get("fetch_count", 0) + 1
        state["last_fetch_iso"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if rem is not None and rem < args.min_quota:
            log(f"quota low ({rem} < {args.min_quota}), skipping writes")
        else:
            if unpredicted:
                log(f"{len(unpredicted)} unpredicted resolved match(es) to fill")
            proposals = compute_proposals(teams, matches_open, mypreds, odds)
            proposals_by_mid = {p["match_id"]: p for p in proposals}
            bot_scores = state.setdefault("bot_scores", {})
            score_pins = set(state.get("score_pins", []))
            newly_pinned = []
            for p in proposals:
                mid = p["match_id"]
                cur = "-".join(map(str, p["current"])) if p["current"] else None
                base = bot_scores.get(mid)
                if mid in score_pins:
                    continue
                # a score moved away from the baseline we wrote -> a manual edit; pin and flag it
                if base is not None and cur is not None and cur != base:
                    score_pins.add(mid)
                    bot_scores[mid] = cur
                    newly_pinned.append((p["label"], cur))
                    continue
                if p["action"] == "keep":
                    if p["current"]:
                        bot_scores[mid] = cur
                    continue
                hrs = hours_to(p["match_date"])
                if hrs < 0.30 or hrs > args.max_hours:
                    continue
                if (p["opt_ev"] - p["cur_ev"]) < args.min_gain:
                    continue
                curs = cur or "NONE"
                desc = f"{p['label']} {curs}->{p['optimal'][0]}-{p['optimal'][1]}"
                log(f"  {p['action'].upper()} {desc} (+{p['opt_ev']-p['cur_ev']:.2f} EV, {hrs:.1f}h)")
                if args.commit:
                    if p["existing_pred_id"]:
                        sb.update_prediction(p["existing_pred_id"], *p["optimal"])
                    else:
                        sb.insert_prediction(p["match_id"], *p["optimal"])
                bot_scores[mid] = f"{p['optimal'][0]}-{p['optimal'][1]}"
                changes.append(desc)
            state["score_pins"] = sorted(score_pins)
            if newly_pinned:
                msg = ["📌 Зафиксировал твои правки счёта (бот их не тронет):"]
                msg += [f"  {lbl} → {sc}" for lbl, sc in newly_pinned]
                msg.append("Если какой-то НЕ твой — скажи, верну EV-оптимум.")
                notify("Счёт: зафиксировал правки", "\n".join(msg))
            log(f"sweep done: {len(changes)} update(s), {len(matches_open)} open, quota {rem}")
            if just_completed:
                log("=== GROUP STAGE COMPLETE -> phase 2 ===")
                notes.append("Group stage complete")
                state["group_done"] = True
            if group_done and state.get("champion_day") != today and not state.get("champion_pin"):  # champion: at most once/day, unless manually pinned
                state["champion_day"] = today
                try:
                    ch = phase2_champion(sb, teams, args.champion_edge)
                    if ch:
                        changes.append(ch)
                except Exception as exc:
                    log(f"phase2 champion error: {exc}")
                    notify("TaxDome FC '26 ERROR", f"champion: {exc}")
    else:
        log(f"no odds fetch (capped={capped}); {len(open_resolved)} resolved open, "
            f"{len(unpredicted)} unpredicted, next refresh in {max(0, args.refine_gap_min - gap_min):.0f}min")

    # match digests every sweep (post-match recaps always; pre-match uses live stats when fetched)
    try:
        dg = run_digests(teams, matches_all, mypreds, proposals_by_mid, state, notify,
                         send=args.commit, prematch_hours=args.prematch_hours)
        if dg:
            log(f"digests sent: {len(dg)} ({', '.join(k for k, _, _ in dg)})")
    except Exception as exc:
        log(f"digest error: {exc}")
        notify("TaxDome FC '26 ERROR", f"digest: {exc}")

    # knockout round-winner bonus picks -- runs every sweep so we never miss a round window
    try:
        bchanges = set_bonus_picks(sb, teams, matches_all, mypreds, odds_events, state, commit=args.commit)
        if bchanges:
            ru = {"R32": "1/16", "R16": "1/8", "QF": "1/4", "SF": "1/2", "TP": "за 3-е", "FINAL": "ФИНАЛ"}
            by_stage = {}
            for ch in bchanges:
                by_stage.setdefault(ch["stage"], []).append(ch)
            for stage, chs in by_stage.items():
                log(f"  BONUS {stage}: " + ", ".join(f"s{c['slot']} {c['home']}-{c['away']}->{c['new']}" for c in chs))
                if any(c["new_round"] for c in chs):  # a round just opened -> alert to review/override
                    lock = min(c["lock"] for c in chs)[:16].replace("T", " ")
                    lines = [f"🏆 Открылся раунд {ru.get(stage, stage)} — проставил победителей:"]
                    lines += [f"  {c['home']}-{c['away']} → {c['new']}" for c in chs]
                    lines.append(f"Лок {lock} UTC. Хочешь поменять — правь на сайте, я не трону.")
                    lines.append("https://td-worldcup-2026.lovable.app/picks/bracket")
                    notify(f"Плей-офф: {ru.get(stage, stage)}", "\n".join(lines))
            changes.extend(f"bonus {c['stage']} s{c['slot']} {c['new']}" for c in bchanges)
    except Exception as exc:
        log(f"bonus picks error: {exc}")
        notify("TaxDome FC '26 ERROR", f"bonus: {exc}")

    save_state(state)
    return changes, notes


def run_and_notify(args, state):
    try:
        changes, notes = sweep(args, state)
    except Exception as exc:
        log(f"sweep error: {exc}")
        notify("TaxDome FC '26 ERROR", f"sweep failed: {exc}")
        return
    if notes:
        notify("TaxDome FC '26", "; ".join(notes))
    if changes:
        head = f"{len(changes)} pick(s) updated" if args.commit else f"{len(changes)} suggested"
        notify("TaxDome FC '26: " + head, ", ".join(changes[:6]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="single sweep then exit (for launchd)")
    ap.add_argument("--interval", type=int, default=1800)
    ap.add_argument("--max-runtime-min", type=float, default=120.0)
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--min-gain", type=float, default=0.08)
    ap.add_argument("--max-hours", type=float, default=168.0,
                    help="only write predictions for matches kicking off within this many hours")
    ap.add_argument("--horizon-hours", type=float, default=168.0,
                    help="fill any unpredicted resolved match kicking off within this many hours")
    ap.add_argument("--refine-window-hours", type=float, default=48.0,
                    help="re-check the market for matches kicking off within this many hours")
    ap.add_argument("--refine-gap-min", type=float, default=180.0,
                    help="minimum minutes between market refreshes (throttle)")
    ap.add_argument("--prematch-hours", type=float, default=1.25,
                    help="send the pre-match Telegram digest when a match is within this many hours")
    ap.add_argument("--min-quota", type=int, default=40)
    ap.add_argument("--daily-fetch-cap", type=int, default=10,
                    help="max odds-API fetches per UTC day (hard budget guard)")
    ap.add_argument("--champion-edge", type=float, default=0.02,
                    help="switch champion to the market favorite when its edge over the current "
                         "pick exceeds this (light hysteresis to avoid flip-flop noise)")
    args = ap.parse_args()

    state = load_state()
    if args.once:
        log("auto.py --once")
        run_and_notify(args, state)
        return

    start = time.monotonic()
    deadline = start + args.max_runtime_min * 60
    log(f"auto.py loop: interval {args.interval}s, runtime {args.max_runtime_min}min, commit={args.commit}")
    n = 0
    while True:
        n += 1
        log(f"--- sweep #{n} ---")
        run_and_notify(args, state)
        if time.monotonic() + args.interval > deadline:
            log(f"runtime budget reached, exiting after {n} sweep(s)")
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
