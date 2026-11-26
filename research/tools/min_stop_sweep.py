r"""What does the minimum stop do on v4? (2026-11-10, the user: "what is the 1.5% min stop, what if we raise or lower it,
and do sudden 1-2 candle crashes get blocked by it?")

v4's rules in fastbt (validated 7606/7606 against the engine), run once without the minimum stop; each threshold then
keeps the signals whose swing stop is at least that far from the order price. btc_against stays on.
  - 4 years (2022-10 to now): the Python Q-Trend/Klinger copies (ETH's Q-Trend matches TradingView only about 30%).
  - Since 1 Aug: the agent's own TradingView snapshots (exact flags), the check that fastbt matches the live trades.
Accounts: the user's rules at a flat 2% (indicator_tournament.account: 12% budget, max 5 open, 2 a coin, opposite
skipped), $150 start.

    .venv\Scripts\python -u research\tools\min_stop_sweep.py
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fb = _load("fastbt")
li = _load("long_indicators")
it = _load("indicator_tournament")
START, SPLIT, AUG = it.START, it.SPLIT, it.AUG
THRESHOLDS = (0.0, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
BUCKETS = ((0, 0.5), (0.5, 0.75), (0.75, 1.0), (1.0, 1.25), (1.25, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 99))


def tv_flags(symbol: str, t15: np.ndarray):
    """Q-Trend flags and the Klinger histogram of the live journal's TradingView snapshots (newest signal version)."""
    longs, shorts = np.zeros(len(t15), bool), np.zeros(len(t15), bool)
    kl = np.full(len(t15), np.nan)
    pos = {int(t): k for k, t in enumerate(t15)}
    for bar, vj in fb.ro(fb.LIVE).execute("SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m'"
                                          " AND problems_json IS NULL ORDER BY bar_time, signal_version, id", (symbol,)):
        k = pos.get(bar)
        if k is None:
            continue
        v = json.loads(vj)
        q = v.get("qtrend") or {}
        longs[k], shorts[k] = q.get("buy") == 1, q.get("sell") == 1
        h = (v.get("klinger") or {}).get("hist")
        kl[k] = np.nan if h is None else h
    return longs, shorts, kl


def stop_pct(t) -> float:
    return abs(t.order_price - t.stop) / t.order_price * 100


def sudden(m, t) -> float:
    """The move of the confirming candle and the one before it, in the trade's direction (%)."""
    i = m.m15.idx(t.confirm_time)
    o_prev, c_now = m.m15.cols[i - 1, 0], m.m15.cols[i, 3]
    return (1 if t.side == "long" else -1) * (c_now / o_prev - 1) * 100


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    all4, alltv = [], []
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        for tr in fb.run(m, btc5, lg, sh, kl, start=START, min_stop_pct=0):
            tr.move = sudden(m, tr) if tr.status != "invalid" else None
            all4.append(tr)
        tlg, tsh, tkl = tv_flags(sym, m.m15.t)
        for tr in fb.run(m, btc5, tlg, tsh, tkl, start=AUG, min_stop_pct=0):
            tr.move = sudden(m, tr) if tr.status != "invalid" else None
            alltv.append(tr)
        print(f"{sym} done ({time.monotonic() - t0:.0f} s)", flush=True)

    def kept(trades, lo, hi=99.0):
        return [t for t in trades if t.status == "closed" and "btc_against" not in t.failed and lo <= stop_pct(t) < hi]

    def line(s):
        return f"{s['n']:5d} {s['day']:4.2f}/day {s['won']:4.0%} {s['r']:+.3f}R PF {s['pf']:4.2f}" if s.get("n") else "    0"

    out = ["== Minimum stop on v4: each threshold keeps the signals whose swing stop is at least that % (btc_against on)",
           f"{'min stop':>8} | 4 years (Python flags): trades, a day, won, R a trade, PF | 2022-24 R | 2024-now R |"
           " account $150 flat 2% (DD) | since Aug (TradingView flags): trades, R, account (DD)"]
    for th in THRESHOLDS:
        k4, ktv = kept(all4, th), kept(alltv, th)
        h1 = it.summary([t for t in k4 if t.entry_time < SPLIT])
        h2 = it.summary([t for t in k4 if t.entry_time >= SPLIT])
        a4, atv = it.account(k4), it.account(ktv)
        stv = it.summary(ktv)
        out.append(f"{th:7.2f}% | {line(it.summary(k4))} | {h1.get('r', 0):+.3f} | {h2.get('r', 0):+.3f} |"
                   f" ${a4[0]:>9,.0f} ({a4[1]:.0%}) | {stv.get('n', 0):4d} {stv.get('r', 0):+.3f}R ${atv[0]:,.0f} ({atv[1]:.0%})")
    out += ["", "== The signals by stop width (R a trade if taken; what lowering the minimum would add)",
            f"{'stop width':>12} | 4 years: trades, R, 2022-24, 2024-now | since Aug: trades, R"]
    for lo, hi in BUCKETS:
        k4, ktv = kept(all4, lo, hi), kept(alltv, lo, hi)
        h1 = it.summary([t for t in k4 if t.entry_time < SPLIT])
        h2 = it.summary([t for t in k4 if t.entry_time >= SPLIT])
        s4, stv = it.summary(k4), it.summary(ktv)
        out.append(f"{lo:5.2f}-{hi if hi < 99 else '':>5}% | {s4.get('n', 0):5d} {s4.get('r', 0):+.3f}R {h1.get('r', 0):+.3f}"
                   f" {h2.get('r', 0):+.3f} | {stv.get('n', 0):4d} {stv.get('r', 0):+.3f}R")
    out += ["", "== Sudden moves: the confirming candle and the one before moved >= X% the trade's way. Are they blocked?",
            f"{'move':>8} | 4 years: signals, share with a stop >= 1.5%, R of those, R of the blocked | since Aug: same"]
    for x in (1.0, 1.5, 2.0, 3.0):
        row = f"  >= {x:3.1f}% |"
        for trades in (all4, alltv):
            sig = [t for t in trades if t.status == "closed" and "btc_against" not in t.failed and t.move is not None and t.move >= x]
            ok = [t for t in sig if stop_pct(t) >= 1.5]
            bad = [t for t in sig if stop_pct(t) < 1.5]
            row += (f" {len(sig):5d} {len(ok) / len(sig) if sig else 0:4.0%} {it.summary(ok).get('r', 0):+.3f}R"
                    f" {it.summary(bad).get('r', 0):+.3f}R |")
        out.append(row)
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "min_stop_sweep.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
