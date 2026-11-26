r"""The no-AI forecast cone (the user, 11-14: tools that "predict the next move in 5-6 directions" and show a cone).

A random-walk cone from the last 14 days' hourly volatility, on the journal's 1h candles (read-only):
- how often the close k hours later ends inside the +-1 sigma cone and the 90% cone (k = 4, 24)
- how often "the same way as the last k hours" gets the direction right
Hourly steps with a k-hour horizon overlap, so about (hours / k) of the windows are independent.

    .venv\Scripts\python -I research\tools\cone_check.py
"""
from __future__ import annotations

import ctypes
import sqlite3
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
W = 336  # 14 days of hourly returns for the volatility


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    conn = sqlite3.connect(f"file:{(ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    for sym in ("XRP", "SOL", "ETH"):
        rows = conn.execute("SELECT open_time, close FROM candles WHERE symbol = ? AND timeframe = '1h' ORDER BY open_time",
                            (sym,)).fetchall()
        t = np.array([r[0] for r in rows], dtype=np.int64)
        c = np.array([r[1] for r in rows], dtype=float)
        lr = np.diff(np.log(c))
        print(f"{sym}: {len(c)} candles {np.datetime64(int(t[0]), 'ms')}..{np.datetime64(int(t[-1]), 'ms')},"
              f" gaps {int((np.diff(t) != 3600000).sum())}")
        for k in (4, 24):
            ins1 = ins16 = hit = n = 0
            for i in range(W + k, len(c) - k):
                sig = lr[i - W:i].std(ddof=1)
                fut, past = np.log(c[i + k] / c[i]), np.log(c[i] / c[i - k])
                ins1 += abs(fut) <= sig * np.sqrt(k)
                ins16 += abs(fut) <= 1.645 * sig * np.sqrt(k)
                if past != 0 and fut != 0:
                    hit += np.sign(past) == np.sign(fut)
                    n += 1
            m = len(c) - k - (W + k)
            print(f"   next {k:2d}h: inside the +-1 sigma cone {ins1 / m:5.1%}, inside the 90% cone {ins16 / m:5.1%},"
                  f" 'same way as the last {k}h' right {hit / n:5.1%} ({m} hours, about {m // k} independent)")


if __name__ == "__main__":
    main()
