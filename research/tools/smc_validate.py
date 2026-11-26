r"""Does smc_port.py reproduce TradingView? (2026-11-10) Compares every output with the user's chart: "SMC + Agent Values"
on Market_check (BTCUSDT 1W, 438 candles from 2018-06-25, read 2026-11-10 into data/research/smc/), computed by the
port on Binance's own weekly candles (identical OHLC on all 437 closed weeks), from the symbol's first week:
TradingView runs the script on the whole history, not only on the candles the chart has loaded. The CRT and previous day/week values
come from lower-timeframe requests on a weekly chart and are not compared here.

    .venv\Scripts\python research\tools\smc_validate.py
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("smc_port", HERE / "smc_port.py")
smc = importlib.util.module_from_spec(spec)
sys.modules["smc_port"] = smc
spec.loader.exec_module(smc)

PAIRS = {  # TradingView plot title -> port output
    "Agent Swing Trend": "swing_trend", "Agent Internal Trend": "internal_trend", "Agent Swing Event": "swing_event",
    "Agent Internal Event": "internal_event", "Agent Swing High": "swing_high", "Agent Swing Low": "swing_low",
    "Agent Internal High": "internal_high", "Agent Internal Low": "internal_low", "Agent Trailing Top": "trail_top",
    "Agent Trailing Bottom": "trail_bottom", "Agent Premium Discount": "premium_discount",
    "Agent Internal Bull OB Top": "int_bull_ob_top", "Agent Internal Bull OB Bottom": "int_bull_ob_bottom",
    "Agent Internal Bear OB Top": "int_bear_ob_top", "Agent Internal Bear OB Bottom": "int_bear_ob_bottom",
    "Agent Swing Bull OB Top": "swing_bull_ob_top", "Agent Swing Bull OB Bottom": "swing_bull_ob_bottom",
    "Agent Swing Bear OB Top": "swing_bear_ob_top", "Agent Swing Bear OB Bottom": "swing_bear_ob_bottom",
    "Agent Bull FVG Top": "bull_fvg_top", "Agent Bull FVG Bottom": "bull_fvg_bottom",
    "Agent Bear FVG Top": "bear_fvg_top", "Agent Bear FVG Bottom": "bear_fvg_bottom",
    "Agent EQH Level": "eqh_level", "Agent EQL Level": "eql_level",
}


def same(a, b) -> bool:
    a = None if a is None or (isinstance(a, float) and math.isnan(a)) else float(a)
    b = None if b is None or (isinstance(b, float) and math.isnan(b)) else float(b)
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def main() -> None:
    tv = json.loads((ROOT / "data/research/smc/tv_btcusdt_1w_2026-11-10.json").read_text(encoding="utf-8"))["charts"][0]
    study = [s for s in tv["studies"] if "Agent Values" in s["name"]][0]
    col = {(p["title"] or p["type"]): k + 1 for k, p in enumerate(study["plots"])}
    rows = study["rows"][:-1]  # closed weeks only
    k = json.loads((ROOT / "data/research/smc/binance_btcusdt_1w_full.json").read_text())  # from the first week (2017-08-14)
    t = np.array([r[0] for r in k], dtype=np.int64)
    o, h, l, c = (np.array([float(r[j]) for r in k]) for j in (1, 2, 3, 4))
    out = smc.compute(t, o, h, l, c)
    first = int(np.searchsorted(t, rows[0][0] * 1000))  # TradingView computes on the whole history
    out = {key: (v[first:] if key != 'alerts' else {a: x[first:] for a, x in v.items()}) for key, v in out.items()}
    day = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
    total = bad = 0
    report = []
    for title, key in list(PAIRS.items()) + [(a, None) for a in smc.ALERTS]:
        miss = []
        for i, r in enumerate(rows):
            tvv = r[col[title]]
            mine = (1.0 if out["alerts"][title][i] else 0.0) if key is None else out[key][i]
            if key is None and tvv is not None:
                tvv = 1.0 if tvv else 0.0
            if not same(tvv, mine):
                miss.append((day(r[0]), tvv, None if isinstance(mine, float) and math.isnan(mine) else mine))
        total += len(rows)
        bad += len(miss)
        report.append(f"{title:32} {len(rows) - len(miss):4d}/{len(rows)}" + (f"  first: {miss[:3]}" if miss else ""))
    print("\n".join(report))
    print(f"\nall values: {total - bad}/{total} identical ({(total - bad) / total:.2%})")


if __name__ == "__main__":
    main()
