"""Step 3 of research/notes/2026-12-03-ml-win-probability-plan.md: the money. The demo's account rules with v4's
sizing, against E1 (skip the bottom 30% of predictions) and E2 (3% / 2% / 1% by third), per window. Agent .venv:

    .venv\\Scripts\\python research\\tools\\ml_account.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import sideways_test as SW  # noqa: E402  (Idle priority, the account)
from tradeagent.config import load_settings  # noqa: E402


def main() -> None:
    rules = load_settings(ROOT).paper_account
    # C1: the account of the agent's 198 trades since 1 Aug must equal 12-02's $706 (DD 14%).
    daily = {c: SW.daily(c) for c in ("XRP", "SOL", "ETH")}
    fwd = [x for x in SW.load_trades(daily) if x["window"] == "Fwd"]
    bal, dd, n = SW.account(fwd, rules)
    print(f"C1: v4 since 1 Aug, all {len(fwd)} trades: ${bal:,.0f} DD {dd:.0%} ({n} taken); 12-02 had $706 DD 14%")
    rows = list(csv.DictReader((ROOT / "data/research/ml/features.csv").open(encoding="utf-8")))
    preds = {int(p["row"]): p for p in csv.DictReader((ROOT / "data/research/ml/predictions.csv").open(encoding="utf-8"))}
    trades = []
    for i, r in enumerate(rows):
        p = preds.get(i)
        if p is None:
            continue
        trades.append({"window": p["window"], "coin": r["coin"], "side": int(float(r["side"])), "T": int(r["T"]),
                       "X": int(r["X"]), "ref": float(r["ref"]), "stop": float(r["stop"]), "r": float(r["r"]),
                       "q": r["q"] or None, **{k: float(v) for k, v in p.items() if k not in ("row", "window")}})
    ok_all = {}
    for tag in ("m1", "m2"):
        for rule in ("E1", "E2"):
            ok = True
            print(f"\n{rule} with {tag.upper()}:")
            for w in ("T1", "T2", "Fwd"):
                ts = [x for x in trades if x["window"] == w]
                b0, d0, n0 = SW.account(ts, rules)
                if rule == "E1":
                    b1, d1, n1 = SW.account(ts, rules, skip=lambda x, t=tag: x[f"p_{t}"] < x[f"q30_{t}"])
                    kept = [x["r"] for x in ts if x[f"p_{tag}"] >= x[f"q30_{tag}"]]
                    cut = [x["r"] for x in ts if x[f"p_{tag}"] < x[f"q30_{tag}"]]
                    extra = (f" | skipped {len(cut)} at {np.mean(cut):+.3f}R, kept {np.mean(kept):+.3f}R"
                             f" vs all {np.mean([x['r'] for x in ts]):+.3f}R")
                else:
                    sized = [dict(x, q="A" if x[f"p_{tag}"] >= x[f"q67_{tag}"] else None) for x in ts]
                    b1, d1, n1 = SW.account(sized, rules,
                                            risk_mult=lambda x, t=tag: 0.5 if x[f"p_{t}"] < x[f"q33_{t}"] else 1.0)
                    tops = [x["r"] for x in ts if x[f"p_{tag}"] >= x[f"q67_{tag}"]]
                    lows = [x["r"] for x in ts if x[f"p_{tag}"] < x[f"q33_{tag}"]]
                    extra = f" | top third {np.mean(tops):+.3f}R ({len(tops)}), bottom third {np.mean(lows):+.3f}R ({len(lows)})"
                good = b1 > b0 and d1 <= d0 + 0.05
                ok &= good
                print(f"  {w:3}: v4 ${b0:,.0f} DD {d0:.0%} ({n0}) -> ${b1:,.0f} DD {d1:.0%} ({n1})"
                      f" {'ok' if good else 'FAIL'}{extra}")
            ok_all[(tag, rule)] = ok
            print(f"  => {'better in all three' if ok else 'fails'}")


if __name__ == "__main__":
    main()
