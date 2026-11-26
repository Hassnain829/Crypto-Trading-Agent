r"""The odds of a Q-Trend signal on 4 years of data (2026-11-18, the user: "what are the chances that a buy or sell signal
works, and how often did such signals hit in the past?"; and: "if volume is high on the higher timeframe, the lower
timeframe trades should be more accurate"). Read-only; Idle priority.

The research journal's Python Q-Trend/Klinger flags on XRP/SOL/ETH 15m, 2022-10 to 2026-10 (fastbt.snapshot_flags), and
fastbt's copy of v4's rules (7606/7606 setups equal to the agent's engine):
1. The funnel: every arrow traded at once (next 1m open, 10-candle swing stop, 1.5R target, costs) -> the arrows Klinger
   and the candle confirm -> v4's filters (1.5% minimum stop, BTC 12 h against) -> the trades v4 takes.
2. "Similar signals": the target-first rate and R of v4's trades by coin, side, stop size, BTC's 12 h move, the volume of
   the last complete 1h / 4h candle against its previous 20 (the user's idea), the 15m trigger candle's volume, the coin's
   24 h volatility against its last 30 days, and the UTC session; for both halves (2022-10..2024-09, 2024-10..2026-10).
3. One probability per signal from all of these: a logistic model fitted on one half and scored on the other (AUC 0.5 =
   no skill, 1.0 = perfect), with its calibration.

    .venv\Scripts\python research\tools\signal_odds.py
"""
from __future__ import annotations

import ctypes
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fastbt as fb  # noqa: E402

COINS = ("XRP", "SOL", "ETH")
M15, H = fb.M15, fb.H
START = 1664582400000  # 2022-10-01
SPLIT = 1727740800000  # 2024-10-01
CUT = fb.CUT  # the research journal's flags end here


def rel_volume(t15: np.ndarray, v15: np.ndarray, block: int, at: np.ndarray, n: int = 20) -> np.ndarray:
    """Volume of the last complete `block`-candle group (1h = 4, 4h = 16 15m candles) before each time in `at`, against
    the mean of the n groups before it."""
    g = t15 // (block * M15)
    starts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    sums = np.add.reduceat(v15, starts)
    full = np.diff(np.r_[starts, len(t15)]) == block
    gt = g[starts] * block * M15
    out = np.full(len(at), np.nan)
    k = np.searchsorted(gt, at, side="right") - 1  # the group containing `at`, so the last complete one is k - 1
    for j, kk in enumerate(k):
        last = kk - 1
        if last - n < 0 or not full[last] or not full[last - n:last].all():
            continue
        out[j] = sums[last] / sums[last - n:last].mean()
    return out


def vol_rank(t15: np.ndarray, c15: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """The coin's 24 h realized volatility (96 15m returns) at each index, as a rank against the last 30 days (0..1)."""
    lr = np.diff(np.log(c15), prepend=np.log(c15[0]))
    sq = np.convolve(lr ** 2, np.ones(96), "full")[:len(lr)]
    vol = np.sqrt(sq)
    out = np.full(len(idx), np.nan)
    for j, i in enumerate(idx):
        if i < 96 + 2880:
            continue
        hist = vol[i - 2880:i:24]
        out[j] = float(np.mean(hist < vol[i]))
    return out


def auc(p: np.ndarray, y: np.ndarray) -> float:
    order = np.argsort(p)
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    pos = y == 1
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / (pos.sum() * (~pos).sum()))


def logistic(x: np.ndarray, y: np.ndarray, l2: float = 1.0, steps: int = 3000, lr: float = 0.5) -> np.ndarray:
    w = np.zeros(x.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-x @ w))
        g = x.T @ (p - y) / len(y) + l2 * np.r_[0, w[1:]] / len(y)
        w -= lr * g
    return w


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    funnel = defaultdict(list)
    rows = []
    for coin in COINS:
        m = fb.Market.of(coin)
        longs, shorts, kl = fb.snapshot_flags(coin, m.m15.t)
        raw = fb.run(m, None, longs, shorts, kl, use_klinger=False, candle=False, dip_minutes=0, min_stop_pct=0,
                     start=START, end=CUT)
        for x in raw:
            if x.status == "closed" and x.trigger_time >= START:
                funnel["1 every arrow, at once"].append((x.r, x.exit_reason))
                pct = abs(x.order_price - x.stop) / x.order_price * 100
                funnel["   its stop < 1.5%" if pct < 1.5 else "   its stop >= 1.5%"].append((x.r, x.exit_reason))
        v4 = fb.run(m, btc5, longs, shorts, kl, start=START, end=CUT)
        n_arrows = int((longs[(m.m15.t >= START) & (m.m15.t < CUT)]).sum() + (shorts[(m.m15.t >= START) & (m.m15.t < CUT)]).sum())
        funnel["n arrows"].append(n_arrows)
        funnel["n confirmed"].append(len(v4))
        for x in v4:
            if x.status != "closed":
                continue
            funnel["2 confirmed by Klinger + candle (v4 entry)"].append((x.r, x.exit_reason))
            funnel["3 taken by v4 (1.5% stop, BTC)" if x.taken else
                   "   skipped by a filter"].append((x.r, x.exit_reason))
        taken = [x for x in v4 if x.status == "closed" and x.taken]
        t15, v15, c15 = m.m15.t, m.m15.cols[:, 4], m.m15.cols[:, 3]
        at = np.array([x.order_time for x in taken], dtype=np.int64)
        idx = np.searchsorted(t15, np.array([x.confirm_time for x in taken], dtype=np.int64))
        rv1, rv4 = rel_volume(t15, v15, 4, at), rel_volume(t15, v15, 16, at)
        trig = np.searchsorted(t15, np.array([x.trigger_time for x in taken], dtype=np.int64))
        rv15 = np.array([v15[i] / v15[i - 20:i].mean() if i >= 20 else np.nan for i in trig])
        vr = vol_rank(t15, c15, idx)
        for j, x in enumerate(taken):
            b = fb.btc_change(btc5, x.order_time)
            rows.append({"coin": coin, "side": x.side, "r": x.r, "win": x.r > 0, "t": x.order_time,
                         "stop": abs(x.order_price - x.stop) / x.order_price * 100, "btc": np.nan if b is None else x.sign * b,
                         "rv1": rv1[j], "rv4": rv4[j], "rv15": rv15[j], "volrank": vr[j],
                         "hour": (x.order_time // H) % 24})
        print(f"{coin}: {n_arrows} arrows, {len(v4)} confirmed, {len(taken)} taken and closed ({time.monotonic() - t0:.0f} s)",
              flush=True)
        del m
    print(f"\n== 1. the funnel, 2022-10 to 2026-10, XRP/SOL/ETH 15m: {sum(funnel['n arrows'])} arrows,"
          f" {sum(funnel['n confirmed'])} confirmed")
    for k in ("1 every arrow, at once", "   its stop < 1.5%", "   its stop >= 1.5%",
              "2 confirmed by Klinger + candle (v4 entry)", "   skipped by a filter", "3 taken by v4 (1.5% stop, BTC)"):
        rs = np.array([a for a, _ in funnel[k]])
        tg = np.mean([e == "target" for _, e in funnel[k]])
        print(f"  {k:44} n {len(rs):5}  won (R > 0) {np.mean(rs > 0):5.1%}  target hit {tg:5.1%}  avg {rs.mean():+.3f}R")
    print("  break-even at 1.5R: 40% before costs, about 42% after them")

    r = np.array([x["r"] for x in rows])
    win = np.array([x["win"] for x in rows], dtype=float)
    h2 = np.array([x["t"] >= SPLIT for x in rows])

    def col(k):
        return np.array([x[k] for x in rows], dtype=float)

    groups = {
        "coin": [(c, np.array([x["coin"] == c for x in rows])) for c in COINS],
        "side": [(s, np.array([x["side"] == s for x in rows])) for s in ("long", "short")],
        "stop size": [(f"{a}-{b}%", (col("stop") >= a) & (col("stop") < b)) for a, b in ((1.5, 2), (2, 3), (3, 5), (5, 99))],
        "BTC 12h move, the trade's way": [("against -2..-1%", col("btc") < -0.01), ("flat -1..+1%", np.abs(col("btc")) <= 0.01),
                                          ("with +1%+", col("btc") > 0.01)],
        "last 1h candle volume vs its 20 before": [("low < 0.8x", col("rv1") < 0.8), ("normal 0.8-1.5x", (col("rv1") >= 0.8) & (col("rv1") <= 1.5)),
                                                   ("high > 1.5x", col("rv1") > 1.5)],
        "last 4h candle volume vs its 20 before": [("low < 0.8x", col("rv4") < 0.8), ("normal 0.8-1.5x", (col("rv4") >= 0.8) & (col("rv4") <= 1.5)),
                                                   ("high > 1.5x", col("rv4") > 1.5)],
        "15m trigger candle volume vs its 20 before": [("low < 1x", col("rv15") < 1), ("1-2x", (col("rv15") >= 1) & (col("rv15") <= 2)),
                                                       ("high > 2x", col("rv15") > 2)],
        "24h volatility vs its last 30 days": [("calm (bottom third)", col("volrank") < 1 / 3),
                                               ("middle", (col("volrank") >= 1 / 3) & (col("volrank") < 2 / 3)),
                                               ("volatile (top third)", col("volrank") >= 2 / 3)],
        "UTC session": [("00-08 Asia", col("hour") < 8), ("08-13 Europe", (col("hour") >= 8) & (col("hour") < 13)),
                        ("13-21 US", (col("hour") >= 13) & (col("hour") < 21)), ("21-24 late", col("hour") >= 21)],
    }
    print(f"\n== 2. v4's trades by group: won (R > 0) and R a trade, half 1 (2022-10..2024-09) | half 2 (2024-10..2026-10);"
          f" all {len(r)}: {win.mean():.1%}, {r.mean():+.3f}R")
    for name, parts in groups.items():
        print(f"  {name}")
        for label, sel in parts:
            a, b = sel & ~h2, sel & h2
            print(f"    {label:22} H1 n {a.sum():4} {win[a].mean() if a.any() else np.nan:5.1%} {r[a].mean() if a.any() else np.nan:+.3f}R"
                  f" | H2 n {b.sum():4} {win[b].mean() if b.any() else np.nan:5.1%} {r[b].mean() if b.any() else np.nan:+.3f}R")

    feats = []
    for name, parts in groups.items():
        for label, sel in parts[1:]:
            feats.append(sel.astype(float))
    x = np.column_stack([np.ones(len(r))] + feats)
    print("\n== 3. one probability per signal from all the groups (logistic, fitted on one half, scored on the other)")
    for fit, test, label in ((~h2, h2, "fit H1 -> score H2"), (h2, ~h2, "fit H2 -> score H1")):
        w = logistic(x[fit], win[fit])
        p = 1 / (1 + np.exp(-x[test] @ w))
        a = auc(p, win[test])
        q = np.quantile(p, [0.2, 0.4, 0.6, 0.8])
        bins = np.digitize(p, q)
        cal = "  ".join(f"{p[bins == k].mean():.0%}->{win[test][bins == k].mean():.0%} ({r[test][bins == k].mean():+.2f}R)"
                        for k in range(5))
        print(f"  {label}: AUC {a:.3f}; by fifth (forecast -> actual won, R): {cal}")
    print(f"\n{time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    main()
