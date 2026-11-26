"""The pattern brain's setup library: a setup = a trigger on a lower timeframe + a place (location) on a higher timeframe
+ a stop rule + a side. The definitions are those of the 2026-11-13 research (research/tools/smc_patterns.py,
list_methods.py and smc_mining.py), so the brain's history equals what was tested.

- **Triggers** (on 15m, 1h and 4h): candle formations K1-K8, chart patterns C1-C6 at pivot sizes k3/k5/k8, structure
  patterns (S1 Quasimodo, S2 swing failure, S3 internal CHoCH), F1 OTE, and the video-list methods (RSI divergence,
  RSI/stochastic oversold, volume profile, Renko, Elliott, harmonics, moon).
- **Places** (from the newest closed higher-timeframe candle): L0 none, Z1 order block, Z2 FVG, Z3 discount/premium,
  Z4 a liquidity sweep in the last 3 candles, Z5 the swing trend, Z6 a key level, Z7 any point of interest.
- **Pairs** (higher > lower): 4h>15m, 1h>15m, 4h>1h, 1d>4h.
- **Stop rules:** (a) skip stops under 0.3% of the entry; (b) v4's rule, skip stops under 1.5%.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tradeagent.brain import formations, methods, patterns
from tradeagent.brain.frames import Frame

PAIRS: dict[str, tuple[str, ...]] = {"15m": ("4h", "1h"), "1h": ("4h",), "4h": ("1d",)}  # trigger timeframe: places
TRIGGER_TFS = ("15m", "1h", "4h")
HOLD = {"15m": 72 * 3_600_000, "1h": 72 * 3_600_000, "4h": 96 * 3_600_000}
LOCS = ("L0 none", "Z1 in an order block", "Z2 in an FVG", "Z3 discount/premium", "Z4 liquidity swept (3 candles)",
        "Z5 swing trend with", "Z6 at a key level", "Z7 any point of interest")
RULES = {"a": 0.3, "b": 1.5}  # the smallest stop, % of the entry
TP_R = 1.5


@dataclass
class Event:
    """A trigger: a market order at the next 1m open (kind "m"), or a resting limit (kind "l")."""
    trigger: str
    side: int
    i: int                  # the trigger candle
    stop: float
    kind: str = "m"
    price: float = float("nan")  # the limit
    valid: int = 0          # candles the limit rests
    cancel: float | None = None  # a limit is cancelled when the price trades beyond this first


def _market(name: str, side: int, items) -> list[Event]:
    return [Event(name, side, int(i), float(stop)) for i, stop in items]


def triggers(f: Frame, s: int, since: int = 0) -> list[Event]:
    """Every trigger of a side on a frame, on candles from `since` on."""
    o, h, l, c, v = f.o, f.h, f.l, f.c, f.v
    out: list[Event] = []
    for name, items in formations.group_events(formations.formations(o, h, l, c), l, h, s, since).items():
        out += _market(name, s, items)
    out += _market("S3 CHoCH", s, patterns.choch_events(h, l, c, f.smc, s, since))
    for k in patterns.FRAMES:
        for name, items in patterns.chart_events(o, h, l, c, s, k, since).items():
            out += _market(name, s, items)
        out += _market(f"S2 SFP k{k}", s, patterns.sfp_events(h, l, c, s, k, since))
        out += [Event(f"S1 Quasimodo k{k}", s, i, head, "l", q, 24) for i, q, head in patterns.qm_events(h, l, c, s, k, since)]
    out += [Event("F1 OTE", s, i, stop, "l", price, valid, cancel)
            for i, price, stop, valid, cancel in patterns.ote_orders(f.t, h, l, f.smc, f.step, s, since)]
    out += _methods(f, s, since)
    return out


def _methods(f: Frame, s: int, since: int) -> list[Event]:
    h, l, c = f.h, f.l, f.c
    r = methods.rsi(c)
    kk, dd = methods.stoch(h, l, c)
    poc, val, vah = methods.volume_profile(h, l, f.v, since=max(0, since - 1))
    out: list[Event] = []

    def keep(items):
        return [x for x in items if x[0] >= since]

    for k in patterns.FRAMES:
        zz = methods.zigzag(h, l, k)
        out += _market(f"D1 RSI divergence k{k}", s, keep(methods.divergence(h, l, c, r, s, k, False)))
        out += _market(f"D2 hidden divergence k{k}", s, keep(methods.divergence(h, l, c, r, s, k, True)))
        out += _market(f"E3 Elliott wave 3 k{k}", s, keep(methods.elliott(zz, c, s, 3)))
        out += _market(f"E5 Elliott wave 5 k{k}", s, keep(methods.elliott(zz, c, s, 5)))
        for name in methods.HARMONICS:
            out += [Event(f"{name} k{k}", s, i, stop, "l", price, valid)
                    for i, price, stop, valid, _ in keep(methods.harmonic(zz, h, l, s, k, name))]
    out += _market("O1 RSI leaves 30/70", s, keep(methods.rsi_leaves(h, l, r, s)))
    out += _market("O2 stochastic cross 20/80", s, keep(methods.stoch_cross(h, l, kk, dd, s)))
    out += _market("O3 stochastic leaves 20/80", s, keep(methods.stoch_leaves(h, l, kk, s)))
    out += _market("V1 value-area rejection", s, keep(methods.va_rejection(h, l, c, val, vah, s)))
    out += _market("V2 value-area breakout", s, keep(methods.va_breakout(c, poc, val, vah, s)))
    if f.tf == "15m":
        out += _market("N1 Renko 1%", s, keep(methods.renko_events(c, 1.0, s)))
    if f.tf == "1h":
        out += _market("N3 Renko 3%", s, keep(methods.renko_events(c, 3.0, s)))
    if f.tf == "4h":
        out += _market("M1 moon", s, keep(methods.moon_events(f.t, h, l, f.step, s)))
    return out


# ---- places on the higher timeframe ----------------------------------------------------------------------------------------

def closed_index(htf: Frame, at: np.ndarray) -> np.ndarray:
    """The newest higher-timeframe candle closed at each time (-1 before the first)."""
    return np.searchsorted(htf.t + htf.step, at, side="right") - 1


def take(arr: np.ndarray, k: np.ndarray) -> np.ndarray:
    out = np.full(len(k), np.nan)
    ok = k >= 0
    out[ok] = arr[k[ok]]
    return out


def rolling_any(x: np.ndarray, n: int) -> np.ndarray:
    cs = np.r_[0, np.cumsum(x.astype(np.int64))]
    k = np.arange(len(x)) + 1
    return (cs[k] - cs[np.maximum(0, k - n)]) > 0


def sweeps(f: Frame, s: int) -> np.ndarray:
    """A candle that wicked beyond a low (long) known before it (internal or swing pivot, equal lows) and closed back
    inside, after a close inside."""
    v = f.smc
    pc = patterns.prev(f.c)
    keys = ("internal_low", "swing_low", "eql_level") if s > 0 else ("internal_high", "swing_high", "eqh_level")
    hit = np.zeros(len(f.t), bool)
    with np.errstate(invalid="ignore"):
        for key in keys:
            lv = patterns.prev(v[key])
            hit |= ((f.l < lv) & (f.c > lv) & (pc > lv)) if s > 0 else ((f.h > lv) & (f.c < lv) & (pc < lv))
    return hit


def places(hf: Frame, lf: Frame, s: int, idx: np.ndarray | None = None) -> np.ndarray:
    """(candles, 8) flags L0..Z7 at the close of lower-timeframe candles (all, or `idx`), from the newest closed
    higher-timeframe candle (research/tools/smc_patterns.locations)."""
    if idx is None:
        idx = np.arange(len(lf.t))
    vh = hf.smc
    k = closed_index(hf, lf.t[idx] + lf.step)
    l, h, c = lf.l[idx], lf.h[idx], lf.c[idx]
    Z = np.zeros((len(idx), len(LOCS)), bool)
    Z[:, 0] = True
    if not vh or not len(hf.t):
        return Z
    tag = "bull" if s > 0 else "bear"
    with np.errstate(invalid="ignore", divide="ignore"):
        for kind in ("int", "swing"):
            top, bot = take(vh[f"{kind}_{tag}_ob_top"], k), take(vh[f"{kind}_{tag}_ob_bottom"], k)
            Z[:, 1] |= (l <= top) & (h >= bot)
        top, bot = take(vh[f"{tag}_fvg_top"], k), take(vh[f"{tag}_fvg_bottom"], k)
        Z[:, 2] = (l <= top) & (h >= bot)
        tt, tb = take(vh["trail_top"], k), take(vh["trail_bottom"], k)
        pdz = (c - tb) / (tt - tb)
        Z[:, 3] = (pdz < 0.5) if s > 0 else (pdz > 0.5)
        Z[:, 4] = take(rolling_any(sweeps(hf, s), 3).astype(float), k) == 1
        Z[:, 5] = take(vh["swing_trend"], k) == s
        atr_h = take(hf.atr, k)
        ext = l if s > 0 else h
        for key in (("internal_low", "swing_low") if s > 0 else ("internal_high", "swing_high")):
            Z[:, 6] |= np.abs(ext - take(vh[key], k)) <= 0.5 * atr_h
        Z[:, 7] = Z[:, 1] | Z[:, 2] | Z[:, 4] | Z[:, 6]
    return Z


def place_bits(frames: dict[str, Frame], tf: str, s: int, idx: np.ndarray) -> np.ndarray:
    """The places of every pair of a trigger timeframe as one integer a candle: 8 bits a pair, in PAIRS order."""
    bits = np.zeros(len(idx), np.int64)
    for p, htf in enumerate(PAIRS[tf]):
        Z = places(frames[htf], frames[tf], s, idx)
        bits |= (Z.astype(np.int64) << np.arange(len(LOCS), dtype=np.int64)).sum(axis=1) << (8 * p)
    return bits


def has_place(bits: np.ndarray, pair_index: int, loc: int) -> np.ndarray:
    return ((bits >> (8 * pair_index + loc)) & 1).astype(bool)


def pair_name(tf: str, p: int) -> str:
    return f"{PAIRS[tf][p]}>{tf}"


def setup_key(pair: str, trigger: str, loc: int, rule: str, side: int) -> str:
    return f"{pair}|{trigger}|{LOCS[loc][:2]}|{rule}|{'long' if side > 0 else 'short'}"


TRIGGER_NOTES: dict[str, str] = {  # what a trigger name means, for the dashboard
    "K": "candle formation", "C": "chart pattern breakout", "S1": "Quasimodo (limit at the left shoulder)",
    "S2": "swing failure (wick beyond a swing, close back inside)", "S3": "SMC internal change of character",
    "F1": "OTE: limit at the 0.705 retracement of the newest internal leg", "D1": "RSI divergence",
    "D2": "RSI hidden divergence", "E3": "Elliott wave-3 entry (the video's rules)", "E5": "Elliott wave-5 entry",
    "H": "harmonic pattern (limit at D)", "O": "oscillator leaving oversold/overbought",
    "V": "volume profile of the last 96 candles", "N": "Renko reversal", "M": "moon phase (new moon long, full moon short)",
}
