r"""The forward check of the market-flow records (research/notes/2026-11-18-new-data-plan.md, part C4): the baseline's
shadow trades since the recorder started (taken and skipped, closed), split by what each trade's `context_json.flow`
recorded at the decision, the way the B tests split the history; plus the two history passes as forward flags:
B4b (against the S&P 500's previous-day move) and B3a2 (the 24 h liquidations in the top third of 90 days), as the
trade's signal card recorded them (context_json.card, from 11-18) or else from the research database.

Judge only with enough trades: a difference of about 0.1R needs several hundred. Run newdata_download.py macro and
coinalyze first to refresh the S&P 500 and the 12h liquidations. Read-only.

    .venv\Scripts\python research\tools\flow_forward.py      (data/research/flow_forward.txt)
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import newdata_common as nc  # noqa: E402

BASELINE = "v0-d1d9b2"


def main() -> None:
    live = sqlite3.connect(f"file:{(nc.ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    rows = live.execute("SELECT symbol, side, taken, confirm_time, r_net, context_json FROM trades WHERE book ="
                        " 'exploration' AND variant_id = ? AND status = 'closed' ORDER BY confirm_time", (BASELINE,)).fetchall()
    trades = []
    for sym, side, taken, conf, r, ctx in rows:
        c = json.loads(ctx)
        if c.get("flow") is None:
            continue
        trades.append({"coin": sym, "sign": 1 if side == "long" else -1, "taken": taken, "order": conf + 15 * nc.MIN,
                       "r": r, "flow": c["flow"], "card": c.get("card") or {}})
    spx = nc.ro().execute("SELECT day, value FROM macro WHERE series = 'SP500' ORDER BY day").fetchall()
    days, vals = [d for d, _ in spx], [v for _, v in spx]
    cz = {}
    for coin in nc.COINS:
        rr = nc.ro().execute("SELECT t, long_usd + short_usd FROM cz_liq WHERE symbol = ? AND interval = '12hour'"
                             " ORDER BY t", (coin,)).fetchall()
        cz[coin] = (np.array([x[0] * 1000 for x in rr], dtype=np.int64), np.array([x[1] for x in rr], dtype=float))

    def spx_against(t: dict) -> bool | None:
        if t["card"].get("spx"):
            return t["card"]["spx"]["against"]
        day = dt.datetime.fromtimestamp(t["order"] / 1000, dt.UTC).date().isoformat()
        i = bisect.bisect_left(days, day) - 1
        return None if i < 1 or vals[i] == vals[i - 1] else (vals[i] > vals[i - 1]) != (t["sign"] > 0)

    def liq_busy(t: dict) -> bool | None:
        if t["card"].get("liq"):
            return t["card"]["liq"]["busy"]
        tt, v = cz[t["coin"]]
        k = int(np.searchsorted(tt, t["order"] - 12 * nc.H, side="right"))
        if k < 182:
            return None
        sums = v[k - 180:k][1:] + v[k - 180:k][:-1]
        return bool(v[k - 2] + v[k - 1] >= np.quantile(sums, 2 / 3))

    def with_trade(key: str, sub: str | None = None):
        def f(t: dict) -> bool | None:
            x = t["flow"].get(key)
            if sub is not None:
                x = (x or {}).get(sub) if isinstance(x, dict) else None
            if x is None:
                return None
            if isinstance(x, list):  # [buys or longs, sells or shorts]
                if key.startswith(("liq_", "cz_")):  # the trade's own side flushed (capitulation)
                    own = x[0] if t["sign"] > 0 else x[1]
                    other = x[1] if t["sign"] > 0 else x[0]
                    return None if own + other <= 0 else own > other
                net = x[0] - x[1]
                return None if net == 0 else (net > 0) == (t["sign"] > 0)
            return None if x == 0 else (x > 0) == (t["sign"] > 0)
        return f

    checks = {
        "B4b against the S&P 500's previous-day move (history PASS as a tier)": spx_against,
        "B3a2 24h liquidations in the top third of 90 days (history PASS as a tier)": liq_busy,
        "taker flow 15m with the trade": with_trade("taker_15m"),
        "taker flow 1h with the trade": with_trade("taker_1h"),
        "taker flow 4h with the trade": with_trade("taker_4h"),
        "$250k+ trades 1h, net with the trade": with_trade("whale_1h"),
        "$250k+ trades 4h, net with the trade": with_trade("whale_4h"),
        "liquidations 4h, the trade's own side flushed (stream)": with_trade("liq_4h"),
        "liquidations 12h, the trade's own side flushed (Coinalyze)": with_trade("cz_12h"),
        "order book within 0.5%, more on the trade's side": with_trade("book", "imb_05"),
        "order book within 1%, more on the trade's side": with_trade("book", "imb_1"),
    }
    lines = [f"Forward check of the flow records: {len(trades)} closed baseline signals with a flow record"
             f" ({sum(t['taken'] for t in trades)} taken)", ""]
    for name, f in checks.items():
        for label, sel in (("taken", [t for t in trades if t["taken"]]), ("all", trades)):
            flags = [(f(t), t["r"]) for t in sel]
            yes = [r for x, r in flags if x is True]
            no = [r for x, r in flags if x is False]
            if not yes or not no:
                lines.append(f"  {name} [{label}]: with {len(yes)}, against {len(no)}: not enough")
                continue
            lines.append(f"  {name} [{label}]: with {np.mean(yes):+.3f}R ({len(yes)}) | against {np.mean(no):+.3f}R"
                         f" ({len(no)})  diff {np.mean(yes) - np.mean(no):+.3f}")
    text = "\n".join(lines)
    print(text)
    (nc.ROOT / "data" / "research" / "flow_forward.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
