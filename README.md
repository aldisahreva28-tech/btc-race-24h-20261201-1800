# Aurora Drift

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/aldisahreva28-tech/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/aldisahreva28-tech/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

A trend-following trading bot for the make.fun bounty **"Race a BTC trading bot live for 24 hours"** (`btc-race-24h-20261201-1800`). It trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars, starting from $1,000 of paper money, long only, no leverage.

## Strategy

Bitcoin's 1-minute tape is mostly noise, but its medium-term drift persists for hours. Aurora Drift therefore stays in cash until the tape proves an uptrend, then rides it with the whole stack:

- **Entry** — only on a *fresh* cross of the 20-bar EMA above the 64-bar EMA, while the trailing 30-bar return is above +0.20%. No chasing: if the cross happened bars ago, the bot waits for the next one.
- **Exit** — whichever comes first: the fast EMA crosses back below the slow EMA, the close falls 2% below the actual fill price (hard stop), or the close falls 1% below the best close since entry (trailing stop).
- **Discipline** — one position at a time, full-size entries, no new trades in the last 45 bars of the window (too little time left for a move to pay the ~40 bps round-trip cost), and every decision is a pure function of the closes received, so two runs on the same bars answer identically.

## Results on the dev window

Graded with the kit's own `grade-local` on the published 24-hour dev window (1,440 bars):

| Metric | Value |
|---|---|
| Net PnL | **+$19.84 USDC** |
| Return | +1.98% |
| Trades | 8 (win rate 75%) |
| Max drawdown | 1.91% |
| Fees paid | $3.27 (net PnL at 2x fees: +$16.59) |
| Determinism | two executions, action log reproduced byte for byte |

The parameters were chosen from the dev window and checked for robustness: the whole neighbourhood (fast EMA 18–24, slow EMA 64–72, trailing stop 0.8–1.2%) stayed comfortably profitable, so the result does not hinge on one tuned number.

## Files

- `main.py` — the bot (Python 3.13, standard library only; speaks `agent-fun/bars-replay/v1`)
- `vendor/makefun_bars.py` — the kit's Python SDK shim, vendored unchanged
- `LICENSE` — MIT
- `.makefun/owner.json` — reward wallet for this entry
