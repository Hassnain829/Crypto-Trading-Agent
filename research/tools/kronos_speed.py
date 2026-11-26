r"""How fast Kronos samples future paths on this VPS's CPU, and what one forecast looks like (feasibility, 2026-11-14).

Reads the journal's last 15m candles of a coin (read-only), builds hourly (or 4-hour) candles, samples paths at Idle
priority, and prints the seconds, the up-probability and the cone at +4h and +24h.

    data\kronos\venv\Scripts\python -I research\tools\kronos_speed.py small 256 24 20 [batch] [hours] [coin]
"""
from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kronos_lib as kl  # noqa: E402


def main() -> None:
    kl.idle_priority()
    name, ctx_len, horizon, samples = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    batch = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    hours = int(sys.argv[6]) if len(sys.argv) > 6 else 1
    coin = sys.argv[7] if len(sys.argv) > 7 else "XRP"
    t0 = time.perf_counter()
    tok, mod, max_ctx = kl.load(name)
    print(f"{name}: loaded in {time.perf_counter() - t0:.1f} s, max context {max_ctx}, torch threads {kl.torch.get_num_threads()}")
    conn = sqlite3.connect(f"file:{(kl.ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    rows = conn.execute("SELECT open_time, open, high, low, close FROM candles WHERE symbol = ? AND timeframe = '15m'"
                        " ORDER BY open_time", (coin,)).fetchall()
    a = np.array(rows, dtype=float)
    t, ohlc = kl.hourly(a[:, 0].astype(np.int64), a[:, 1], a[:, 2], a[:, 3], a[:, 4], hours)
    step = 3_600_000 * hours
    ends = [len(t) - 1 - 24 // hours * k for k in range(batch)]
    win = np.stack([ohlc[e - ctx_len + 1:e + 1] for e in ends])
    tx = np.stack([t[e - ctx_len + 1:e + 1] for e in ends])
    ty = np.stack([t[e] + step * np.arange(1, horizon + 1) for e in ends])
    t0 = time.perf_counter()
    dl, dp = kl.check_cache(tok, mod, win[:1, -64:], tx[:1, -64:], ty[:1, :6], samples=3, ctx=max_ctx)
    print(f"cache check vs Kronos' own decoding: largest logit difference {dl:.2e}, largest price difference {dp:.2e}"
          f" ({time.perf_counter() - t0:.1f} s)")
    t0 = time.perf_counter()
    paths = kl.sample_paths_cached(tok, mod, win, tx, ty, samples=samples, ctx=max_ctx, seed=1)
    sec = time.perf_counter() - t0
    print(f"{coin} {hours}h candles, context {ctx_len}, horizon {horizon}, {samples} paths x {batch} windows: {sec:.1f} s"
          f" ({sec / batch:.1f} s a forecast)")
    last = win[0, -1, 3]
    for k in sorted({max(1, 4 // hours), horizon}):
        ch = paths[0, :, k - 1, 3] / last - 1
        q = np.quantile(ch, [0.05, 0.16, 0.5, 0.84, 0.95])
        print(f"   +{k * hours:2d}h from {np.datetime64(int(t[ends[0]]), 'ms')} (close {last:g}): P(up) {np.mean(ch > 0):.0%},"
              f" median {q[2]:+.2%}, 16-84% {q[1]:+.2%}..{q[3]:+.2%}, 5-95% {q[0]:+.2%}..{q[4]:+.2%}")
    print("   six paths at +24h:", " ".join(f"{x:+.2%}" for x in paths[0, :6, -1, 3] / last - 1))


if __name__ == "__main__":
    main()
