r"""What if the swing stop used 7, 5 or 3 candles instead of 10? (2026-11-10, the user, before the E1-E3 tests.)

v4's rules in fastbt; only stop.lookback changes (the stop at the extreme of the last N 15m candles, the confirming one
included; the target 1.5 x that swing). Each lookback runs once without the minimum stop, then keeps the signals whose
stop is at least the minimum. Same data and accounts as min_stop_sweep.py:
  - 4 years (2022-10 to now): the Python Q-Trend/Klinger copies (ETH's Q-Trend matches TradingView only about 30%).
  - Since 1 Aug: the agent's own TradingView snapshots (exact flags).
  - Accounts: the user's rules at a flat 2%, $150 start (indicator_tournament.account).
Earlier: lookback 15 (10-04) and 8 (10-22) were worse than 10 on the older baselines.

    .venv\Scripts\python -u research\tools\lookback_sweep.py
"""
from __future__ import annotations

import ctypes
import importlib.util
import sys
import time
from datetime import datetime, timezone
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
ms = _load("min_stop_sweep")
START, SPLIT, AUG = it.START, it.SPLIT, it.AUG
WEEK = int(datetime(2026, 11, 5, tzinfo=timezone.utc).timestamp() * 1000)
LOOKBACKS = (3, 5, 7, 8, 10, 12, 15, 20)
GRID_LOOKBACKS = (3, 5, 7, 10)
GRID_MINS = (0.0, 0.5, 0.75, 1.0, 1.25, 1.5)


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    res4 = {n: [] for n in LOOKBACKS}
    restv = {n: [] for n in LOOKBACKS}
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        tlg, tsh, tkl = ms.tv_flags(sym, m.m15.t)
        for n in LOOKBACKS:
            res4[n] += fb.run(m, btc5, lg, sh, kl, start=START, min_stop_pct=0, lookback=n)
            restv[n] += fb.run(m, btc5, tlg, tsh, tkl, start=AUG, min_stop_pct=0, lookback=n)
        print(f"{sym} done ({time.monotonic() - t0:.0f} s)", flush=True)

    def kept(trades, lo):
        return [t for t in trades if t.status == "closed" and "btc_against" not in t.failed and ms.stop_pct(t) >= lo]

    def acct(trades):
        a = it.account(trades)
        return f"${a[0]:>7,.0f} ({a[1]:.0%})"

    out = ["== Swing stop over N candles, minimum stop 1.5% (everything else v4)",
           f"{'N':>3} | signals: median stop, share >= 1.5% | 4 years: trades a day, won, R a trade, PF, 2022-24 R, 2024-now R,"
           " account | since Aug (TradingView): trades, won, R, account | 11-05..now: trades, R total"]
    for n in LOOKBACKS:
        sig4 = [t for t in res4[n] if t.status == "closed" and "btc_against" not in t.failed]
        med = float(np.median([ms.stop_pct(t) for t in sig4]))
        share = np.mean([ms.stop_pct(t) >= 1.5 for t in sig4])
        k4, ktv = kept(res4[n], 1.5), kept(restv[n], 1.5)
        s4 = it.summary(k4)
        h1 = it.summary([t for t in k4 if t.entry_time < SPLIT])
        h2 = it.summary([t for t in k4 if t.entry_time >= SPLIT])
        stv = it.summary(ktv)
        wk = [t for t in ktv if t.entry_time >= WEEK]
        out.append(f"{n:3d} | {med:4.2f}% {share:4.0%} | {s4['day']:4.2f} {s4['won']:4.0%} {s4['r']:+.3f}R {s4['pf']:4.2f}"
                   f" {h1['r']:+.3f} {h2['r']:+.3f} {acct(k4)} | {stv.get('n', 0):4d} {stv.get('won', 0):4.0%}"
                   f" {stv.get('r', 0):+.3f}R {acct(ktv)} | {len(wk):3d} {sum(t.r for t in wk):+6.2f}R")
    out += ["", "== The same with a lower minimum stop: account $150 -> (4 years | since Aug), R a trade in brackets"]
    out.append(f"{'N':>3} | " + " | ".join(f"min {x:4.2f}%" + " " * 22 for x in GRID_MINS))
    for n in GRID_LOOKBACKS:
        cells = []
        for x in GRID_MINS:
            k4, ktv = kept(res4[n], x), kept(restv[n], x)
            a4, atv = it.account(k4), it.account(ktv)
            cells.append(f"${a4[0]:>6,.0f} ({it.summary(k4).get('r', 0):+.3f}) | ${atv[0]:>4,.0f} ({it.summary(ktv).get('r', 0):+.3f})")
        out.append(f"{n:3d} | " + " || ".join(cells))
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "lookback_sweep.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
