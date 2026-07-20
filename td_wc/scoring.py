"""Scoring rules for TaxDome FC '26 prode, verified against 60/60 finished matches."""


def match_points(pred, actual):
    """Points for a single match score prediction.

    5 = exact score
    3 = correct winner AND one team's goal count exact
    2 = correct winner (incl. correctly called draw)
    0 = wrong winner
    Judged on the 90-minute score for knockout games too.
    """
    ph, pa = pred
    ah, aa = actual
    if ph == ah and pa == aa:
        return 5
    pred_w = 0 if ph > pa else (1 if ph < pa else 2)
    act_w = 0 if ah > aa else (1 if ah < aa else 2)
    if pred_w != act_w:
        return 0
    if ph == ah or pa == aa:
        return 3
    return 2


# Escalating knockout advancement bonus (separate from the score points).
KNOCKOUT_BONUS = {"R32": 5, "R16": 8, "QF": 12, "SF": 18, "3RD": 18, "FINAL": 25}
