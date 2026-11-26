r"""Open-source TradingView indicators as buy/sell triggers, in numpy, for the 2026-11-08 indicator tournament
(research/notes/2026-11-08-new-info-plan.md). Research only; the agent reads its indicators from TradingView.

Each function takes the closed 15m candles (arrays o, h, l, c, v) and returns (longs, shorts): True on the candle where
the indicator turns long / short, using only that candle and earlier ones (nothing repaints). The formulas follow the
public Pine scripts named in each docstring, with their default inputs unless the plan says otherwise.
"""
from __future__ import annotations

import numpy as np

NAN = np.nan


# ---- building blocks (Pine semantics) ----------------------------------------------------------------------------

def ema(x: np.ndarray, n: int) -> np.ndarray:
    """ta.ema: alpha 2/(n+1), seeded with the first value."""
    a = 2.0 / (n + 1)
    out = np.empty(len(x))
    s = NAN
    for i, v in enumerate(x):
        if np.isnan(v):
            out[i] = s
            continue
        s = v if np.isnan(s) else a * v + (1 - a) * s
        out[i] = s
    return out


def rma(x: np.ndarray, n: int) -> np.ndarray:
    """ta.rma: alpha 1/n, seeded with the SMA of the first n values."""
    out = np.full(len(x), NAN)
    s, buf = NAN, []
    for i, v in enumerate(x):
        if np.isnan(s):
            if not np.isnan(v):
                buf.append(v)
            if len(buf) == n:
                s = sum(buf) / n
            out[i] = s
        else:
            s = (v + (n - 1) * s) / n
            out[i] = s
    return out


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), NAN)
    cs = np.cumsum(np.insert(np.nan_to_num(x), 0, 0.0))
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def wma(x: np.ndarray, n: int) -> np.ndarray:
    w = np.arange(1, n + 1, dtype=float)
    out = np.full(len(x), NAN)
    if len(x) >= n:
        out[n - 1:] = np.convolve(x, w[::-1], mode="valid") / w.sum()
    return out


def highest(x: np.ndarray, n: int) -> np.ndarray:
    from numpy.lib.stride_tricks import sliding_window_view
    out = np.full(len(x), NAN)
    out[n - 1:] = sliding_window_view(x, n).max(axis=1)
    return out


def lowest(x: np.ndarray, n: int) -> np.ndarray:
    from numpy.lib.stride_tricks import sliding_window_view
    out = np.full(len(x), NAN)
    out[n - 1:] = sliding_window_view(x, n).min(axis=1)
    return out


def true_range(h, l, c):
    pc = np.r_[NAN, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    return tr


def atr(h, l, c, n):
    return rma(true_range(h, l, c), n)


def cross_up(a, b):
    pa, pb = np.r_[NAN, a[:-1]], np.r_[NAN, b[:-1]]
    return (a > b) & (pa <= pb)


def cross_down(a, b):
    pa, pb = np.r_[NAN, a[:-1]], np.r_[NAN, b[:-1]]
    return (a < b) & (pa >= pb)


def flips(direction: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Signals where a +1/-1 direction changes (0 = undefined)."""
    prev = np.r_[0, direction[:-1]]
    return (direction == 1) & (prev == -1), (direction == -1) & (prev == 1)


# ---- the indicators ---------------------------------------------------------------------------------------------

def supertrend(o, h, l, c, v, factor=3.0, n=10):
    """ta.supertrend(factor, atrPeriod), line by line (Pine's direction 1 = down, -1 = up; returned as +1 up)."""
    a = atr(h, l, c, n)
    hl2 = (h + l) / 2
    ub_raw, lb_raw = hl2 + factor * a, hl2 - factor * a
    ub, lb = np.full(len(c), NAN), np.full(len(c), NAN)
    d = np.zeros(len(c), int)
    pine_prev = 1
    for i in range(len(c)):
        if np.isnan(a[i]):
            continue
        plb = lb[i - 1] if i > 0 and not np.isnan(lb[i - 1]) else 0.0  # nz(lowerBand[1])
        pub = ub[i - 1] if i > 0 and not np.isnan(ub[i - 1]) else 0.0  # nz(upperBand[1])
        lb[i] = lb_raw[i] if (lb_raw[i] > plb or c[i - 1] < plb) else plb
        ub[i] = ub_raw[i] if (ub_raw[i] < pub or c[i - 1] > pub) else pub
        if i == 0 or np.isnan(a[i - 1]):
            pine = 1
        elif pine_prev == 1:  # the previous supertrend was the upper band
            pine = -1 if c[i] > ub[i] else 1
        else:
            pine = 1 if c[i] < lb[i] else -1
        pine_prev = pine
        d[i] = -pine
    return flips(d)


def ut_bot(o, h, l, c, v, key=1.0, n=10):
    """UT Bot Alerts (QuantNomad): an ATR trailing stop; buy when the close crosses above it."""
    nloss = key * atr(h, l, c, n)
    stop = np.zeros(len(c))
    for i in range(1, len(c)):
        p = stop[i - 1]
        if np.isnan(nloss[i]):
            stop[i] = p
        elif c[i] > p and c[i - 1] > p:
            stop[i] = max(p, c[i] - nloss[i])
        elif c[i] < p and c[i - 1] < p:
            stop[i] = min(p, c[i] + nloss[i])
        else:
            stop[i] = c[i] - nloss[i] if c[i] > p else c[i] + nloss[i]
    valid = ~np.isnan(nloss)
    return cross_up(c, stop) & valid, cross_down(c, stop) & valid


def range_filter(o, h, l, c, v, per=100, mult=3.0):
    """Range Filter Buy and Sell (DonovanWall / guikroth)."""
    avrng = ema(np.abs(c - np.r_[c[0], c[:-1]]), per)
    rng = ema(avrng, per * 2 - 1) * mult
    filt = np.empty(len(c))
    filt[0] = c[0]
    for i in range(1, len(c)):
        p, r = filt[i - 1], rng[i]
        if c[i] > p:
            filt[i] = p if c[i] - r < p else c[i] - r
        else:
            filt[i] = p if c[i] + r > p else c[i] + r
    upward = np.zeros(len(c))
    downward = np.zeros(len(c))
    for i in range(1, len(c)):
        upward[i] = upward[i - 1] + 1 if filt[i] > filt[i - 1] else (0 if filt[i] < filt[i - 1] else upward[i - 1])
        downward[i] = downward[i - 1] + 1 if filt[i] < filt[i - 1] else (0 if filt[i] > filt[i - 1] else downward[i - 1])
    pc = np.r_[c[0], c[:-1]]
    long_cond = (c > filt) & (upward > 0) & ((c > pc) | (c < pc))
    short_cond = (c < filt) & (downward > 0) & ((c < pc) | (c > pc))
    cond = np.zeros(len(c), int)
    longs, shorts = np.zeros(len(c), bool), np.zeros(len(c), bool)
    for i in range(1, len(c)):
        cond[i] = 1 if long_cond[i] else (-1 if short_cond[i] else cond[i - 1])
        longs[i] = long_cond[i] and cond[i - 1] == -1
        shorts[i] = short_cond[i] and cond[i - 1] == 1
    return longs, shorts


def ssl_channel(o, h, l, c, v, n=10):
    """SSL Channel (ErwinBeckers)."""
    sh, sl_ = sma(h, n), sma(l, n)
    d = np.zeros(len(c), int)
    for i in range(len(c)):
        d[i] = 1 if c[i] > sh[i] else (-1 if c[i] < sl_[i] else (d[i - 1] if i else 0))
    return flips(d)


def halftrend(o, h, l, c, v, amplitude=2, deviation=2):
    """HalfTrend (everget)."""
    a2 = atr(h, l, c, 100) / 2
    hma_, lma = sma(h, amplitude), sma(l, amplitude)
    trend, nxt = 0, 0
    max_low, min_high = l[0], h[0]
    out = np.zeros(len(c), int)
    for i in range(len(c)):
        hp = h[max(0, i - amplitude + 1):i + 1].max()
        lp = l[max(0, i - amplitude + 1):i + 1].min()
        if nxt == 1:
            max_low = max(lp, max_low)
            if hma_[i] < max_low and c[i] < (l[i - 1] if i else l[i]):
                trend, nxt, min_high = 1, 0, hp
        else:
            min_high = min(hp, min_high)
            if lma[i] > min_high and c[i] > (h[i - 1] if i else h[i]):
                trend, nxt, max_low = 0, 1, lp
        out[i] = 1 if trend == 0 else -1
    out[np.isnan(a2)] = 0
    return flips(out)


def chandelier(o, h, l, c, v, n=22, mult=3.0):
    """Chandelier Exit (everget, use close for extremums)."""
    a = mult * atr(h, l, c, n)
    hi, lo = highest(c, n), lowest(c, n)
    ls, ss = hi - a, lo + a
    d = np.zeros(len(c), int)
    lsp, ssp = NAN, NAN
    for i in range(len(c)):
        if np.isnan(ls[i]):
            continue
        cur_l = max(ls[i], lsp) if not np.isnan(lsp) and c[i - 1] > lsp else ls[i]
        cur_s = min(ss[i], ssp) if not np.isnan(ssp) and c[i - 1] < ssp else ss[i]
        prev_d = d[i - 1] if i else 1
        d[i] = 1 if (not np.isnan(ssp) and c[i] > ssp) else (-1 if (not np.isnan(lsp) and c[i] < lsp) else (prev_d or 1))
        lsp, ssp = cur_l, cur_s
    return flips(d)


def hull(o, h, l, c, v, n=55):
    """Hull Suite (InSilico): HMA rising against two bars ago."""
    hm = wma(2 * wma(c, n // 2) - wma(c, n), int(round(np.sqrt(n))))
    prev2 = np.r_[NAN, NAN, hm[:-2]]
    d = np.where(hm > prev2, 1, np.where(hm < prev2, -1, 0))
    for i in range(1, len(d)):
        if d[i] == 0:
            d[i] = d[i - 1]
    return flips(d)


def macd_cross(o, h, l, c, v, fast=12, slow=26, sig=9):
    m = ema(c, fast) - ema(c, slow)
    s = ema(m, sig)
    return cross_up(m, s), cross_down(m, s)


def ema_cross(o, h, l, c, v, fast=9, slow=21):
    a, b = ema(c, fast), ema(c, slow)
    return cross_up(a, b), cross_down(a, b)


def donchian(o, h, l, c, v, n=20):
    """A close beyond the previous n candles' high / low; a signal when the side changes."""
    hi, lo = np.r_[NAN, highest(h, n)[:-1]], np.r_[NAN, lowest(l, n)[:-1]]
    d = np.zeros(len(c), int)
    for i in range(len(c)):
        d[i] = 1 if c[i] > hi[i] else (-1 if c[i] < lo[i] else (d[i - 1] if i else 0))
    return flips(d)


def psar(o, h, l, c, v, start=0.02, inc=0.02, mx=0.2):
    """ta.sar: a signal when the SAR flips sides."""
    n = len(c)
    d = np.zeros(n, int)
    up, af = True, start
    ep, sar = h[0], l[0]
    for i in range(1, n):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < sar:
                up, sar, ep, af = False, ep, l[i], start
            elif h[i] > ep:
                ep, af = h[i], min(af + inc, mx)
        else:
            sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > sar:
                up, sar, ep, af = True, ep, h[i], start
            elif l[i] < ep:
                ep, af = l[i], min(af + inc, mx)
        d[i] = 1 if up else -1
    return flips(d)


def wavetrend(o, h, l, c, v, n1=10, n2=21):
    """WaveTrend Oscillator (LazyBear): wt1 crossing wt2."""
    ap = (h + l + c) / 3
    esa = ema(ap, n1)
    d = ema(np.abs(ap - esa), n1)
    ci = (ap - esa) / (0.015 * np.where(d == 0, NAN, d))
    wt1 = ema(np.nan_to_num(ci), n2)
    wt2 = sma(wt1, 4)
    return cross_up(wt1, wt2), cross_down(wt1, wt2)


def squeeze_zero(o, h, l, c, v, momentum: np.ndarray | None = None):
    """Squeeze Momentum [LazyBear]: the momentum crossing zero (momentum from long_indicators.squeeze)."""
    z = np.zeros(len(momentum))
    return cross_up(momentum, z), cross_down(momentum, z)


def zerolag_flip(o, h, l, c, v, trend: np.ndarray | None = None):
    """Zero Lag Trend Signals [AlgoAlpha] 70/1.2: the trend turning (trend from long_indicators.zerolag bands)."""
    return flips(trend)


def ichimoku_tk(o, h, l, c, v, conv=9, base=26):
    t = (highest(h, conv) + lowest(l, conv)) / 2
    k = (highest(h, base) + lowest(l, base)) / 2
    return cross_up(t, k), cross_down(t, k)


def heikin_ashi(o, h, l, c, v):
    hc = (o + h + l + c) / 4
    ho = np.empty(len(c))
    ho[0] = (o[0] + c[0]) / 2
    for i in range(1, len(c)):
        ho[i] = (ho[i - 1] + hc[i - 1]) / 2
    d = np.where(hc > ho, 1, np.where(hc < ho, -1, 0))
    for i in range(1, len(d)):
        if d[i] == 0:
            d[i] = d[i - 1]
    return flips(d)


def kama(o, h, l, c, v, n=10, fast=2, slow=30):
    change = np.abs(c - np.r_[np.full(n, NAN), c[:-n]])
    vol = np.full(len(c), NAN)
    dc = np.abs(np.diff(c, prepend=c[0]))
    cs = np.cumsum(dc)
    vol[n:] = cs[n:] - cs[:-n]
    er = np.where(vol > 0, change / vol, 0.0)
    fsc, ssc = 2 / (fast + 1), 2 / (slow + 1)
    sc = (np.nan_to_num(er) * (fsc - ssc) + ssc) ** 2
    k = np.empty(len(c))
    k[0] = c[0]
    for i in range(1, len(c)):
        k[i] = k[i - 1] + sc[i] * (c[i] - k[i - 1])
    d = np.where(k > np.r_[k[0], k[:-1]], 1, np.where(k < np.r_[k[0], k[:-1]], -1, 0))
    for i in range(1, len(d)):
        if d[i] == 0:
            d[i] = d[i - 1]
    d[:n] = 0
    return flips(d)


def rsi50(o, h, l, c, v, n=14):
    ch = np.diff(c, prepend=c[0])
    up, dn = rma(np.maximum(ch, 0), n), rma(np.maximum(-ch, 0), n)
    r = np.where(dn == 0, 100.0, 100 - 100 / (1 + up / np.where(dn == 0, NAN, dn)))
    fifty = np.full(len(c), 50.0)
    return cross_up(r, fifty), cross_down(r, fifty)


TRIGGERS = {
    "Supertrend 10/3": supertrend,
    "UT Bot 1/10": ut_bot,
    "Range Filter 100/3": range_filter,
    "SSL Channel 10": ssl_channel,
    "HalfTrend 2/2": halftrend,
    "Chandelier Exit 22/3": chandelier,
    "Hull MA 55": hull,
    "MACD 12/26/9 cross": macd_cross,
    "EMA 9/21 cross": ema_cross,
    "Donchian 20 breakout": donchian,
    "Parabolic SAR": psar,
    "WaveTrend 10/21 cross": wavetrend,
    "Squeeze zero cross": squeeze_zero,
    "Zero Lag 70/1.2 flip": zerolag_flip,
    "Ichimoku TK 9/26": ichimoku_tk,
    "Heikin-Ashi flip": heikin_ashi,
    "KAMA 10/2/30": kama,
    "RSI 14 cross 50": rsi50,
}

# the two neighbouring settings of each, for the robustness check of a winner
NEIGHBOURS = {
    "Supertrend 10/3": [("Supertrend 10/2.5", supertrend, {"factor": 2.5}), ("Supertrend 10/3.5", supertrend, {"factor": 3.5})],
    "UT Bot 1/10": [("UT Bot 0.8/10", ut_bot, {"key": 0.8}), ("UT Bot 1.2/10", ut_bot, {"key": 1.2})],
    "Range Filter 100/3": [("Range Filter 80/3", range_filter, {"per": 80}), ("Range Filter 120/3", range_filter, {"per": 120})],
    "SSL Channel 10": [("SSL Channel 8", ssl_channel, {"n": 8}), ("SSL Channel 12", ssl_channel, {"n": 12})],
    "HalfTrend 2/2": [("HalfTrend 3/2", halftrend, {"amplitude": 3}), ("HalfTrend 2/2.5", halftrend, {"deviation": 2.5})],
    "Chandelier Exit 22/3": [("Chandelier 22/2.5", chandelier, {"mult": 2.5}), ("Chandelier 22/3.5", chandelier, {"mult": 3.5})],
    "Hull MA 55": [("Hull MA 45", hull, {"n": 45}), ("Hull MA 65", hull, {"n": 65})],
    "MACD 12/26/9 cross": [("MACD 10/24/9", macd_cross, {"fast": 10, "slow": 24}), ("MACD 14/28/9", macd_cross, {"fast": 14, "slow": 28})],
    "EMA 9/21 cross": [("EMA 8/21", ema_cross, {"fast": 8}), ("EMA 10/24", ema_cross, {"fast": 10, "slow": 24})],
    "Donchian 20 breakout": [("Donchian 16", donchian, {"n": 16}), ("Donchian 24", donchian, {"n": 24})],
    "Parabolic SAR": [("PSAR 0.015", psar, {"start": 0.015, "inc": 0.015}), ("PSAR 0.025", psar, {"start": 0.025, "inc": 0.025})],
    "WaveTrend 10/21 cross": [("WaveTrend 9/19", wavetrend, {"n1": 9, "n2": 19}), ("WaveTrend 11/23", wavetrend, {"n1": 11, "n2": 23})],
    "Ichimoku TK 9/26": [("Ichimoku 8/24", ichimoku_tk, {"conv": 8, "base": 24}), ("Ichimoku 10/30", ichimoku_tk, {"conv": 10, "base": 30})],
    "KAMA 10/2/30": [("KAMA 8/2/30", kama, {"n": 8}), ("KAMA 12/2/30", kama, {"n": 12})],
    "RSI 14 cross 50": [("RSI 12 cross 50", rsi50, {"n": 12}), ("RSI 16 cross 50", rsi50, {"n": 16})],
}
