"""Candle formations for the pattern brain: about 60 one- to five-candle formations (copied 2026-11-13 from
research/tools/patterns_test.py and patterns_more.py, with pandas' rolling mean written in numpy; tests/test_brain.py
checks that the masks are the same).

Every formation is {name: (direction, span, mask)}: +1 bullish / -1 bearish, the number of candles it uses, and a mask
of the candle that completes it. Reversal formations need the trend before them (the close 10 candles earlier).
"""

from __future__ import annotations

import numpy as np

# The groups the brain's setups use (bullish names, bearish names), as research/tools/smc_patterns.py.
GROUPS: dict[str, tuple[set[str], set[str]]] = {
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


def shift(x: np.ndarray, k: int) -> np.ndarray:
    y = np.roll(x, k)
    y[:k] = False if x.dtype == bool else np.nan
    return y


def prev_mean(x: np.ndarray, n: int = 10) -> np.ndarray:
    """The mean of the n values before each one (pandas' shift(1).rolling(n).mean())."""
    out = np.full(len(x), np.nan)
    if len(x) > n:
        cs = np.r_[0.0, np.cumsum(x)]
        out[n:] = (cs[n:-1] - cs[:-n - 1]) / n
    return out


def formations(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray) -> dict[str, tuple[int, int, np.ndarray]]:
    """All formations: the classic ones and the second set."""
    return _classic(o, h, l, c) | _more(o, h, l, c)


def _classic(o, h, l, c) -> dict[str, tuple[int, int, np.ndarray]]:
    S = shift
    body, rng = np.abs(c - o), h - l
    upper, lower = h - np.maximum(o, c), np.minimum(o, c) - l
    bull, bear = c > o, c < o
    avgb, avgr = prev_mean(body), prev_mean(rng)
    down = lambda n: S(c, n) < S(c, n + 10)  # the trend before the formation's first candle
    up = lambda n: S(c, n) > S(c, n + 10)
    o1, h1, l1, c1, b1, bu1, be1, ab1, ar1, up1, lo1 = (S(x, 1) for x in (o, h, l, c, body, bull, bear, avgb, avgr, upper, lower))
    o2, c2, b2, bu2, be2, ab2, up2, lo2 = (S(x, 2) for x in (o, c, body, bull, bear, avgb, upper, lower))
    with np.errstate(invalid="ignore"):
        small = (rng > 0) & (body <= 0.35 * rng)
        hammer = small & (lower >= 2 * body) & (upper <= 0.15 * rng)
        inverted = small & (upper >= 2 * body) & (lower <= 0.15 * rng)
        doji = (rng > 0) & (body <= 0.1 * rng)
        p = {
            "hammer": (1, 1, hammer & down(1)),
            "inverted hammer": (1, 1, inverted & down(1)),
            "dragonfly doji": (1, 1, doji & (upper <= 0.1 * rng) & (lower >= 0.6 * rng) & down(1)),
            "bullish marubozu": (1, 1, bull & (body >= 0.9 * rng) & (body > 1.5 * avgb)),
            "hanging man": (-1, 1, hammer & up(1)),
            "shooting star": (-1, 1, inverted & up(1)),
            "gravestone doji": (-1, 1, doji & (lower <= 0.1 * rng) & (upper >= 0.6 * rng) & up(1)),
            "bearish marubozu": (-1, 1, bear & (body >= 0.9 * rng) & (body > 1.5 * avgb)),
            "bullish engulfing": (1, 2, be1 & bull & (o <= c1) & (c >= o1) & (body > b1) & down(2)),
            "bearish engulfing": (-1, 2, bu1 & bear & (o >= c1) & (c <= o1) & (body > b1) & up(2)),
            "bullish harami": (1, 2, be1 & (b1 > ab1) & bull & (o >= c1) & (c <= o1) & (body < 0.5 * b1) & down(2)),
            "bearish harami": (-1, 2, bu1 & (b1 > ab1) & bear & (o <= c1) & (c >= o1) & (body < 0.5 * b1) & up(2)),
            "piercing line": (1, 2, be1 & (b1 > ab1) & bull & (o <= c1) & (c > (o1 + c1) / 2) & (c < o1) & down(2)),
            "dark cloud cover": (-1, 2, bu1 & (b1 > ab1) & bear & (o >= c1) & (c < (o1 + c1) / 2) & (c > o1) & up(2)),
            "tweezer bottom": (1, 2, be1 & bull & (np.abs(l - l1) <= 0.1 * ar1) & down(2)),
            "tweezer top": (-1, 2, bu1 & bear & (np.abs(h - h1) <= 0.1 * ar1) & up(2)),
            "bullish kicker": (1, 2, be1 & (b1 > ab1) & bull & (o >= o1) & (body > ab1) & down(2)),
            "bearish kicker": (-1, 2, bu1 & (b1 > ab1) & bear & (o <= o1) & (body > ab1) & up(2)),
            "morning star": (1, 3, be2 & (b2 > ab2) & (b1 < 0.3 * b2) & bull & (c > (o2 + c2) / 2) & down(3)),
            "evening star": (-1, 3, bu2 & (b2 > ab2) & (b1 < 0.3 * b2) & bear & (c < (o2 + c2) / 2) & up(3)),
            "three white soldiers": (1, 3, bu2 & bu1 & bull & (c1 > c2) & (c > c1) & (o1 >= o2) & (o1 <= c2) & (o >= o1)
                                     & (o <= c1) & (np.minimum(np.minimum(b2, b1), body) > 0.5 * ab2)
                                     & (upper <= 0.3 * body) & (up1 <= 0.3 * b1) & (up2 <= 0.3 * b2)),
            "three black crows": (-1, 3, be2 & be1 & bear & (c1 < c2) & (c < c1) & (o1 <= o2) & (o1 >= c2) & (o <= o1)
                                  & (o >= c1) & (np.minimum(np.minimum(b2, b1), body) > 0.5 * ab2)
                                  & (lower <= 0.3 * body) & (lo1 <= 0.3 * b1) & (lo2 <= 0.3 * b2)),
        }
        p["three inside up"] = (1, 3, S(p["bullish harami"][2], 1) & bull & (c > o2))
        p["three inside down"] = (-1, 3, S(p["bearish harami"][2], 1) & bear & (c < o2))
        p["three outside up"] = (1, 3, S(p["bullish engulfing"][2], 1) & bull & (c > c1))
        p["three outside down"] = (-1, 3, S(p["bearish engulfing"][2], 1) & bear & (c < c1))
    return {k: (d, n, np.nan_to_num(m, nan=0).astype(bool)) for k, (d, n, m) in p.items()}


def _more(o, h, l, c) -> dict[str, tuple[int, int, np.ndarray]]:
    S = shift
    body, rng = np.abs(c - o), h - l
    upper, lower = h - np.maximum(o, c), np.minimum(o, c) - l
    bull, bear = c > o, c < o
    avgb, avgr = prev_mean(body), prev_mean(rng)
    down = lambda n: S(c, n) < S(c, n + 10)
    up = lambda n: S(c, n) > S(c, n + 10)
    o1, h1, l1, c1, b1, bu1, be1, ab1, ar1, u1 = (S(x, 1) for x in (o, h, l, c, body, bull, bear, avgb, avgr, upper))
    o2, h2, l2, c2, b2, bu2, be2, ab2, ar2, u2 = (S(x, 2) for x in (o, h, l, c, body, bull, bear, avgb, avgr, upper))
    o3, h3, l3, c3, bu3, be3 = (S(x, 3) for x in (o, h, l, c, bull, bear))
    o4, h4, l4, c4, b4, bu4, be4, ab4 = (S(x, 4) for x in (o, h, l, c, body, bull, bear, avgb))
    with np.errstate(invalid="ignore"):
        doji = (rng > 0) & (body <= 0.1 * rng)
        d1, d2 = S(doji, 1), S(doji, 2)
        tol = 0.05 * ar1
        spin = (rng > 0) & (body <= 0.3 * rng) & (body > 0.1 * rng) & (upper >= body) & (lower >= body)
        legs = doji & (upper >= 0.3 * rng) & (lower >= 0.3 * rng)
        wave = (rng > 0) & (body <= 0.15 * rng) & (upper >= 3 * body) & (lower >= 3 * body) & (rng > 1.5 * avgr)
        inside3 = (np.fmax(np.fmax(h3, h2), h1) < h4) & (np.fmin(np.fmin(l3, l2), l1) > l4)
        p = {
            "bullish belt hold": (1, 1, bull & (o - l <= 0.05 * rng) & (body >= 0.6 * rng) & (body > avgb) & down(1)),
            "bearish belt hold": (-1, 1, bear & (h - o <= 0.05 * rng) & (body >= 0.6 * rng) & (body > avgb) & up(1)),
            "bullish spinning top": (1, 1, spin & down(1)),
            "bearish spinning top": (-1, 1, spin & up(1)),
            "long-legged doji after a fall": (1, 1, legs & down(1)),
            "long-legged doji after a rise": (-1, 1, legs & up(1)),
            "high wave after a fall": (1, 1, wave & down(1)),
            "high wave after a rise": (-1, 1, wave & up(1)),
            "bullish harami cross": (1, 2, be1 & (b1 > ab1) & doji & (np.maximum(o, c) <= o1) & (np.minimum(o, c) >= c1)
                                     & down(2)),
            "bearish harami cross": (-1, 2, bu1 & (b1 > ab1) & doji & (np.maximum(o, c) <= c1) & (np.minimum(o, c) >= o1)
                                     & up(2)),
            "bullish separating lines": (1, 2, be1 & bull & (np.abs(o - o1) <= tol) & (body > ab1) & up(2)),
            "bearish separating lines": (-1, 2, bu1 & bear & (np.abs(o - o1) <= tol) & (body > ab1) & down(2)),
            "bullish counterattack": (1, 2, be1 & (b1 > ab1) & bull & (body > ab1) & (np.abs(c - c1) <= tol) & down(2)),
            "bearish counterattack": (-1, 2, bu1 & (b1 > ab1) & bear & (body > ab1) & (np.abs(c - c1) <= tol) & up(2)),
            "on-neck": (-1, 2, be1 & (b1 > ab1) & bull & (o < l1) & (np.abs(c - l1) <= 0.1 * ar1) & down(2)),
            "in-neck": (-1, 2, be1 & (b1 > ab1) & bull & (o < l1) & (c >= c1) & (c <= c1 + 0.1 * b1) & down(2)),
            "thrusting": (-1, 2, be1 & (b1 > ab1) & bull & (o < l1) & (c > c1 + 0.1 * b1) & (c < (o1 + c1) / 2) & down(2)),
            "matching low": (1, 2, be1 & (b1 > ab1) & bear & (np.abs(c - c1) <= tol) & down(2)),
            "matching high": (-1, 2, bu1 & (b1 > ab1) & bull & (np.abs(c - c1) <= tol) & up(2)),
            "homing pigeon": (1, 2, be1 & (b1 > ab1) & bear & (o <= o1) & (c >= c1) & (body < 0.5 * b1) & down(2)),
            "descending hawk": (-1, 2, bu1 & (b1 > ab1) & bull & (o >= o1) & (c <= c1) & (body < 0.5 * b1) & up(2)),
            "morning doji star": (1, 3, be2 & (b2 > ab2) & d1 & bull & (c > (o2 + c2) / 2) & down(3)),
            "evening doji star": (-1, 3, bu2 & (b2 > ab2) & d1 & bear & (c < (o2 + c2) / 2) & up(3)),
            "bullish abandoned baby": (1, 3, be2 & (b2 > ab2) & d1 & (h1 < l2) & (l > h1) & bull & down(3)),
            "bearish abandoned baby": (-1, 3, bu2 & (b2 > ab2) & d1 & (l1 > h2) & (h < l1) & bear & up(3)),
            "bullish tri-star": (1, 3, d2 & d1 & doji & (l1 < np.minimum(l2, l)) & down(3)),
            "bearish tri-star": (-1, 3, d2 & d1 & doji & (h1 > np.maximum(h2, h)) & up(3)),
            "advance block": (-1, 3, bu2 & bu1 & bull & (c1 > c2) & (c > c1) & (b1 < b2) & (body < b1) & (u1 > u2)
                              & (upper > u1) & up(3)),
            "deliberation": (-1, 3, bu2 & bu1 & bull & (b2 > ab2) & (b1 > ab2) & (body < 0.5 * b1) & (c > c1) & up(3)),
            "upside gap two crows": (-1, 3, bu2 & (b2 > ab2) & be1 & (c1 > c2) & bear & (o >= o1) & (c < c1) & (c > c2)
                                     & up(3)),
            "unique three river": (1, 3, be2 & (b2 > ab2) & be1 & (l1 < l2) & (c1 > c2) & (o1 < o2) & bull
                                   & (body < 0.5 * b1) & (c < c1) & down(3)),
            "stick sandwich": (1, 3, be2 & bu1 & bear & (np.abs(c - c2) <= 0.05 * ar2) & (c1 > o2) & down(3)),
            "identical three crows": (-1, 3, be2 & be1 & bear & (np.abs(o1 - c2) <= tol) & (np.abs(o - c1) <= tol)
                                      & (c1 < c2) & (c < c1) & (np.minimum(np.minimum(b2, b1), body) > 0.5 * ab2) & up(3)),
            "bullish three-line strike": (1, 4, bu3 & bu2 & bu1 & (c2 > c3) & (c1 > c2) & bear & (o >= c1) & (c <= o3)),
            "bearish three-line strike": (-1, 4, be3 & be2 & be1 & (c2 < c3) & (c1 < c2) & bull & (o <= c1) & (c >= o3)),
            "rising three methods": (1, 5, bu4 & (b4 > ab4) & inside3 & bull & (c > c4) & (body > ab4)),
            "falling three methods": (-1, 5, be4 & (b4 > ab4) & inside3 & bear & (c < c4) & (body > ab4)),
            "ladder bottom": (1, 5, be4 & be3 & be2 & (c3 < c4) & (c2 < c3) & be1 & (u1 > b1) & bull & (o > o1) & down(5)),
        }
    return {k: (d, n, np.nan_to_num(m, nan=0).astype(bool)) for k, (d, n, m) in p.items()}


def stop_of(l: np.ndarray, h: np.ndarray, i: int, d: int, span: int) -> float:
    """The formation's extreme: the lowest low (bullish) / highest high (bearish) of its candles."""
    a = max(0, i - span + 1)
    return float(l[a:i + 1].min() if d > 0 else h[a:i + 1].max())


def group_events(form: dict, l: np.ndarray, h: np.ndarray, s: int, since: int = 0) -> dict[str, list[tuple[int, float]]]:
    """The K1-K8 triggers for a side: {group: [(candle, stop)]} from candle `since` on; when two formations of a group
    complete on the same candle, the stop is the farther one."""
    out = {}
    for name, (bull, bear) in GROUPS.items():
        stops: dict[int, float] = {}
        for fname in (bull if s > 0 else bear):
            d, span, mask = form[fname]
            for i in np.nonzero(mask[since:])[0] + since:
                if i < span:
                    continue
                sp = stop_of(l, h, int(i), d, span)
                stops[int(i)] = sp if int(i) not in stops else (min(stops[int(i)], sp) if s > 0 else max(stops[int(i)], sp))
        out[name] = sorted(stops.items())
    return out
