"""Task A of research/notes/2026-12-03-ml-trend-and-60-candles-plan.md: the market trend of every v4 trade (the coin's
and BTC's, from daily candles closed before the entry) added to data/research/ml/features.csv, written to
data/research/ml/features_trend.csv. Read-only; Idle priority. Agent .venv:

    .venv\\Scripts\\python research\\tools\\ml_trend_data.py
"""

from __future__ import annotations

import csv
import math
import sys
import time
from calendar import timegm
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import sideways_test as SW  # noqa: E402  (Idle priority, daily candles)
import zerolag_chop_test as Z  # noqa: E402  (Zero Lag)

DAY = 86_400_000
AUG = SW.AUG
COINS = ("XRP", "SOL", "ETH")
IN = ROOT / "data/research/ml/features.csv"
OUT = ROOT / "data/research/ml/features_trend.csv"
TREND = ["sma50", "sma200", "slope50", "ret30", "ret90", "zl", "regime"]  # per market (coin c_, BTC b_)


def ms(y: int, m: int) -> int:
    return timegm((y, m, 1, 0, 0, 0)) * 1000


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    cs = np.cumsum(np.r_[0.0, x])
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def daily_btc() -> dict:
    """BTC's days: outside.db 1d, then the journal's 5m candles summed to complete UTC days (the journal keeps no BTC 1h,
    so sideways_test.daily stops at outside.db's last day, 2026-10-29)."""
    d = SW.daily("BTC")
    days = {int(t): (o, h, l, c) for t, o, h, l, c in zip(d["t"], d["o"], d["h"], d["l"], d["c"])}
    agg: dict[int, list] = {}
    for t, o, h, l, c in SW.ro("data/journal.db").execute(
            "SELECT open_time, open, high, low, close FROM candles WHERE symbol = 'BTC' AND timeframe = '5m' ORDER BY open_time"):
        a = agg.get(SW.day_of(t))
        if a is None:
            agg[SW.day_of(t)] = [t, o, h, l, c, 1]
        else:
            a[2], a[3], a[4], a[5] = max(a[2], h), min(a[3], l), c, a[5] + 1
    full = {k: a for k, a in agg.items() if a[5] == 288 and a[0] == k}
    diffs = [max(abs(a[i + 1] - days[k][i]) / days[k][i] for i in range(4)) for k, a in full.items()
             if k in days and k < max(days)]
    last = max(days)
    added = 0
    for k, a in sorted(full.items()):
        if k >= last:
            days[k] = tuple(a[1:5])
            added += 1
    t = np.array(sorted(days), dtype=np.int64)
    ohlc = np.array([days[int(x)] for x in t], dtype=float)
    assert (np.diff(t) == DAY).all(), "a missing BTC day"
    print(f"  BTC: {added} days from the journal's 5m up to {SW.ymd(int(t[-1]))} (overlap check on {len(diffs)} days:"
          f" max difference {max(diffs):.2e})")
    return {"t": t, "o": ohlc[:, 0], "h": ohlc[:, 1], "l": ohlc[:, 2], "c": ohlc[:, 3]}


def trend_of(d: dict) -> dict[str, np.ndarray]:
    """Per daily candle (known at its close): the trend measures of the plan."""
    c = d["c"]
    s50, s200 = sma(c, 50), sma(c, 200)
    slope = np.full(len(c), np.nan)
    slope[20:] = s50[20:] / s50[:-20] - 1
    r30, r90 = np.full(len(c), np.nan), np.full(len(c), np.nan)
    r30[30:] = np.log(c[30:] / c[:-30])
    r90[90:] = np.log(c[90:] / c[:-90])
    zl = Z.zerolag({k: d[k] for k in ("t", "o", "h", "l", "c")})["trend"].astype(float)
    regime = np.where((c > s200) & (slope > 0), 1.0, np.where((c < s200) & (slope < 0), -1.0, 0.0))
    regime[np.isnan(s200) | np.isnan(slope)] = np.nan
    return {"t": d["t"], "c": c, "sma50": c / s50 - 1, "sma200": c / s200 - 1, "slope50": slope, "ret30": r30, "ret90": r90,
            "zl": zl, "regime": regime}


def main() -> None:
    started = time.time()
    tr = {coin: trend_of(SW.daily(coin)) for coin in COINS}
    tr["BTC"] = trend_of(daily_btc())
    for coin in COINS:
        assert (np.diff(tr[coin]["t"]) == DAY).all(), f"a missing {coin} day"
    rows = list(csv.DictReader(IN.open(encoding="utf-8")))
    out, dropped = [], 0
    for r in rows:
        T, side, coin = int(r["T"]), int(float(r["side"])), r["coin"]
        f: dict[str, float] = {}
        for prefix, market in (("c_", coin), ("b_", "BTC")):
            d = tr[market]
            i = SW.before(d, T)
            assert i is not None and d["t"][i] + DAY <= T, "a daily candle that closes after the entry"
            for k in TREND:
                f[prefix + k] = float(d[k][i])
                f["w" + prefix + k] = side * float(d[k][i])  # signed: with the trend is positive
        f["with_coin"], f["with_btc"] = f["wc_regime"], f["wb_regime"]
        if any(math.isnan(v) for v in f.values()):
            dropped += 1
            continue
        out.append({**r, **f})
    assert not dropped, f"{dropped} trades without 200 days of history"
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} trades written to {OUT.name} ({time.time() - started:.0f} s)")

    # D1: the regimes per window, and v4's trades with / against the regime
    windows = {"train": (ms(2022, 10), ms(2023, 10)), "T1": (ms(2023, 10), ms(2024, 10)), "T2": (ms(2024, 10), AUG),
               "Fwd": (AUG, int(time.time() * 1000))}
    print("\nD1a, the share of days in each regime (up / side / down) and the move over the window:")
    for market in (*COINS, "BTC"):
        d, t = tr[market], tr[market]["t"]
        parts = []
        for w, (a, b) in windows.items():
            i = (t >= a) & (t < b) & ~np.isnan(d["regime"])
            g = d["regime"][i]
            c = d["c"][(t >= a) & (t < b)]
            parts.append(f"{w} up {np.mean(g == 1):4.0%} side {np.mean(g == 0):4.0%} down {np.mean(g == -1):4.0%}"
                         f" move {c[-1] / c[0] - 1:+5.0%}")
        print(f"  {market:4} " + " | ".join(parts))
    print("\nD1b, v4's trades by the coin's regime relation (with = long in up / short in down):")
    win = {"T1": (ms(2023, 10), ms(2024, 10)), "T2": (ms(2024, 10), AUG)}
    for coin in COINS:
        for wname in ("T1", "T2", "Fwd"):
            sel = [x for x in out if x["coin"] == coin and (x["src"] == "fwd" if wname == "Fwd" else
                                                             x["src"] == "hist" and win[wname][0] <= int(x["T"]) < win[wname][1])]
            parts = []
            for rel, name in ((1.0, "with"), (0.0, "side"), (-1.0, "against")):
                g = [x for x in sel if x["with_coin"] == rel]
                if not g:
                    parts.append(f"{name:7} n    0")
                    continue
                rr = np.array([float(x["r"]) for x in g])
                sl = np.mean([x["exit"] == "stop" for x in g])
                parts.append(f"{name:7} n {len(g):4} won {np.mean(rr > 0):4.0%} SL {sl:4.0%} {rr.mean():+.3f}R")
            print(f"  {coin} {wname:3} " + " | ".join(parts))
    for coin in COINS:
        for wname in ("T1", "T2", "Fwd"):
            sel = [x for x in out if x["coin"] == coin and (x["src"] == "fwd" if wname == "Fwd" else
                                                             x["src"] == "hist" and win[wname][0] <= int(x["T"]) < win[wname][1])]
            parts = []
            for rel, name in ((1.0, "BTC with"), (0.0, "BTC side"), (-1.0, "BTC against")):
                g = [x for x in sel if x["with_btc"] == rel]
                if not g:
                    parts.append(f"{name} n 0")
                    continue
                rr = np.array([float(x["r"]) for x in g])
                sl = np.mean([x["exit"] == "stop" for x in g])
                parts.append(f"{name} n {len(g):4} won {np.mean(rr > 0):4.0%} SL {sl:4.0%} {rr.mean():+.3f}R")
            print(f"  {coin} {wname:3} " + " | ".join(parts))


if __name__ == "__main__":
    main()
