"""Indicator methods for the pattern brain (copied 2026-11-13 from research/tools/methods_lib.py; tests/test_brain.py
checks that the events are the same): RSI and stochastic, RSI divergence, the volume profile, moon phases, Renko, Elliott
waves (the rules of the user's video) and harmonic patterns (Gartley, Bat, Butterfly, Crab).

Plain numpy on one coin's candles of one timeframe. Every detector is shown for a long (s = 1); s = -1 is the mirror
image. Events use only what is known at the event candle's close:
- market triggers: [(candle index, stop)]
- limit triggers: [(candle index the order is placed after, limit price, stop, candles valid, first touch index or -1)]
"""
from __future__ import annotations

import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

NAN = float("nan")


# ---- basic series ------------------------------------------------------------------------------------------------------

def rma(x: np.ndarray, n: int) -> np.ndarray:
    """ta.rma: alpha 1/n, seeded with the SMA of the first n values."""
    out = np.full(len(x), NAN)
    if len(x) < n:
        return out
    s = float(np.mean(x[:n]))
    out[n - 1] = s
    for i in range(n, len(x)):
        s = (x[i] + (n - 1) * s) / n
        out[i] = s
    return out


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), NAN)
    if len(x) >= n:
        out[n - 1:] = sliding_window_view(x, n).mean(axis=1)
    return out


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    """ta.rsi(close, n)."""
    ch = np.diff(c, prepend=c[0])
    up, dn = rma(np.maximum(ch, 0.0), n), rma(np.maximum(-ch, 0.0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(dn == 0, 100.0, np.where(up == 0, 0.0, 100 - 100 / (1 + up / dn)))


def stoch(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14, k: int = 3, d: int = 3):
    """TradingView's Stochastic: %K = sma(stoch(close, high, low, n), k), %D = sma(%K, d)."""
    hh, ll = np.full(len(c), NAN), np.full(len(c), NAN)
    if len(c) >= n:
        hh[n - 1:], ll[n - 1:] = sliding_window_view(h, n).max(axis=1), sliding_window_view(l, n).min(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = np.where(hh > ll, 100 * (c - ll) / (hh - ll), 50.0)
    raw[np.isnan(hh)] = NAN
    kk = _sma_nan(raw, k)
    return kk, _sma_nan(kk, d)


def _sma_nan(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), NAN)
    ok = np.nonzero(np.isfinite(x))[0]
    if len(ok) >= n:
        a = ok[0]
        out[a + n - 1:] = sliding_window_view(x[a:], n).mean(axis=1)
    return out


def prev(x: np.ndarray) -> np.ndarray:
    return np.r_[NAN, x[:-1]]


def extreme(h: np.ndarray, l: np.ndarray, i: int, s: int, n: int = 10) -> float:
    """v4's stop: the lowest low (long) / highest high (short) of the last n candles up to i."""
    a = max(0, i - n + 1)
    return float(l[a:i + 1].min() if s > 0 else h[a:i + 1].max())


def pivots(h: np.ndarray, l: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """patterns_more.pivots, vectorized: the candles whose high (low) is the highest (lowest) of k candles each side."""
    n = len(h)
    if n < 2 * k + 1:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    mx, mn = sliding_window_view(h, 2 * k + 1).max(axis=1), sliding_window_view(l, 2 * k + 1).min(axis=1)
    return np.nonzero(h[k:n - k] == mx)[0] + k, np.nonzero(l[k:n - k] == mn)[0] + k


def scale(k: int):
    return lambda x: max(1, int(round(x * k / 3)))


def zigzag(h: np.ndarray, l: np.ndarray, k: int) -> list[list]:
    """Alternating swing points in confirmation order: for each newly confirmed pivot (known k candles later), the zigzag
    as known then. Returns [(known index, [(pivot index, +1 high / -1 low, price), ...])] for every change."""
    hi, lo = pivots(h, l, k)
    both = np.intersect1d(hi, lo)  # an outside candle that is both: ambiguous, skipped
    events = sorted([(int(i), 1) for i in np.setdiff1d(hi, both)] + [(int(i), -1) for i in np.setdiff1d(lo, both)])
    seq: list = []
    out = []
    for i, kind in events:
        price = float(h[i] if kind > 0 else l[i])
        if seq and seq[-1][1] == kind:
            if (price > seq[-1][2]) if kind > 0 else (price < seq[-1][2]):
                seq[-1] = (i, kind, price)
            else:
                continue
        else:
            seq.append((i, kind, price))
        out.append((i + k, list(seq[-6:])))
    return out


# ---- D1 / D2: RSI divergence --------------------------------------------------------------------------------------------

def divergence(h, l, c, r, s: int, k: int, hidden: bool) -> list:
    """D1 (regular): the price makes a lower low and RSI a higher low, at two consecutive pivot lows 5-60 candles apart
    (x k/3); D2 (hidden): a higher low in price, a lower low in RSI. The event is the second pivot's confirmation (k
    candles later), when the close is beyond the pivot. Stop: the second pivot."""
    w = scale(k)
    hi, lo = pivots(h, l, k)
    piv = lo if s > 0 else hi
    ext = l if s > 0 else h
    n, out = len(c), []
    for x in range(1, len(piv)):
        p1, p2 = int(piv[x - 1]), int(piv[x])
        if not (w(5) <= p2 - p1 <= w(60)) or not (np.isfinite(r[p1]) and np.isfinite(r[p2])):
            continue
        beyond = s * (ext[p1] - ext[p2]) > 0      # long: a lower low
        osc_in = s * (r[p2] - r[p1]) > 0          # long: RSI a higher low
        if hidden:
            ok = s * (ext[p2] - ext[p1]) > 0 and s * (r[p1] - r[p2]) > 0
        else:
            ok = beyond and osc_in
        t = p2 + k
        if ok and t < n and s * (c[t] - ext[p2]) > 0:
            out.append((t, float(ext[p2])))
    return out


# ---- O1-O3: oscillators -------------------------------------------------------------------------------------------------

def rsi_leaves(h, l, r, s: int) -> list:
    """O1: RSI crosses above 30 (long) / below 70 (short). Stop: the 10-candle extreme."""
    pr = prev(r)
    with np.errstate(invalid="ignore"):
        hit = ((r > 30) & (pr <= 30)) if s > 0 else ((r < 70) & (pr >= 70))
    return [(int(i), extreme(h, l, int(i), s)) for i in np.nonzero(hit)[0]]


def stoch_cross(h, l, kk, dd, s: int) -> list:
    """O2: %K crosses above %D with both under 20 (long) / below with both over 80 (short)."""
    pk, pd_ = prev(kk), prev(dd)
    with np.errstate(invalid="ignore"):
        if s > 0:
            hit = (kk > dd) & (pk <= pd_) & (kk < 20) & (dd < 20)
        else:
            hit = (kk < dd) & (pk >= pd_) & (kk > 80) & (dd > 80)
    return [(int(i), extreme(h, l, int(i), s)) for i in np.nonzero(hit)[0]]


def stoch_leaves(h, l, kk, s: int) -> list:
    """O3: %K crosses above 20 (long) / below 80 (short)."""
    pk = prev(kk)
    with np.errstate(invalid="ignore"):
        hit = ((kk > 20) & (pk <= 20)) if s > 0 else ((kk < 80) & (pk >= 80))
    return [(int(i), extreme(h, l, int(i), s)) for i in np.nonzero(hit)[0]]


# ---- V1 / V2: volume profile ----------------------------------------------------------------------------------------------

def volume_profile(h, l, v, n: int = 96, bins: int = 50, area: float = 0.70, since: int = 0):
    """The profile of the n candles before each candle (the candle itself excluded): each candle's volume spread evenly
    over the bins its range covers. Returns poc, val, vah (NaN for the first n candles, and before `since`)."""
    N = len(h)
    poc, val, vah = np.full(N, NAN), np.full(N, NAN), np.full(N, NAN)
    for i in range(max(n, since), N):
        hh, ll, vv = h[i - n:i], l[i - n:i], v[i - n:i]
        lo, hi = float(ll.min()), float(hh.max())
        if not hi > lo:
            continue
        step = (hi - lo) / bins
        a = np.minimum(((ll - lo) / step).astype(np.int64), bins - 1)
        b = np.minimum(((hh - lo) / step).astype(np.int64), bins - 1)
        w = vv / (b - a + 1)
        diff = np.bincount(a, weights=w, minlength=bins + 1) - np.bincount(b + 1, weights=w, minlength=bins + 1)
        prof = np.cumsum(diff[:bins])
        p = int(prof.argmax())
        total, acc, lo_i, hi_i = float(prof.sum()), float(prof[p]), p, p
        while acc < area * total and (lo_i > 0 or hi_i < bins - 1):
            up = prof[hi_i + 1] if hi_i + 1 < bins else -1.0
            dn = prof[lo_i - 1] if lo_i > 0 else -1.0
            if up >= dn:
                hi_i += 1
                acc += up
            else:
                lo_i -= 1
                acc += dn
        poc[i], val[i], vah[i] = lo + (p + 0.5) * step, lo + lo_i * step, lo + (hi_i + 1) * step
    return poc, val, vah


def va_rejection(h, l, c, val, vah, s: int) -> list:
    """V1: the candle trades below the value-area low and closes back above it (long). Stop: the candle's low."""
    with np.errstate(invalid="ignore"):
        hit = ((l < val) & (c > val)) if s > 0 else ((h > vah) & (c < vah))
    return [(int(i), float(l[i] if s > 0 else h[i])) for i in np.nonzero(hit)[0]]


def va_breakout(c, poc, val, vah, s: int) -> list:
    """V2: the close moves above the value-area high (long) from inside the value area. Stop: the point of control."""
    pc, pval, pvah = prev(c), prev(val), prev(vah)
    with np.errstate(invalid="ignore"):
        inside = (pc >= pval) & (pc <= pvah)
        hit = inside & ((c > vah) if s > 0 else (c < val))
    return [(int(i), float(poc[i])) for i in np.nonzero(hit)[0] if s * (c[i] - poc[i]) > 0]


# ---- M1: moon phases ------------------------------------------------------------------------------------------------------

def _phase_jde(k: float, full: bool) -> float:
    """Meeus, Astronomical Algorithms ch. 49: the true new (k integer) or full (k + 0.5) moon, JDE (periodic terms only;
    accurate to about a minute)."""
    T = k / 1236.85
    jde = 2451550.09766 + 29.530588861 * k + 0.00015437 * T ** 2 - 0.000000150 * T ** 3 + 0.00000000073 * T ** 4
    E = 1 - 0.002516 * T - 0.0000074 * T ** 2
    rad = math.radians
    M = rad(2.5534 + 29.10535670 * k - 0.0000014 * T ** 2 - 0.00000011 * T ** 3)
    Mp = rad(201.5643 + 385.81693528 * k + 0.0107582 * T ** 2 + 0.00001238 * T ** 3 - 0.000000058 * T ** 4)
    F = rad(160.7108 + 390.67050284 * k - 0.0016118 * T ** 2 - 0.00000227 * T ** 3 + 0.000000011 * T ** 4)
    Om = rad(124.7746 - 1.56375588 * k + 0.0020672 * T ** 2 + 0.00000215 * T ** 3)
    a = (-0.40614, 0.17302, 0.01614, 0.01043, 0.00734, -0.00515, 0.00209) if full else \
        (-0.40720, 0.17241, 0.01608, 0.01039, 0.00739, -0.00514, 0.00208)
    sin = math.sin
    corr = (a[0] * sin(Mp) + a[1] * E * sin(M) + a[2] * sin(2 * Mp) + a[3] * sin(2 * F) + a[4] * E * sin(Mp - M)
            + a[5] * E * sin(Mp + M) + a[6] * E * E * sin(2 * M) - 0.00111 * sin(Mp - 2 * F) - 0.00057 * sin(Mp + 2 * F)
            + 0.00056 * E * sin(2 * Mp + M) - 0.00042 * sin(3 * Mp) + 0.00042 * E * sin(M + 2 * F)
            + 0.00038 * E * sin(M - 2 * F) - 0.00024 * E * sin(2 * Mp - M) - 0.00017 * sin(Om)
            - 0.00007 * sin(Mp + 2 * M) + 0.00004 * sin(2 * Mp - 2 * F) + 0.00004 * sin(3 * M)
            + 0.00003 * sin(Mp + M - 2 * F) + 0.00003 * sin(2 * Mp + 2 * F) - 0.00003 * sin(Mp + M + 2 * F)
            + 0.00003 * sin(Mp - M + 2 * F) - 0.00002 * sin(Mp - M - 2 * F) - 0.00002 * sin(3 * Mp + M)
            + 0.00002 * sin(4 * Mp))
    return jde + corr


def moon_times(t0_ms: int, t1_ms: int) -> tuple[np.ndarray, np.ndarray]:
    """New moons and full moons (ms, UTC) between t0 and t1."""
    k0 = math.floor((t0_ms / 86_400_000 + 2440587.5 - 2451550.09766) / 29.530588861) - 1
    new, full = [], []
    k = k0
    while True:
        tn = (_phase_jde(k, False) - 2440587.5) * 86_400_000
        tf = (_phase_jde(k + 0.5, True) - 2440587.5) * 86_400_000
        if tn > t1_ms:
            break
        if tn >= t0_ms:
            new.append(int(tn))
        if t0_ms <= tf <= t1_ms:
            full.append(int(tf))
        k += 1
    return np.array(new, dtype=np.int64), np.array(full, dtype=np.int64)


def waxing(at: np.ndarray, new: np.ndarray, full: np.ndarray) -> np.ndarray:
    """True between a new moon and the next full moon (the newest of the two before `at` is a new moon)."""
    ln = np.searchsorted(new, at, side="right") - 1
    lf = np.searchsorted(full, at, side="right") - 1
    tn = np.where(ln >= 0, new[np.maximum(ln, 0)], -1)
    tf = np.where(lf >= 0, full[np.maximum(lf, 0)], -1)
    return tn > tf


def moon_events(t, h, l, step: int, s: int) -> list:
    """M1: the first candle that opens at or after a new moon (long) / full moon (short). Stop: the 10-candle extreme."""
    new, full = moon_times(int(t[0]) - 40 * 86_400_000, int(t[-1]) + step)
    times = new if s > 0 else full
    idx = np.searchsorted(t, times, side="left")
    return [(int(i), extreme(h, l, int(i), s)) for i in idx if 0 < i < len(t)]


# ---- N1 / N3: Renko ------------------------------------------------------------------------------------------------------

def renko(c: np.ndarray, box_pct: float):
    """Percentage Renko on closes (box in log space, reversal 2 boxes). Returns per candle: the last brick's direction
    (+1/-1/0), the run length of same-colour bricks before the newest change, and reversal events
    [(candle, +1/-1, the lowest/highest brick's edge)]."""
    box = math.log(1 + box_pct / 100)
    x = np.log(c)
    lo = hi = float(x[0])
    d, run = 0, 0
    dirs = np.zeros(len(c), np.int64)
    events = []
    for i in range(1, len(c)):
        xi = float(x[i])
        if d >= 0 and xi >= hi + box:            # up bricks (continuation, or the first bricks)
            while xi >= hi + box:
                lo, hi = hi, hi + box
                run = run + 1 if d > 0 else 1
                d = 1
        elif d <= 0 and xi <= lo - box:          # down bricks
            while xi <= lo - box:
                hi, lo = lo, lo - box
                run = run + 1 if d < 0 else 1
                d = -1
        elif d > 0 and xi <= lo - box:           # reversal down: 2 boxes from the top
            before, base = run, hi
            hi, lo = lo, lo - box
            d, run = -1, 1
            while xi <= lo - box:
                hi, lo = lo, lo - box
                run += 1
            if before >= 2:
                events.append((i, -1, math.exp(base)))
        elif d < 0 and xi >= hi + box:           # reversal up
            before, base = run, lo
            lo, hi = hi, hi + box
            d, run = 1, 1
            while xi >= hi + box:
                lo, hi = hi, hi + box
                run += 1
            if before >= 2:
                events.append((i, 1, math.exp(base)))
        dirs[i] = d
    return dirs, events


def renko_events(c, box_pct: float, s: int) -> list:
    """N1/N3: the first brick of the trade's colour after 2 or more of the other. Stop: the lowest (highest) brick's
    bottom (top)."""
    _, events = renko(c, box_pct)
    return [(i, edge) for i, d, edge in events if d == s]


# ---- E3 / E5: Elliott waves (the video's rules) -----------------------------------------------------------------------------

def elliott(zz: list, c: np.ndarray, s: int, wave: int) -> list:
    """E3: P0 low, P1 high, P2 low; P2 above P0 (wave 2 shorter than wave 1); wave 2 retraced 0.5-0.786 of wave 1.
    E5: P0..P4; P2 above P0, wave 3 longer than wave 1, P4 above P1 (wave 4 above wave 1's peak), wave 4 retraced
    0.236-0.5 of wave 3. The event is the last pivot's confirmation, when the close is beyond it. Stop: the last pivot."""
    need = 3 if wave == 3 else 5
    out, seen = [], set()
    for known, seq in zz:
        if len(seq) < need or known >= len(c):
            continue
        pts = seq[-need:]
        if pts[-1][1] != -s or pts[-1][0] in seen:
            continue
        p = [s * q[2] for q in pts]  # long: prices as they are; short: negated, so the same rules apply
        if wave == 3:
            w1, w2 = p[1] - p[0], p[1] - p[2]
            ok = w1 > 0 and p[2] > p[0] and 0.5 <= w2 / w1 <= 0.786
        else:
            w1, w3, w4 = p[1] - p[0], p[3] - p[2], p[3] - p[4]
            ok = (w1 > 0 and w3 > 0 and p[2] > p[0] and w3 > w1 and p[4] > p[1] and 0.236 <= w4 / w3 <= 0.5)
        if ok and s * (c[known] - pts[-1][2]) > 0:
            seen.add(pts[-1][0])
            out.append((known, float(pts[-1][2])))
    return out


# ---- H1-H4: harmonic patterns -------------------------------------------------------------------------------------------

HARMONICS = {  # name: (AB/XA range, D as a fraction of XA from A, CD/BC range, stop beyond X (True) or 0.13 XA past D)
    "H1 Gartley": ((0.618 * 0.95, 0.618 * 1.05), 0.786, (1.27, 1.618), True),
    "H2 Bat": ((0.382, 0.5), 0.886, (1.618, 2.618), True),
    "H3 Butterfly": ((0.786 * 0.95, 0.786 * 1.05), 1.27, (1.618, 2.24), False),
    "H4 Crab": ((0.382, 0.618), 1.618, (2.24, 3.618), False),
}


def harmonic(zz: list, h, l, s: int, k: int, name: str) -> list:
    """X, A, B, C alternating pivots (long: X low, A high, B low, C high). A limit at D = A - ratio x XA (long), for 24
    candles (x k/3) after C is confirmed, if the CD/BC ratio at D is in range and the price has not reached D yet.
    Returns [(placed after candle, limit, stop, candles valid, first touch candle or -1)]."""
    ab_r, d_r, cd_r, stop_x = HARMONICS[name]
    w = scale(k)
    n, out, seen = len(h), [], set()
    for known, seq in zz:
        if len(seq) < 4 or known >= n:
            continue
        pts = seq[-4:]
        if pts[-1][1] != s or pts[-1][0] in seen:  # C is a high for a long
            continue
        X, A, B, C = (s * q[2] for q in pts)
        xa, ab, bc = A - X, A - B, C - B
        if not (xa > 0 and ab > 0 and bc > 0):
            continue
        if not (ab_r[0] <= ab / xa <= ab_r[1] and 0.382 <= bc / ab <= 0.886):
            continue
        D = A - d_r * xa
        if not (cd_r[0] <= (C - D) / bc <= cd_r[1]):
            continue
        stop = X if stop_x else D - 0.13 * xa
        if not stop < D:
            continue
        price, stop_p = s * D, s * stop
        c_i = pts[-1][0]
        reached = (l[c_i:known + 1].min() <= price) if s > 0 else (h[c_i:known + 1].max() >= price)
        if reached:
            continue
        seen.add(c_i)
        valid = w(24)
        seg = slice(known + 1, min(n, known + 1 + valid))
        hit = np.nonzero((l[seg] <= price) if s > 0 else (h[seg] >= price))[0]
        out.append((known, float(price), float(stop_p), valid, int(known + 1 + hit[0]) if len(hit) else -1))
    return out


# ---- conditions on v4's trades --------------------------------------------------------------------------------------------

def recent(n: int, events: list, window: int) -> np.ndarray:
    """True at candle j when an event happened at a candle in (j - window, j]."""
    mark = np.zeros(n, bool)
    for i in events:
        if 0 <= i < n:
            mark[i:min(n, i + window)] = True
    return mark
