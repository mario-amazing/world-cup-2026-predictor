"""Turn market probabilities into a score distribution via a (Dixon-Coles) Poisson model."""
import math

MAXG = 10


def poisson_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _dc_tau(i, j, lh, la, rho):
    if i == 0 and j == 0:
        return 1 - lh * la * rho
    if i == 0 and j == 1:
        return 1 + lh * rho
    if i == 1 and j == 0:
        return 1 + la * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def score_matrix(lh, la, rho=-0.08, maxg=MAXG):
    """Joint P(home=i, away=j). rho<0 inflates low-score draws (Dixon-Coles)."""
    m = {}
    for i in range(maxg + 1):
        pi = poisson_pmf(i, lh)
        for j in range(maxg + 1):
            m[(i, j)] = pi * poisson_pmf(j, la) * _dc_tau(i, j, lh, la, rho)
    s = sum(m.values())
    return {k: v / s for k, v in m.items()}


def outcome_probs(matrix):
    ph = pd = pa = 0.0
    for (i, j), p in matrix.items():
        if i > j:
            ph += p
        elif i < j:
            pa += p
        else:
            pd += p
    return ph, pd, pa


def lambda_total_from_over(line, p_over):
    """Back out expected total goals from a totals market: P(N > line) = p_over, N~Poisson(L)."""
    lo, hi = 0.2, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        # P(N > line) where line is e.g. 2.5 -> P(N >= ceil(line))
        thr = math.floor(line) + 1
        p = 1 - sum(poisson_pmf(k, mid) for k in range(thr))
        if p < p_over:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def fit_lambdas(p_home, p_draw, p_away, total=None, rho=-0.08):
    """Fit (lh, la) to market 1X2, optionally anchored to an expected total."""
    best = None
    grid = [round(0.15 + 0.05 * k, 3) for k in range(int((4.2 - 0.15) / 0.05) + 1)]
    for lh in grid:
        for la in grid:
            if total is not None and abs((lh + la) - total) > 0.7:
                continue
            ph, pd, pa = outcome_probs(score_matrix(lh, la, rho=rho, maxg=8))
            err = (ph - p_home) ** 2 + (pd - p_draw) ** 2 + (pa - p_away) ** 2
            if total is not None:
                err += 0.4 * ((lh + la - total) / total) ** 2
            if best is None or err < best[0]:
                best = (err, lh, la)
    return best[1], best[2]
