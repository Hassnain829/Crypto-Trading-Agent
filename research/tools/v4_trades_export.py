r"""v4's closed, taken trades on XRP/SOL/ETH from 2024-07 to now (fastbt.py on the research journal plus the live journal), as a
CSV for tests that run in another venv (the Kronos test, 2026-11-14).

    .venv\Scripts\python -u research\tools\v4_trades_export.py      (data/research/kronos/v4_trades.csv)
"""
from __future__ import annotations

import csv
import ctypes
import importlib.util
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COINS = ("XRP", "SOL", "ETH")
START = 1719792000000  # 2024-07-01, after Kronos' pre-training data


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    sp = _load("smc_patterns")
    fb, li = sp.fb, sp.li
    fb.LONG4 = fb.ROOT / "data" / "research" / "long4" / "journal.db"
    btc5 = fb.load("BTC", "5m", True, "open, close")
    out = ROOT / "data" / "research" / "kronos" / "v4_trades.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ("coin", "side", "trigger_time", "confirm_time", "order_time", "entry_time", "exit_time", "exit_reason",
              "entry_ref", "stop", "r")
    rows = []
    for c in COINS:
        m = fb.Market.of(c)
        vals = li.compute([(int(t), *map(float, x)) for t, x in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        trades = [x for x in fb.run(m, btc5, lg, sh, kl, start=START) if x.status == "closed" and x.taken]
        rows += [{"coin": c, **{f: getattr(x, f) for f in fields[1:]}} for x in trades]
        print(f"{c}: {len(trades)} trades, {np.mean([x.r for x in trades]):+.3f}R ({time.monotonic() - t0:.0f} s)", flush=True)
        del m
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} trades -> {out}")


if __name__ == "__main__":
    main()
