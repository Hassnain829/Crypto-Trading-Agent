r"""How XRP/SOL/ETH behaved by half-year since 2022-10 (2026-11-10, the user: "the market of 2021-23 behaved differently;
the last 2 years are more stable and trending"). Read-only and descriptive: daily volatility, trend strength as the
30-day efficiency ratio, the move over the half-year, and the median 10-candle 15m swing that the minimum stop sees.

    .venv\Scripts\python research\tools\regime_look.py
"""
import ctypes
import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
T = Path(r"C:\Crypt-Ai-Trading\research\tools")
spec = importlib.util.spec_from_file_location("fastbt", T / "fastbt.py")
fb = importlib.util.module_from_spec(spec)
sys.modules["fastbt"] = fb
spec.loader.exec_module(fb)

ms = lambda s: int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1000)
EDGES = ["2022-10-01", "2023-04-01", "2023-10-01", "2024-04-01", "2024-10-01", "2025-04-01", "2025-10-01", "2026-04-01",
         "2026-11-11"]
rows = {}
for sym in ("XRP", "SOL", "ETH"):
    s = fb.load(sym, "15m", True)
    t, h, l, c = s.t, s.cols[:, 1], s.cols[:, 2], s.cols[:, 3]
    day = t // 86_400_000
    ends = np.r_[np.nonzero(np.diff(day))[0], len(t) - 1]
    dt, dc = t[ends], c[ends]
    ret = np.diff(np.log(dc))
    er = np.full(len(dc), np.nan)
    for i in range(30, len(dc)):
        er[i] = abs(dc[i] - dc[i - 30]) / np.abs(np.diff(dc[i - 30:i + 1])).sum()
    swing = (np.lib.stride_tricks.sliding_window_view(h, 10).max(axis=1) - np.lib.stride_tricks.sliding_window_view(l, 10).min(axis=1)) / c[9:] * 100
    for a, b in zip(EDGES[:-1], EDGES[1:]):
        m = (dt[1:] >= ms(a)) & (dt[1:] < ms(b))
        k = (dt >= ms(a)) & (dt < ms(b))
        q = (t[9:] >= ms(a)) & (t[9:] < ms(b))
        if not m.any():
            continue
        first, last = dc[k][0], dc[k][-1]
        rows.setdefault(a[:7], []).append((sym, ret[m].std() * np.sqrt(365) * 100, np.nanmean(er[k]), (last / first - 1) * 100,
                                           np.median(swing[q])))
print(f"{'half from':10} | per coin: annual volatility %, 30-day trend strength (ER), move in the half %, median 10-candle swing %")
for a, vals in rows.items():
    print(f"{a:10} | " + " | ".join(f"{s} {v:4.0f}% ER {e:.2f} {mv:+5.0f}% sw {sw:.2f}%" for s, v, e, mv, sw in vals)
          + f" || mean ER {np.mean([x[2] for x in vals]):.2f}, vol {np.mean([x[1] for x in vals]):.0f}%")
