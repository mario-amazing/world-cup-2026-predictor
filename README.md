# World Cup 2026 Prediction Optimizer

An autonomous system that predicted every match of a 126-player World Cup 2026
fantasy pool (*"TaxDome FC '26"*), optimized each pick against the pool's exact
scoring rules, and managed its own standings strategy end to end.

## Result: **2nd place out of 126** 🥈

| # | Entry | Points | Exact scores |
|---|-------|-------:|-------------:|
| 1 | Leader | 559 | 16 |
| **2** | **This system** | **549** | **14** |
| 3 | — | 541 | 14 |
| 4 | — | 526 | 12 |
| 5 | — | 525 | 14 |

*(Other participants anonymized — only public leaderboard totals are shown.)*

The final placement was decided by the last match. Going into the final the
system sat 5th, four points off the podium. See
[The endgame](#the-endgame-how-2nd-was-won) below.

---

## What it does

For every fixture it reads the betting market, converts it into a probability
distribution over exact scorelines, and picks the prediction that **maximizes
expected points under the pool's specific scoring scheme** — not the most likely
result, the most *valuable* one. It then writes the pick to the live pool backend,
tracks the standings, and adapts strategy as the field of opponents narrows.

Everything runs unattended: a scheduled bot sweeps every 30 minutes, sets picks
as new rounds unlock, and sends Telegram digests before/after each match plus a
daily standings report.

## Scoring model

Per match, judged on the 90-minute score:

| Points | Condition |
|-------:|-----------|
| 5 | exact score |
| 3 | correct winner **and** one team's goal count exact |
| 2 | correct winner (a correctly called draw counts) |
| 0 | wrong winner |

Plus bracket bonuses: group-stage advancers, and an escalating knockout
advancement bonus (**5 / 8 / 12 / 18 / 18 / 25** per round from Round-of-32 to
Final) plus a single champion pick. Bonuses turned out to be **~60% of the total
score** — which is why the strategy centers on them.

## The prediction engine

1. **Market → probabilities.** De-vig the 1X2 (moneyline) consensus across ~45
   bookmakers (The Odds API), anchor it to the over/under total, and fit Poisson
   goal rates `(λ_home, λ_away)`.
2. **Poisson → scoreline matrix.** A Dixon-Coles adjusted bivariate Poisson gives
   `P(home=i, away=j)` for every scoreline.
3. **Distribution → optimal pick.** Maximize expected points over the 5/3/2/0
   scheme. Key findings baked into the model:
   - Clear favorite → a clean-sheet win (`2-0` sweeps the whole clean-sheet
     column for the 3-pt partial); `1-0` when the favorite is weak/low-scoring.
   - In tight knockout ties, the modal scoreline shifts toward **the loser
     scoring 1** (`2-1`), which trades a little EV for a much higher chance of
     the exact-score jackpot — the tiebreaker currency.

## The standings strategy (game theory)

The core insight: **if the players ahead of you use the same odds and pick the
same favorites, playing identical "chalk" freezes the gap forever** — you finish
exactly where you started. To climb you must *decorrelate*: deliberately pick
differently from the (assumed-chalk) field on the highest-value bonus spots
(closest-odds matches), where a correct contrarian call swings a big advancement
bonus that the field misses.

The system continuously computed, for each opponent ahead:
- the exact gap and the tiebreaker (exact-score count) situation,
- the smallest still-open round bonus that could close it in one differentiated hit,
- and how each remaining outcome reshaped the table.

## The endgame: how 2nd was won

- **Semi-final decorrelation.** In a coin-flip semi (England vs Argentina, 35/33/32),
  the system swung *against* the two leaders (who were on the favorite) and nailed
  Argentina 1-2 exactly: +5 for the score, +18 for the advancement bonus, +23 total
  — a swing the top two entirely missed.
- **The final call.** Three of the four players above went contrarian on the
  *final*, stacking onto underdog Argentina. The system stayed on the favorite,
  Spain. Spain won 1-0. Those three banked **zero** from the final; the system
  banked the **+25** champion/advancement bonus — and vaulted from 5th to **2nd**.

The lesson the endgame encodes: decorrelation cuts both ways. Diverge from the
field when you're behind and the favorite is underpriced; converge on the favorite
when the field over-diverges. The engine sized both correctly.

## Architecture

```
td_wc/                  core library (pure-Python, stdlib only)
├── model.py            Dixon-Coles bivariate Poisson, market → scoreline matrix
├── odds.py             de-vig bookmaker 1X2 + totals into a consensus
├── optimizer.py        EV-optimal scoreline under the 5/3/2/0 scheme
├── engine.py           per-match proposal pipeline
├── bracket.py          knockout advancement-bonus picks (versioned, favorite/contrarian)
├── scoring.py          the pool's exact scoring rules (verified on finished matches)
├── digest.py           pre/post-match Telegram digests
├── teams.py            team name/code resolution
└── supabase_client.py  minimal REST client for the pool backend

bin/                    entry points
├── auto.py             the 30-min sweep bot (picks, digests, champion, bonuses)
├── propose.py          print the EV-optimal proposal table
├── standing.py         standings monitor + decorrelation advice (Telegram)
├── daily_summary.py    daily match/standings digest
└── optimize_*.py       group + bracket optimizers
```

Deployment was a set of `systemd` timers on a small Linux host (30-min sweep,
daily summary, daily standings), sending to Telegram. No framework, no
dependencies beyond the Python standard library.

## Setup

```bash
cp .env.example .env      # fill in your own values
python3 bin/propose.py    # print the EV-optimal proposal table from cached data
```

Configuration (see `.env.example`): pool login, The Odds API key, and a Telegram
bot token for notifications. The Supabase URL + anon key in `supabase_client.py`
are the pool app's public values (embedded in its own web bundle).

## Notes

- Pure standard library — no `pip install` required.
- Score predictions of other players are private (row-level security); only public
  leaderboard totals and public bracket pages were ever read.
- Built and operated by one participant for one tournament. The tournament is over;
  this is the archived, read-only codebase.
