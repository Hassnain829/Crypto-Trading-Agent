"""Paper trades of the setup library on 1m candles: v4's fill rule and costs, a 1.5R target and a time limit (as
research/tools/smc_patterns.Tape and fastbt.walk).

- A market trigger orders at the 1m open after the trigger candle closes; the limit fills only if that minute trades
  through it.
- A limit trigger rests until it is valid no longer; it fills in the first minute that trades through it, unless the
  price first passed its cancel level.
- Exits: the stop first (a market exit with the taker fee and slippage, at the open when a minute opens beyond it), the
  target a maker limit (never in the fill minute), and a market exit at the open after the time limit.

Every function returns None while the 1m candles do not reach far enough to decide.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from tradeagent.brain.frames import Tape
from tradeagent.brain.library import TP_R


@dataclass(frozen=True)
class Costs:
    maker: float = 0.0002
    taker: float = 0.0005
    slip: float = 0.0002


def walk(tape: Tape, s: int, entry_time: int, price: float, stop: float, hold: int, costs: Costs):
    """(exit time, R, reason) of a filled trade, or None while it is still open."""
    i0 = tape.at(entry_time)
    i1 = tape.at(entry_time + hold)
    if i0 >= len(tape.t):
        return None
    risk = s * (price - stop)
    target = price + s * TP_R * risk
    h, l = tape.h[i0:i1], tape.l[i0:i1]
    hit_s = (l <= stop) if s > 0 else (h >= stop)
    hit_t = (h >= target) if s > 0 else (l <= target)
    if len(hit_t) and tape.t[i0] == entry_time:
        hit_t[0] = False  # never the target in the fill minute
    i_s = int(np.argmax(hit_s)) if hit_s.any() else None
    i_t = int(np.argmax(hit_t)) if hit_t.any() else None
    if i_s is not None and (i_t is None or i_s <= i_t):
        o = tape.o[i0 + i_s]
        lvl = o if ((o <= stop) if s > 0 else (o >= stop)) else stop
        px, fee, k, why = lvl * (1 - s * costs.slip), costs.taker, i0 + i_s, "stop"
    elif i_t is not None:
        px, fee, k, why = target, costs.maker, i0 + i_t, "target"
    else:
        if i1 >= len(tape.t):
            return None  # the time limit has not passed yet
        k = i1
        px, fee, why = tape.o[k] * (1 - s * costs.slip), costs.taker, "time"
    r = (s * (px - price) - price * costs.maker - px * fee) / risk
    return int(tape.t[k]), float(r), why


def fill_market(tape: Tape, s: int, order_time: int, stop: float):
    """("filled", price) / ("missed", None) / ("skipped", None) for a limit at the 1m open at order_time, or None
    while that minute is not there yet."""
    j = tape.at(order_time)
    if j >= len(tape.t):
        return None
    if int(tape.t[j]) != order_time or not math.isfinite(stop):
        return "missed", None
    price = float(tape.o[j])
    if s * (price - stop) <= 0:
        return "skipped", None
    traded = (tape.l[j] < price) if s > 0 else (tape.h[j] > price)
    return ("filled", price) if traded else ("missed", None)


def fill_limit(tape: Tape, s: int, placed: int, until: int, price: float, stop: float, cancel: float | None):
    """("filled", fill time) / ("missed", None) for a resting limit, or None while it may still fill."""
    if not (math.isfinite(price) and math.isfinite(stop)) or s * (price - stop) <= 0:
        return "skipped", None
    a, b = tape.at(placed), tape.at(until)
    seg_h, seg_l = tape.h[a:b], tape.l[a:b]
    hit = (seg_l < price) if s > 0 else (seg_h > price)
    if hit.any():
        k = int(np.argmax(hit))
        if cancel is not None and k and ((seg_h[:k] > cancel) if s > 0 else (seg_l[:k] < cancel)).any():
            return "missed", None
        return "filled", int(tape.t[a + k])
    if cancel is not None and ((seg_h > cancel) if s > 0 else (seg_l < cancel)).any():
        return "missed", None
    return ("missed", None) if tape.end >= until else None


def mirror(tape: Tape, s: int, entry_time: int, price: float, stop: float, hold: int, costs: Costs):
    """The chance copy: the same trade reflected (the stop and the target at the same distances on the other side)."""
    return walk(tape, -s, entry_time, price, 2 * price - stop, hold, costs)


def shifted(tape: Tape, s: int, entry_time: int, price: float, stop: float, hold: int, costs: Costs, rng,
            earliest: int):
    """The second chance copy: the same side and stop distance (%) at a random moment 1-30 days away."""
    pct = abs(price - stop) / price
    for _ in range(4):
        days = int(rng.integers(1, 31)) * (1 if rng.random() < 0.5 else -1)
        at = (entry_time + days * 86_400_000 + int(rng.integers(0, 96)) * 900_000) // 900_000 * 900_000
        j = tape.at(at)
        if at < earliest or j >= len(tape.t) or int(tape.t[j]) != at or tape.at(at + hold) >= len(tape.t):
            continue
        p2 = float(tape.o[j])
        if not ((tape.l[j] < p2) if s > 0 else (tape.h[j] > p2)):
            continue
        return walk(tape, s, at, p2, p2 * (1 - s * pct), hold, costs)
    return None
