"""Chart and structure patterns for the pattern brain (copied 2026-11-13 from research/tools/smc_patterns.py, which
builds on patterns_test.py / patterns_more.py; tests/test_brain.py checks that the events are the same).

- Chart patterns (double, triple, head and shoulders, triangles, rectangles, wedges, flags) with pivots of k candles on
  each side. Every window scales with k/3, so k = 3, 5 and 8 find patterns of about 60, 100 and 160 candles.
- Structure patterns: the swing failure (SFP), the Quasimodo and the SMC internal CHoCH.

Events use only what is known at the event candle's close. `since` limits the work to events on candles from `since` on
(the forward step looks at the newest candles only).
"""

from __future__ import annotations

import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

FRAMES = (3, 5, 8)
CHARTS: dict[str, tuple[set[str], set[str]]] = {  # group: (bullish names, bearish names)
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


def pivots(h: np.ndarray, l: np.ndarray, k: int) -> tuple[list[int], list[int]]:
    """The candles whose high (low) is the highest (lowest) of k candles on each side; known k candles later."""
    n = len(h)
    if n < 2 * k + 1:
        return [], []
    mx, mn = sliding_window_view(h, 2 * k + 1).max(axis=1), sliding_window_view(l, 2 * k + 1).min(axis=1)
    return (np.nonzero(h[k:n - k] == mx)[0] + k).tolist(), (np.nonzero(l[k:n - k] == mn)[0] + k).tolist()


def atr_mean(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    """patterns_test.atr: the simple mean of the true range over n candles."""
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    out = np.full(len(c), np.nan)
    if len(c) >= n:
        out[n - 1:] = sliding_window_view(tr, n).mean(axis=1)  # NaN in the first true range keeps out[n - 1] NaN
    return out


def _fit(x: list, y: list) -> tuple[float, float]:
    """Least-squares line through a few points: slope, intercept."""
    n = len(x)
    xm, ym = sum(x) / n, sum(y) / n
    sxx = sum((a - xm) ** 2 for a in x)
    slope = sum((a - xm) * (b - ym) for a, b in zip(x, y)) / sxx
    return slope, ym - slope * xm


def chart_patterns(o, h, l, c, k: int, since: int = 0) -> dict[str, tuple[int, list[int], list[float]]]:
    """{name: (direction, [breakout candles], [stops])} with pivots of k candles; breakouts from candle `since` on."""
    f = k / 3
    w = lambda x: max(1, int(round(x * f)))
    n, a = len(c), atr_mean(h, l, c)
    hi, lo = pivots(h, l, k)
    out: dict = {}

    def add(name, d, t, stop):
        if t < since:
            return
        out.setdefault(name, (d, [], []))
        out[name][1].append(t)
        out[name][2].append(float(stop))

    def breakout(start, level, d):
        for t in range(start, min(start + w(20), n - 1)):
            if (d > 0 and c[t] > level) or (d < 0 and c[t] < level):
                return t
        return None

    first_pivot = since - w(160) - k  # older pivots cannot make a pattern that breaks out from `since` on
    for lows, d, name in ((lo, 1, "double bottom"), (hi, -1, "double top")):
        ext = l if d > 0 else h
        for x2 in range(1, len(lows)):
            j2 = lows[x2]
            if j2 < first_pivot:
                continue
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
            if s2 < first_pivot:
                continue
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
            if p3 < first_pivot:
                continue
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
    for t in range(max(win, since), n - 1):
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
    p = max(pole_max + 1, since - w(21) - 1)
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


def chart_events(o, h, l, c, s: int, k: int, since: int = 0) -> dict[str, list[tuple[int, float]]]:
    """The C1-C6 triggers for a side at frame k: {"C1 double k5": [(candle, stop)], ...}; the farther stop when two
    patterns of a group break out on the same candle."""
    pats = chart_patterns(o, h, l, c, k, since)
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


def prev(x: np.ndarray) -> np.ndarray:
    return np.r_[np.nan, x[:-1]]


def sfp_events(h, l, c, s: int, k: int, since: int = 0) -> list[tuple[int, float]]:
    """S2 swing failure: the candle wicks beyond the last pivot confirmed before it (k candles each side) and closes back
    inside, after a close inside. Stop at the wick."""
    hi, lo = pivots(h, l, k)
    piv = np.array(lo if s > 0 else hi, dtype=np.int64)
    if not len(piv):
        return []
    n = len(c)
    j = np.searchsorted(piv + k, np.arange(n) - 1, side="right") - 1
    lv = np.where(j >= 0, (l if s > 0 else h)[piv[np.maximum(j, 0)]], np.nan)
    pc = prev(c)
    with np.errstate(invalid="ignore"):
        hit = ((l < lv) & (c > lv) & (pc > lv)) if s > 0 else ((h > lv) & (c < lv) & (pc < lv))
    return [(int(i), float(l[i] if s > 0 else h[i])) for i in np.nonzero(hit)[0] if i >= since]


def qm_events(h, l, c, s: int, k: int, since: int = 0) -> list[tuple[int, float, float]]:
    """S1 Quasimodo (long): consecutive pivots L1, H1, L2 with L2 < L1 (the head sweeps L1), then a close above H1 within
    20 candles (x k/3) after L2 is confirmed. A limit at L1 (the QML), the stop at L2. [(candle, limit, stop)]."""
    hi, lo = pivots(h, l, k)
    seq = sorted([(i, 1) for i in hi] + [(i, -1) for i in lo])
    span = max(1, int(round(20 * k / 3)))
    n, out = len(c), []
    want = (-1, 1, -1) if s > 0 else (1, -1, 1)
    for x in range(2, len(seq)):
        (i1, t1), (i2, t2), (i3, t3) = seq[x - 2], seq[x - 1], seq[x]
        if (t1, t2, t3) != want or i3 + k + span < since:
            continue
        if s > 0:
            q, brk, head = l[i1], h[i2], l[i3]
            if not head < q:
                continue
        else:
            q, brk, head = h[i1], l[i2], h[i3]
            if not head > q:
                continue
        for t in range(i3 + k, min(i3 + k + span, n - 1)):
            if (c[t] > brk) if s > 0 else (c[t] < brk):
                if t >= since:
                    out.append((t, float(q), float(head)))
                break
    return out


def choch_events(h, l, c, smc: dict, s: int, since: int = 0) -> list[tuple[int, float]]:
    """S3: an internal CHoCH the trade's way; the stop at the internal pivot beyond the price, else the 10-candle
    extreme."""
    out = []
    ev = smc["internal_event"]
    for i in np.nonzero(ev[since:] == 2 * s)[0] + since:
        level = smc["internal_low" if s > 0 else "internal_high"][i]
        if math.isfinite(level) and s * (c[i] - level) > 0:
            stop = float(level)
        else:
            a = max(0, i - 9)
            stop = float(l[a:i + 1].min() if s > 0 else h[a:i + 1].max())
        out.append((int(i), stop))
    return out


def ote_orders(t, h, l, smc: dict, step: int, s: int, since: int = 0) -> list[tuple[int, float, float, int, float]]:
    """OTE (research/tools/smc_mining.py T12-T14): a new internal pivot high (long) confirmed while the internal trend is
    up; a limit at the 0.705 retracement of the leg from the internal low, the stop at that low, cancelled if the price
    passes the high first; for 24 candles. Skipped when the price already reached 0.705 in the last 5 candles.
    [(candle, limit, stop, candles valid, cancel level)]."""
    hi, lo, trend = smc["internal_high"], smc["internal_low"], smc["internal_trend"]
    piv = hi if s > 0 else lo
    pp = prev(piv)
    with np.errstate(invalid="ignore"):
        new = np.isfinite(piv) & ~(piv == pp) & (trend == s)
    out = []
    for k in np.nonzero(new[since:])[0] + since:
        top, bot = hi[k], lo[k]
        if not (math.isfinite(top) and math.isfinite(bot) and top > bot):
            continue
        leg = top - bot
        price = top - 0.705 * leg if s > 0 else bot + 0.705 * leg
        stop, cancel = (bot, top) if s > 0 else (top, bot)
        a = max(0, k - 4)
        if (l[a:k + 1].min() <= price) if s > 0 else (h[a:k + 1].max() >= price):
            continue
        out.append((int(k), float(price), float(stop), 24, float(cancel)))
    return out


def forming(o, h, l, c, k: int) -> list[dict]:
    """Patterns still forming at the newest candle (no breakout yet), for the chart notes: double tops/bottoms, head and
    shoulders, and the triangle/rectangle/wedge shapes of chart_patterns(). Descriptive only; never a trigger."""
    f = k / 3
    w = lambda x: max(1, int(round(x * f)))
    n = len(c)
    if n < w(60) + 2 * k:
        return []
    a = atr_mean(h, l, c)
    t = n - 1
    if not np.isfinite(a[t]) or a[t] <= 0:
        return []
    hi, lo = pivots(h, l, k)
    hi = [p for p in hi if p + k <= t]
    lo = [p for p in lo if p + k <= t]
    out = []
    for piv, d, name in ((hi, -1, "double top"), (lo, 1, "double bottom")):
        ext = h if d < 0 else l
        if len(piv) < 2:
            continue
        j1, j2 = piv[-2], piv[-1]
        if not (w(5) <= j2 - j1 <= w(60)) or abs(ext[j1] - ext[j2]) > a[t]:
            continue
        neck = l[j1:j2 + 1].min() if d < 0 else h[j1:j2 + 1].max()
        level = max(ext[j1], ext[j2]) if d < 0 else min(ext[j1], ext[j2])
        if abs(level - neck) < a[t] or t - j2 > w(20):
            continue
        if (neck < c[t] <= level + a[t]) if d < 0 else (level - a[t] <= c[t] < neck):
            out.append({"name": f"{name} forming", "side": d, "k": k, "level": float(level), "neck": float(neck)})
    for piv, d, name in ((hi, -1, "head and shoulders"), (lo, 1, "inverse head and shoulders")):
        ext = h if d < 0 else l
        if len(piv) < 3:
            continue
        s1, hd, s2 = piv[-3], piv[-2], piv[-1]
        if s2 - s1 > w(80) or abs(ext[s1] - ext[s2]) > a[t] or t - s2 > w(20):
            continue
        if -d * (ext[hd] - (max(ext[s1], ext[s2]) if d < 0 else min(ext[s1], ext[s2]))) < 0.5 * a[t]:
            continue
        neck = (max(l[s1:hd + 1].min(), l[hd:s2 + 1].min()) if d < 0 else min(h[s1:hd + 1].max(), h[hd:s2 + 1].max()))
        if (c[t] > neck) if d < 0 else (c[t] < neck):
            out.append({"name": f"{name} forming", "side": d, "k": k, "level": float(ext[hd]), "neck": float(neck)})
    win, slope_min = w(60), 0.03 / f
    hi_arr, lo_arr = np.array(hi, dtype=np.int64), np.array(lo, dtype=np.int64)
    ch = hi_arr[(hi_arr >= t - win) & (hi_arr <= t - 1 - k)][-3:]
    cl = lo_arr[(lo_arr >= t - win) & (lo_arr <= t - 1 - k)][-3:]
    if len(ch) >= 2 and len(cl) >= 2:
        su, iu = _fit(ch.tolist(), h[ch].tolist())
        sl, il = _fit(cl.tolist(), l[cl].tolist())
        nu, nl = su / a[t], sl / a[t]
        flat_u, flat_l = abs(nu) < slope_min, abs(nl) < slope_min
        shape = ("rectangle" if flat_u and flat_l else "ascending triangle" if flat_u and nl > slope_min else
                 "descending triangle" if nu < -slope_min and flat_l else
                 "symmetrical triangle" if nu < -slope_min and nl > slope_min else
                 "rising wedge" if nu > slope_min and nl > slope_min and nl > nu else
                 "falling wedge" if nu < -slope_min and nl < -slope_min and nu < nl else None)
        up_now, lo_now = iu + su * t, il + sl * t
        if shape and lo_now < c[t] < up_now:
            out.append({"name": f"{shape} forming", "side": 0, "k": k, "upper": float(up_now), "lower": float(lo_now)})
    return out
