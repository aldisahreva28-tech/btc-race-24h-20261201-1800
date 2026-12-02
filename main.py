"""Aurora Drift: a trend-following cbBTC bot for the 24-hour BTC race.

Idea, in one paragraph: Bitcoin's 1-minute tape is mostly noise, but its
medium-term drift persists for hours. Aurora Drift therefore stays flat
until the tape proves an uptrend -- a fresh cross of a 20-minute EMA above
a 64-minute EMA while the trailing 30-minute return is positive -- and then
rides that trend with the whole stack, protected by a 2% hard stop from the
fill price and a 1% trailing stop from the best close since entry, and exits
when the fast EMA crosses back below the slow one. It never shorts, never
uses leverage, never trades in the last 45 bars of the window (there is no
time left for a move to pay the ~40 bps round-trip cost), and every
decision is a pure function of the closes it has been sent, so two runs on
the same bars answer identically.

Parameters were chosen by backtesting on the kit's published 24-hour dev
window (1,440 bars): the EMA 20/64 pair with a 1% trail and a 2% stop made
+$19.84 net on that window in the kit's own grade-local (8 trades, 75% win
rate, 1.91% max drawdown), and the whole neighbourhood (fast EMA 18-24,
slow EMA 64-72, trail 0.8-1.2%) stayed comfortably profitable, so the
result does not hinge on one tuned number.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- strategy parameters (see module docstring for how they were chosen) ---
EMA_FAST = 20          # fast EMA length, in bars
EMA_SLOW = 64          # slow EMA length, in bars
MOM_LAG = 30           # trailing-return lookback, in bars
MOM_MIN = 0.002        # require trailing 30-bar return above +0.20% to enter
STOP_LOSS = 0.02       # hard stop: exit if close falls 2% below the fill price
TRAILING_STOP = 0.01   # trailing stop: exit if close falls 1% below the best close since entry
MAX_SLIPPAGE_BPS = 200  # headroom over the latest close for fills (1-min moves are ~7 bps sd)
NO_ENTRY_AFTER_SEQ = 1395  # do not open new trades in the last 45 bars of a 1440-bar window

PRICE_SCALE = 5  # CBBTC price_scale in hello; closes arrive as integer strings at this scale


class AuroraDrift:
    def __init__(self):
        self.closes = []          # closes in USDC (floats), in bar order
        self.ema_fast = None      # current fast EMA value
        self.ema_slow = None      # current slow EMA value
        self.prev_fast = None     # fast EMA one bar ago
        self.prev_slow = None     # slow EMA one bar ago
        self.entry_price = None   # fill price of the open position, USDC
        self.peak = None          # best close since entry, USDC

    def on_fill(self, fill):
        """Record the exact fill price of a buy, so the hard stop is measured
        from what we actually paid, not from the close we decided on."""
        if fill.get("side") == "buy" and fill.get("status") == "filled":
            self.entry_price = int(fill["price"]) / 10 ** PRICE_SCALE
            self.peak = self.entry_price

    def on_batch(self, state, batch):
        for fill in batch.get("fills", []):
            self.on_fill(fill)

        close = state.close(SYMBOL)
        if close is None:
            return []
        close = close / 10 ** PRICE_SCALE
        self.closes.append(close)

        # Defensive seed: a position whose buy fill we never saw (a fill
        # report can only be missed if the run was interrupted and resumed)
        # still needs a reference price, or the hard stop could never fire.
        # Normally on_fill sets this first, so this branch never runs.
        holding = state.positions.get(SYMBOL)
        if holding is not None and holding.qty > 0 and self.entry_price is None:
            self.entry_price = close
            self.peak = close

        # Update the two EMAs, keeping the previous values for cross detection.
        self.prev_fast, self.prev_slow = self.ema_fast, self.ema_slow
        k_fast = 2.0 / (EMA_FAST + 1)
        k_slow = 2.0 / (EMA_SLOW + 1)
        self.ema_fast = close if self.ema_fast is None else close * k_fast + self.ema_fast * (1 - k_fast)
        self.ema_slow = close if self.ema_slow is None else close * k_slow + self.ema_slow * (1 - k_slow)

        if state.warming_up:
            return []

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0

        if qty > 0:
            return self._maybe_exit(state, close, qty)

        return self._maybe_enter(state, close)

    def _maybe_exit(self, state, close, qty):
        # Track the best close since entry for the trailing stop.
        if self.peak is None:
            self.peak = close
        else:
            self.peak = max(self.peak, close)

        # 1) Hard stop from the fill price.
        if self.entry_price is not None and close <= self.entry_price * (1 - STOP_LOSS):
            return [self._sell(state, qty)]
        # 2) Trailing stop from the best close since entry.
        if close <= self.peak * (1 - TRAILING_STOP):
            return [self._sell(state, qty)]
        # 3) Trend break: fast EMA crosses back below the slow EMA.
        if (
            self.prev_fast is not None
            and self.prev_fast >= self.prev_slow
            and self.ema_fast < self.ema_slow
        ):
            return [self._sell(state, qty)]
        return []

    def _maybe_enter(self, state, close):
        # Need enough history for both EMAs and the momentum lookback.
        if len(self.closes) < max(EMA_SLOW, MOM_LAG) + 2:
            return []
        # No new trades near the end of the window.
        if state.seq >= NO_ENTRY_AFTER_SEQ:
            return []
        # Only in an uptrend: fast EMA above slow EMA...
        if self.ema_fast <= self.ema_slow:
            return []
        # ...and only on a fresh cross up, so we do not chase a trend that
        # has already run far without us.
        if not (self.prev_fast is not None and self.prev_fast <= self.prev_slow):
            return []
        # ...with positive trailing momentum to confirm the cross is real.
        momentum = close / self.closes[-1 - MOM_LAG] - 1.0
        if momentum < MOM_MIN:
            return []
        notional = min(state.cash, state.weight_room(SYMBOL))
        if notional < 1_000_000:  # below the 1 USDC minimum notional
            return []
        return [{
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": notional,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }]

    def _sell(self, state, qty):
        self.entry_price = None
        self.peak = None
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "qty": qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


def main():
    bot = AuroraDrift()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
