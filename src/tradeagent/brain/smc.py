"""Smart Money Concepts [LuxAlgo] version 7.0 in Python, for the pattern brain (copied 2026-11-13 from
research/tools/smc_port.py; the source is research/pine/smc_luxalgo.pine, CC BY-NC-SA 4.0 (c) LuxAlgo). The user's
Market_check settings are the defaults: internal structure 5 and swing structure 50 with the confluence filter, internal
and swing order blocks (ATR(200) filter, High/Low mitigation), EQH/EQL (3 bars, 0.1 ATR), fair value gaps (auto
threshold, chart timeframe) and the strong/weak high/low (trailing extremes).

The Pine script's order of execution on each candle is kept, Pine's na rules included (a comparison with na is false;
math.max/min with na is na; ta.cum skips na), because the values depend on it. The research copy equals TradingView's
values on the user's chart (17,917 of 17,917, research/tools/smc_validate.py); tests/test_brain.py checks that this copy
equals the research copy.

    out = compute(time_ms, open, high, low, close)   # numpy arrays of one market and timeframe
    out["swing_trend"], out["internal_event"], out["int_bull_ob_top"], out["alerts"]["Bullish FVG"], ...
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

BULLISH, BEARISH = 1, -1
NAN = float("nan")

ALERTS = ("Internal Bullish BOS", "Internal Bullish CHoCH", "Internal Bearish BOS", "Internal Bearish CHoCH",
          "Bullish BOS", "Bullish CHoCH", "Bearish BOS", "Bearish CHoCH",
          "Bullish Internal OB Breakout", "Bearish Internal OB Breakout", "Bullish Swing OB Breakout",
          "Bearish Swing OB Breakout", "Equal Highs", "Equal Lows", "Bullish FVG", "Bearish FVG")


@dataclass
class Settings:
    swing_len: int = 50
    internal_len: int = 5
    eq_len: int = 3
    eq_threshold: float = 0.1
    confluence: bool = True
    internal_obs: bool = True
    swing_obs: bool = True
    ob_filter_atr: bool = True        # False: cumulative mean range
    ob_mitigation_highlow: bool = True  # False: close
    equal_highs_lows: bool = True
    fvg: bool = True
    fvg_auto_threshold: bool = True
    trailing: bool = True             # "Show Strong/Weak High/Low" or "Premium/Discount Zones" on
    show_internals: bool = True
    show_structure: bool = True


class Pivot:
    __slots__ = ("current", "last", "crossed", "bar_index")

    def __init__(self) -> None:
        self.current, self.last, self.crossed, self.bar_index = NAN, NAN, False, 0


def _lt(a: float, b: float) -> bool:  # Pine: any comparison with na is false
    return a < b


def _ne(a: float, b: float) -> bool:
    return not (math.isnan(a) or math.isnan(b)) and a != b


def _rma(x: np.ndarray, n: int) -> np.ndarray:
    """Pine ta.rma: na until n values, seeded with their simple mean."""
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    out[n - 1] = x[:n].mean()
    a = 1.0 / n
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def compute(t: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
            s: Settings | None = None) -> dict:
    s = s or Settings()
    n = len(c)
    o, h, l, c = (np.asarray(a, dtype=float) for a in (o, h, l, c))
    prev_c = np.r_[np.nan, c[:-1]]
    tr = np.where(np.isnan(prev_c), h - l, np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c))))
    atr = _rma(tr, 200)
    if s.ob_filter_atr:
        vol = atr
    else:
        idx = np.arange(n, dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            vol = np.where(idx > 0, np.cumsum(tr) / idx, np.nan)
    with np.errstate(invalid="ignore"):
        high_vol = (h - l) >= 2 * vol  # NaN compares False
    parsed_high = np.where(high_vol, l, h)
    parsed_low = np.where(high_vol, h, l)

    # rolling extremes of the last `size` candles (ta.highest/ta.lowest), for the three structure sizes
    def rolling(a: np.ndarray, size: int, fn) -> np.ndarray:
        out = np.full(n, np.nan)
        if n >= size:
            out[size - 1:] = fn(np.lib.stride_tricks.sliding_window_view(a, size), axis=1)
        return out

    sizes = {s.swing_len, s.internal_len, s.eq_len}
    highest = {k: rolling(h, k, np.max) for k in sizes}
    lowest = {k: rolling(l, k, np.min) for k in sizes}

    swing_high, swing_low, int_high, int_low, eq_high, eq_low = (Pivot() for _ in range(6))
    swing_trend = internal_trend = 0
    trail_top = trail_bottom = NAN
    legs = {"swing": 0, "internal": 0, "eq": 0}
    prev_legs: dict[str, float] = {"swing": NAN, "internal": NAN, "eq": NAN}
    cross_hist = {k: NAN for k in ("ib", "is", "sb", "ss")}  # last level seen by each ta.crossover/under call site
    bull_bar = bear_bar = True  # `var` in displayStructure, one per call site; reassigned every bar with the filter
    int_obs: list[tuple[float, float, int, int]] = []   # (high, low, time, bias), newest first
    swing_obs: list[tuple[float, float, int, int]] = []
    fvgs: list[list] = []  # [top, bottom, bias, created], newest first (a bearish gap has top = its lower edge)
    fvg_bull_max_bottom = fvg_bear_min_top = NAN  # a quick test: can any gap be deleted on this candle?
    fvg_cum = 0.0
    eq_high_level = eq_low_level = NAN

    keys = ("int_bull_ob_created", "int_bear_ob_created", "swing_bull_ob_created", "swing_bear_ob_created",
            "bull_fvg_created", "bear_fvg_created", "swing_trend", "internal_trend", "swing_event", "internal_event", "swing_high", "swing_low",
            "internal_high", "internal_low", "trail_top", "trail_bottom", "premium_discount",
            "int_bull_ob_top", "int_bull_ob_bottom", "int_bear_ob_top", "int_bear_ob_bottom",
            "swing_bull_ob_top", "swing_bull_ob_bottom", "swing_bear_ob_top", "swing_bear_ob_bottom",
            "bull_fvg_top", "bull_fvg_bottom", "bear_fvg_top", "bear_fvg_bottom", "eqh_level", "eql_level",
            # research only (not plotted): the newest order block of each kind broken on this candle (breaker blocks)
            "int_bull_ob_broken_top", "int_bull_ob_broken_bottom", "int_bear_ob_broken_top", "int_bear_ob_broken_bottom",
            "swing_bull_ob_broken_top", "swing_bull_ob_broken_bottom", "swing_bear_ob_broken_top",
            "swing_bear_ob_broken_bottom")
    out = {k: np.full(n, np.nan) for k in keys}
    alerts = {k: np.zeros(n, dtype=bool) for k in ALERTS}

    def structure(i: int, size: int, kind: str) -> None:
        nonlocal trail_top, trail_bottom, eq_high_level, eq_low_level
        leg = legs[kind]
        if i >= size:
            if h[i - size] > highest[size][i]:
                leg = 0
            elif l[i - size] < lowest[size][i]:
                leg = 1
        legs[kind] = leg
        change = leg - prev_legs[kind]  # NaN on the first candle
        prev_legs[kind] = leg
        if math.isnan(change) or change == 0:
            return
        if change == 1:  # a bullish leg starts: the candle `size` ago is a pivot low
            p = eq_low if kind == "eq" else int_low if kind == "internal" else swing_low
            if kind == "eq" and _lt(abs(p.current - l[i - size]), s.eq_threshold * atr[i]):
                alerts["Equal Lows"][i] = True
                eq_low_level = l[i - size]
            p.last, p.current, p.crossed, p.bar_index = p.current, l[i - size], False, i - size
            if kind == "swing":
                trail_bottom = p.current
        else:  # a bearish leg starts: a pivot high
            p = eq_high if kind == "eq" else int_high if kind == "internal" else swing_high
            if kind == "eq" and _lt(abs(p.current - h[i - size]), s.eq_threshold * atr[i]):
                alerts["Equal Highs"][i] = True
                eq_high_level = h[i - size]
            p.last, p.current, p.crossed, p.bar_index = p.current, h[i - size], False, i - size
            if kind == "swing":
                trail_top = p.current

    def store_ob(i: int, p: Pivot, internal: bool, bias: int) -> None:
        if not ((internal and s.internal_obs) or (not internal and s.swing_obs)):
            return
        if bias == BEARISH:
            seg = parsed_high[p.bar_index:i]
            k = p.bar_index + int(np.argmax(seg))
        else:
            seg = parsed_low[p.bar_index:i]
            k = p.bar_index + int(np.argmin(seg))
        arr = int_obs if internal else swing_obs
        if len(arr) >= 100:
            arr.pop()
        arr.insert(0, (float(parsed_high[k]), float(parsed_low[k]), int(t[k]), bias, i))

    def display(i: int, internal: bool) -> None:
        nonlocal swing_trend, internal_trend, bull_bar, bear_bar
        if s.confluence:
            upper = h[i] - max(c[i], o[i])
            ref = min(c[i], o[i] - l[i])
            bull_bar, bear_bar = upper > ref, upper < ref
        trend = internal_trend if internal else swing_trend
        # bullish break of the high pivot
        p = int_high if internal else swing_high
        extra = (_ne(int_high.current, swing_high.current) and bull_bar) if internal else True
        key = "ib" if internal else "sb"
        lvl, prev = p.current, cross_hist[key]
        cross_hist[key] = lvl
        crossover = i > 0 and c[i] > lvl and c[i - 1] <= prev  # NaN compares False
        if crossover and not p.crossed and extra:
            choch = trend == BEARISH
            if internal:
                alerts["Internal Bullish CHoCH" if choch else "Internal Bullish BOS"][i] = True
            else:
                alerts["Bullish CHoCH" if choch else "Bullish BOS"][i] = True
            p.crossed = True
            trend = BULLISH
            store_ob(i, p, internal, BULLISH)
        # bearish break of the low pivot
        p = int_low if internal else swing_low
        extra = (_ne(int_low.current, swing_low.current) and bear_bar) if internal else True
        key = "is" if internal else "ss"
        lvl, prev = p.current, cross_hist[key]
        cross_hist[key] = lvl
        crossunder = i > 0 and c[i] < lvl and c[i - 1] >= prev
        if crossunder and not p.crossed and extra:
            choch = trend == BULLISH
            if internal:
                alerts["Internal Bearish CHoCH" if choch else "Internal Bearish BOS"][i] = True
            else:
                alerts["Bearish CHoCH" if choch else "Bearish BOS"][i] = True
            p.crossed = True
            trend = BEARISH
            store_ob(i, p, internal, BEARISH)
        if internal:
            internal_trend = trend
        else:
            swing_trend = trend

    def delete_obs(i: int, internal: bool) -> None:
        arr = int_obs if internal else swing_obs
        bear_src = h[i] if s.ob_mitigation_highlow else c[i]
        bull_src = l[i] if s.ob_mitigation_highlow else c[i]
        name = "int" if internal else "swing"
        k = 0
        while k < len(arr):  # Pine's for...in with remove(): the element after a removed one is skipped this candle
            ob = arr[k]
            if bear_src > ob[0] and ob[3] == BEARISH:
                alerts["Bearish Internal OB Breakout" if internal else "Bearish Swing OB Breakout"][i] = True
                if math.isnan(out[f"{name}_bear_ob_broken_top"][i]):
                    out[f"{name}_bear_ob_broken_top"][i], out[f"{name}_bear_ob_broken_bottom"][i] = ob[0], ob[1]
                arr.pop(k)
            elif bull_src < ob[1] and ob[3] == BULLISH:
                alerts["Bullish Internal OB Breakout" if internal else "Bullish Swing OB Breakout"][i] = True
                if math.isnan(out[f"{name}_bull_ob_broken_top"][i]):
                    out[f"{name}_bull_ob_broken_top"][i], out[f"{name}_bull_ob_broken_bottom"][i] = ob[0], ob[1]
                arr.pop(k)
            k += 1

    for i in range(n):
        if s.trailing:  # updateTrailingExtremes (math.max with na stays na)
            trail_top = max(h[i], trail_top) if not math.isnan(trail_top) else NAN
            trail_bottom = min(l[i], trail_bottom) if not math.isnan(trail_bottom) else NAN
        if s.fvg and fvgs and (l[i] < fvg_bull_max_bottom or h[i] > fvg_bear_min_top):
            k = 0  # deleteFairValueGaps (Pine's for...in with remove(): the next gap is skipped this candle)
            while k < len(fvgs):
                g = fvgs[k]
                if (l[i] < g[1] and g[2] == BULLISH) or (h[i] > g[0] and g[2] == BEARISH):
                    fvgs.pop(k)
                k += 1
            fvg_bull_max_bottom = max((g[1] for g in fvgs if g[2] == BULLISH), default=NAN)
            fvg_bear_min_top = min((g[0] for g in fvgs if g[2] == BEARISH), default=NAN)
        structure(i, s.swing_len, "swing")
        structure(i, s.internal_len, "internal")
        if s.equal_highs_lows:
            structure(i, s.eq_len, "eq")
        if s.show_internals or s.internal_obs:
            display(i, True)
        if s.show_structure or s.swing_obs or s.trailing:
            display(i, False)
        if s.internal_obs:
            delete_obs(i, True)
        if s.swing_obs:
            delete_obs(i, False)
        if s.fvg:  # drawFairValueGaps on the chart's own timeframe
            delta = (c[i - 1] - o[i - 1]) / (o[i - 1] * 100) if i > 0 else NAN
            if not math.isnan(delta):
                fvg_cum += abs(delta)
            threshold = (fvg_cum / i * 2 if i > 0 else NAN) if s.fvg_auto_threshold else 0.0
            if i >= 2:
                if l[i] > h[i - 2] and c[i - 1] > h[i - 2] and delta > threshold:
                    alerts["Bullish FVG"][i] = True
                    fvgs.insert(0, [l[i], h[i - 2], BULLISH, i])
                    fvg_bull_max_bottom = h[i - 2] if math.isnan(fvg_bull_max_bottom) else max(fvg_bull_max_bottom, h[i - 2])
                if h[i] < l[i - 2] and c[i - 1] < l[i - 2] and -delta > threshold:
                    alerts["Bearish FVG"][i] = True
                    fvgs.insert(0, [h[i], l[i - 2], BEARISH, i])
                    fvg_bear_min_top = h[i] if math.isnan(fvg_bear_min_top) else min(fvg_bear_min_top, h[i])

        # the agent values (research/pine/smc_luxalgo_agent_values.pine)
        out["swing_trend"][i], out["internal_trend"][i] = swing_trend, internal_trend
        a = alerts
        out["swing_event"][i] = (2 if a["Bullish CHoCH"][i] else 1 if a["Bullish BOS"][i] else -2 if a["Bearish CHoCH"][i]
                                 else -1 if a["Bearish BOS"][i] else 0)
        out["internal_event"][i] = (2 if a["Internal Bullish CHoCH"][i] else 1 if a["Internal Bullish BOS"][i]
                                    else -2 if a["Internal Bearish CHoCH"][i] else -1 if a["Internal Bearish BOS"][i] else 0)
        out["swing_high"][i], out["swing_low"][i] = swing_high.current, swing_low.current
        out["internal_high"][i], out["internal_low"][i] = int_high.current, int_low.current
        out["trail_top"][i], out["trail_bottom"][i] = trail_top, trail_bottom
        rng = trail_top - trail_bottom
        out["premium_discount"][i] = (c[i] - trail_bottom) / rng if rng > 0 else NAN
        for name, arr in (("int", int_obs), ("swing", swing_obs)):
            for bias, tag in ((BULLISH, "bull"), (BEARISH, "bear")):
                ob = next((x for x in arr if x[3] == bias), None)
                if ob is not None:
                    out[f"{name}_{tag}_ob_top"][i], out[f"{name}_{tag}_ob_bottom"][i] = ob[0], ob[1]
                    out[f"{name}_{tag}_ob_created"][i] = ob[4]
        for bias, tag in ((BULLISH, "bull"), (BEARISH, "bear")):
            g = next((x for x in fvgs if x[2] == bias), None)
            if g is not None:
                out[f"{tag}_fvg_top"][i], out[f"{tag}_fvg_bottom"][i] = max(g[0], g[1]), min(g[0], g[1])
                out[f"{tag}_fvg_created"][i] = g[3]
        out["eqh_level"][i], out["eql_level"][i] = eq_high_level, eq_low_level
    out["alerts"] = alerts
    out["atr"] = atr
    return out
