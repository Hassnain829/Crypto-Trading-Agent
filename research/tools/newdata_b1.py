r"""B1: quarter-hour order flow (research/notes/2026-11-18-new-data-plan.md, pre-registered). Binance UM 1m klines with
taker-buy volume (newdata_download.py klines1m), 2022-10..2026-10, halves split 2024-10-01. Read-only; Idle priority.

- B1a: the confirming 15m candle's taker imbalance TI = (2 x taker buy - volume) / volume, the trade's way, with vs
  against (v4's taken trades).
- B1b: TI of the first minute after the order (the quarter-hour opening), with vs against.
- B1c: at every quarter-hour opening, the sign of the first minute's TI against the return from that minute's close to
  +4h and +12h; and the after-cost check on the openings whose |TI| is in the top 10% of the trailing 30 days (enter at
  the next minute's open, exit at market 4h / 12h later).

    .venv\Scripts\python research\tools\newdata_b1.py      (data/research/newdata_b1.txt)
"""
from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import newdata_common as nc  # noqa: E402

START, END = 1664582400000, 1792454400000  # 2022-10-01 .. 2026-10-20


def load(coin: str):
    rows = nc.ro().execute("SELECT t, open, close, volume, taker_buy FROM klines1m WHERE symbol = ? ORDER BY t",
                           (coin,)).fetchall()
    a = np.array(rows, dtype=float)
    return a[:, 0].astype(np.int64), a[:, 1], a[:, 2], a[:, 3], a[:, 4]


def ti_window(t, vol, buy, start: int, minutes: int) -> float:
    i = np.searchsorted(t, start)
    j = i + minutes
    if j > len(t) or t[i] != start or t[j - 1] != start + (minutes - 1) * nc.MIN:
        return np.nan
    v = vol[i:j].sum()
    return (2 * buy[i:j].sum() - v) / v if v > 0 else np.nan


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    lines = ["B1: quarter-hour order flow (pre-registered, research/notes/2026-11-18-new-data-plan.md)", ""]
    trades = nc.v4_trades()
    data = {c: load(c) for c in nc.COINS}
    a_vals, b_vals = [], []
    for tr in trades:
        t, o, cl, vol, buy = data[tr["coin"]]
        a_vals.append(tr["sign"] * ti_window(t, vol, buy, tr["confirm_time"], 15))
        b_vals.append(tr["sign"] * ti_window(t, vol, buy, tr["order_time"], 1))
    a_vals, b_vals = np.array(a_vals), np.array(b_vals)
    passes = 0
    lines.append(f"v4's taken trades 2022-10..2026-10: {len(trades)}")
    for name, vals in (("B1a confirming 15m candle's taker imbalance, the trade's way", a_vals),
                       ("B1b the first minute after the order (quarter-hour opening), the trade's way", b_vals)):
        ok = ~np.isnan(vals)
        sub = [tr for tr, k in zip(trades, ok) if k]
        passes += nc.factor_test(name, sub, vals[ok] > 0, nc.SPLIT_4Y, lines)
    lines.append("")
    lines.append("B1c: every quarter-hour opening, the first minute's TI sign -> the return to +4h / +12h")
    preds, rets4, rets12, times, coins, net4, net12, tt4, tt12 = [], [], [], [], [], [], [], [], []
    for coin, (t, o, cl, vol, buy) in data.items():
        idx = np.flatnonzero((t % (15 * nc.MIN) == 0) & (t >= START) & (t < END))
        idx = idx[idx + 721 < len(t)]
        idx = idx[(t[idx + 240] == t[idx] + 240 * nc.MIN) & (t[idx + 720] == t[idx] + 720 * nc.MIN)]
        v = vol[idx]
        ti = np.where(v > 0, (2 * buy[idx] - v) / np.where(v > 0, v, 1), 0.0)
        r4 = cl[idx + 240] / cl[idx] - 1
        r12 = cl[idx + 720] / cl[idx] - 1
        preds.append(np.sign(ti))
        rets4.append(np.sign(r4))
        rets12.append(np.sign(r12))
        times.append(t[idx])
        coins.append(np.full(len(idx), coin))
        # after costs: |TI| in the top 10% of the trailing 30 days (2,880 openings), enter at the next minute's open
        a = np.abs(ti)
        thr = np.array([np.quantile(a[max(0, k - 2880):k], 0.9) if k >= 2880 else np.inf for k in range(len(a))])
        sel = a >= thr
        e = idx[sel] + 1
        s = np.sign(ti[sel])
        net4.append(s * (o[e + 240] / o[e] - 1))
        net12.append(s * (o[e + 720] / o[e] - 1))
        tt4.append(t[idx[sel]])
        lines.append(f"  {coin}: {len(idx)} openings, {int(sel.sum())} in the top 10% ({time.monotonic() - t0:.0f} s)")
    P, T, C = np.concatenate(preds), np.concatenate(times), np.concatenate(coins)
    passes += nc.signal_test("B1c +4h", P, np.concatenate(rets4), T, C, nc.SPLIT_4Y, lines)
    passes += nc.signal_test("B1c +12h", P, np.concatenate(rets12), T, C, nc.SPLIT_4Y, lines)
    TT = np.concatenate(tt4)
    passes += nc.cost_check("B1c top 10% |TI|, hold 4h", np.concatenate(net4), TT, nc.SPLIT_4Y, lines)
    passes += nc.cost_check("B1c top 10% |TI|, hold 12h", np.concatenate(net12), TT, nc.SPLIT_4Y, lines)
    lines += ["", f"B1: {passes} of 6 checks pass ({time.monotonic() - t0:.0f} s)"]
    text = "\n".join(lines)
    print(text)
    (nc.ROOT / "data" / "research" / "newdata_b1.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
