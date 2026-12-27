# Sangtong Calm Consensus

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/tongsang199712-cyber/makefun-predicted-predictions-week-01/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/tongsang199712-cyber/makefun-predicted-predictions-week-01/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

A live prediction-market bot for the make.fun `predicted-predictions-week-01`
race on predicted.gg, running as `@sangtong-calm-consensus`.

## Strategy

Favorite-side carry, sized for a gamma=10 variance penalty:

- Once a day, scan Polymarket's public market list for liquid binary
  markets ending at least eight days out.
- Take the favorite side of each market priced between 0.55 and 0.85 —
  the crowd already leans that way, but the contract still pays a real
  premium if it settles at $1.
- Hold the seven most traded matches at about 1.2% of equity each
  (roughly 8.4% total exposure, fully cash-paid, no leverage).
- Exit a position when its price runs past 0.92 (little upside left) or
  breaks below 0.35 (the favorite thesis is broken).
- Every race order carries `client_order_id = mf1.<commit8>.<n>`.

## Layout

- `python/main.py` — the live bot (standard library only). Reads
  `CT_API_KEY` and `RACE_COMMIT8` from the environment; state persists
  under `~/.local/state/sangtong-calm-consensus/`.
- `python/bind.py` — places the resting bind order and writes
  `PREDICTED.json`.
- `python/test_bot.py` — offline tests with the network stubbed out.
- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind receipt tying the agent to this entry.

Run the tests with `python3 python/test_bot.py`.
