r"""What XRP, SOL and ETH did after BTC moved 2%+ in one hour (2026-11-08; descriptive, before costs, not a strategy).

The user's view after 11-05: the coins kept falling after the crash, so the agent should have shorted. For every closed
BTC 1h candle (from the 4-year research journal's 15m candles) that moved 2% or more, the coin's move from that candle's
close over the next 1, 4 and 12 hours, signed in the shock's direction (positive = it continued), with both halves.

    .venv\Scripts\python -u research\tools\btc_shock_followthrough.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SPLIT = 1727740800000  # 2024-10-01


def hourly(conn: sqlite3.Connection, sym: str) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT open_time, open, close FROM candles WHERE symbol = ? AND timeframe = '15m' ORDER BY open_time",
                           conn, params=(sym,))
    g = df.groupby(df["open_time"] // 3_600_000 * 3_600_000).agg(o=("open", "first"), c=("close", "last"), n=("open", "size"))
    return g[g["n"] == 4]


def main() -> None:
    conn = sqlite3.connect(f"file:{(ROOT / 'data/research/long4/journal.db').as_posix()}?mode=ro", uri=True)
    btc = hourly(conn, "BTC")
    alts = {s: hourly(conn, s) for s in ("XRP", "SOL", "ETH")}
    r = btc["c"] / btc["o"] - 1
    for sign, label in ((-1, "BTC -2% hour"), (1, "BTC +2% hour")):
        ev = r[(sign * r) >= 0.02].index
        print(f"\n{label}: {len(ev)} hours ({sum(ev < SPLIT)} in 2022-24, {sum(ev >= SPLIT)} in 2024-26)")
        for sym, a in alts.items():
            rows = []
            for t in ev:
                ends = {h: t + h * 3_600_000 for h in (1, 4, 12)}
                if t in a.index and all(e in a.index for e in ends.values()):
                    rows.append((t, {h: sign * (a.loc[e, "c"] / a.loc[t, "c"] - 1) for h, e in ends.items()}))
            for h in (1, 4, 12):
                x = np.array([o[h] for _t, o in rows])
                x1 = np.array([o[h] for t, o in rows if t < SPLIT])
                x2 = np.array([o[h] for t, o in rows if t >= SPLIT])
                print(f"   {sym} next {h:2d}h in the shock's direction: mean {x.mean():+.2%}, median {np.median(x):+.2%},"
                      f" continues {np.mean(x > 0):.0%} | halves {x1.mean():+.2%} / {x2.mean():+.2%}")


if __name__ == "__main__":
    main()
