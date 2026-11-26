r"""B3: liquidations (research/notes/2026-11-18-new-data-plan.md, pre-registered). Read-only; Idle priority.

- B3a (Coinalyze's real Binance liquidations, 12h bars, v4's taken trades 2024-10-26..2026-10-20, halves split
  2025-11-01): LQ = (long - short liquidations) / both in the last two complete 12h bars before the order, signed so that
  > 0 means the side against the trade was flushed (longs for a long trade); B3a2: the total in those 24 h in the top
  third of the trailing 90 days against the rest.
- B3b (our own liquidation map from Binance 5m open interest, 2022-10..2026-10, halves split 2024-10-01): each 5m bar
  with rising OI adds the new contracts at its close, split into longs and shorts by its taker buy share; leverage 10 /
  25 / 50 / 100x weighted 0.4 / 0.3 / 0.2 / 0.1; a long is liquidated at P(1 - 1/L + 0.5%), a short at
  P(1 + 1/L - 0.5%), in 0.1% buckets; falling OI removes positions in proportion; a bucket is removed when the 5m high /
  low crosses it. Feature: ln(the map's notional between the order price and the target / between it and the stop),
  > 0 against <= 0.
- B3c (standalone "magnet"): every hour, the map's notional within 3% above against within 3% below -> a move toward
  the larger side at +4h / +12h; and the after-cost check on the hours where one side is at least twice the other.

    .venv\Scripts\python research\tools\newdata_b3.py      (data/research/newdata_b3.txt)
"""
from __future__ import annotations

import ctypes
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import newdata_common as nc  # noqa: E402

DERIV = nc.ROOT / "data" / "research" / "deriv" / "deriv.db"
M5 = 300_000
START, END = 1664582400000, 1792454400000  # 2022-10-01 .. 2026-10-20
LEV = ((10, 0.4), (25, 0.3), (50, 0.2), (100, 0.1))
STEP = 0.001  # bucket width: 0.1% in log price


def b3a(trades: list[dict], lines: list[str]) -> int:
    start, split = 1729900800000, 1761955200000  # 2024-10-26, 2025-11-01
    c = nc.ro()
    lq, tot = [], []
    hist: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for coin in nc.COINS:
        rows = c.execute("SELECT t, long_usd, short_usd FROM cz_liq WHERE symbol = ? AND interval = '12hour' ORDER BY t",
                         (coin,)).fetchall()
        a = np.array(rows, dtype=float)
        hist[coin] = (a[:, 0].astype(np.int64) * 1000, a[:, 1], a[:, 2])
    sub = [t for t in trades if start <= t["order_time"] < END]
    keep = []
    for tr in sub:
        t, lo, sh = hist[tr["coin"]]
        k = int(np.searchsorted(t, tr["order_time"] - 12 * nc.H, side="right"))  # bars that closed by the order
        if k < 2 + 180:
            continue
        L, S = lo[k - 2:k].sum(), sh[k - 2:k].sum()
        if L + S <= 0:
            continue
        flushed = (L - S) / (L + S) * tr["sign"]  # > 0: the trade's own side was flushed (capitulation before it)
        past = lo[k - 180:k] + sh[k - 180:k]
        sums = past[1:] + past[:-1]
        keep.append(tr)
        lq.append(flushed)
        tot.append(float(L + S >= np.quantile(sums, 2 / 3)))
    lq, tot = np.array(lq), np.array(tot)
    lines.append(f"B3a: Coinalyze 12h liquidations, v4's taken trades 2024-10-26..2026-10-20: {len(keep)} with data")
    passes = nc.factor_test("B3a liquidations of the trade's own side dominated (capitulation)", keep, lq > 0, split, lines)
    passes += nc.factor_test("B3a2 24h liquidations in the top third of 90 days", keep, tot > 0.5, split, lines)
    return passes


def load_deriv(coin: str):
    c = sqlite3.connect(f"file:{DERIV.as_posix()}?mode=ro", uri=True)
    sym = coin  # deriv.db names the coins without USDT
    k = np.array(c.execute("SELECT open_time, high, low, close, volume, taker_buy_volume FROM klines5m WHERE symbol = ?"
                           " AND open_time >= ? AND open_time < ? ORDER BY open_time",
                           (sym, START - 30 * 86_400_000, END + 86_400_000)).fetchall(), dtype=float)
    m = dict(c.execute("SELECT time, oi FROM metrics WHERE symbol = ? AND time >= ? AND time < ?",
                       (sym, START - 30 * 86_400_000, END + 86_400_000)).fetchall())
    t = k[:, 0].astype(np.int64)
    oi = np.array([m.get(int(x) + M5, m.get(int(x), np.nan)) for x in t])  # OI at the bar's end (metrics stamp)
    return t, k[:, 1], k[:, 2], k[:, 3], k[:, 4], k[:, 5], oi


def liquidation_map(coin: str, probes: dict[int, list]) -> dict[int, list]:
    """Walk the 5m bars and keep the estimated liquidation notional per 0.1% log-price bucket (longs and shorts). At
    each probe time (the map of the bars that ended by then) every probe function gets (longs, shorts, base) and its
    result is kept: {time: [results]}. The maps are not copied (they would need gigabytes)."""
    t, hi, lo, cl, vol, tb, oi = load_deriv(coin)
    base = np.log(np.nanmin(lo) * 0.2)
    n = int((np.log(np.nanmax(hi) * 5) - base) / STEP) + 2
    longs, shorts = np.zeros(n), np.zeros(n)
    want = sorted(probes)
    w = 0
    out: dict[int, list] = {}
    prev = np.nan
    for i in range(len(t)):
        end = int(t[i]) + M5
        while w < len(want) and want[w] < end:
            out[want[w]] = [f((longs, shorts, base)) for f in probes[want[w]]]
            w += 1
        o = oi[i]
        if np.isnan(o):
            continue
        # liquidations: buckets crossed by this bar
        b_lo = int((np.log(lo[i]) - base) / STEP)
        b_hi = int((np.log(hi[i]) - base) / STEP)
        longs[b_lo:] = 0.0  # long liquidation prices at or above the low were hit
        shorts[:b_hi + 1] = 0.0  # short liquidation prices at or below the high were hit
        if not np.isnan(prev):
            d = o - prev
            if d > 0:
                share = tb[i] / vol[i] if vol[i] > 0 else 0.5
                usd = d * cl[i]
                for lev, wgt in LEV:
                    lb = int((np.log(cl[i] * (1 - 1 / lev + 0.005)) - base) / STEP)
                    sb = int((np.log(cl[i] * (1 + 1 / lev - 0.005)) - base) / STEP)
                    longs[lb] += usd * share * wgt
                    shorts[sb] += usd * (1 - share) * wgt
            elif d < 0 and prev > 0:
                f = max(0.0, 1 + d / prev)
                longs *= f
                shorts *= f
        prev = o
    while w < len(want):
        out[want[w]] = [f((longs, shorts, base)) for f in probes[want[w]]]
        w += 1
    return out


def band(m, lo_price: float, hi_price: float) -> float:
    longs, shorts, base = m
    a = int((np.log(lo_price) - base) / STEP)
    b = int((np.log(hi_price) - base) / STEP)
    return float(longs[a:b + 1].sum() + shorts[a:b + 1].sum())


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    lines = ["B3: liquidations (pre-registered, research/notes/2026-11-18-new-data-plan.md)", ""]
    trades = nc.v4_trades()
    passes = b3a(trades, lines)
    lines += ["", "B3b/B3c: our liquidation map from Binance 5m open interest, 2022-10..2026-10"]
    feats, keep = [], []
    preds, r4, r12, times, coins, net, ntimes = [], [], [], [], [], [], []
    for coin in nc.COINS:
        mine = [tr for tr in trades if tr["coin"] == coin and START <= tr["order_time"] < END]
        hours = list(range(START + 30 * 86_400_000, END - 13 * nc.H, nc.H))
        t, hi, lo, cl, vol, tb, oi = load_deriv(coin)
        pos = {int(x): k for k, x in enumerate(t)}
        probes: dict[int, list] = {}
        for j, tr in enumerate(mine):
            p, stop, tgt = tr["order_price"], tr["stop"], tr["target"]
            probes.setdefault(tr["order_time"], []).append(
                lambda m, p=p, stop=stop, tgt=tgt, j=j: ("trade", j, band(m, min(p, tgt), max(p, tgt)),
                                                         band(m, min(p, stop), max(p, stop))))
        for h in hours:
            k = pos.get(h - M5)
            if k is None:
                continue
            price = cl[k]
            probes.setdefault(h, []).append(
                lambda m, price=price, h=h: ("hour", h, band(m, price * 1.0005, price * 1.03),
                                             band(m, price * 0.97, price * 0.9995)))
        maps = liquidation_map(coin, probes)
        hour_vals = {}
        for results in maps.values():
            for kind, key, a, b in results:
                if kind == "trade":
                    if a > 0 and b > 0:
                        feats.append(np.log(a / b))
                        keep.append(mine[key])
                else:
                    hour_vals[key] = (a, b)
        for h in hours:
            k = pos.get(h - M5)
            k4, k12 = pos.get(h + 4 * nc.H - M5), pos.get(h + 12 * nc.H - M5)
            if k is None or k4 is None or k12 is None or h not in hour_vals:
                continue
            price = cl[k]
            up, down = hour_vals[h]
            if up <= 0 or down <= 0:
                continue
            side = 1 if up > down else -1
            preds.append(side)
            r4.append(np.sign(cl[k4] / price - 1))
            r12.append(np.sign(cl[k12] / price - 1))
            times.append(h)
            coins.append(coin)
            if max(up, down) >= 2 * min(up, down):
                net.append(side * (cl[k4] / price - 1))
                ntimes.append(h)
        lines.append(f"  {coin}: {len(mine)} trades, {len(hours)} hours ({time.monotonic() - t0:.0f} s)")
        print(lines[-1], flush=True)
    feats = np.array(feats)
    passes += nc.factor_test("B3b more estimated liquidations toward the target than toward the stop", keep, feats > 0,
                             nc.SPLIT_4Y, lines)
    P, T, C = np.array(preds), np.array(times), np.array(coins)
    passes += nc.signal_test("B3c magnet +4h", P, np.array(r4), T, C, nc.SPLIT_4Y, lines)
    passes += nc.signal_test("B3c magnet +12h", P, np.array(r12), T, C, nc.SPLIT_4Y, lines)
    passes += nc.cost_check("B3c one side 2x the other, hold 4h", np.array(net), np.array(ntimes), nc.SPLIT_4Y, lines)
    lines += ["", f"B3: {passes} of 6 checks pass ({time.monotonic() - t0:.0f} s)"]
    text = "\n".join(lines)
    print(text)
    (nc.ROOT / "data" / "research" / "newdata_b3.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
