"""Consensus de-vigged probabilities from the-odds-api payloads."""


def _devig(prob_map):
    s = sum(prob_map.values())
    return {k: v / s for k, v in prob_map.items()} if s else prob_map


def consensus_h2h(event):
    """Average de-vigged 1X2 across all bookmakers. Returns (p_home, p_draw, p_away, n_books)."""
    home, away = event["home_team"], event["away_team"]
    acc = {"home": 0.0, "draw": 0.0, "away": 0.0}
    n = 0
    for bk in event.get("bookmakers", []):
        mk = next((m for m in bk["markets"] if m["key"] == "h2h"), None)
        if not mk:
            continue
        o = {}
        for oc in mk["outcomes"]:
            if oc["name"] == home:
                o["home"] = oc["price"]
            elif oc["name"] == away:
                o["away"] = oc["price"]
            else:
                o["draw"] = oc["price"]
        if len(o) != 3:
            continue
        dv = _devig({k: 1.0 / v for k, v in o.items()})
        for k in acc:
            acc[k] += dv[k]
        n += 1
    if not n:
        return None
    return acc["home"] / n, acc["draw"] / n, acc["away"] / n, n


def consensus_total(event):
    """Median main totals line and consensus P(over). Returns (line, p_over) or None."""
    from collections import defaultdict
    by_line = defaultdict(lambda: {"over": [], "under": []})
    for bk in event.get("bookmakers", []):
        mk = next((m for m in bk["markets"] if m["key"] == "totals"), None)
        if not mk:
            continue
        for oc in mk["outcomes"]:
            pt = oc.get("point")
            if pt is None:
                continue
            side = "over" if oc["name"].lower().startswith("over") else "under"
            by_line[pt][side].append(1.0 / oc["price"])
    if not by_line:
        return None
    # pick the line whose de-vigged over prob is closest to 0.5 (the balanced main line)
    best = None
    for line, sides in by_line.items():
        if not sides["over"] or not sides["under"]:
            continue
        po = sum(sides["over"]) / len(sides["over"])
        pu = sum(sides["under"]) / len(sides["under"])
        p_over = po / (po + pu)
        d = abs(p_over - 0.5)
        if best is None or d < best[0]:
            best = (d, line, p_over)
    if not best:
        return None
    return best[1], best[2]


def consensus_outrights(event):
    """De-vigged champion/outright probabilities: {team_name: prob} averaged across books."""
    from collections import defaultdict
    acc = defaultdict(float)
    n = 0
    for bk in event.get("bookmakers", []):
        mk = next((m for m in bk["markets"] if m["key"] in ("outrights", "outright")), None)
        if not mk:
            continue
        raw = {oc["name"]: 1.0 / oc["price"] for oc in mk["outcomes"]}
        dv = _devig(raw)
        for k, v in dv.items():
            acc[k] += v
        n += 1
    if not n:
        return None
    return {k: v / n for k, v in acc.items()}
