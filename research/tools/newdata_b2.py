r"""B2: the order book's depth (research/notes/2026-11-18-new-data-plan.md, pre-registered). Binance UM bookDepth
(newdata_download.py bookdepth: per minute, the last valid snapshot of the cumulative bid / ask notional within 1, 2 and
5% of the mid), 2023-01-01..2026-10-20, halves split 2024-12-01. Read-only; Idle priority.

A snapshot is valid when each side's 5% notional is more than 1.05 x its 1% notional; a day is used when at least 80%
of its snapshots are valid; a value is the last valid one at most 5 minutes before the time (its minute must be over).

- B2a: DI1 = ln(bids / asks within 1%) the trade's way at the order, with (> 0) vs against.
- B2b: DI5 (within 5%) the same way.
- B2c: the change of DI1 over the previous 60 minutes, the trade's way.
- B2d: every hour on the hour, the sign of DI1 -> the return to +4h / +12h; and the after-cost check on the hours whose
  |DI1| is in the top 10% of the trailing 30 days (enter at the hour's open, exit at market 4h later).

    .venv\Scripts\python research\tools\newdata_b2.py      (data/research/newdata_b2.txt)
"""
from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import newdata_common as nc  # noqa: E402

START, END = 1672531200000, 1792454400000  # 2023-01-01 .. 2026-10-20
SPLIT = 1733011200000  # 2024-12-01
DAY = 86_400_000


def load_depth(coin: str):
    c = nc.ro()
    good = {d for d, n, v in c.execute("SELECT day, snapshots, valid FROM depth_days WHERE symbol = ?", (coin,))
            if n and v / n >= 0.8}
    rows = c.execute("SELECT t, bid1, ask1, bid5, ask5 FROM depth1m WHERE symbol = ? AND valid = 1 ORDER BY t",
                     (coin,)).fetchall()
    a = np.array(rows, dtype=float)
    t = a[:, 0].astype(np.int64)
    import datetime as dt
    keep = np.array([dt.datetime.fromtimestamp(x / 1000, dt.UTC).date().isoformat() in good for x in t // DAY * DAY])
    return t[keep], a[keep, 1], a[keep, 2], a[keep, 3], a[keep, 4], len(good)


def value_at(t: np.ndarray, at: int) -> int | None:
    """Index of the last valid minute that is over by `at` and at most 5 minutes old."""
    k = int(np.searchsorted(t, at - nc.MIN, side="right")) - 1
    return k if k >= 0 and at - t[k] <= 6 * nc.MIN else None


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    lines = ["B2: order book depth (pre-registered, research/notes/2026-11-18-new-data-plan.md)", ""]
    trades = [t for t in nc.v4_trades() if START <= t["order_time"] < END]
    depth = {}
    for coin in nc.COINS:
        depth[coin] = load_depth(coin)
        lines.append(f"  {coin}: {len(depth[coin][0])} valid minutes on {depth[coin][5]} usable days")
    vals = {"a": [], "b": [], "c": []}
    for tr in trades:
        t, b1, a1, b5, a5, _ = depth[tr["coin"]]
        k = value_at(t, tr["order_time"])
        k0 = value_at(t, tr["order_time"] - 60 * nc.MIN)
        s = tr["sign"]
        vals["a"].append(s * np.log(b1[k] / a1[k]) if k is not None else np.nan)
        vals["b"].append(s * np.log(b5[k] / a5[k]) if k is not None else np.nan)
        vals["c"].append(s * (np.log(b1[k] / a1[k]) - np.log(b1[k0] / a1[k0])) if k is not None and k0 is not None
                         else np.nan)
    lines.append(f"v4's taken trades 2023-01..2026-10: {len(trades)}")
    passes = 0
    names = {"a": "B2a bids vs asks within 1%, the trade's way", "b": "B2b bids vs asks within 5%, the trade's way",
             "c": "B2c the 60-minute change of the 1% imbalance, the trade's way"}
    for key, name in names.items():
        v = np.array(vals[key])
        ok = ~np.isnan(v)
        sub = [tr for tr, k in zip(trades, ok) if k]
        passes += nc.factor_test(name, sub, v[ok] > 0, SPLIT, lines)
    lines += ["", "B2d: every hour, the sign of the 1% imbalance -> the return to +4h / +12h"]
    c = nc.ro()
    preds, r4, r12, times, coins, net, ntimes = [], [], [], [], [], [], []
    for coin in nc.COINS:
        t, b1, a1, b5, a5, _ = depth[coin]
        k1 = np.array(c.execute("SELECT t, open, close FROM klines1m WHERE symbol = ? AND t >= ? AND t < ? ORDER BY t",
                                (coin, START, END + 2 * DAY)).fetchall(), dtype=float)
        kt, ko, kc = k1[:, 0].astype(np.int64), k1[:, 1], k1[:, 2]
        pos = {int(x): i for i, x in enumerate(kt)}
        di_hist = []
        for h in range(START, END, nc.H):
            k = value_at(t, h)
            i0, i4, i12 = pos.get(h - nc.MIN), pos.get(h + 4 * nc.H - nc.MIN), pos.get(h + 12 * nc.H - nc.MIN)
            if k is None or i0 is None or i4 is None or i12 is None:
                continue
            di = np.log(b1[k] / a1[k])
            preds.append(np.sign(di))
            r4.append(np.sign(kc[i4] / kc[i0] - 1))
            r12.append(np.sign(kc[i12] / kc[i0] - 1))
            times.append(h)
            coins.append(coin)
            di_hist.append(abs(di))
            if len(di_hist) > 720 and abs(di) >= np.quantile(di_hist[-721:-1], 0.9):
                e, x = pos.get(h), pos.get(h + 4 * nc.H)
                if e is not None and x is not None:
                    net.append(np.sign(di) * (ko[x] / ko[e] - 1))
                    ntimes.append(h)
        lines.append(f"  {coin}: hours with a value {sum(1 for x in coins if x == coin)} ({time.monotonic() - t0:.0f} s)")
        print(lines[-1], flush=True)
    P, T, C = np.array(preds), np.array(times), np.array(coins)
    passes += nc.signal_test("B2d +4h", P, np.array(r4), T, C, SPLIT, lines)
    passes += nc.signal_test("B2d +12h", P, np.array(r12), T, C, SPLIT, lines)
    passes += nc.cost_check("B2d top 10% |imbalance|, hold 4h", np.array(net), np.array(ntimes), SPLIT, lines)
    lines += ["", f"B2: {passes} of 6 checks pass ({time.monotonic() - t0:.0f} s)"]
    text = "\n".join(lines)
    print(text)
    (nc.ROOT / "data" / "research" / "newdata_b2.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
