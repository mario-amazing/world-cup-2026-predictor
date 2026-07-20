"""Core pipeline: live odds -> model -> EV-optimal scoreline -> proposals vs current picks."""
from .model import fit_lambdas, score_matrix, lambda_total_from_over
from .optimizer import rank_scorelines, hit_breakdown
from .odds import consensus_h2h, consensus_total
from .teams import build_lookup, resolve
from .scoring import match_points


def compute_proposals(teams, matches, mypreds_by_match, odds_events):
    """Return a list of proposal dicts for every odds event matched to an open DB match."""
    by_name, by_code = build_lookup(teams)
    tid = {t["id"]: t for t in teams}

    def code(i):
        return tid.get(i, {}).get("code", "TBD") if i else "TBD"

    db_by_pair = {}
    for m in matches:
        if m["team_home_id"] and m["team_away_id"] and m["status"] == "SCHEDULED":
            key = frozenset([code(m["team_home_id"]), code(m["team_away_id"])])
            db_by_pair.setdefault(key, []).append(m)

    proposals = []
    for ev in odds_events:
        th = resolve(ev["home_team"], by_name, by_code)
        ta = resolve(ev["away_team"], by_name, by_code)
        if not th or not ta:
            continue
        dbm = db_by_pair.get(frozenset([th["code"], ta["code"]]), [])
        if not dbm:
            continue
        m = dbm[0]
        h2h = consensus_h2h(ev)
        if not h2h:
            continue
        p_h, p_d, p_a, nbk = h2h
        # orient market to DB home/away
        if code(m["team_home_id"]) == th["code"]:
            pH, pD, pA = p_h, p_d, p_a
        else:
            pH, pD, pA = p_a, p_d, p_h
        tot = consensus_total(ev)
        total_goals = lambda_total_from_over(*tot) if tot else None
        lh, la = fit_lambdas(pH, pD, pA, total=total_goals)
        mat = score_matrix(lh, la)
        opt_ev, opt = rank_scorelines(mat)[0]
        hb = hit_breakdown(mat, opt)
        cur = mypreds_by_match.get(m["id"])
        cur_sc = (cur["predicted_score_home"], cur["predicted_score_away"]) if cur else None
        cur_ev = (sum(p * match_points(cur_sc, a) for a, p in mat.items()) if cur else 0.0)
        if cur is None:
            action = "insert"
        elif cur_sc != opt:
            action = "update"
        else:
            action = "keep"
        proposals.append({
            "match_id": m["id"],
            "existing_pred_id": cur["id"] if cur and "id" in cur else None,
            "label": f"{code(m['team_home_id'])}-{code(m['team_away_id'])}",
            "stage": m["stage"],
            "match_date": m["match_date"],
            "market": [round(pH, 3), round(pD, 3), round(pA, 3), nbk],
            "lambdas": [round(lh, 2), round(la, 2)],
            "current": list(cur_sc) if cur_sc else None,
            "optimal": list(opt),
            "opt_ev": round(opt_ev, 3),
            "cur_ev": round(cur_ev, 3),
            "p5": round(hb[5], 3),
            "p3": round(hb[3], 3),
            "action": action,
        })
    proposals.sort(key=lambda r: r["match_date"])
    return proposals
