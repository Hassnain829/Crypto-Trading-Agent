r"""A post-hoc look at the Kronos test's Part B (2026-11-18; NOT pre-registered): v4 trades AGAINST Kronos' +4h view did
better than the trades it agreed with (H1 +0.108 vs -0.081R, H2 +0.156 vs -0.029R). Is that only simple momentum, i.e.
the price had already run the trade's way in the hours before the decision? Read-only on data/research/kronos.

    .venv\Scripts\python research\tools\kronos_vs_momentum.py
"""
from __future__ import annotations

import csv
import ctypes
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kronos_test as kt  # noqa: E402


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    trades = {}
    with (kt.OUT / "v4_trades.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            trades[(r["coin"], f"{r['side']}:{int(r['order_time'])}")] = (r["side"], float(r["r"]))
    conn = sqlite3.connect(f"file:{kt.STORE.as_posix()}?mode=ro", uri=True)
    rows = []
    for coin in kt.COINS:
        t, ohlc = kt.load_hourly(coin)
        pos = {int(v): i for i, v in enumerate(t)}
        for origin, key, samples, blob in conn.execute(
                "SELECT origin, tkey, samples, paths FROM forecasts WHERE part = 'B' AND coin = ?", (coin,)):
            if (coin, key) not in trades:
                continue
            side, r = trades[(coin, key)]
            e = pos[origin - kt.H]
            rel = np.frombuffer(blob, dtype=np.float16).astype(float).reshape(samples, kt.HORIZON, 3)
            s = 1 if side == "long" else -1
            rows.append({"h2": origin >= kt.SPLIT, "R": r, "agree4": (np.mean(rel[:, 3, 2] > 0) > 0.5) == (s > 0),
                         "med4": s * float(np.median(rel[:, 3, 2])),
                         **{f"m{k}": s * (ohlc[e, 3] / ohlc[e - k, 3] - 1) for k in (1, 4, 24)}})
    R = np.array([x["R"] for x in rows])
    h2 = np.array([x["h2"] for x in rows])
    ag = np.array([x["agree4"] for x in rows])
    m = {k: np.array([x[f"m{k}"] for x in rows]) for k in (1, 4, 24)}
    print(f"{len(rows)} v4 trades with a Part B forecast")

    def split(name: str, flag: np.ndarray) -> None:
        for half, sel in (("H1", ~h2), ("H2", h2)):
            a, b = flag & sel, ~flag & sel
            print(f"  {name:40} {half}: yes {R[a].mean():+.3f} ({a.sum()}) | no {R[b].mean():+.3f} ({b.sum()})"
                  f"  diff {R[a].mean() - R[b].mean():+.3f}")

    split("Kronos agrees at +4h", ag)
    for k in (1, 4, 24):
        split(f"the price ran the trade's way, last {k} h", m[k] > 0)
    med4 = np.array([x["med4"] for x in rows])
    print(f"  Kronos agree4 equals 'the last 4 h ran the trade's way' on {np.mean(ag == (m[4] > 0)):.0%} of trades;"
          f" correlation of its +4h median with the last 1 h / 4 h move {np.corrcoef(med4, m[1])[0, 1]:+.2f} /"
          f" {np.corrcoef(med4, m[4])[0, 1]:+.2f}")
    for label, g in (("the last 4 h ran with the trade", m[4] > 0), ("the last 4 h ran against it", m[4] <= 0)):
        for half, sel in (("H1", ~h2), ("H2", h2)):
            a, b = g & sel & ag, g & sel & ~ag
            print(f"  within '{label}' {half}: Kronos agrees {R[a].mean():+.3f} ({a.sum()}) | against"
                  f" {R[b].mean():+.3f} ({b.sum()})")


if __name__ == "__main__":
    main()
