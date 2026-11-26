r"""v4's closed trades on XRP/SOL/ETH, 2022-10-01 to 2026-10-20, for the new-data tests (research/notes/2026-11-18-new-
data-plan.md): fastbt.py on the research journal's Python flags (fastbt.snapshot_flags), the agent's rules (validated
7606/7606). Every confirmed signal is written, taken or skipped by a filter (`taken`), so an account test can use it.

    .venv\Scripts\python -u research\tools\newdata_trades.py      (data/research/orderflow/v4_trades_4y.csv)
"""
from __future__ import annotations

import csv
import ctypes
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fastbt as fb  # noqa: E402

START = 1664582400000  # 2022-10-01
OUT = fb.ROOT / "data" / "research" / "orderflow" / "v4_trades_4y.csv"
FIELDS = ("coin", "side", "trigger_time", "confirm_time", "order_time", "order_price", "stop", "target", "entry_time",
          "entry_ref", "exit_time", "exit_reason", "r", "taken", "reason")


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    rows = []
    for coin in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(coin)
        longs, shorts, kl = fb.snapshot_flags(coin, m.m15.t)
        trades = [x for x in fb.run(m, btc5, longs, shorts, kl, start=START, end=fb.CUT) if x.status == "closed"]
        rows += [{"coin": coin, **{f: getattr(x, f) for f in FIELDS[1:]}} for x in trades]
        print(f"{coin}: {len(trades)} closed ({sum(x.taken for x in trades)} taken), {time.monotonic() - t0:.0f} s",
              flush=True)
        del m
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} trades -> {OUT}")


if __name__ == "__main__":
    main()
