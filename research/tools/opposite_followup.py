r"""Follow-up to opposite_test.py (2026-11-08, written AFTER its results, so this is exploratory).

opposite_detail.py showed that reversing helped only when the open trade was already at -0.5R or worse when the
opposite trade filled (+0.11R a pair in both halves); everywhere else it lost. The -0.5R line is the bucket edge of the
2026-10-29 exits table, not tuned here. This checks "switch only when the open position is at X R or worse" for
X = -0.5 (the line), with -0.25 and -0.75 beside it to see whether the effect is smooth, on every window of the plan,
each year, each coin, and per pair.

    .venv\Scripts\python -u research\tools\opposite_followup.py
"""
from __future__ import annotations

import importlib.util
import math
import sqlite3
import statistics as st
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
spec = importlib.util.spec_from_file_location("opposite_test", HERE / "opposite_test.py")
ot = importlib.util.module_from_spec(spec)
sys.modules["opposite_test"] = ot
spec.loader.exec_module(ot)

from tradeagent.account.engine import AccountEngine  # noqa: E402
from tradeagent.config import load_settings  # noqa: E402

VERSIONS = ("skip", "loss_le_-0.25", "loss_le_-0.5", "loss_le_-0.75")
YEARS = [("2022-10", 1664582400000, 1696118400000), ("2023-10", 1696118400000, 1727740800000),
         ("2024-10", 1727740800000, 1759276800000), ("2025-10", 1759276800000, 1790812800000)]


def name(v: str) -> str:
    return "skip (today)" if v == "skip" else f"switch at {float(v[8:]):+.2f}R or worse"


def main() -> None:
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    t0 = time.monotonic()
    settings = load_settings(ROOT)
    costs = AccountEngine(settings, sqlite3.connect(":memory:")).costs
    live = ot.ro(ot.LIVE)
    market_info = [dict(r) for r in live.execute("SELECT * FROM market_info")]
    four = ot.sample_4y(market_info)
    tv = ot.sample_tv(live, market_info)
    out = []

    def say(line=""):
        print(line, flush=True)
        out.append(line)

    say(f"opposite_followup (exploratory; {time.monotonic() - t0:.0f} s to load)")
    windows = [("4 years", four, None, None), ("half 1: 2022-10 to 2024-09", four, None, ot.SPLIT),
               ("half 2: 2024-10 to 2026-10", four, ot.SPLIT, None)]
    windows += [(f"year {label}", four, a, b) for label, a, b in YEARS]
    windows += [("since 1 Aug (TradingView)", tv, ot.AUG, None), ("since the switch 10-24", tv, ot.SWITCH, None)]
    res = {}
    for wlabel, sample, a, b in windows:
        say(f"-- {wlabel}")
        for v in VERSIONS:
            r = ot.account(sample, settings, v, since=a, until=b)
            res[(wlabel, v)] = r
            say(f"   {name(v):28} {ot.fmt(r)}")
    say("-- per coin, 4 years from $150")
    for coin in ("XRP", "SOL", "ETH"):
        sub = ot.Sample(coin, [r for r in four.rows if r["symbol"] == coin], four.variant, four.market_info, four.prices, {},
                        {i: four.info[i].strong for i in four.info if four.info[i].symbol == coin})
        say(f"   {coin}: " + " | ".join(f"{name(v)} ${ot.account(sub, settings, v)['balance']:,.0f}" for v in VERSIONS))

    say("")
    say("-- per pair (each open trade once, the first opposite fill): gain over skip in R at equal risk")
    for label, sample, mid in (("4 years", four, ot.SPLIT), ("since 1 Aug", tv, None)):
        fp = ot.first_pairs(sample, ot.conflicts(sample))
        for v in VERSIONS[1:]:
            gains = []
            for o, n, t, m in fp:
                g = (ot.switch_r(sample, o, t, costs) - o.r_net + n.r_net) if m <= float(v[8:]) else 0.0
                gains.append((t, g))
            say(f"   {label:12} {name(v):28} " + ot.pair_stats("R", gains, mid))

    say("")
    say("-- the plan's pass rule")
    for v in VERSIONS[1:]:
        g = lambda w: res[(w, v)]["balance"] > res[(w, "skip")]["balance"]
        four_ok = g("4 years") and res[("4 years", v)]["dd"] <= res[("4 years", "skip")]["dd"] + 0.05
        aug_ok = res[("since 1 Aug (TradingView)", v)]["balance"] >= res[("since 1 Aug (TradingView)", "skip")]["balance"]
        years = sum(g(f"year {label}") for label, *_ in YEARS)
        say(f"   {name(v):28} 4y account {'yes' if four_ok else 'no'}, half 1 {'yes' if g('half 1: 2022-10 to 2024-09') else 'no'},"
            f" half 2 {'yes' if g('half 2: 2024-10 to 2026-10') else 'no'}, since Aug {'yes' if aug_ok else 'no'}; years better {years}/4")
    say(f"\n{time.monotonic() - t0:.0f} s")
    (ROOT / "data" / "research" / "opposite_followup.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
