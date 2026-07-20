"""EV-optimal scoreline selection under the 5/3/2/0 scheme."""
from .scoring import match_points


def rank_scorelines(matrix, cap=6):
    """All candidate scorelines ranked by expected points (tie-break: fewer total goals)."""
    out = []
    for i in range(cap + 1):
        for j in range(cap + 1):
            ev = sum(p * match_points((i, j), a) for a, p in matrix.items())
            out.append((ev, (i, j)))
    out.sort(key=lambda x: (-x[0], x[1][0] + x[1][1]))
    return out


def optimal_scoreline(matrix):
    return rank_scorelines(matrix)[0]


def hit_breakdown(matrix, pred):
    """Probability of landing 5 / 3 / 2 / 0 with a given prediction."""
    buckets = {5: 0.0, 3: 0.0, 2: 0.0, 0: 0.0}
    for actual, p in matrix.items():
        buckets[match_points(pred, actual)] += p
    return buckets
