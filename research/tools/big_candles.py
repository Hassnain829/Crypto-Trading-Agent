r"""What v4 does around huge 15m candles (2026-11-18, the user: "a sudden huge red candle stops all my longs, and the agent
gets no chance to short in the same move"). Read-only.

- Huge = a 15m candle whose body is at or above the coin's 99.9% quantile since 2024-07 (XRP 3.6%, SOL 3.0%, ETH 2.6%).
- v4's trades are data/research/kronos/v4_trades.csv (v4_trades_export.py: fastbt, every signal the filters take, no
  account limits), 2024-07 to 11-14.
- For each huge candle: the trades open on the wrong side and whether the candle stopped them (R includes gaps: fastbt
  exits at the 1m open when a minute opens beyond the stop), and the trades confirmed in the next 6 h with the candle's
  direction (chasing it) or against it (the bounce). Also the worst 15-minute windows by stops across the coins.

    .venv\Scripts\python research\tools\big_candles.py
"""
from __future__ import annotations

import csv
import ctypes
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fastbt as fb  # noqa: E402

M15, H = 900_000, 3_600_000
START = 1719792000000  # 2024-07-01, as v4_trades.csv
COINS = ("XRP", "SOL", "ETH")


def ts(t: int) -> str:
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def load_trades() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    with (fb.ROOT / "data" / "research" / "kronos" / "v4_trades.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["coin"]].append({k: int(v) if k.endswith("_time") else float(v) if k in ("entry_ref", "stop", "r")
                                   else v for k, v in r.items()})
    return out


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    trades = load_trades()
    events = []
    for c in COINS:
        s = fb.load(c, "15m", True, "open, high, low, close")
        k0 = int(np.searchsorted(s.t, START))
        t, o, h, l, cl = s.t[k0:], s.cols[k0:, 0], s.cols[k0:, 1], s.cols[k0:, 2], s.cols[k0:, 3]
        body, rng = cl / o - 1, (h - l) / o
        q = float(np.quantile(np.abs(body), 0.999))
        print(f"{c}: {len(t)} candles, huge = |body| >= {q:.2%} (max {np.abs(body).max():.2%})")
        events += [(int(t[i]), c, float(body[i]), float(rng[i])) for i in np.flatnonzero(np.abs(body) >= q)]
    events.sort()
    wrong, stopped, follow, fade = [], [], [], []
    for t0, c, b, rg in events:
        d = "short" if b < 0 else "long"
        opp = "long" if d == "short" else "short"
        w = [x for x in trades[c] if x["entry_time"] < t0 + M15 and x["exit_time"] >= t0 and x["side"] == opp]
        hit = [x for x in w if t0 <= x["exit_time"] < t0 + M15 and x["exit_reason"] == "stop"]
        nxt = [x for x in trades[c] if t0 + M15 <= x["confirm_time"] <= t0 + 6 * H]
        fo, fa = [x for x in nxt if x["side"] == d], [x for x in nxt if x["side"] == opp]
        wrong += w
        stopped += hit
        follow += fo
        fade += fa
        if w or nxt:
            print(f"{ts(t0)} {c} {'red  ' if b < 0 else 'green'} body {b:+.2%} range {rg:.2%} | open on the wrong side"
                  f" {len(w)}, stopped in it: {' '.join(f'{x["r"]:+.2f}' for x in hit) or '-'} | next 6 h with it:"
                  f" {' '.join(f'{x["r"]:+.2f}' for x in fo) or '-'}; against it: {' '.join(f'{x["r"]:+.2f}' for x in fa) or '-'}")
    n_all = sum(len(v) for v in trades.values())
    print(f"\n{len(events)} huge candles; {n_all} v4 trades")
    for label, xs in (("open on the wrong side (final R)", wrong), ("  stopped inside the candle", stopped),
                      ("confirmed in the next 6 h WITH the candle", follow),
                      ("confirmed in the next 6 h AGAINST the candle", fade)):
        rs = [x["r"] for x in xs]
        print(f"  {label:44} n {len(rs):3}  R {np.mean(rs) if rs else float('nan'):+.3f} a trade, won {sum(r > 0 for r in rs)}")
    win: dict[int, list] = defaultdict(list)
    for c, v in trades.items():
        for x in v:
            if x["exit_reason"] == "stop":
                win[x["exit_time"] // M15 * M15].append((c, x["side"], round(x["r"], 2)))
    print("\nworst 15-minute windows by stops (all coins):")
    for t0, lst in sorted(win.items(), key=lambda kv: sum(r for *_, r in kv[1]))[:6]:
        print(f"  {ts(t0)}: {len(lst)} stops, {sum(r for *_, r in lst):+.2f}R {lst}")
    sr = np.array([x["r"] for v in trades.values() for x in v if x["exit_reason"] == "stop"])
    print(f"all stops: {len(sr)}, median {np.median(sr):+.3f}R, worst {sr.min():+.2f}R, worse than -1.2R: {int(np.sum(sr < -1.2))}")


if __name__ == "__main__":
    main()
