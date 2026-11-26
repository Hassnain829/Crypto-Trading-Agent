r"""Why the opposite versions do what they do (2026-11-08; follows opposite_test.py, same samples and account).

1. The 4-year pairs (an open trade and the first opposite trade that filled while it was open) by the open trade's R
   at that moment: what holding, closing there and the new trade made.
2. Each year from $150: skip against the versions closest to it.
3. Per coin over 4 years.
4. The hedge and reverse accounts: what the extra trades made, and how often a switch was switched again.

    .venv\Scripts\python -u research\tools\opposite_detail.py
"""
from __future__ import annotations

import importlib.util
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
sys.modules["opposite_test"] = ot  # its dataclasses look themselves up there
spec.loader.exec_module(ot)

from tradeagent.account.engine import AccountEngine  # noqa: E402
from tradeagent.config import load_settings  # noqa: E402

YEARS = [("2022-10", 1664582400000, 1696118400000), ("2023-10", 1696118400000, 1727740800000),
         ("2024-10", 1727740800000, 1759276800000), ("2025-10", 1759276800000, 1790812800000)]


def mean(x):
    return st.mean(x) if x else float("nan")


def main() -> None:
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    t0 = time.monotonic()
    settings = load_settings(ROOT)
    costs = AccountEngine(settings, sqlite3.connect(":memory:")).costs
    live = ot.ro(ot.LIVE)
    market_info = [dict(r) for r in live.execute("SELECT * FROM market_info")]
    four = ot.sample_4y(market_info)
    pairs = ot.conflicts(four)
    fp = ot.first_pairs(four, pairs)
    m1 = ot.train(four, pairs, 0, ot.SPLIT)
    m2 = ot.train(four, pairs, ot.SPLIT, ot.AUG)
    model_4y = lambda t: m2 if t < ot.SPLIT else m1
    out = []

    def say(line=""):
        print(line, flush=True)
        out.append(line)

    say(f"opposite_detail ({time.monotonic() - t0:.0f} s to load); 4 years, {len(fp)} pairs")
    say("")
    say("== 1. By the open trade's R when the opposite trade filled (4 years): held to its own exit | closed at that"
        " moment | the new trade | reverse's gain (closed - held + new)")
    rows = [(o, n, t, m, ot.switch_r(four, o, t, costs)) for o, n, t, m in fp]
    buckets = [("-0.5R or worse", lambda m: m <= -0.5), ("-0.5R .. 0", lambda m: -0.5 < m <= 0),
               ("0 .. +0.5R", lambda m: 0 < m <= 0.5), ("+0.5R or better", lambda m: m > 0.5)]
    for label, f in buckets:
        sel = [x for x in rows if f(x[3])]
        for half, part in (("all", sel), ("2022-24", [x for x in sel if x[2] < ot.SPLIT]), ("2024-26", [x for x in sel if x[2] >= ot.SPLIT])):
            if not part:
                continue
            held = [o.r_net for o, *_ in part]
            closed = [c for *_, c in part]
            new = [n.r_net for _o, n, *_ in part]
            tgt = sum(1 for o, *_ in part if o.exit_reason == "target") / len(part)
            gain = [c - o.r_net + n.r_net for o, n, _t, _m, c in part]
            say(f"   {label:16} {half:8} {len(part):4d} pairs: held {mean(held):+.3f}R (target {tgt:.0%}) | closed {mean(closed):+.3f}R |"
                f" new {mean(new):+.3f}R (won {sum(1 for x in new if x > 0) / len(new):.0%}) | reverse gain {mean(gain):+.3f}R")
    say("   (the 2026-11-04 XRP case: the short at -0.83R; the 11-05 SOL case: the long at -0.41R)")

    say("")
    say("== 2. Each year from $150 (the user's rules; 4-year sample)")
    versions = ("skip", "reverse", "both", "p_geo", "ev_learned", "losing")
    say("   " + " | ".join(f"{ot.NAMES[v][:22]:>22}" for v in versions))
    for label, a, b in YEARS:
        cells = []
        for v in versions:
            r = ot.account(four, settings, v, since=a, until=b, model_for=model_4y)
            cells.append(f"${r['balance']:7,.0f} DD {r['dd']:4.0%}")
        say(f"   {label}: " + " | ".join(f"{c:>22}" for c in cells))

    say("")
    say("== 3. Per coin, 4 years from $150 (one coin's trades alone)")
    for coin in ("XRP", "SOL", "ETH"):
        sub = ot.Sample(coin, [r for r in four.rows if r["symbol"] == coin], four.variant, four.market_info, four.prices, {},
                        {i: four.info[i].strong for i in four.info if four.info[i].symbol == coin})
        cells = []
        for v in versions:
            r = ot.account(sub, settings, v, model_for=model_4y)
            cells.append(f"{ot.NAMES[v][:14]} ${r['balance']:,.0f}")
        say(f"   {coin}: " + " | ".join(cells))

    say("")
    say("== 4. Inside the accounts (4 years)")
    base = ot.account(four, settings, "skip", model_for=model_4y)
    base_ids = {r["trade_id"] for r in base["closed_rows"]}
    for v in ("both", "reverse", "losing"):
        r = ot.account(four, settings, v, model_for=model_4y)
        ids = {x["trade_id"] for x in r["closed_rows"]}
        extra = [x for x in r["closed_rows"] if x["trade_id"] not in base_ids]
        lost = [x for x in base["closed_rows"] if x["trade_id"] not in ids]
        switched_new = {e["new"] for e in r["event_list"] if e["switch"] or v == "both"}
        opp_new = [x for x in r["closed_rows"] if x["trade_id"] in switched_new]
        closes = [x for x in r["closed_rows"] if x["exit_reason"] == "opposite switch"]
        say(f"   {ot.NAMES[v]}: {len(extra)} trades skip did not take ({mean([x['r_net'] for x in extra]):+.3f}R a trade,"
            f" ${sum(x['pnl_usd'] for x in extra):+,.0f}); {len(lost)} of skip's trades it did not take ({mean([x['r_net'] for x in lost]):+.3f}R)")
        say(f"      the opposite trades it took: {len(opp_new)}, {mean([x['r_net'] for x in opp_new]):+.3f}R a trade;"
            f" positions it closed early: {len(closes)}, {mean([x['r_net'] for x in closes]):+.3f}R a trade")
        if v != "both":
            # a switch whose new position was itself closed by a later switch
            closed_by_switch = {x["trade_id"] for x in closes}
            chained = sum(1 for e in r["event_list"] if e["switch"] and e["new"] in closed_by_switch)
            say(f"      switches whose new position was switched away again: {chained} of {sum(e['switch'] for e in r['event_list'])}")
    say(f"\n{time.monotonic() - t0:.0f} s")
    (ROOT / "data" / "research" / "opposite_detail.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
