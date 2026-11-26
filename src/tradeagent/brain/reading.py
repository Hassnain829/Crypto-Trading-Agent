"""The pattern brain's chart reading: what a trader would note on each timeframe at the newest closed candle, as numbers
(the reading) and as plain sentences (the note). It describes the chart; it is not a signal.
"""

from __future__ import annotations

import math
import time

import numpy as np

from tradeagent.brain import formations, methods, patterns
from tradeagent.brain.frames import Frame
from tradeagent.brain.library import sweeps

RECENT = {"15m": 8, "1h": 6, "4h": 4, "1d": 3}  # "recent" = within this many candles


def _f(x) -> float | None:
    return None if x is None or not math.isfinite(float(x)) else float(x)


def _pct(a: float | None, b: float) -> float | None:
    return None if a is None or not b else (a - b) / b * 100


def read(f: Frame) -> dict:
    """The reading of a frame at its newest candle."""
    i = len(f.t) - 1
    if i < 50 or not f.smc:
        return {"candle": int(f.t[i]) if i >= 0 else 0, "too_short": True}
    v, c = f.smc, float(f.c[i])
    recent = RECENT[f.tf]
    out: dict = {"candle": int(f.t[i]), "close": c}

    # market structure (SMC)
    out["swing_trend"], out["internal_trend"] = int(v["swing_trend"][i]), int(v["internal_trend"][i])
    for kind in ("swing", "internal"):
        ev = v[f"{kind}_event"]
        last = np.nonzero(ev[:i + 1])[0]
        if len(last):
            j = int(last[-1])
            e = int(ev[j])
            out[f"{kind}_last_break"] = {"type": "CHoCH" if abs(e) == 2 else "BOS", "side": 1 if e > 0 else -1,
                                         "ago": i - j}
    out["swing_high"], out["swing_low"] = _f(v["swing_high"][i]), _f(v["swing_low"][i])
    out["range_high"], out["range_low"] = _f(v["trail_top"][i]), _f(v["trail_bottom"][i])  # LuxAlgo's strong/weak high/low
    out["internal_high"], out["internal_low"] = _f(v["internal_high"][i]), _f(v["internal_low"][i])
    pdz = _f(v["premium_discount"][i])
    out["zone"] = None if pdz is None else ("premium" if pdz > 0.55 else "discount" if pdz < 0.45 else "equilibrium")
    out["zone_pct"] = None if pdz is None else round(pdz * 100)
    for tag in ("bull", "bear"):
        zones = []
        for kind in ("int", "swing"):
            top, bot = _f(v[f"{kind}_{tag}_ob_top"][i]), _f(v[f"{kind}_{tag}_ob_bottom"][i])
            if top is not None and bot is not None:
                zones.append({"kind": "internal" if kind == "int" else "swing", "top": top, "bottom": bot})
        out[f"{tag}_ob"] = zones
        top, bot = _f(v[f"{tag}_fvg_top"][i]), _f(v[f"{tag}_fvg_bottom"][i])
        out[f"{tag}_fvg"] = {"top": top, "bottom": bot} if top is not None and bot is not None else None
    out["eqh"], out["eql"] = _f(v["eqh_level"][i]), _f(v["eql_level"][i])
    for s, name in ((1, "swept_lows"), (-1, "swept_highs")):
        sw = np.nonzero(sweeps(f, s)[max(0, i - recent + 1):i + 1])[0]
        out[name] = int(recent - 1 - sw[-1]) if len(sw) else None  # candles ago

    # candle formations on the newest candles
    form = formations.formations(f.o, f.h, f.l, f.c)
    seen = []
    for name, (d, span, mask) in form.items():
        hits = np.nonzero(mask[max(0, i - 2):i + 1])[0]
        if len(hits):
            seen.append({"name": name, "side": d, "ago": int(2 - hits[-1]) if i >= 2 else 0})
    out["formations"] = sorted(seen, key=lambda x: x["ago"])

    # chart and structure patterns completed recently, at the three pivot sizes
    since = max(0, i - recent + 1)
    found = []
    for k in patterns.FRAMES:
        for name, (d, idx, stops) in patterns.chart_patterns(f.o, f.h, f.l, f.c, k, since).items():
            for t, stop in zip(idx, stops):
                found.append({"name": name, "side": d, "k": k, "ago": i - t, "stop": stop})
        for s in (1, -1):
            for t, stop in patterns.sfp_events(f.h, f.l, f.c, s, k, since):
                found.append({"name": "swing failure", "side": s, "k": k, "ago": i - t, "stop": stop})
            for t, q, head in patterns.qm_events(f.h, f.l, f.c, s, k, since):
                found.append({"name": "Quasimodo", "side": s, "k": k, "ago": i - t, "stop": head, "entry": q})
    out["patterns"] = sorted(found, key=lambda x: (x["ago"], -x["k"]))
    shapes: dict[str, dict] = {}
    for k in patterns.FRAMES:  # the biggest frame wins when one shape is seen at several sizes
        for x in patterns.forming(f.o, f.h, f.l, f.c, k):
            shapes[x["name"]] = x
    out["forming"] = list(shapes.values())

    # the video-list methods
    r = methods.rsi(f.c)
    kk, dd = methods.stoch(f.h, f.l, f.c)
    out["rsi"], out["stoch_k"], out["stoch_d"] = _f(r[i]), _f(kk[i]), _f(dd[i])
    poc, val, vah = methods.volume_profile(np.r_[f.h, f.h[-1]], np.r_[f.l, f.l[-1]], np.r_[f.v, f.v[-1]], since=i + 1)
    out["poc"], out["val"], out["vah"] = _f(poc[i + 1]), _f(val[i + 1]), _f(vah[i + 1])
    dirs, _ = methods.renko(f.c, 1.0 if f.tf == "15m" else 3.0 if f.tf == "1h" else 5.0)
    out["renko"] = int(dirs[i])
    divs, waves = [], []
    zz = methods.zigzag(f.h, f.l, 5)
    for s in (1, -1):
        for hidden in (False, True):
            for t, _ in methods.divergence(f.h, f.l, f.c, r, s, 5, hidden):
                if t >= since:
                    divs.append({"side": s, "hidden": hidden, "ago": i - t})
        for wave in (3, 5):
            for t, stop in methods.elliott(zz, f.c, s, wave):
                if t >= since:
                    waves.append({"side": s, "wave": wave, "ago": i - t, "stop": stop})
    out["divergences"], out["elliott"] = divs, waves
    pending = []
    for s in (1, -1):
        for name in methods.HARMONICS:
            for t, price, stop, valid, touch in methods.harmonic(zz, f.h, f.l, s, 5, name):
                if t + valid >= i and touch < 0:  # still resting at the newest candle
                    pending.append({"name": name[3:], "side": s, "price": price, "stop": stop})
    out["harmonics"] = pending
    return out


def moon_now(now_ms: int) -> dict:
    new, full = methods.moon_times(now_ms - 40 * 86_400_000, now_ms + 40 * 86_400_000)
    nxt_new, nxt_full = new[new > now_ms], full[full > now_ms]
    waxing = bool(methods.waxing(np.array([now_ms]), new, full)[0])
    return {"waxing": waxing, "next_new": int(nxt_new[0]) if len(nxt_new) else None,
            "next_full": int(nxt_full[0]) if len(nxt_full) else None}


def _px(x: float | None) -> str:
    if x is None:
        return "-"
    return f"{x:,.2f}" if x >= 100 else f"{x:.4f}" if x >= 1 else f"{x:.5f}"


def _side(s: int) -> str:
    return "bullish" if s > 0 else "bearish"


def lines(rd: dict, tf: str) -> list[str]:
    """Plain sentences for the dashboard."""
    if rd.get("too_short"):
        return ["Not enough candles yet."]
    c = rd["close"]
    out = []
    trend = {1: "up", -1: "down", 0: "not set"}
    t = f"Structure: swing trend {trend[rd['swing_trend']]}, internal trend {trend[rd['internal_trend']]}"
    br = rd.get("internal_last_break")
    if br:
        t += f"; last internal break: {_side(br['side'])} {br['type']} {br['ago']} candles ago"
    out.append(t + ".")
    if rd["zone"]:
        out.append(f"Price is in the {rd['zone']} of the range ({rd['zone_pct']}% from its low): range high"
                   f" {_px(rd.get('range_high'))}, range low {_px(rd.get('range_low'))}.")
    zones = []
    for tag, label in (("bull", "bullish"), ("bear", "bearish")):
        for z in rd[f"{tag}_ob"]:
            d = _pct((z["top"] + z["bottom"]) / 2, c)
            zones.append(f"{label} {z['kind']} order block {_px(z['bottom'])}-{_px(z['top'])} ({d:+.1f}%)")
        g = rd[f"{tag}_fvg"]
        if g:
            zones.append(f"{label} FVG {_px(g['bottom'])}-{_px(g['top'])} ({_pct((g['top'] + g['bottom']) / 2, c):+.1f}%)")
    if zones:
        out.append("Zones: " + "; ".join(zones) + ".")
    liq = []
    if rd["eqh"]:
        liq.append(f"equal highs {_px(rd['eqh'])}" + (" (taken)" if c > rd["eqh"] else ""))
    if rd["eql"]:
        liq.append(f"equal lows {_px(rd['eql'])}" + (" (taken)" if c < rd["eql"] else ""))
    if rd["swept_lows"] is not None:
        liq.append(f"lows swept {rd['swept_lows']} candles ago")
    if rd["swept_highs"] is not None:
        liq.append(f"highs swept {rd['swept_highs']} candles ago")
    if liq:
        out.append("Liquidity: " + ", ".join(liq) + ".")
    if rd["formations"]:
        out.append("Candles: " + ", ".join(f"{x['name']}" + (f" ({x['ago']} ago)" if x["ago"] else " (last candle)")
                                           for x in rd["formations"][:4]) + ".")
    if rd["patterns"]:
        named = lambda x: (f"{_side(x['side'])} {x['name']}" if x["name"] in ("swing failure", "Quasimodo") else x["name"])
        out.append("Patterns: " + ", ".join(f"{named(x)} k{x['k']}" + (f" ({x['ago']} ago)" if x["ago"] else " (now)")
                                             for x in rd["patterns"][:4]) + ".")
    if rd.get("forming"):
        parts = []
        for x in rd["forming"][:3]:
            if "neck" in x:
                parts.append(f"{x['name']} k{x['k']} (level {_px(x['level'])}, neckline {_px(x['neck'])})")
            else:
                parts.append(f"{x['name']} k{x['k']} (upper {_px(x['upper'])}, lower {_px(x['lower'])})")
        out.append("Forming: " + "; ".join(parts) + ".")
    ind = [f"RSI {rd['rsi']:.0f}" if rd["rsi"] is not None else None,
           f"stochastic {rd['stoch_k']:.0f}" if rd["stoch_k"] is not None else None,
           ("Renko up" if rd["renko"] > 0 else "Renko down" if rd["renko"] < 0 else None)]
    if rd["poc"] is not None:
        where = "above" if c > rd["vah"] else "below" if c < rd["val"] else "inside"
        ind.append(f"price {where} the value area (POC {_px(rd['poc'])})")
    out.append("Indicators: " + ", ".join(x for x in ind if x) + ".")
    extra = [f"{'hidden ' if d['hidden'] else ''}{_side(d['side'])} RSI divergence ({d['ago']} ago)" for d in rd["divergences"][:2]]
    extra += [f"Elliott wave-{w['wave']} setup {_side(w['side'])} ({w['ago']} ago)" for w in rd["elliott"][:2]]
    extra += [f"{_side(p['side'])} {p['name']} waiting at {_px(p['price'])}" for p in rd["harmonics"][:2]]
    if extra:
        out.append("Also: " + "; ".join(extra) + ".")
    return out


def stamp(ms: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ms / 1000))
