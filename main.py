# Donchian-breakout cbBTC bot for the bars-replay/v1 harness.
#
# Long-only, one position at a time. It buys when the close breaks the
# highest close of the previous 30 bars, banks the move at +5%, cuts at
# -4%, and flattens near the end of the window. Sizing respects the
# weight cap the shim reports. Every decision is a pure function of the
# bars seen so far: no clock, no environment, no randomness, so both
# grading runs agree byte for byte. Paper money only.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOK = 30          # breakout lookback in bars
STOP = 0.96        # hard stop: exit at 4% below entry
TAKE = 1.05        # take profit: exit at 5% above entry
COOLDOWN = 15      # bars to sit out after an exit
SPEND = 0.85       # share of cash committed to one position
SLIP = 150         # max slippage tolerance, bps
END_FLAT = 1420    # flatten once this many scored bars have passed

closes = []
entry_close = None
cooldown_until = -1


def on_batch(state, batch):
    global entry_close, cooldown_until
    if not state.symbols:
        return []
    symbol = next(iter(state.symbols))
    close = state.close(symbol)
    if close is None:
        return []
    closes.append(close)
    held = state.positions.get(symbol)
    scored = state.seq - state.warmup_bars

    if held is not None:
        if entry_close is None:
            entry_close = close
        if state.warming_up:
            return []
        if close < entry_close * STOP or close > entry_close * TAKE or scored >= END_FLAT:
            entry_close = None
            cooldown_until = state.seq + COOLDOWN
            return [{"side": "sell", "symbol": symbol, "qty": held.qty,
                     "max_slippage_bps": SLIP}]
        return []

    entry_close = None
    if state.warming_up or state.seq < cooldown_until:
        return []
    if len(closes) <= LOOK or scored >= END_FLAT:
        return []
    if close >= max(closes[-LOOK - 1:-1]):
        notional = int(state.cash * SPEND)
        room = state.weight_room(symbol)
        if room is not None:
            notional = min(notional, int(room))
        if notional <= 0:
            return []
        return [{"side": "buy", "symbol": symbol,
                 "notional_quote_units": notional, "max_slippage_bps": SLIP}]
    return []


makefun_bars.run(on_batch)
