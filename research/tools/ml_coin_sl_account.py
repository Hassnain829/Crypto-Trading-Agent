"""The money part of Tasks 1 and 3 (research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md): the demo account with
all three coins ($150, the demo's rules, v4's sizing) with each model's per-coin skips, per window. Agent .venv:

    .venv\\Scripts\\python research\\tools\\ml_coin_sl_account.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import sideways_test as SW  # noqa: E402  (Idle priority, the account)
from tradeagent.config import load_settings  # noqa: E402


def main() -> None:
    rules = load_settings(ROOT).paper_account
    rows = list(csv.DictReader((ROOT / "data/research/ml/features.csv").open(encoding="utf-8")))
    name = sys.argv[1] if len(sys.argv) > 1 else "coin_sl_skips.csv"  # trend_skips.csv: the trend round (Task A)
    skips = list(csv.DictReader((ROOT / "data/research/ml" / name).open(encoding="utf-8")))
    cols = [c for c in skips[0] if "|" in c]
    trades = []
    for s in skips:
        r = rows[int(s["row"])]
        trades.append({"window": s["window"], "coin": r["coin"], "side": int(float(r["side"])), "T": int(r["T"]),
                       "X": int(r["X"]), "ref": float(r["ref"]), "stop": float(r["stop"]), "r": float(r["r"]),
                       "q": r["q"] or None, **{c: s[c] == "1" for c in cols}})
    fwd = [x for x in trades if x["window"] == "Fwd"]
    b, d, n = SW.account(fwd, rules)
    print(f"C1: v4 since 1 Aug, {len(fwd)} trades: ${b:,.0f} DD {d:.0%} ({n} taken); 12-02 had $706 DD 14% on 198 trades"
          f" (one SOL trade closed since)")
    base = {}
    for w in ("T1", "T2", "Fwd"):
        ts = [x for x in trades if x["window"] == w]
        base[w] = SW.account(ts, rules)
    print("\nThe demo account from $150 per window: v4 -> v4 with the model's skips (all three coins together)")
    print("  v4:" + "".join(f"  {w} ${base[w][0]:,.0f} DD {base[w][1]:.0%}" for w in base))
    for c in cols:
        parts = []
        for w in ("T1", "T2", "Fwd"):
            ts = [x for x in trades if x["window"] == w]
            bal, dd, _ = SW.account(ts, rules, skip=lambda x, c=c: x[c])
            parts.append(f"{w} ${bal:,.0f} DD {dd:.0%}")
        print(f"  {c:34} " + " | ".join(parts))


if __name__ == "__main__":
    main()
