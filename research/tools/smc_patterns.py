r"""SMC location + pattern trigger, on higher and lower timeframes (2026-11-13). The plan and the judging were fixed
before any result: research/notes/2026-11-13-smc-patterns-plan.md.

- **Where:** the higher timeframe's SMC (an order block, an FVG, discount, a swept low, the trend, a key level).
- **When:** a candle formation, a chart pattern or a structure pattern on the lower timeframe.
- **Pairs:** 4h>15m, 1h>15m, 4h>1h, 1d>4h.
- **Fills and exits:** as fastbt (v4's costs, 1.5R).
- **Chance checks:** the reflected trades, and the same trades moved to a random moment 1-30 days away.
- **Also:** the walk-forward test of trading the setups that worked in the last 12 months.

    .venv\Scripts\python -u research\tools\smc_patterns.py          (data/research/smc_patterns.txt and .json)
    .venv\Scripts\python -u research\tools\smc_patterns.py quick    (XRP only, for a code check)
"""
from __future__ import annotations

import calendar
import ctypes
import importlib.util
import json
import math
import sys
import time
import zlib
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


sm = _load("smc_mining")
st, fb, smc, li, it, ms = sm.st, sm.fb, sm.smc, sm.li, sm.it, sm.ms
pt = _load("patterns_test")
pm = _load("patterns_more")

M1, M15, H = fb.M1, fb.M15, fb.H
START, SPLIT, AUG = it.START, it.SPLIT, it.AUG  # 2022-10-01, 2024-10-01, 2026-08-01
END = 1 << 62


def ms_of(day: str) -> int:
    return calendar.timegm(time.strptime(day, "%Y-%m-%d")) * 1000


LAST12 = ms_of("2025-11-01")
PERIODS = {"H1": (START, SPLIT), "H2": (SPLIT, END), "L12": (LAST12, END),
           "Y1": (START, ms_of("2023-10-01")), "Y2": (ms_of("2023-10-01"), SPLIT),
           "Y3": (SPLIT, ms_of("2025-10-01")), "Y4": (ms_of("2025-10-01"), END)}
WF_START = ms_of("2023-10-01")
WF_SPLIT = ms_of("2025-04-01")
COINS = ("XRP", "SOL", "ETH")
PAIRS = (("4h", "15m"), ("1h", "15m"), ("4h", "1h"), ("1d", "4h"))
HOLD = {"15m": 72 * H, "1h": 72 * H, "4h": 96 * H}
FLOOR, MIN_STOP, TP = 0.3, 1.5, 1.5
FRAMES = (3, 5, 8)
LOCS = ("L0 none", "Z1 in HTF order block", "Z2 in HTF FVG", "Z3 HTF discount/premium", "Z4 HTF sweep (3 candles)",
        "Z5 HTF trend with", "Z6 at HTF key level", "Z7 any point of interest")

CANDLES = {  # bullish names, bearish names (patterns_test.py / patterns_more.py)
    "K1 engulfing": ({"bullish engulfing"}, {"bearish engulfing"}),
    "K2 pin bar": ({"hammer", "dragonfly doji"}, {"shooting star", "gravestone doji"}),
    "K3 star": ({"morning star", "morning doji star", "bullish abandoned baby"},
                {"evening star", "evening doji star", "bearish abandoned baby"}),
    "K4 piercing/kicker": ({"piercing line", "bullish kicker", "bullish counterattack"},
                           {"dark cloud cover", "bearish kicker", "bearish counterattack"}),
    "K5 harami": ({"bullish harami", "bullish harami cross", "three inside up"},
                  {"bearish harami", "bearish harami cross", "three inside down"}),
    "K6 tweezer": ({"tweezer bottom", "matching low"}, {"tweezer top", "matching high"}),
    "K7 soldiers/outside": ({"three white soldiers", "three outside up"}, {"three black crows", "three outside down"}),
    "K8 marubozu": ({"bullish marubozu"}, {"bearish marubozu"}),
}
CHARTS = {
    "C1 double": ({"double bottom"}, {"double top"}),
    "C2 head & shoulders": ({"inverse head and shoulders"}, {"head and shoulders"}),
    "C3 triple": ({"triple bottom"}, {"triple top"}),
    "C4 wedge": ({"falling wedge, break up", "rising wedge, break up"},
                 {"rising wedge, break down", "falling wedge, break down"}),
    "C5 flag": ({"bull flag"}, {"bear flag"}),
    "C6 triangle/range": ({"ascending triangle, break up", "descending triangle, break up", "symmetrical triangle, break up",
                           "rectangle, break up"},
                          {"ascending triangle, break down", "descending triangle, break down",
                           "symmetrical triangle, break down", "rectangle, break down"}),
}


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


# ---- candles and SMC of every timeframe --------------------------------------------------------------------------------

@dataclass
class Frame:
    b: object       # Bars (open time, o, h, l, c)
    v: dict         # SMC values (smc_port, the user's settings)
    atr: np.ndarray


def load_coin(sym: str):
    m = fb.Market.of(sym)
    b15 = st.Bars.of(m.m15)
    bars = {"15m": b15, "1h": st.aggregate(b15, 60), "4h": st.aggregate(b15, 240), "1d": st.aggregate(b15, 1440)}
    frames = {k: Frame(b, smc.compute(b.t, b.o, b.h, b.l, b.c), sm.ti.atr(b.h, b.l, b.c, 14)) for k, b in bars.items()}
    return m, frames


# ---- triggers on the lower timeframe: (candle index, stop) or for S1 (candle, limit price, stop) ----------------------

def candle_events(b, s: int) -> dict:
    pats = pt.candle_patterns(b.o, b.h, b.l, b.c) | pm.extra_patterns(b.o, b.h, b.l, b.c)
    out = {}
    for name, (bull, bear) in CANDLES.items():
        stop = np.full(len(b.t), np.nan)
        for pname in (bull if s > 0 else bear):
            d, span, mask = pats[pname]
            idx = np.nonzero(mask)[0]
            idx = idx[idx >= span]
            if not len(idx):
                continue
            sp = pt.pattern_stop(b.l, b.h, idx, d, span)
            cur = stop[idx]
            stop[idx] = np.where(np.isnan(cur), sp, np.minimum(cur, sp) if s > 0 else np.maximum(cur, sp))
        out[name] = [(int(i), float(stop[i])) for i in np.nonzero(np.isfinite(stop))[0]]
    return out


def _fit(x: list, y: list) -> tuple[float, float]:
    """Least-squares line through a few points: slope, intercept."""
    n = len(x)
    xm, ym = sum(x) / n, sum(y) / n
    sxx = sum((a - xm) ** 2 for a in x)
    slope = sum((a - xm) * (b - ym) for a, b in zip(x, y)) / sxx
    return slope, ym - slope * xm


def chart_scaled(o, h, l, c, k: int) -> dict:
    """patterns_test.chart_patterns + patterns_more.chart_more with pivots of k candles; every window, the triangle slope
    threshold and the flag's pole size scale with k/3. {name: (direction, [indices], [stops])}."""
    f = k / 3
    w = lambda x: max(1, int(round(x * f)))
    n, a = len(c), pt.atr(h, l, c)
    hi, lo = pm.pivots(h, l, k)
    out: dict = {}

    def add(name, d, t, stop):
        out.setdefault(name, (d, [], []))
        out[name][1].append(t)
        out[name][2].append(float(stop))

    def breakout(start, level, d):
        for t in range(start, min(start + w(20), n - 1)):
            if (d > 0 and c[t] > level) or (d < 0 and c[t] < level):
                return t
        return None

    for lows, d, name in ((lo, 1, "double bottom"), (hi, -1, "double top")):
        ext = l if d > 0 else h
        for x2 in range(1, len(lows)):
            j2 = lows[x2]
            for x1 in range(x2 - 1, -1, -1):
                j1 = lows[x1]
                if j2 - j1 > w(60):
                    break
                if j2 - j1 < w(5) or np.isnan(a[j2]) or abs(ext[j1] - ext[j2]) > a[j2]:
                    continue
                mid = h[j1:j2 + 1].max() if d > 0 else l[j1:j2 + 1].min()
                if d * (mid - ext[j2]) < a[j2]:
                    continue
                t = breakout(j2 + k, mid, d)
                if t is not None:
                    add(name, d, t, min(ext[j1], ext[j2]) if d > 0 else max(ext[j1], ext[j2]))
                break
    for piv, d, name in ((hi, -1, "head and shoulders"), (lo, 1, "inverse head and shoulders")):
        ext = h if d < 0 else l
        for x in range(2, len(piv)):
            s1, hd, s2 = piv[x - 2], piv[x - 1], piv[x]
            if s2 - s1 > w(80) or np.isnan(a[s2]) or abs(ext[s1] - ext[s2]) > a[s2]:
                continue
            if -d * (ext[hd] - (max(ext[s1], ext[s2]) if d < 0 else min(ext[s1], ext[s2]))) < 0.5 * a[s2]:
                continue
            neck = (max(l[s1:hd + 1].min(), l[hd:s2 + 1].min()) if d < 0 else
                    min(h[s1:hd + 1].max(), h[hd:s2 + 1].max()))
            t = breakout(s2 + k, neck, d)
            if t is not None:
                add(name, d, t, ext[s2])
    for piv, d, name, ext in ((hi, -1, "triple top", h), (lo, 1, "triple bottom", l)):
        for x in range(2, len(piv)):
            p1, p2, p3 = piv[x - 2], piv[x - 1], piv[x]
            if p3 - p1 > w(100) or np.isnan(a[p3]):
                continue
            vals = ext[[p1, p2, p3]]
            if vals.max() - vals.min() > a[p3]:
                continue
            neck = l[p1:p3 + 1].min() if d < 0 else h[p1:p3 + 1].max()
            for t in range(p3 + k, min(p3 + k + w(20), n - 1)):
                if (d < 0 and c[t] < neck) or (d > 0 and c[t] > neck):
                    add(name, d, t, vals.max() if d < 0 else vals.min())
                    break

    hi_arr, lo_arr = np.array(hi, dtype=np.int64), np.array(lo, dtype=np.int64)
    win, slope_min = w(60), 0.03 / f
    for t in range(win, n - 1):
        if np.isnan(a[t]) or a[t] <= 0:
            continue
        ch = hi_arr[np.searchsorted(hi_arr, t - win):np.searchsorted(hi_arr, t - 1 - k, side="right")][-3:]
        cl = lo_arr[np.searchsorted(lo_arr, t - win):np.searchsorted(lo_arr, t - 1 - k, side="right")][-3:]
        if len(ch) < 2 or len(cl) < 2:
            continue
        su, iu = _fit(ch.tolist(), h[ch].tolist())
        sl, il = _fit(cl.tolist(), l[cl].tolist())
        nu, nl = su / a[t], sl / a[t]
        flat_u, flat_l = abs(nu) < slope_min, abs(nl) < slope_min
        if flat_u and flat_l:
            shape = "rectangle"
        elif flat_u and nl > slope_min:
            shape = "ascending triangle"
        elif nu < -slope_min and flat_l:
            shape = "descending triangle"
        elif nu < -slope_min and nl > slope_min:
            shape = "symmetrical triangle"
        elif nu > slope_min and nl > slope_min and nl > nu:
            shape = "rising wedge"
        elif nu < -slope_min and nl < -slope_min and nu < nl:
            shape = "falling wedge"
        else:
            continue
        up_now, up_prev = iu + su * t, iu + su * (t - 1)
        lo_now, lo_prev = il + sl * t, il + sl * (t - 1)
        if up_now <= lo_now:
            continue
        if c[t] > up_now and c[t - 1] <= up_prev:
            add(f"{shape}, break up", 1, t, l[cl[-1]])
        elif c[t] < lo_now and c[t - 1] >= lo_prev:
            add(f"{shape}, break down", -1, t, h[ch[-1]])

    pole_max, pole_atr = w(9), 3 * math.sqrt(f)
    p = pole_max + 1
    while p < n - w(25):
        if np.isnan(a[p]):
            p += 1
            continue
        moved = None
        for mm in range(2, pole_max):
            if c[p] - c[p - mm] >= pole_atr * a[p]:
                moved = 1
                break
            if c[p - mm] - c[p] >= pole_atr * a[p]:
                moved = -1
                break
        if moved is None:
            p += 1
            continue
        pole_hi, pole_lo = h[p - mm:p + 1].max(), l[p - mm:p + 1].min()
        height = pole_hi - pole_lo
        found = None
        for t in range(p + w(5), min(p + w(21), n - 1)):
            cons_h, cons_l = h[p + 1:t].max(), l[p + 1:t].min()
            if moved > 0 and cons_l < pole_hi - 0.5 * height:
                break
            if moved < 0 and cons_h > pole_lo + 0.5 * height:
                break
            if moved > 0 and c[t] > max(cons_h, pole_hi):
                found = ("bull flag", 1, t, cons_l)
                break
            if moved < 0 and c[t] < min(cons_l, pole_lo):
                found = ("bear flag", -1, t, cons_h)
                break
        if found:
            add(*found)
            p = found[2] + 1
        else:
            p += 1
    return out


def chart_events(b, s: int, k: int) -> dict:
    pats = chart_scaled(b.o, b.h, b.l, b.c, k)
    out = {}
    for name, (bull, bear) in CHARTS.items():
        rows: dict[int, float] = {}
        for pname in (bull if s > 0 else bear):
            if pname not in pats:
                continue
            _, idx, stops = pats[pname]
            for i, sp in zip(idx, stops):
                rows[i] = sp if i not in rows else (min(rows[i], sp) if s > 0 else max(rows[i], sp))
        out[f"{name} k{k}"] = sorted(rows.items())
    return out


def sfp_events(b, s: int, k: int) -> list:
    """S2: the candle wicks beyond the last pivot confirmed before it (k candles each side) and closes back inside,
    after a close inside. Stop at the wick."""
    hi, lo = pm.pivots(b.h, b.l, k)
    piv = np.array(lo if s > 0 else hi, dtype=np.int64)
    if not len(piv):
        return []
    n = len(b.t)
    j = np.searchsorted(piv + k, np.arange(n) - 1, side="right") - 1
    lv = np.where(j >= 0, (b.l if s > 0 else b.h)[piv[np.maximum(j, 0)]], np.nan)
    pc = sm.prev(b.c)
    with np.errstate(invalid="ignore"):
        hit = ((b.l < lv) & (b.c > lv) & (pc > lv)) if s > 0 else ((b.h > lv) & (b.c < lv) & (pc < lv))
    return [(int(i), float(b.l[i] if s > 0 else b.h[i])) for i in np.nonzero(hit)[0]]


def qm_events(b, s: int, k: int) -> list:
    """S1 Quasimodo (long): consecutive pivots L1, H1, L2 with L2 < L1 (the head sweeps L1), then a close above H1 within
    20 candles (x k/3) after L2 is confirmed. A limit at L1 (the QML), the stop at L2. Only pivots known at the time."""
    hi, lo = pm.pivots(b.h, b.l, k)
    seq = sorted([(i, 1) for i in hi] + [(i, -1) for i in lo])
    span = max(1, int(round(20 * k / 3)))
    n, out = len(b.t), []
    want = (-1, 1, -1) if s > 0 else (1, -1, 1)
    for x in range(2, len(seq)):
        (i1, t1), (i2, t2), (i3, t3) = seq[x - 2], seq[x - 1], seq[x]
        if (t1, t2, t3) != want:
            continue
        if s > 0:
            q, brk, head = b.l[i1], b.h[i2], b.l[i3]
            if not head < q:
                continue
        else:
            q, brk, head = b.h[i1], b.l[i2], b.h[i3]
            if not head > q:
                continue
        for t in range(i3 + k, min(i3 + k + span, n - 1)):
            if (b.c[t] > brk) if s > 0 else (b.c[t] < brk):
                out.append((t, float(q), float(head)))
                break
    return out


def choch_events(fr: Frame, s: int) -> list:
    """S3: an internal CHoCH the trade's way; the stop at the internal pivot beyond the price, else the 10-candle
    extreme."""
    b, v = fr.b, fr.v
    out = []
    for i in np.nonzero(v["internal_event"] == 2 * s)[0]:
        level = v["internal_low" if s > 0 else "internal_high"][i]
        if math.isfinite(level) and s * (b.c[i] - level) > 0:
            stop = float(level)
        else:
            lo = max(0, i - 9)
            stop = float(b.l[lo:i + 1].min() if s > 0 else b.h[lo:i + 1].max())
        out.append((int(i), stop))
    return out


# ---- trades on 1m candles ----------------------------------------------------------------------------------------------

class Tape:
    """One coin's 1m candles (contiguous) for fills and exits."""

    def __init__(self, m):
        self.t, self.cols = m.m1.t, m.m1.cols
        self.t0 = int(self.t[0])

    def walk(self, s: int, entry_time: int, price: float, stop: float, hold: int):
        """fastbt.walk with a hold time: (entry, exit, R, price, stop) or None while still open."""
        i0 = (entry_time - self.t0) // M1
        seg, ts = self.cols[i0:i0 + hold // M1 + 1], self.t[i0:i0 + hold // M1 + 1]
        risk = s * (price - stop)
        target = price + s * TP * risk
        o, h, l = seg[:, 0], seg[:, 1], seg[:, 2]
        inside = ts < entry_time + hold
        hit_s = ((l <= stop) if s > 0 else (h >= stop)) & inside
        hit_t = ((h >= target) if s > 0 else (l <= target)) & inside
        hit_t[0] = False
        i_s = int(np.argmax(hit_s)) if hit_s.any() else None
        i_t = int(np.argmax(hit_t)) if hit_t.any() else None
        if i_s is not None and (i_t is None or i_s <= i_t):
            lvl = o[i_s] if ((o[i_s] <= stop) if s > 0 else (o[i_s] >= stop)) else stop
            px, fee, k = lvl * (1 - s * fb.SLIP), fb.TAKER, i_s
        elif i_t is not None:
            px, fee, k = target, fb.MAKER, i_t
        else:
            after = np.nonzero(~inside)[0]
            if not len(after):
                return None
            k = int(after[0])
            px, fee = o[k] * (1 - s * fb.SLIP), fb.TAKER
        r = (s * (px - price) - price * fb.MAKER - px * fee) / risk
        return int(entry_time), int(ts[k]), float(r), float(price), float(stop)

    def at_open(self, s: int, order_time: int, stop: float, hold: int):
        """A limit at the 1m open at order_time, filled when that minute trades through it (v4's rule)."""
        j = (order_time - self.t0) // M1
        if not (0 <= j < len(self.t)) or int(self.t[j]) != order_time or not math.isfinite(stop):
            return None
        price = float(self.cols[j, 0])
        risk = s * (price - stop)
        if risk <= 0 or risk / price * 100 < FLOOR:
            return None
        if not ((self.cols[j, 2] < price) if s > 0 else (self.cols[j, 1] > price)):
            return None
        return self.walk(s, order_time, price, stop, hold)

    def resting(self, s: int, placed: int, until: int, price: float, stop: float, hold: int):
        """A limit from placed to until, filled in the first minute trading through it."""
        risk = s * (price - stop)
        if not (risk > 0) or risk / price * 100 < FLOOR:
            return None
        a, b = (placed - self.t0) // M1, min((until - self.t0) // M1, len(self.t))
        if a < 0 or b <= a:
            return None
        seg = self.cols[a:b]
        hit = (seg[:, 2] < price) if s > 0 else (seg[:, 1] > price)
        if not hit.any():
            return None
        return self.walk(s, int(self.t[a + int(np.argmax(hit))]), price, stop, hold)

    def shifted(self, s: int, real, hold: int, rng) -> tuple | None:
        """The second chance check: the same side and stop distance (%) at a random moment 1-30 days away."""
        if real is None:
            return None
        entry_time, _, _, price, stop = real
        pct = abs(price - stop) / price
        for _ in range(4):
            days = int(rng.integers(1, 31)) * (1 if rng.random() < 0.5 else -1)
            at = (entry_time + days * 24 * H + int(rng.integers(0, 96)) * M15) // M15 * M15
            j = (at - self.t0) // M1
            if not (START <= at and 0 <= j < len(self.t) - hold // M1):
                continue
            p2 = float(self.cols[j, 0])
            if not ((self.cols[j, 2] < p2) if s > 0 else (self.cols[j, 1] > p2)):
                continue
            return self.walk(s, int(self.t[j]), p2, p2 * (1 - s * pct), hold)
        return None

    def mirror(self, s: int, real, hold: int):
        """The chance check: the same trade reflected (the stop and the target at the same distances, other side)."""
        if real is None:
            return None
        entry_time, _, _, price, stop = real
        return self.walk(-s, entry_time, price, 2 * price - stop, hold)


# ---- locations on the higher timeframe ---------------------------------------------------------------------------------

def htf_sweeps(fr: Frame, s: int) -> np.ndarray:
    """A higher-timeframe candle that wicked beyond a low (long) known before it (internal or swing pivot, equal lows)
    and closed back inside, after a close inside."""
    b, v = fr.b, fr.v
    pc = sm.prev(b.c)
    keys = ("internal_low", "swing_low", "eql_level") if s > 0 else ("internal_high", "swing_high", "eqh_level")
    hit = np.zeros(len(b.t), bool)
    with np.errstate(invalid="ignore"):
        for key in keys:
            lv = sm.prev(v[key])
            hit |= ((b.l < lv) & (b.c > lv) & (pc > lv)) if s > 0 else ((b.h > lv) & (b.c < lv) & (pc < lv))
    return hit


def locations(hf: Frame, lf: Frame, s: int) -> np.ndarray:
    """(lower-timeframe candles, 8): L0..Z7 at each candle's close, from the newest closed higher-timeframe candle."""
    bl, bh, vh = lf.b, hf.b, hf.v
    k = sm.closed_index(bh, bl.t + bl.step)
    l, h, c = bl.l, bl.h, bl.c
    Z = np.zeros((len(bl.t), len(LOCS)), bool)
    Z[:, 0] = True
    tag = "bull" if s > 0 else "bear"
    with np.errstate(invalid="ignore", divide="ignore"):
        for kind in ("int", "swing"):
            top, bot = sm.take(vh[f"{kind}_{tag}_ob_top"], k), sm.take(vh[f"{kind}_{tag}_ob_bottom"], k)
            Z[:, 1] |= (l <= top) & (h >= bot)
        top, bot = sm.take(vh[f"{tag}_fvg_top"], k), sm.take(vh[f"{tag}_fvg_bottom"], k)
        Z[:, 2] = (l <= top) & (h >= bot)
        tt, tb = sm.take(vh["trail_top"], k), sm.take(vh["trail_bottom"], k)
        pdz = (c - tb) / (tt - tb)
        Z[:, 3] = (pdz < 0.5) if s > 0 else (pdz > 0.5)
        Z[:, 4] = sm.take(sm.rolling_any(htf_sweeps(hf, s), 3).astype(float), k) == 1
        Z[:, 5] = sm.take(vh["swing_trend"], k) == s
        atr_h = sm.take(hf.atr, k)
        ext = l if s > 0 else h
        for key in (("internal_low", "swing_low") if s > 0 else ("internal_high", "swing_high")):
            Z[:, 6] |= np.abs(ext - sm.take(vh[key], k)) <= 0.5 * atr_h
        Z[:, 7] = Z[:, 1] | Z[:, 2] | Z[:, 4] | Z[:, 6]
    return Z


# ---- evaluation --------------------------------------------------------------------------------------------------------

@dataclass
class Book:
    coin: np.ndarray
    loc: np.ndarray     # (n, 8)
    real: np.ndarray    # (n, 3) entry, exit, R
    mirror: np.ndarray
    shift: np.ndarray
    risk: np.ndarray    # stop distance, % of the entry


def book_of(rows: list) -> Book:
    def arr(trades):
        return np.array([x[:3] if x is not None else (np.nan,) * 3 for x in trades], dtype=float).reshape(-1, 3)
    return Book(np.array([r[0] for r in rows], dtype=np.int64), np.array([r[1] for r in rows], bool).reshape(-1, len(LOCS)),
                arr([r[2] for r in rows]), arr([r[3] for r in rows]), arr([r[4] for r in rows]),
                np.array([r[5] for r in rows], dtype=float))


def kept(book: Book, which: str, loc: int, rule: str) -> np.ndarray:
    """Indices of the setup's trades (one position at a time per coin), in coin and entry order."""
    e = getattr(book, which)
    ok = np.isfinite(e[:, 2]) & book.loc[:, loc]
    if rule == "b":
        ok &= book.risk >= MIN_STOP
    idx = np.nonzero(ok)[0]
    idx = idx[np.lexsort((e[idx, 0], book.coin[idx]))]
    out, last_coin, last_exit = [], -1, -1.0
    for j, co, en, ex in zip(idx.tolist(), book.coin[idx].tolist(), e[idx, 0].tolist(), e[idx, 1].tolist()):
        if co != last_coin:
            last_coin, last_exit = co, -1.0
        if en >= last_exit:
            out.append(j)
            last_exit = ex
    return np.array(out, dtype=np.int64)


def stats_of(entry: np.ndarray, r: np.ndarray) -> dict:
    out = {}
    for name, (a, b) in PERIODS.items():
        x = r[(entry >= a) & (entry < b)]
        neg = -x[x < 0].sum()
        out[name] = (int(len(x)), float(x.mean()) if len(x) else 0.0,
                     float(x[x > 0].sum() / neg) if neg > 0 else (9.9 if len(x) else 0.0))
    return out


def category(s: dict) -> str:
    h1, h2, l12 = s["H1"], s["H2"], s["L12"]
    if (h1[0] >= 60 and h1[1] >= 0.05 and h1[2] >= 1.1 and h2[0] >= 60 and h2[1] >= 0.05 and h2[2] >= 1.1
            and l12[0] > 0 and l12[1] > 0):
        return "robust"
    if h2[0] >= 80 and h2[1] >= 0.10 and h2[2] >= 1.2 and l12[0] > 0 and l12[1] > 0:
        return "now"
    if h1[0] >= 80 and h1[1] >= 0.10 and h1[2] >= 1.2 and h2[1] <= 0:
        return "before"
    return ""


def quarters(now: int) -> list[int]:
    out = []
    for y in range(2023, 2027):
        for mo in (1, 4, 7, 10):
            q = ms_of(f"{y}-{mo:02d}-01")
            if WF_START <= q <= now:
                out.append(q)
    return out


def main() -> None:
    quick = "quick" in sys.argv
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    coins = COINS[:1] if quick else COINS
    rows: dict = {}
    v4_4y, v4_tv = [], []
    for ci, sym in enumerate(coins):
        m, fr = load_coin(sym)
        tape = Tape(m)
        log(f"{sym}: candles and SMC on 15m/1h/4h/1d ready ({time.monotonic() - t0:.0f} s)")
        for ltf in ("15m", "1h", "4h"):
            b, hold = fr[ltf].b, HOLD[ltf]
            i0 = int(np.searchsorted(b.t, START))
            for s in (1, -1):
                def row(i, real, name):
                    rng = np.random.default_rng(zlib.crc32(f"{sym}|{ltf}|{name}|{s}|{i}".encode()))
                    return (i, real, tape.mirror(s, real, hold), tape.shifted(s, real, hold, rng),
                            abs(real[3] - real[4]) / real[3] * 100 if real else 0.0)

                def market(items, name):
                    return [row(i, tape.at_open(s, int(b.t[i]) + b.step, stop, hold), name)
                            for i, stop in items if i0 <= i < len(b.t)]

                def limits(items, name):
                    return [row(i, tape.resting(s, int(b.t[i]) + b.step, int(b.t[i]) + 25 * b.step, price, stop, hold), name)
                            for i, price, stop in items if i >= i0]

                ev = {name: market(items, name) for name, items in candle_events(b, s).items()}
                ev["S3 CHoCH"] = market(choch_events(fr[ltf], s), "S3")
                for k in FRAMES:
                    ev |= {name: market(items, name) for name, items in chart_events(b, s, k).items()}
                    ev[f"S2 SFP k{k}"] = market(sfp_events(b, s, k), f"S2 k{k}")
                    ev[f"S1 Quasimodo k{k}"] = limits(qm_events(b, s, k), f"S1 k{k}")
                for htf, lt in PAIRS:
                    if lt != ltf:
                        continue
                    Z = locations(fr[htf], fr[ltf], s)
                    for name, items in ev.items():
                        rows.setdefault((f"{htf}>{lt}", name, s), []).extend(
                            (ci, Z[i], real, mirror, shift, risk) for i, real, mirror, shift, risk in items)
            log(f"{sym} {ltf}: triggers and trades done ({time.monotonic() - t0:.0f} s)")
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        v4_4y += [t for t in fb.run(m, btc5, lg, sh, kl, start=START) if t.status == "closed" and t.taken]
        v4_tv += [t for t in fb.run(m, btc5, *ms.tv_flags(sym, m.m15.t), start=AUG) if t.status == "closed" and t.taken]
        log(f"{sym}: v4 {len(v4_4y)} / {len(v4_tv)} trades ({time.monotonic() - t0:.0f} s)")
        del m, fr, tape

    books = {key: book_of(r) for key, r in rows.items()}
    del rows
    log(f"{len(books)} books ready ({time.monotonic() - t0:.0f} s)")

    now = int(max(np.nanmax(bk.real[:, 0]) for bk in books.values() if np.isfinite(bk.real[:, 0]).any()))
    qs = quarters(now)
    year = 365 * 24 * H
    results = {}
    for (pair, trig, s), bk in books.items():
        for which in ("real", "mirror", "shift"):
            e = getattr(bk, which)
            for loc in range(len(LOCS)):
                for rule in ("a", "b"):
                    idx = kept(bk, which, loc, rule)
                    ent, ext, r = e[idx, 0], e[idx, 1], e[idx, 2]
                    order = np.argsort(ext)
                    ext_s, cum = ext[order], np.r_[0.0, np.cumsum(r[order])]
                    lo_ = np.searchsorted(ext_s, np.array(qs) - year)
                    hi_ = np.searchsorted(ext_s, np.array(qs))
                    results[(pair, trig, loc, rule, s, which)] = {
                        "stats": stats_of(ent, r), "score": (cum[hi_] - cum[lo_]).tolist(), "nq": (hi_ - lo_).tolist()}
        log(f"{pair} {trig} {'long' if s > 0 else 'short'} evaluated ({time.monotonic() - t0:.0f} s)") if trig == "S3 CHoCH" else None
    for res in results.values():
        res["cat"] = category(res["stats"])
    log(f"{len(results)} setups evaluated ({time.monotonic() - t0:.0f} s)")

    side_name = {1: "long", -1: "short"}

    def trades_of(key) -> list:
        pair, trig, loc, rule, s, which = key
        bk = books[(pair, trig, s)]
        e = getattr(bk, which)
        side = side_name[-s] if which == "mirror" else side_name[s]
        idx = kept(bk, which, loc, rule)
        return [sm.Light(coins[int(co)], side, int(en), int(ex), float(rr))
                for co, en, ex, rr in zip(bk.coin[idx], e[idx, 0], e[idx, 1], e[idx, 2])]

    cache: dict = {}

    def both_sides(pair, trig, loc, rule, which) -> dict:
        """Stats of a setup's long and short trades together."""
        key = (pair, trig, loc, rule, which)
        if key in cache:
            return cache[key]
        ent, rr = [], []
        for s in (1, -1):
            bk = books.get((pair, trig, s))
            if bk is None:
                continue
            e = getattr(bk, which)
            idx = kept(bk, which, loc, rule)
            ent.append(e[idx, 0])
            rr.append(e[idx, 2])
        cache[key] = stats_of(np.concatenate(ent), np.concatenate(rr))
        return cache[key]

    def f3(x: tuple) -> str:
        return f"{x[0]:5d} {x[1]:+.3f}" if x[0] else "    0       "

    triggers = list(dict.fromkeys(trig for _, trig, _ in books))
    lines = ["SMC location + pattern trigger, 2026-11-13 (plan: research/notes/2026-11-13-smc-patterns-plan.md)",
             f"coins {', '.join(coins)}; from 2022-10; H1 2022-10..2024-09, H2 2024-10..now, L12 2025-11..now",
             "", "== 1. Each trigger alone (no SMC location), long and short together; stop rule (a) >= 0.3%",
             "   n and R a trade in H1 | H2 | L12, then the R of the mirror and of the shifted trades in H1 / H2;"
             " [rule (b) >= 1.5%: n and R in H1 | H2]"]
    for ltf, pair in (("15m", "4h>15m"), ("1h", "4h>1h"), ("4h", "1d>4h")):
        lines.append(f"-- {ltf} triggers")
        for trig in triggers:
            if (pair, trig, 1) not in books or (" k5" in trig or " k8" in trig):
                continue
            a, m_, sh_, b = (both_sides(pair, trig, 0, "a", "real"), both_sides(pair, trig, 0, "a", "mirror"),
                             both_sides(pair, trig, 0, "a", "shift"), both_sides(pair, trig, 0, "b", "real"))
            lines.append(f"   {trig:24} {f3(a['H1'])} | {f3(a['H2'])} | {f3(a['L12'])}   mirror {m_['H1'][1]:+.3f} /"
                         f" {m_['H2'][1]:+.3f}  shifted {sh_['H1'][1]:+.3f} / {sh_['H2'][1]:+.3f}"
                         f"   [{f3(b['H1'])} | {f3(b['H2'])}]")

    lines += ["", "== 2. Does the SMC location help? Each location against the same trigger alone (rule a, long and"
              " short together)", "   mean change of R a trade over the triggers with >= 30 trades in the half, H1 / H2;"
              " triggers better in both halves: real vs mirror vs shifted"]
    for pair in [f"{h}>{l}" for h, l in PAIRS]:
        lines.append(f"-- {pair}")
        for loc in range(1, len(LOCS)):
            d1, d2, better, better_m, better_s, n_tr = [], [], 0, 0, 0, 0
            for trig in triggers:
                if (pair, trig, 1) not in books:
                    continue
                base, with_, mb, mw = (both_sides(pair, trig, 0, "a", "real"), both_sides(pair, trig, loc, "a", "real"),
                                       both_sides(pair, trig, 0, "a", "mirror"), both_sides(pair, trig, loc, "a", "mirror"))
                if min(with_["H1"][0], with_["H2"][0]) < 30:
                    continue
                n_tr += 1
                d1.append(with_["H1"][1] - base["H1"][1])
                d2.append(with_["H2"][1] - base["H2"][1])
                better += with_["H1"][1] > base["H1"][1] and with_["H2"][1] > base["H2"][1]
                better_m += mw["H1"][1] > mb["H1"][1] and mw["H2"][1] > mb["H2"][1]
                sb, sw = both_sides(pair, trig, 0, "a", "shift"), both_sides(pair, trig, loc, "a", "shift")
                better_s += sw["H1"][1] > sb["H1"][1] and sw["H2"][1] > sb["H2"][1]
            if n_tr:
                lines.append(f"   {LOCS[loc]:28} {np.mean(d1):+.3f} / {np.mean(d2):+.3f}   better in both: {better:3d} of"
                             f" {n_tr:3d} (mirror {better_m:3d}, shifted {better_s:3d})")

    lines += ["", "== 3. Categories (setups by side; real (mirror / shifted))",
              f"   {'':10} {'robust':>20} {'works now':>20} {'worked before':>20}"]
    for pair in [f"{h}>{l}" for h, l in PAIRS] + ["all"]:
        cnt = {w: {c: sum(1 for key, res in results.items() if key[5] == w and res["cat"] == c and
                          (pair == "all" or key[0] == pair)) for c in ("robust", "now", "before")}
               for w in ("real", "mirror", "shift")}
        lines.append(f"   {pair:10} " + " ".join(f"{cnt['real'][c]:6d} ({cnt['mirror'][c]:4d} / {cnt['shift'][c]:4d})"
                                                 for c in ("robust", "now", "before")))

    def setup_line(key, res) -> str:
        pair, trig, loc, rule, s, which = key
        st_ = res["stats"]
        return (f"   {pair:7} {trig:24} {LOCS[loc][:24]:24} ({rule}) {side_name[s]:5} " +
                " ".join(f"{p} {f3(st_[p])}" for p in ("H1", "H2", "L12")) + " | years " +
                " ".join(f"{st_[p][1]:+.2f}" for p in ("Y1", "Y2", "Y3", "Y4")))

    for cat, title, top in (("robust", "Robust setups (both halves and the last 12 months)", 40),
                            ("now", "Works now (the last two years), the best 25 by H2 R", 25),
                            ("before", "Worked before (2022-24) and not now, the best 15 by H1 R", 15)):
        found = [(key, res) for key, res in results.items() if key[5] == "real" and res["cat"] == cat]
        found.sort(key=lambda kr: -kr[1]["stats"]["H2" if cat != "before" else "H1"][1])
        lines += ["", f"== 4. {title}: {len(found)}"] + [setup_line(k, r) for k, r in found[:top]]

    # frame size: chart and structure triggers alone, rule (a), long and short together
    lines += ["", "== 5. Frame size (pivot k: about 60 / 100 / 160 candles a pattern), triggers alone, rule (a)",
              "   n and R a trade in H1 | H2"]
    for ltf, pair in (("15m", "4h>15m"), ("1h", "4h>1h"), ("4h", "1d>4h")):
        for base_name in list(CHARTS) + ["S1 Quasimodo", "S2 SFP"]:
            cells = []
            for k in FRAMES:
                x = both_sides(pair, f"{base_name} k{k}", 0, "a", "real")
                cells.append(f"k{k} {f3(x['H1'])} | {f3(x['H2'])}")
            lines.append(f"   {ltf:4} {base_name:22} " + "   ".join(cells))

    # the walk-forward ("use what worked in the last 12 months")
    picks = {}
    for which in ("real", "mirror", "shift"):
        for qi, q in enumerate(qs):
            cands = [(res["score"][qi], key) for key, res in results.items()
                     if key[5] == which and res["nq"][qi] >= 30 and res["score"][qi] > 0]
            picks[(which, q)] = [key for _, key in sorted(cands, reverse=True)[:5]]

    def picked_trades(which) -> list:
        out = {}
        for qi, q in enumerate(qs):
            end = qs[qi + 1] if qi + 1 < len(qs) else END
            for key in picks[(which, q)]:
                for tr in trades_of(key):
                    if q <= tr.entry_time < end:
                        out[(tr.symbol, tr.side, tr.entry_time)] = tr
        return sorted(out.values(), key=lambda t: t.entry_time)

    real_p, mirror_p, shift_p = picked_trades("real"), picked_trades("mirror"), picked_trades("shift")

    def acc(trades, a, b=END):
        return it.account([t for t in trades if a <= t.entry_time < b])

    def mean_r(trades, a, b=END):
        x = [t.r for t in trades if a <= t.entry_time < b]
        return (len(x), float(np.mean(x)) if x else 0.0)

    halves = ((WF_START, WF_SPLIT), (WF_SPLIT, END))
    lines += ["", "== 6. Walk-forward: every quarter from 2023-10, trade the 5 setups with the most R in the last 12 months"]
    for qi, q in enumerate(qs):
        lines.append(f"   {time.strftime('%Y-%m', time.gmtime(q / 1000))}: " +
                     "; ".join(f"{p} {t} {LOCS[l][:3]}({r}) {side_name[s]}" for p, t, l, r, s, _ in picks[("real", q)]))
    v4w = [t for t in v4_4y if t.entry_time >= WF_START]
    for label, tr in (("picks", real_p), ("mirror picks", mirror_p), ("shifted picks", shift_p)):
        lines.append(f"   {label:13} R a trade: " + " | ".join(f"half {h + 1} {mean_r(tr, a, b)[0]:4d} {mean_r(tr, a, b)[1]:+.3f}"
                                                         for h, (a, b) in enumerate(halves)))
    rows6 = [("v4 alone", v4w, v4_tv), ("picks alone", real_p, real_p), ("v4 + picks", v4w + real_p, v4_tv + real_p),
             ("v4 + mirror picks", v4w + mirror_p, v4_tv + mirror_p),
             ("v4 + shifted picks", v4w + shift_p, v4_tv + shift_p)]
    for label, tr, tr_aug in rows6:
        w_, h1_, h2_ = acc(tr, WF_START), acc(tr, *halves[0]), acc(tr, *halves[1])
        lines.append(f"   {label:18} ${w_[0]:>8,.0f} (DD {w_[1]:.0%})  halves ${h1_[0]:>6,.0f} / ${h2_[0]:>6,.0f}  since Aug"
                     f" ${acc(tr_aug, AUG)[0]:,.0f}")
    base_w, base_h = acc(v4w, WF_START), [acc(v4w, a, b) for a, b in halves]
    both_w, both_h = acc(v4w + real_p, WF_START), [acc(v4w + real_p, a, b) for a, b in halves]
    ok = (all(mean_r(real_p, a, b)[1] > max(0.0, mean_r(mirror_p, a, b)[1], mean_r(shift_p, a, b)[1])
              for a, b in halves)
          and all(x[0] > y[0] for x, y in zip(both_h, base_h)) and both_w[1] <= base_w[1] + 0.05
          and acc(v4_tv + real_p, AUG)[0] >= acc(v4_tv, AUG)[0])
    lines.append(f"   walk-forward verdict: {'PASSES' if ok else 'fails'}")
    lines += ["", f"{time.monotonic() - t0:.0f} s"]

    text = "\n".join(lines)
    print(text)
    tag = "_quick" if quick else ""
    (ROOT / "data" / "research" / f"smc_patterns{tag}.txt").write_text(text + "\n", encoding="utf-8")
    dump = {f"{p}|{t}|{LOCS[l][:2]}|{r}|{side_name[s]}|{w}": {"stats": res["stats"], "cat": res["cat"]}
            for (p, t, l, r, s, w), res in results.items()}
    (ROOT / "data" / "research" / f"smc_patterns{tag}.json").write_text(json.dumps(dump), encoding="utf-8")


if __name__ == "__main__":
    main()
