r"""The signal card's 4-year part (research/notes/2026-11-18-new-data-plan.md, part A; the agent's src/tradeagent/setups/
card.py reads it): v4's trades over 4 years grouped one property at a time, with the same groups and flags the agent uses.

- Trades: the design's trades in the 4-year replay (journal-news.db v0-e78944, XRP/SOL/ETH 15m, 2022-10..2026-10-20;
  the same sample as opposite_test.sample_4y and newdata_account.py). v4 = the design without the trades against a 2%+
  BTC 12 h move; tier A = OI/Trendline or a 4h chart breakout or BTC 2%+ the trade's way (factor_compare.py).
  Filtered: the design's minimum-stop counterfactuals and the trades against BTC.
- Flags: the S&P 500's daily closes and Coinalyze's 12 h liquidations from data/research/orderflow/orderflow.db
  (newdata_download.py macro / coinalyze), through the agent's own card.Flags.
- Halves split 2024-10-01; the liquidation groups (data from 2024-10-26, so from 2025-01-25 with 90 days) split
  2025-11-01.
- The funnel's first line: every Q-Trend arrow traded at once, 4 years with costs (data/research/signal_odds.txt) and
  since 1 Aug before costs (signal_report.at_once on the agent's TradingView snapshots).

Read-only on the journals; writes research/signal_card_history.json. Idle priority.

    .venv\Scripts\python -u research\tools\signal_card_history.py
"""
from __future__ import annotations

import ctypes
import datetime as dt
import importlib.util
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

from tradeagent.setups import card  # noqa: E402

NEWS = ROOT / "data" / "replay" / "journal-news.db"
LIVE = ROOT / "data" / "journal.db"
ORDERFLOW = ROOT / "data" / "research" / "orderflow" / "orderflow.db"
ODDS = ROOT / "data" / "research" / "signal_odds.txt"
OUT = ROOT / "research" / "signal_card_history.json"
VID = "v0-e78944"
SPLIT = 1727740800000  # 2024-10-01
LIQ_SPLIT = 1761955200000  # 2025-11-01
M15 = 900_000


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def flags() -> card.Flags:
    c = ro(ORDERFLOW)
    spx = c.execute("SELECT day, value FROM macro WHERE series = 'SP500'").fetchall()
    liq: dict[str, list[tuple[int, float]]] = {}
    for coin, t, usd in c.execute("SELECT symbol, t, long_usd + short_usd FROM cz_liq WHERE interval = '12hour'"
                                  " ORDER BY symbol, t"):
        liq.setdefault(coin, []).append((int(t) * 1000, usd))
    return card.Flags(spx, liq)


def add(groups: dict, key: str, r: float, half: str) -> None:
    g = groups.setdefault(key, {"all": [0, 0, 0.0], "h1": [0, 0, 0.0], "h2": [0, 0, 0.0]})
    for part in ("all", half):
        x = g[part]
        x[0] += 1
        x[1] += int(r > 0)
        x[2] += r


def arrows_4y() -> list | None:
    """Every arrow at once, 4 years, from signal_odds.py's report: [n, won, sum R]."""
    if not ODDS.exists():
        return None
    m = re.search(r"1 every arrow, at once\s+n\s+(\d+)\s+won \(R > 0\)\s+([\d.]+)%.*?avg ([+-][\d.]+)R",
                  ODDS.read_text(encoding="utf-8"))
    if not m:
        return None
    n, won, avg = int(m.group(1)), float(m.group(2)) / 100, float(m.group(3))
    return [n, round(n * won), round(n * avg, 2)]


def arrows_aug() -> list:
    """Every Q-Trend arrow on the agent's TradingView 15m snapshots since 1 Aug traded at once (signal_report.at_once:
    next 1m open, 10-candle swing stop, 1.5R, 72 h, before costs): [n, won, sum R] of the finished ones."""
    sr = _load("signal_report")
    c = ro(LIVE)
    n = won = 0
    total = 0.0
    for sym in ("XRP", "SOL", "ETH"):
        snaps = {}
        for bt_, vals in c.execute("SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m'"
                                   " AND bar_time >= ? AND problems_json IS NULL ORDER BY bar_time, signal_version",
                                   (sym, card.AUG)):
            snaps[bt_] = json.loads(vals)
        for t in sorted(snaps):
            q = snaps[t].get("qtrend") or {}
            for side, flag in (("long", "buy"), ("short", "sell")):
                if q.get(flag) == 1:
                    _, r, _ = sr.at_once(c, sym, side, t)
                    if r is not None:
                        n += 1
                        won += int(r > 0)
                        total += r
    return [n, won, round(total, 2)]


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    fc = _load("factor_compare")
    tr = fc.trades(NEWS, VID)  # the design's taken, closed trades with the tier-A reasons and BTC's 12 h move
    news = ro(NEWS)
    prices = {i: (e, s) for i, e, s in news.execute("SELECT id, entry_ref, stop_initial FROM trades WHERE variant_id = ?",
                                                    (VID,))}
    fl = flags()
    print(f"taken by the design: {len(tr)} ({time.monotonic() - t0:.0f} s)", flush=True)
    groups: dict[str, dict] = {}
    move = fc.bt.btc_move_12h(tr["decision"].to_numpy())
    tier_a = (tr["a"] | tr["c"] | tr["d_btc"]).to_numpy()
    counts = {"v4": 0, "liq": 0, "spx": 0}
    for j, row in enumerate(tr.itertuples(index=False)):
        sign = 1 if row.side == "long" else -1
        at, r = int(row.decision), float(row.r)
        half = "h1" if at < SPLIT else "h2"
        add(groups, "confirmed", r, half)
        if row.against:  # v4 skips trades against a 2%+ BTC 12 h move
            add(groups, "filtered", r, half)
            add(groups, card.filtered_key("btc_against"), r, half)
            continue
        counts["v4"] += 1
        entry, stop = prices[int(row.id)]
        spx, liq = fl.spx(at, sign), fl.liq_busy(row.symbol, at)
        counts["spx"] += spx is not None and spx["against"] is not None
        counts["liq"] += liq is not None
        keys = card.keys_of(row.symbol, row.side, "A" if tier_a[j] else "B", abs(entry - stop) / entry * 100,
                            sign * float(move[j]), None if spx is None else spx["against"],
                            None if liq is None else liq["busy"])
        for key in keys:
            add(groups, key, r, ("h1" if at < LIQ_SPLIT else "h2") if key.startswith("liq:") else half)
    # the design's minimum-stop counterfactuals (and those also against BTC)
    rows = news.execute("SELECT confirm_time, side, r_net, reason FROM trades WHERE variant_id = ? AND taken = 0"
                        " AND status = 'closed' AND r_net IS NOT NULL", (VID,)).fetchall()
    at = np.array([c + M15 for c, *_ in rows], dtype=np.int64)  # all 15m
    m = fc.bt.btc_move_12h(at)
    for k, (_, side, r, reason) in enumerate(rows):
        sign = 1 if side == "long" else -1
        against = abs(m[k]) >= 0.02 and np.sign(m[k]) == -sign
        half = "h1" if at[k] < SPLIT else "h2"
        add(groups, "confirmed", r, half)
        add(groups, "filtered", r, half)
        add(groups, card.filtered_key(reason + (", btc_against" if against else "")), r, half)
    print(f"v4 taken {counts['v4']}, with the S&P flag {counts['spx']}, with the liquidation flag {counts['liq']};"
          f" filtered {groups['filtered']['all'][0]} ({time.monotonic() - t0:.0f} s)", flush=True)
    live = ro(LIVE)
    params_hash = live.execute("SELECT params_hash FROM variants WHERE id = 'v0-d1d9b2'").fetchone()[0]
    funnel = {"arrows": {"all": arrows_4y(), "note": "with costs, signal_odds.py"},
              "arrows_aug": {"all": arrows_aug(), "note": "before costs, signal_report.at_once"}}
    out = {"built": dt.datetime.now(dt.UTC).date().isoformat(), "rules": "v4", "params_hash": params_hash,
           "sample": f"journal-news.db {VID} (the design) without the trades against a 2%+ BTC 12 h move",
           "period": "2022-10..2026-10-20", "split": "2024-10-01",
           "liq_period": "2025-01-25..2026-10-20", "liq_split": "2025-11-01",
           "groups": {k: {p: [v[0], v[1], round(v[2], 4)] for p, v in g.items()} for k, g in sorted(groups.items())},
           "funnel": funnel}
    text = json.dumps(out, indent=1)
    text = re.sub(r"\[\s+([^\[\]{}]*?)\s+\]", lambda x: "[" + re.sub(r"\s+", " ", x.group(1)) + "]", text)  # [n, won, R]
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"\n{'group':52} {'4 years':>24} {'half 1':>18} {'half 2':>18}")
    for key in sorted(groups, key=lambda k: (k.partition(':')[0], k)):
        g = groups[key]
        print(f"{card.label(key):52} {card.fmt(g['all']):>24} {card.fmt(g['h1']):>18} {card.fmt(g['h2']):>18}")
    print(f"\nfunnel: arrows 4 years {card.fmt(funnel['arrows']['all'])}, since 1 Aug {card.fmt(funnel['arrows_aug']['all'])}"
          f" (before costs)\nwritten {OUT} ({time.monotonic() - t0:.0f} s)")


if __name__ == "__main__":
    main()
