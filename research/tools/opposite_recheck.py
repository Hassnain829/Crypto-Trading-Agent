r"""Re-check of opposite_test.py with a separate, plain account (2026-11-08): no AccountEngine, no tradeagent code.

The same 4-year v4 trades (stored results, re-walk-checked by data_audit.py), the same user's rules written out here:
balance sizing A 3% / B 2%, a 12% open-risk budget (a trade is made smaller to fit, skipped when nothing is left), max 5
open with the first position of a coin always allowed, max 2 a coin. Market limits and the leverage cap are left out.
A switch closes the open position(s) at the open of the new fill's minute with taker fee and slippage. If the ranking
of the versions matches opposite_test.py, the result does not hang on the account code.

    .venv\Scripts\python -u research\tools\opposite_recheck.py
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAKER, TAKER, SLIP = 0.0002, 0.0005, 0.0002
SPLIT = 1727740800000


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    fc = _load("factor_compare")
    tr = fc.trades(ROOT / "data" / "replay" / "journal-news.db", "v0-e78944")
    tr = tr[~tr["against"].to_numpy()]
    quality = {int(i): ("A" if (a or c or d) else "B") for i, a, c, d in zip(tr["id"], tr["a"], tr["c"], tr["d_btc"])}
    news = sqlite3.connect(f"file:{(ROOT / 'data/replay/journal-news.db').as_posix()}?mode=ro", uri=True)
    long4 = sqlite3.connect(f"file:{(ROOT / 'data/research/long4/journal.db').as_posix()}?mode=ro", uri=True)
    trades = []
    for tid, sym, side, et, xt, ref, stop, r, sj in news.execute(
            "SELECT id, symbol, side, entry_time, exit_time, entry_ref, stop_initial, r_net, state_json FROM trades"
            " WHERE variant_id = 'v0-e78944' AND taken = 1 AND status = 'closed' ORDER BY entry_time, id"):
        if tid in quality:
            fill = json.loads(sj).get("entry_fill", ref)
            trades.append({"id": tid, "sym": sym, "s": 1 if side == "long" else -1, "et": et, "xt": xt, "ref": ref,
                           "risk": abs(ref - stop), "fill": fill, "r": r, "q": quality[tid]})
    price_cache: dict = {}

    def price(sym: str, t: int) -> float:
        if (sym, t) not in price_cache:
            price_cache[(sym, t)] = long4.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time >= ?"
                                                  " ORDER BY open_time LIMIT 1", (sym, t)).fetchone()[0]
        return price_cache[(sym, t)]

    def close_r(p: dict, t: int) -> float:
        px = price(p["sym"], t)
        fill = px * (1 - p["s"] * SLIP)
        return (p["s"] * (fill - p["fill"]) - p["fill"] * MAKER - fill * TAKER) / p["risk"]

    def run(rows: list[dict], version: str) -> tuple[float, float, int]:
        bal = peak = 150.0
        dd = 0.0
        open_: list[dict] = []  # {trade, risk_usd}
        n = 0

        def settle(pos: dict, r: float) -> None:
            nonlocal bal, peak, dd
            bal += pos["usd"] * r
            peak = max(peak, bal)
            dd = max(dd, 1 - bal / peak)

        for t in rows:
            for pos in sorted([p for p in open_ if p["tr"]["xt"] < t["et"]], key=lambda p: p["tr"]["xt"]):
                settle(pos, pos["tr"]["r"])
                open_.remove(pos)
            coin = [p for p in open_ if p["tr"]["sym"] == t["sym"]]
            opp = [p for p in coin if p["tr"]["s"] != t["s"]]
            if opp:
                w = sum(p["usd"] for p in opp)
                m = sum(p["usd"] * p["tr"]["s"] * (price(t["sym"], t["et"]) - p["tr"]["ref"]) / p["tr"]["risk"] for p in opp) / w
                switch = {"skip": False, "both": False, "reverse": True, "losing": m < 0, "loss_le_-0.5": m <= -0.5,
                          "older_b": all(p["tr"]["q"] != "A" for p in opp)}[version]
                if switch:
                    for p in opp:
                        settle(p, p["tr"]["r"] if p["tr"]["xt"] <= t["et"] else close_r(p["tr"], t["et"]))
                        open_.remove(p)
                    coin = [p for p in open_ if p["tr"]["sym"] == t["sym"]]
                elif version != "both":
                    continue
            if len(coin) >= 2 or (len(open_) >= 5 and coin):
                continue
            want = bal * (0.03 if t["q"] == "A" else 0.02)
            room = 0.12 * bal - sum(p["usd"] for p in open_)
            if room <= 0.001 * bal:
                continue
            open_.append({"tr": t, "usd": min(want, room)})
            n += 1
        for pos in sorted(open_, key=lambda p: p["tr"]["xt"]):
            settle(pos, pos["tr"]["r"])
        return bal, dd, n

    print("plain account, $150 (compare with opposite_test.txt):        4 years             | 2022-24           | 2024-26")
    for v in ("skip", "reverse", "both", "older_b", "losing", "loss_le_-0.5"):
        cells = []
        for rows in (trades, [t for t in trades if t["et"] < SPLIT], [t for t in trades if t["et"] >= SPLIT]):
            bal, dd, n = run(rows, v)
            cells.append(f"${bal:9,.0f} DD {dd:4.0%} ({n})")
        print(f"   {v:14} " + " | ".join(cells), flush=True)


if __name__ == "__main__":
    main()
