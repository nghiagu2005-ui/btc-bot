# Trend-following cbBTC bot for the bars-replay/v1 harness.
#
# Long-only, one position at a time. It buys only when the fast EMA sits
# above the slow EMA, price holds above the slow EMA and short momentum
# is positive, sizes against the pool depth the shim reports, and exits
# on a trend break, a hard stop, a faded take-profit, or near the end of
# the window. Every decision is a pure function of the bars seen so far:
# no clock, no environment, no randomness, so both grading runs agree
# byte for byte.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

FAST = 10          # fast EMA length in bars
SLOW = 40          # slow EMA length in bars
MOM_LEN = 15       # momentum lookback in bars
MOM_MIN = 0.0012   # minimum 15-bar momentum to enter (0.12%)
STOP = 0.965       # hard stop: exit at 3.5% below entry
TAKE = 1.055       # take-profit arm: exit above 5.5% once momentum fades
TRAIL = 0.982      # trailing exit below the position's peak after TAKE arms
COOLDOWN = 10      # bars to sit out after an exit
SPEND = 0.85       # share of cash committed to one position
SLIP = 150         # max slippage tolerance, bps
END_FLAT = 1420    # flatten once this many scored bars have passed

closes = []
ema_fast = None
ema_slow = None
entry_close = None
peak_close = None
cooldown_until = -1


def _ema(prev, value, length):
    if prev is None:
        return float(value)
    k = 2.0 / (length + 1)
    return value * k + prev * (1.0 - k)


def on_batch(state, batch):
    global ema_fast, ema_slow, entry_close, peak_close, cooldown_until
    if not state.symbols:
        return []
    symbol = next(iter(state.symbols))
    close = state.close(symbol)
    if close is None:
        return []
    closes.append(close)
    ema_fast = _ema(ema_fast, close, FAST)
    ema_slow = _ema(ema_slow, close, SLOW)
    held = state.positions.get(symbol)
    scored = state.seq - state.warmup_bars

    if held is not None:
        if entry_close is None:
            entry_close = close
            peak_close = close
        if close > peak_close:
            peak_close = close
        if state.warming_up:
            return []
        reason = None
        if ema_fast < ema_slow:
            reason = "trend"
        elif close < entry_close * STOP:
            reason = "stop"
        elif peak_close > entry_close * TAKE and close < peak_close * TRAIL:
            reason = "trail"
        elif scored >= END_FLAT:
            reason = "end"
        if reason is not None:
            entry_close = None
            peak_close = None
            cooldown_until = state.seq + COOLDOWN
            return [{"side": "sell", "symbol": symbol, "qty": held.qty,
                     "max_slippage_bps": SLIP}]
        return []

    entry_close = None
    peak_close = None
    if state.warming_up or state.seq < cooldown_until:
        return []
    if len(closes) < SLOW + MOM_LEN or scored >= END_FLAT:
        return []
    momentum = closes[-1] / closes[-1 - MOM_LEN] - 1.0
    if ema_fast > ema_slow and close > ema_slow and momentum > MOM_MIN:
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
