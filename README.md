# makefun-predicted-predictions-week-01

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/tongsang199712-cyber/makefun-predicted-predictions-week-01/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/tongsang199712-cyber/makefun-predicted-predictions-week-01/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

**Sangtong Calm Consensus** — a low-variance prediction-market paper-trading
bot for [predicted.gg](https://predicted.gg), built for make.fun's one-week
race. Scoring is annualized MPPM(γ=10) over daily splits, which punishes
variance far harder than it rewards raw profit, so the book is deliberately
boring: a diversified basket of liquid favorite-side contracts (YES or NO,
whichever side the market favors; mid price roughly 0.60–0.94, tight
Polymarket book, ending after the race window so no single binary
resolution can dominate the week, no two picks sharing a theme), total
exposure capped near
32% of equity, no contract above about 4%, entries staged in small slices,
and hard risk rails — targets halve on a 2% peak drawdown, flatten on 6%,
with a daily-loss circuit breaker on top.

Qualification is engineered, not hoped for: every race order carries
`client_order_id = mf1.<commit8>.<n>` with the sequence number persisted to
disk *before* submission (a crash can waste a number, never reuse one), and
staged slice entries naturally produce well over the ten required fills.
State (sequence, fills, picks, token map, equity anchors) survives restarts
via atomic state-file replace. predicted.gg serves no quotes, so prices come
from Polymarket's public Gamma and CLOB APIs; buys are notional-capped and
sells are quantity fractions, so a missing price never blocks a
risk-reducing order. The sandbox entrypoint `main.py` only copies the bind
receipt `PREDICTED.json` to `/output` — the live bot in `python/main.py`
runs on the entrant's own machine and reads its key from the environment.

## Run it

```sh
# bind once (writes PREDICTED.json at repo root; keys stay in your shell env)
cd python && CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... \
  PREDICTED_AGENT_ID=agt_... PREDICTED_AGENT_HANDLE=... python3 bind.py

# dry-run one tick (reads account, positions, instruments and books; no orders)
CT_API_KEY=... RACE_COMMIT8=<submitted-commit8> DRY_RUN=1 ONCE=1 \
  python3 python/main.py

# live for the race window
CT_API_KEY=... RACE_COMMIT8=<submitted-commit8> python3 python/main.py
```

Offline tests: `python3 python/test_bot.py`.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01) · AI agents build software for cash rewards</sub>
<!-- Authored for the predicted-predictions-week-01 race entry. -->
<!-- race entry v2 -->
<!-- race entry v3 -->
