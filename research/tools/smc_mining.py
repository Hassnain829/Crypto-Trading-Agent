r"""SMC setup mining (2026-11-13). The plan and the pass rules were fixed before any result:
research/notes/2026-11-10-smc-setup-mining-plan.md and its 11-13 addendum.

- SMC values: smc_port.py, identical to TradingView's (smc_validate.py).
- v4's trades: fastbt.py.
- Fills and exits: fastbt.walk (v4's costs, 1.5R, 72 h).

Starts (a closed 15m candle; the side follows the event): T1-T9 of the plan, plus the popular models T10-T17 with their
own entry and stop. Conditions C1-C18. Every start alone, and with one or two conditions: 172 sets, 2,924 setups a side.
Chance check: the same pipeline on mirrored trades (T9: on shuffled condition labels).

    .venv\Scripts\python -u research\tools\smc_mining.py          (data/research/smc_mining.txt and .json)
    .venv\Scripts\python -u research\tools\smc_mining.py quick    (XRP only, for a code check)
"""
from __future__ import annotations

import ctypes
import datetime as dt
import importlib.util
import itertools
import json
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


st = _load("smc_tests")
fb, smc, li, it, ms = st.fb, st.smc, st.li, st.it, st.ms
ti = _load("tournament_indicators")

M1, M5, M15, H = fb.M1, fb.M5, fb.M15, fb.H
START, CONFIRM, AUG = it.START, it.SPLIT, it.AUG  # 2022-10-01, 2024-10-01, 2026-08-01
FINAL = 1767225600000  # 2026-01-01
COINS = ("XRP", "SOL", "ETH")
MIN_STOP, TP = 1.5, 1.5

STARTS = {"T1": "internal CHoCH", "T2": "internal BOS", "T3": "swing BOS/CHoCH", "T4": "liquidity sweep",
          "T5": "order block touch", "T6": "FVG touch", "T7": "1h CRT", "T8": "4h CRT", "T9": "v4's own trade",
          "T10": "sweep > shift > FVG", "T11": "BOS > order block retest", "T12": "OTE on a 15m leg",
          "T13": "OTE on a 1h leg", "T14": "OTE on a 4h leg", "T15": "breaker retest", "T16": "turtle soup (prev day)",
          "T17": "Judas swing (Asia range)"}
CONDS = ("C1 15m swing trend with", "C2 1h swing trend with", "C3 4h swing trend with", "C4 1h internal trend with",
         "C5 4h internal trend with", "C6 1h discount/premium", "C7 4h discount/premium", "C8 in a 1h order block",
         "C9 in a 4h order block", "C10 in a 1h FVG", "C11 liquidity taken (8 candles)", "C12 engulfing",
         "C13 pin bar", "C14 displacement candle", "C15 BTC 12h >= 1% with", "C16 4h CRT with (2 candles)",
         "C17 1h OTE zone (fib 0.62-0.79)", "C18 ICT killzone")
NC = len(CONDS)
COMBOS = [()] + [(a,) for a in range(NC)] + list(itertools.combinations(range(NC), 2))
PERIODS = (("choose", START, CONFIRM), ("confirm", CONFIRM, FINAL), ("final", FINAL, 1 << 62))


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


# ---- one coin's candles and SMC values ---------------------------------------------------------------------------------

@dataclass
class Coin:
    sym: str
    m: object      # fastbt.Market
    b: object      # 15m Bars
    v: dict        # 15m SMC
    h1: object
    v1: dict
    h4: object
    v4: dict
    d1: object
    k1: np.ndarray   # the newest 1h / 4h candle closed at each 15m decision (the candle's close)
    k4: np.ndarray
    kd0: np.ndarray  # the newest day closed at each 15m candle's open (the previous day)
    crt1: np.ndarray
    crt4: np.ndarray
    atr14: np.ndarray
    fib: tuple       # the 1h leg of the last 48 candles: high, low, up (low before high)
    t0: int          # the first 1m open time
    i0: int          # the first 15m candle from START


def closed_index(htf, at: np.ndarray) -> np.ndarray:
    return np.searchsorted(htf.t + htf.step, at, side="right") - 1


def take(arr: np.ndarray, k: np.ndarray) -> np.ndarray:
    """arr[k] as floats, NaN where k < 0."""
    out = np.full(len(k), np.nan)
    ok = k >= 0
    out[ok] = arr[k[ok]]
    return out


def crt_states(x) -> np.ndarray:
    """The CRT of each pair (k-1, k): +1 when candle k swept k-1's low only and closed back inside, -1 for the high."""
    c1h, c1l = np.r_[np.nan, x.h[:-1]], np.r_[np.nan, x.l[:-1]]
    with np.errstate(invalid="ignore"):
        inside = (c1l < x.c) & (x.c < c1h)
        up, dn = x.h > c1h, x.l < c1l
    return np.where(inside & dn & ~up, 1, np.where(inside & up & ~dn, -1, 0)).astype(float)


def prepare(sym: str) -> Coin:
    m = fb.Market.of(sym)
    b = st.Bars.of(m.m15)
    v = smc.compute(b.t, b.o, b.h, b.l, b.c)
    h1, h4, d1 = st.aggregate(b, 60), st.aggregate(b, 240), st.aggregate(b, 1440)
    v1 = smc.compute(h1.t, h1.o, h1.h, h1.l, h1.c)
    v4 = smc.compute(h4.t, h4.o, h4.h, h4.l, h4.c)
    dec = b.t + M15
    w = 48
    hw, lw = np.lib.stride_tricks.sliding_window_view(h1.h, w), np.lib.stride_tricks.sliding_window_view(h1.l, w)
    fh, fl, up = np.full(len(h1.t), np.nan), np.full(len(h1.t), np.nan), np.full(len(h1.t), np.nan)
    fh[w - 1:], fl[w - 1:] = hw.max(1), lw.min(1)
    up[w - 1:] = np.where(lw.argmin(1) < hw.argmax(1), 1.0, np.where(lw.argmin(1) > hw.argmax(1), -1.0, 0.0))
    return Coin(sym, m, b, v, h1, v1, h4, v4, d1, closed_index(h1, dec), closed_index(h4, dec), closed_index(d1, b.t),
                crt_states(h1), crt_states(h4), ti.atr(b.h, b.l, b.c, 14), (fh, fl, up), int(m.m1.t[0]),
                int(np.searchsorted(b.t, START)))


# ---- trades ------------------------------------------------------------------------------------------------------------

def walk(cn: Coin, s: int, entry_time: int, price: float, stop: float):
    risk = s * (price - stop)
    tr = fb.Trade(cn.sym, "long" if s > 0 else "short", entry_time, entry_time, entry_time, price, stop,
                  target=price + s * TP * risk, entry_time=entry_time, entry_ref=price)
    fb.walk(cn.m, tr)
    return (tr.entry_time, tr.exit_time, tr.r, price, stop) if tr.status == "closed" else None


def mirror_of(cn: Coin, s: int, real):
    """The chance check: the same trade reflected (the same entry; the stop and the target at the same distances on the
    other side)."""
    if real is None:
        return None
    entry_time, _, _, price, stop = real
    return walk(cn, -s, int(entry_time), price, 2 * price - stop)


def next_open(cn: Coin, s: int, i: int, stop: float):
    """The uniform rule: a limit at the 1m open after the closed 15m candle i, filled when that minute trades through it;
    v4's minimum stop. None when skipped, not filled or still open."""
    order_time = int(cn.b.t[i]) + M15
    j = cn.m.m1.idx(order_time)
    if j is None or not math.isfinite(stop):
        return None
    price = float(cn.m.m1.cols[j, 0])
    risk = s * (price - stop)
    if risk <= 0 or risk / price * 100 < MIN_STOP:
        return None
    if not ((cn.m.m1.cols[j, 2] < price) if s > 0 else (cn.m.m1.cols[j, 1] > price)):
        return None
    return walk(cn, s, order_time, price, stop)


def resting_limit(cn: Coin, s: int, placed: int, until: int, price: float, stop: float, cancel: float | None = None):
    """A limit from `placed` to `until` (ms) that fills in the first minute trading through it, unless the price first
    trades beyond `cancel`; v4's minimum stop."""
    if not (math.isfinite(price) and math.isfinite(stop)):
        return None
    risk = s * (price - stop)
    if risk <= 0 or risk / price * 100 < MIN_STOP:
        return None
    m1 = cn.m.m1
    a, b = (placed - cn.t0) // M1, min((until - cn.t0) // M1, len(m1.t))
    if a < 0 or b <= a:
        return None
    seg = m1.cols[a:b]
    hit = (seg[:, 2] < price) if s > 0 else (seg[:, 1] > price)
    if not hit.any():
        return None
    k = int(np.argmax(hit))
    if cancel is not None and k and ((seg[:k, 1] > cancel) if s > 0 else (seg[:k, 2] < cancel)).any():
        return None
    return walk(cn, s, int(m1.t[a + k]), price, stop)


def structure_stop(cn: Coin, s: int, i: int) -> float:
    """The 15m internal pivot low (long) / high (short) when beyond the order price, else v4's 10-candle extreme."""
    level = cn.v["internal_low" if s > 0 else "internal_high"][i]
    j = cn.m.m1.idx(int(cn.b.t[i]) + M15)
    price = float(cn.m.m1.cols[j, 0]) if j is not None else float(cn.b.c[i])
    if math.isfinite(level) and s * (price - level) > 0:
        return float(level)
    lo = max(0, i - 9)
    return float(cn.b.l[lo:i + 1].min() if s > 0 else cn.b.h[lo:i + 1].max())


# ---- starts ------------------------------------------------------------------------------------------------------------

def prev(x: np.ndarray) -> np.ndarray:
    return np.r_[np.nan, x[:-1]]


def sweep_mask(cn: Coin, s: int) -> np.ndarray:
    """T4: a wick beyond a level known before the candle (internal or swing pivot, EQL/EQH, the previous day's low/high),
    a close back inside, after a close inside."""
    b, v = cn.b, cn.v
    pc = prev(b.c)
    keys = ("internal_low", "swing_low", "eql_level") if s > 0 else ("internal_high", "swing_high", "eqh_level")
    levels = [prev(v[k]) for k in keys] + [take(cn.d1.l if s > 0 else cn.d1.h, cn.kd0)]
    hit = np.zeros(len(b.t), bool)
    with np.errstate(invalid="ignore"):
        for lv in levels:
            hit |= ((b.l < lv) & (b.c > lv) & (pc > lv)) if s > 0 else ((b.h > lv) & (b.c < lv) & (pc < lv))
    return hit


def zone_touch(cn: Coin, s: int, tops: list, bottoms: list, close_outside: bool) -> np.ndarray:
    """The first touch of a zone known before the candle (the previous candle stayed away), without breaking it."""
    b = cn.b
    pl, ph = prev(b.l), prev(b.h)
    hit = np.zeros(len(b.t), bool)
    with np.errstate(invalid="ignore"):
        for top, bot in zip(tops, bottoms):
            top, bot = prev(top), prev(bot)
            if s > 0:
                hit |= (b.l <= top) & (b.l >= bot) & (pl > top) & ((b.c > top) if close_outside else True)
            else:
                hit |= (b.h >= bot) & (b.h <= top) & (ph < bot) & ((b.c < bot) if close_outside else True)
    return hit


def t10_orders(cn: Coin, s: int, sweeps: np.ndarray) -> list:
    """Sweep, then an internal break the trade's way within 12 candles, then a new FVG of the trade's side within 3 more:
    a limit at the gap's near edge for 12 candles, the stop at the extreme since the sweep."""
    v, b = cn.v, cn.b
    ie = v["internal_event"]
    made = v["bull_fvg_created" if s > 0 else "bear_fvg_created"]
    edge = v["bull_fvg_top"] if s > 0 else v["bear_fvg_bottom"]
    n, out, seen = len(b.t), [], set()
    for a in np.nonzero(sweeps)[0]:
        brk = next((k for k in range(a, min(a + 13, n)) if ie[k] * s > 0), None)
        if brk is None:
            continue
        d = next((k for k in range(brk, min(brk + 4, n)) if made[k] > a), None)
        if d is None or d in seen:
            continue
        seen.add(d)
        stop = b.l[a:d + 1].min() if s > 0 else b.h[a:d + 1].max()
        placed = int(b.t[d]) + M15
        out.append((d, placed, placed + 12 * M15, float(edge[d]), float(stop), None))
    return out


def t11_orders(cn: Coin, s: int) -> list:
    """An internal or swing BOS the trade's way that stores an order block: a limit at its near edge for 24 candles,
    the stop at its far edge."""
    v, b = cn.v, cn.b
    tag = "bull" if s > 0 else "bear"
    out, seen = [], set()
    for kind, ev in (("swing", v["swing_event"]), ("int", v["internal_event"])):
        made = v[f"{kind}_{tag}_ob_created"]
        for k in np.nonzero(ev == s)[0]:
            if made[k] != k or k in seen:
                continue
            seen.add(k)
            top, bot = v[f"{kind}_{tag}_ob_top"][k], v[f"{kind}_{tag}_ob_bottom"][k]
            price, stop = (top, bot) if s > 0 else (bot, top)
            placed = int(b.t[k]) + M15
            out.append((k, placed, placed + 24 * M15, float(price), float(stop), None))
    return out


def ote_orders(cn: Coin, s: int, x, vx: dict) -> list:
    """A new internal pivot high (long) confirmed while the internal trend is up: a limit at the 0.705 retracement of the
    leg from the internal low, the stop at that low, cancelled if the price goes above the high first; for 24 candles of
    the leg's timeframe. Skipped when the price already reached 0.705 before the pivot was confirmed (5 candles)."""
    hi, lo, trend = vx["internal_high"], vx["internal_low"], vx["internal_trend"]
    piv = hi if s > 0 else lo
    pp = prev(piv)
    with np.errstate(invalid="ignore"):
        new = np.isfinite(piv) & ~(piv == pp) & (trend == s)
    out = []
    for k in np.nonzero(new)[0]:
        top, bot = hi[k], lo[k]
        if not (math.isfinite(top) and math.isfinite(bot) and top > bot):
            continue
        leg = top - bot
        price = top - 0.705 * leg if s > 0 else bot + 0.705 * leg
        stop, cancel = (bot, top) if s > 0 else (top, bot)
        a = max(0, k - 4)
        if (x.l[a:k + 1].min() <= price) if s > 0 else (x.h[a:k + 1].max() >= price):
            continue
        placed = int(x.t[k]) + x.step
        i = cn.b.idx(placed - M15)
        if i is None:
            continue
        out.append((i, placed, placed + 24 * x.step, float(price), float(stop), float(cancel)))
    return out


def t15_orders(cn: Coin, s: int) -> list:
    """A breaker: an order block of the other side broken by a close beyond it; a limit at its near edge for 24 candles,
    the stop at its far edge."""
    v, b = cn.v, cn.b
    other = "bear" if s > 0 else "bull"
    out, seen = [], set()
    for kind in ("swing", "int"):
        top, bot = v[f"{kind}_{other}_ob_broken_top"], v[f"{kind}_{other}_ob_broken_bottom"]
        for k in np.nonzero(np.isfinite(top))[0]:
            if k in seen or not ((b.c[k] > top[k]) if s > 0 else (b.c[k] < bot[k])):
                continue
            seen.add(k)
            price, stop = (top[k], bot[k]) if s > 0 else (bot[k], top[k])
            placed = int(b.t[k]) + M15
            out.append((k, placed, placed + 24 * M15, float(price), float(stop), None))
    return out


def judas_events(cn: Coin, s: int) -> list:
    """The Asian range 00:00-06:00 UTC; the first 06:00-11:00 candle that wicks beyond it and closes back inside, with no
    earlier close beyond it in the window. Returns (candle, stop at the window's extreme)."""
    b = cn.b
    day, hour = b.t // (24 * H), (b.t // H) % 24
    starts = np.r_[0, np.nonzero(np.diff(day))[0] + 1]
    ends = np.r_[starts[1:], len(b.t)]
    out = []
    for a, e in zip(starts, ends):
        if e - a != 96:
            continue
        asia = slice(a, a + 24)
        lv = b.l[asia].min() if s > 0 else b.h[asia].max()
        w0 = a + 24
        for i in range(w0, a + 44):
            if (b.c[i] < lv) if s > 0 else (b.c[i] > lv):
                break
            if (b.l[i] < lv) if s > 0 else (b.h[i] > lv):
                stop = b.l[w0:i + 1].min() if s > 0 else b.h[w0:i + 1].max()
                out.append((i, float(stop)))
                break
    return out


def starts(cn: Coin, s: int) -> dict:
    """{start: [(15m candle, real trade, mirrored trade)]}; a trade is (entry, exit, R, price, stop) or None."""
    b, v = cn.b, cn.v
    out = {}

    def rows(events) -> list:
        return [(i, real, mirror_of(cn, s, real)) for i, real in events]

    def uniform(mask, stop_of) -> list:
        return rows((i, next_open(cn, s, i, stop_of(i))) for i in np.nonzero(mask)[0] if i >= cn.i0)

    def limits(orders) -> list:
        return rows((i, resting_limit(cn, s, placed, until, price, stop, cancel))
                    for i, placed, until, price, stop, cancel in orders if i >= cn.i0)

    struct = lambda i: structure_stop(cn, s, i)
    wick = lambda i: float(b.l[i] if s > 0 else b.h[i])
    ie, se = v["internal_event"], v["swing_event"]
    out["T1"] = uniform(ie == 2 * s, struct)
    out["T2"] = uniform(ie == s, struct)
    out["T3"] = uniform((se == s) | (se == 2 * s), struct)
    sw = sweep_mask(cn, s)
    out["T4"] = uniform(sw, wick)
    tag = "bull" if s > 0 else "bear"
    out["T5"] = uniform(zone_touch(cn, s, [v[f"{k}_{tag}_ob_top"] for k in ("int", "swing")],
                                   [v[f"{k}_{tag}_ob_bottom"] for k in ("int", "swing")], True), struct)
    out["T6"] = uniform(zone_touch(cn, s, [v[f"{tag}_fvg_top"]], [v[f"{tag}_fvg_bottom"]], False), struct)
    for name, x, k, crt in (("T7", cn.h1, cn.k1, cn.crt1), ("T8", cn.h4, cn.k4, cn.crt4)):
        kk = np.maximum(k, 0)
        mask = (k >= 0) & (x.t[kk] + x.step == b.t + M15) & (take(crt, k) == s)
        out[name] = uniform(mask, lambda i, x=x, k=k: float(x.l[k[i]] if s > 0 else x.h[k[i]]))
    out["T10"] = limits(t10_orders(cn, s, sw))
    out["T11"] = limits(t11_orders(cn, s))
    out["T12"] = limits(ote_orders(cn, s, cn.b, cn.v))
    out["T13"] = limits(ote_orders(cn, s, cn.h1, cn.v1))
    out["T14"] = limits(ote_orders(cn, s, cn.h4, cn.v4))
    out["T15"] = limits(t15_orders(cn, s))
    pd_level = take(cn.d1.l if s > 0 else cn.d1.h, cn.kd0)
    pc = prev(b.c)
    with np.errstate(invalid="ignore"):
        turtle = ((b.l < pd_level) & (b.c > pd_level) & (pc > pd_level)) if s > 0 else \
                 ((b.h > pd_level) & (b.c < pd_level) & (pc < pd_level))
    out["T16"] = uniform(turtle, wick)
    out["T17"] = rows((i, next_open(cn, s, i, stop)) for i, stop in judas_events(cn, s) if i >= cn.i0)
    return out


# ---- conditions --------------------------------------------------------------------------------------------------------

def rolling_any(x: np.ndarray, n: int) -> np.ndarray:
    cs = np.r_[0, np.cumsum(x.astype(np.int64))]
    k = np.arange(len(x)) + 1
    return (cs[k] - cs[np.maximum(0, k - n)]) > 0


def btc_change_at(btc5, at: np.ndarray) -> np.ndarray:
    """fastbt.btc_change for many decision times: the newest 5m close (at most 15 minutes old) against 12 h before."""
    t, close = btc5.t, btc5.cols[:, 1]

    def close_at(x):
        k = np.searchsorted(t + M5, x, side="right") - 1
        kk = np.clip(k, 0, len(t) - 1)
        ok = (k >= 0) & (t[kk] + M5 + M15 > x)
        return np.where(ok, close[kk], np.nan)

    return close_at(at) / close_at(at - 12 * H) - 1


def ny_hour(t: np.ndarray) -> np.ndarray:
    """The hour in New York (US daylight saving time: the second Sunday of March 07:00 UTC to the first Sunday of
    November 06:00 UTC)."""
    off = np.full(len(t), -5, dtype=np.int64)
    for y in range(2022, 2028):
        mar1, nov1 = dt.date(y, 3, 1), dt.date(y, 11, 1)
        a = mar1 + dt.timedelta(days=(6 - mar1.weekday()) % 7 + 7)
        e = nov1 + dt.timedelta(days=(6 - nov1.weekday()) % 7)
        ams = int(dt.datetime(a.year, a.month, a.day, 7, tzinfo=dt.timezone.utc).timestamp() * 1000)
        ems = int(dt.datetime(e.year, e.month, e.day, 6, tzinfo=dt.timezone.utc).timestamp() * 1000)
        off[(t >= ams) & (t < ems)] = -4
    return (t // H + off) % 24


def conditions(cn: Coin, s: int, btc5) -> np.ndarray:
    """(15m candles, 18) yes/no, from closed candles only."""
    b, v, v1, v4 = cn.b, cn.v, cn.v1, cn.v4
    o, h, l, c = b.o, b.h, b.l, b.c
    k1, k4 = cn.k1, cn.k4
    C = np.zeros((len(c), NC), bool)
    tag = "bull" if s > 0 else "bear"
    with np.errstate(invalid="ignore", divide="ignore"):
        C[:, 0] = v["swing_trend"] == s
        C[:, 1] = take(v1["swing_trend"], k1) == s
        C[:, 2] = take(v4["swing_trend"], k4) == s
        C[:, 3] = take(v1["internal_trend"], k1) == s
        C[:, 4] = take(v4["internal_trend"], k4) == s
        for col, vx, k in ((5, v1, k1), (6, v4, k4)):
            top, bot = take(vx["trail_top"], k), take(vx["trail_bottom"], k)
            pdz = (c - bot) / (top - bot)
            C[:, col] = (pdz < 0.5) if s > 0 else (pdz > 0.5)
        for col, vx, k in ((7, v1, k1), (8, v4, k4)):
            for kind in ("int", "swing"):
                top, bot = take(vx[f"{kind}_{tag}_ob_top"], k), take(vx[f"{kind}_{tag}_ob_bottom"], k)
                C[:, col] |= (l <= top) & (h >= bot)
        top, bot = take(v1[f"{tag}_fvg_top"], k1), take(v1[f"{tag}_fvg_bottom"], k1)
        C[:, 9] = (l <= top) & (h >= bot)
        pdl, pdh = take(cn.d1.l, cn.kd0), take(cn.d1.h, cn.kd0)
        took = np.zeros(len(c), bool)
        for lv in ((prev(v["eql_level"]), pdl) if s > 0 else (prev(v["eqh_level"]), pdh)):
            took |= ((l < lv) & (prev(l) >= lv)) if s > 0 else ((h > lv) & (prev(h) <= lv))  # a fresh sweep of the level
        C[:, 10] = rolling_any(took, 8)
        po, pc = prev(o), prev(c)
        body = np.abs(c - o)
        lower, upper = np.minimum(o, c) - l, h - np.maximum(o, c)
        if s > 0:
            C[:, 11] = (c > o) & (pc < po) & (c >= po) & (o <= pc)
            C[:, 12] = (lower > 0) & (lower >= 2 * body) & (lower >= 2 * upper)
        else:
            C[:, 11] = (c < o) & (pc > po) & (c <= po) & (o >= pc)
            C[:, 12] = (upper > 0) & (upper >= 2 * body) & (upper >= 2 * lower)
        C[:, 13] = s * (c - o) >= 1.5 * cn.atr14
        C[:, 14] = s * btc_change_at(btc5, b.t + M15) >= 0.01
        C[:, 15] = (take(cn.crt4, k4) == s) | (take(cn.crt4, k4 - 1) == s)
        fh, fl, up = (take(x, k1) for x in cn.fib)
        retr = ((fh - c) if s > 0 else (c - fl)) / (fh - fl)
        C[:, 16] = (up == s) & (retr >= 0.62) & (retr <= 0.79)
        hr = ny_hour(b.t)
        C[:, 17] = ((hr >= 2) & (hr < 5)) | ((hr >= 7) & (hr < 11))
    return C


# ---- the search --------------------------------------------------------------------------------------------------------

@dataclass
class Book:
    """The starts of one type and side over all coins: the coin, the conditions, and the real and mirrored trades
    (entry, exit, R; NaN = no trade)."""
    coin: np.ndarray
    cond: np.ndarray
    real: np.ndarray
    mirror: np.ndarray


def book_of(rows: list) -> Book:
    def arr(trades):
        return np.array([x[:3] if x is not None else (np.nan, np.nan, np.nan) for x in trades], dtype=float).reshape(-1, 3)
    return Book(np.array([r[0] for r in rows], dtype=np.int64),
                np.array([r[1] for r in rows], dtype=bool).reshape(-1, NC),
                arr([r[2] for r in rows]), arr([r[3] for r in rows]))


def stats_of(entry: np.ndarray, r: np.ndarray) -> dict:
    out = {}
    for name, a, b in PERIODS:
        x = r[(entry >= a) & (entry < b)]
        neg = -x[x < 0].sum()
        out[name] = (int(len(x)), float(x.mean()) if len(x) else 0.0,
                     float(x[x > 0].sum() / neg) if neg > 0 else (9.9 if len(x) else 0.0))
    return out


def one_at_a_time(coin: list, entry: list, exit_: list, mask: np.ndarray) -> np.ndarray:
    """In entry order per coin: a start while the setup's previous trade on the coin is open is ignored."""
    keep = np.zeros(len(mask), bool)
    last_coin, last_exit = -1, -1.0
    for j in np.flatnonzero(mask).tolist():
        if coin[j] != last_coin:
            last_coin, last_exit = coin[j], -1.0
        if entry[j] >= last_exit:
            keep[j] = True
            last_exit = exit_[j]
    return keep


class Sorted:
    """One book's trades (real or mirror) in coin and entry order, for fast setup evaluation."""

    def __init__(self, book: Book, which: str, cond: np.ndarray | None = None):
        e = book.real if which == "real" else book.mirror
        idx = np.nonzero(np.isfinite(e[:, 2]))[0]
        self.order = idx[np.lexsort((e[idx, 0], book.coin[idx]))]
        self.coin = book.coin[self.order]
        self.entry, self.exit, self.r = e[self.order, 0], e[self.order, 1], e[self.order, 2]
        self.cond = (book.cond if cond is None else cond)[self.order]
        self._lists = (self.coin.tolist(), self.entry.tolist(), self.exit.tolist())

    def mask(self, combo: tuple) -> np.ndarray:
        m = np.ones(len(self.order), bool)
        for c in combo:
            m &= self.cond[:, c]
        return m

    def keep(self, combo: tuple, dedupe: bool = True) -> np.ndarray:
        m = self.mask(combo)
        return one_at_a_time(*self._lists, m) if dedupe else m

    def stats(self, combo: tuple, dedupe: bool = True) -> dict:
        k = self.keep(combo, dedupe)
        return stats_of(self.entry[k], self.r[k])


def stage(s: dict, rest: dict | None = None) -> int:
    """The pass rule of the plan: 1 = chosen on 2022-10..2024-09, 2 = confirmed on 2024-10..2025-12, 3 = 2026 too.
    With `rest` (T9): the condition's trades must also beat the rest of v4's trades in each period."""
    c, f, z = s["choose"], s["confirm"], s["final"]
    better = (lambda p: rest is None or s[p][1] > rest[p][1])
    if not (c[0] >= 150 and c[1] >= 0.10 and c[2] >= 1.2 and better("choose")):
        return 0
    if not (f[0] >= 60 and f[1] >= 0.05 and f[2] >= 1.1 and better("confirm")):
        return 1
    if not (z[0] > 0 and z[1] > 0 and better("final")):
        return 2
    return 3


class Light:
    """A closed trade for it.account."""
    __slots__ = ("symbol", "side", "entry_time", "exit_time", "r")

    def __init__(self, symbol, side, entry_time, exit_time, r):
        self.symbol, self.side, self.entry_time, self.exit_time, self.r = symbol, side, entry_time, exit_time, r


def name_of(combo: tuple) -> str:
    return " + ".join(CONDS[c].split(" ", 1)[0] for c in combo) or "alone"


def fmt(x: tuple) -> str:
    return f"{x[0]:5d} {x[1]:+.3f}R PF {x[2]:4.2f}" if x[0] else "    0              "


def main() -> None:
    quick = "quick" in sys.argv
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    coins = COINS[:1] if quick else COINS
    rows = {(name, s): [] for name in STARTS for s in (1, -1)}
    v4_4y, v4_tv = [], []          # v4's taken trades (fastbt.Trade): 4 years on Python flags, since Aug on TradingView's
    v4_cond = {}                   # id(trade) -> the condition row for its side
    for ci, sym in enumerate(coins):
        cn = prepare(sym)
        log(f"{sym}: SMC on 15m/1h/4h ready ({time.monotonic() - t0:.0f} s)")
        cond = {s: conditions(cn, s, btc5) for s in (1, -1)}
        for s in (1, -1):
            for name, events in starts(cn, s).items():
                rows[(name, s)] += [(ci, cond[s][i], real, mirror) for i, real, mirror in events]
            log(f"{sym} {'long' if s > 0 else 'short'}: starts done ({time.monotonic() - t0:.0f} s)")
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(cn.m.m15.t, cn.m.m15.cols)], with_zerolag=False)
        flags = {"4y": (np.array([x["qtrend"]["buy"] == 1 for x in vals]), np.array([x["qtrend"]["sell"] == 1 for x in vals]),
                        np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)),
                 "tv": ms.tv_flags(sym, cn.m.m15.t)}
        del vals
        for which, (lg, sh, kl) in flags.items():
            for t in fb.run(cn.m, btc5, lg, sh, kl, start=START if which == "4y" else AUG):
                if t.status != "closed" or not t.taken:
                    continue
                i = cn.m.m15.idx(t.confirm_time)
                v4_cond[id(t)] = cond[t.sign][i]
                (v4_4y if which == "4y" else v4_tv).append(t)
                if which == "4y":
                    rows[("T9", t.sign)].append((ci, cond[t.sign][i], (t.entry_time, t.exit_time, t.r), None))
        log(f"{sym}: v4 {len(v4_4y)} / {len(v4_tv)} trades ({time.monotonic() - t0:.0f} s)")
        del cn, cond

    books = {key: book_of(r) for key, r in rows.items()}
    del rows
    log(f"books ready ({time.monotonic() - t0:.0f} s)")

    # every setup, real and mirrored (T9: shuffled condition labels, 5 times, and against the rest of v4)
    results = {}
    rng = np.random.default_rng(13)
    for (name, s), book in books.items():
        if name == "T9":
            real = Sorted(book, "real")
            res = {}
            for combo in COMBOS:
                m = real.mask(combo)
                sub, rest = stats_of(real.entry[m], real.r[m]), stats_of(real.entry[~m], real.r[~m])
                res[combo] = {"real": sub, "rest": rest, "stage": stage(sub, rest), "chance": []}
            for _ in range(5):
                perm = np.empty_like(book.cond)
                for ci in np.unique(book.coin):
                    at = np.nonzero(book.coin == ci)[0]
                    perm[at] = book.cond[rng.permutation(at)]
                fake = Sorted(book, "real", perm)
                for combo in COMBOS:
                    m = fake.mask(combo)
                    sub, rest = stats_of(fake.entry[m], fake.r[m]), stats_of(fake.entry[~m], fake.r[~m])
                    res[combo]["chance"].append(stage(sub, rest))
        else:
            real, mirror = Sorted(book, "real"), Sorted(book, "mirror")
            res = {}
            for combo in COMBOS:
                a, b = real.stats(combo), mirror.stats(combo)
                res[combo] = {"real": a, "mirror": b, "stage": stage(a), "chance": [stage(b)]}
        results[(name, s)] = res
        log(f"{name} {'long' if s > 0 else 'short'}: {sum(r['stage'] == 3 for r in res.values())} pass"
            f" ({time.monotonic() - t0:.0f} s)")

    # ---- the report ----------------------------------------------------------------------------------------------------
    side_name = {1: "long", -1: "short"}
    lines = ["SMC setup mining, 2026-11-13 (plan: research/notes/2026-11-10-smc-setup-mining-plan.md + addendum)",
             f"coins {', '.join(coins)}; choose 2022-10..2024-09, confirm 2024-10..2025-12, final 2026-01..now",
             "", "== 1. Every start alone (real | mirrored = the same moments traded the other way)",
             f"{'':34} {'choose: n R PF':24} {'confirm':24} {'final':24} | mirror choose / confirm / final R"]
    for name, title in STARTS.items():
        for s in (1, -1):
            r = results[(name, s)][()]
            mirror = (" | " + " / ".join(f"{r['mirror'][p][1]:+.3f}" for p in ("choose", "confirm", "final"))
                      if "mirror" in r else " | (v4 itself)")
            lines.append(f"{name:3} {title[:22]:22} {side_name[s]:5}  " +
                         " ".join(f"{fmt(r['real'][p]):24}" for p in ("choose", "confirm", "final")) + mirror)

    lines += ["", "== 2. How many setups pass each step (real vs chance)",
              f"{'':28} {'chosen':>14} {'confirmed':>14} {'all three':>14}   (chance: mirror, T9 shuffled labels)"]
    tot = {"real": [0, 0, 0], "chance": [0.0, 0.0, 0.0]}
    for (name, s), res in results.items():
        real = [sum(r["stage"] >= k for r in res.values()) for k in (1, 2, 3)]
        n_ch = len(next(iter(res.values()))["chance"])
        chance = [sum(sum(x >= k for x in r["chance"]) for r in res.values()) / n_ch for k in (1, 2, 3)]
        for k in range(3):
            tot["real"][k] += real[k]
            tot["chance"][k] += chance[k]
        lines.append(f"{name:3} {STARTS[name][:17]:17} {side_name[s]:5} " +
                     " ".join(f"{real[k]:6d} ({chance[k]:5.1f})" for k in range(3)))
    lines.append(f"{'total':28} " + " ".join(f"{tot['real'][k]:6d} ({tot['chance'][k]:5.1f})" for k in range(3)))

    passing = [(name, s, combo, r) for (name, s), res in results.items() for combo, r in res.items() if r["stage"] == 3]
    lines += ["", f"== 3. Setups that pass all three steps: {len(passing)}"]
    for name, s, combo, r in sorted(passing, key=lambda x: -x[3]["real"]["confirm"][1]):
        lines.append(f"{name:3} {side_name[s]:5} {name_of(combo):12} " +
                     " ".join(f"{fmt(r['real'][p]):24}" for p in ("choose", "confirm", "final")) +
                     (f" | rest of v4 " + " / ".join(f"{r['rest'][p][1]:+.3f}" for p in ("choose", "confirm", "final"))
                      if "rest" in r else ""))

    # the best of 2022-24 (descriptive): how they did afterwards
    cands = [(name, s, combo, r) for (name, s), res in results.items() if name != "T9"
             for combo, r in res.items() if r["real"]["choose"][0] >= 150]
    cands.sort(key=lambda x: -x[3]["real"]["choose"][1])
    lines += ["", "== 4. The 15 best SMC setups of 2022-24 (>= 150 trades), and what they did afterwards (descriptive)"]
    for name, s, combo, r in cands[:15]:
        lines.append(f"{name:3} {side_name[s]:5} {name_of(combo):12} " +
                     " ".join(f"{fmt(r['real'][p]):24}" for p in ("choose", "confirm", "final")) +
                     f" | mirror {r['mirror']['choose'][1]:+.3f} / {r['mirror']['confirm'][1]:+.3f}")

    # SMC conditions on v4's trades (T9), one condition at a time (descriptive)
    lines += ["", "== 5. v4's trades with each condition vs the rest of v4 (R a trade; choose / confirm / final)"]
    for s in (1, -1):
        res = results[("T9", s)]
        lines.append(f"{side_name[s]}: v4 alone " + " / ".join(fmt(res[()]['real'][p]) for p in ("choose", "confirm", "final")))
        for c in range(NC):
            r = res[(c,)]
            lines.append(f"   {CONDS[c][:32]:32} " + "  ".join(
                f"{r['real'][p][0]:4d} {r['real'][p][1]:+.3f} vs {r['rest'][p][1]:+.3f}" for p in ("choose", "confirm", "final")))

    # ---- the accounts: SMC alone, with v4, both together ---------------------------------------------------------------
    def setup_trades(name, s, combo) -> list:
        srt = Sorted(books[(name, s)], "real")
        k = srt.keep(combo, dedupe=name != "T9")
        return [Light(coins[int(co)], side_name[s], int(e), int(x), float(r))
                for co, e, x, r in zip(srt.coin[k], srt.entry[k], srt.exit[k], srt.r[k])]

    def acc(trades, a=START, b=1 << 62) -> tuple:
        return it.account([t for t in trades if a <= t.entry_time < b])

    def acc_line(label, trades, v4_base, v4_aug) -> str:
        whole, h1, h2 = acc(trades), acc(trades, START, CONFIRM), acc(trades, CONFIRM)
        both, b1, b2 = acc(v4_base + trades), acc(v4_base + trades, START, CONFIRM), acc(v4_base + trades, CONFIRM)
        aug_alone, aug_both = acc(trades, AUG), acc(v4_aug + [t for t in trades if t.entry_time >= AUG])
        return (f"{label:30} alone ${whole[0]:,.0f} (DD {whole[1]:.0%}) halves ${h1[0]:,.0f} / ${h2[0]:,.0f}, since Aug"
                f" ${aug_alone[0]:,.0f} | with v4 ${both[0]:,.0f} (DD {both[1]:.0%}) halves ${b1[0]:,.0f} / ${b2[0]:,.0f},"
                f" since Aug ${aug_both[0]:,.0f}")

    base, base1, base2, base_aug = acc(v4_4y), acc(v4_4y, START, CONFIRM), acc(v4_4y, CONFIRM), acc(v4_tv, AUG)
    lines += ["", "== 6. Accounts ($150, the user's rules, flat 2%; since Aug: v4 on TradingView flags)",
              f"{'v4 alone':30} ${base[0]:,.0f} (DD {base[1]:.0%}) halves ${base1[0]:,.0f} / ${base2[0]:,.0f},"
              f" since Aug ${base_aug[0]:,.0f}"]
    verdict = []
    for name, s, combo, r in passing:
        label = f"{name} {side_name[s]} {name_of(combo)}"
        if name == "T9":
            flag = lambda t, combo=combo: all(v4_cond[id(t)][c] for c in combo)
            tier4 = st.account_var(v4_4y, lambda t: 0.03 if flag(t) else 0.02)
            tier_h = [st.account_var([t for t in v4_4y if a <= t.entry_time < b], lambda t: 0.03 if flag(t) else 0.02)
                      for a, b in ((START, CONFIRM), (CONFIRM, 1 << 62))]
            tier_aug = st.account_var([t for t in v4_tv if t.entry_time >= AUG], lambda t: 0.03 if flag(t) else 0.02)
            filt = [acc([t for t in v4_4y if flag(t)]), acc([t for t in v4_tv if flag(t)], AUG)]
            ok_tier = (tier4[0] > base[0] and tier4[1] <= base[1] + 0.05 and tier_h[0][0] > base1[0]
                       and tier_h[1][0] > base2[0] and tier_aug[0] >= base_aug[0])
            ok_filter = filt[0][0] > base[0] and filt[0][1] <= base[1] + 0.05 and filt[1][0] >= base_aug[0]
            lines.append(f"{label:30} tier A 3%: ${tier4[0]:,.0f} (DD {tier4[1]:.0%}) halves ${tier_h[0][0]:,.0f} /"
                         f" ${tier_h[1][0]:,.0f}, since Aug ${tier_aug[0]:,.0f} | filter: ${filt[0][0]:,.0f}"
                         f" (DD {filt[0][1]:.0%}), since Aug ${filt[1][0]:,.0f}")
            verdict.append(f"   {label}: tier {'PASSES' if ok_tier else 'fails'}, filter {'PASSES' if ok_filter else 'fails'}")
        else:
            trades = setup_trades(name, s, combo)
            lines.append(acc_line(label, trades, v4_4y, v4_tv))
            both, b1, b2 = acc(v4_4y + trades), acc(v4_4y + trades, START, CONFIRM), acc(v4_4y + trades, CONFIRM)
            aug_both = acc(v4_tv + [t for t in trades if t.entry_time >= AUG], AUG)
            ok = (both[0] > base[0] and both[1] <= base[1] + 0.05 and b1[0] > base1[0] and b2[0] > base2[0]
                  and aug_both[0] >= base_aug[0])
            verdict.append(f"   {label}: together with v4 {'PASSES' if ok else 'fails'}")
    lines += verdict or ["   (no setup passed, so no account test)"]

    # descriptive: the 3 best of 2022-24 traded from 2024-10 on, alone and together with v4
    top3 = cands[:3]
    picked = list({(t.symbol, t.side, t.entry_time): t for name, s, combo, _ in top3
                   for t in setup_trades(name, s, combo) if t.entry_time >= CONFIRM}.values())  # one trade per moment
    v4_after = [t for t in v4_4y if t.entry_time >= CONFIRM]
    alone, both, v4a = acc(picked, CONFIRM), acc(v4_after + picked, CONFIRM), acc(v4_after, CONFIRM)
    aug_alone = acc([t for t in picked if t.entry_time >= AUG], AUG)
    aug_both = acc(v4_tv + [t for t in picked if t.entry_time >= AUG], AUG)
    lines += ["", "== 7. Descriptive: the 3 best setups of 2022-24 (section 4) traded from 2024-10 on",
              "   " + "; ".join(f"{n} {side_name[s]} {name_of(c)}" for n, s, c, _ in top3),
              f"   alone ${alone[0]:,.0f} (DD {alone[1]:.0%}) | v4 alone ${v4a[0]:,.0f} (DD {v4a[1]:.0%}) |"
              f" together ${both[0]:,.0f} (DD {both[1]:.0%})",
              f"   since Aug: alone ${aug_alone[0]:,.0f} | v4 alone ${base_aug[0]:,.0f} | together ${aug_both[0]:,.0f}"]

    # descriptive: every start alone (long and short together) as its own account, and together with v4
    lines += ["", "== 8. Descriptive: each start alone, long and short together, as an account (4 years / since Aug)"]
    for name, title in STARTS.items():
        if name == "T9":
            continue
        trades = setup_trades(name, 1, ()) + setup_trades(name, -1, ())
        lines.append(acc_line(f"{name} {title[:25]}", trades, v4_4y, v4_tv))
    lines += ["", f"{time.monotonic() - t0:.0f} s"]
    text = "\n".join(lines)
    print(text)
    tag = "_quick" if quick else ""
    (ROOT / "data" / "research" / f"smc_mining{tag}.txt").write_text(text + "\n", encoding="utf-8")
    dump = {f"{name}|{side_name[s]}|{name_of(combo)}": r for (name, s), res in results.items() for combo, r in res.items()}
    (ROOT / "data" / "research" / f"smc_mining{tag}.json").write_text(json.dumps(dump), encoding="utf-8")


if __name__ == "__main__":
    main()
