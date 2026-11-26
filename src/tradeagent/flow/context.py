"""What the market-flow database knew at a decision, as recorded on every trade (setups/engine.py `_flow`). Recorded only
(the user, 2026-11-18; research/notes/2026-11-18-new-data-plan.md): no decision uses it. Only data from before `at`.

- taker_15m / taker_1h / taker_4h: (taker buys - taker sells) / both, over the complete minutes of the window (None when
  fewer than 80% of its minutes were recorded)
- whale_1h / whale_4h: [buys, sells] in USD of single trades of $250k or more in the window
- liq_1h / liq_4h / liq_12h: [longs, shorts] liquidated in USD, from our Binance stream (at most one order a second a
  market, so a lower bound)
- cz_1h / cz_4h / cz_12h: the same from Coinalyze's 1-minute history, when it had been read up to `at` (None otherwise;
  the research can fill it later from the cz_liq table)
- book: the newest order book at most 3 minutes before `at`: ln(bids / asks) within 0.5% and 1% (1% only when the
  1000 levels reach it), USD within 0.5% each side, and the largest level within 1% on each side ([distance %, USD])
"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

from tradeagent.flow import store

MINUTE_MS = 60_000


def _ratio(a: float | None, b: float | None) -> float | None:
    return round(math.log(a / b), 4) if a and b and a > 0 and b > 0 else None


def flow_context(conn: sqlite3.Connection, coin: str, at: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    end = at // MINUTE_MS * MINUTE_MS  # the minute containing `at` is not over yet
    for name, minutes in (("15m", 15), ("1h", 60), ("4h", 240)):
        row = conn.execute(
            "SELECT count(*), sum(buy_usd), sum(sell_usd), sum(buy250), sum(sell250) FROM trade_flow"
            " WHERE symbol = ? AND minute >= ? AND minute < ?", (coin, end - minutes * MINUTE_MS, end)).fetchone()
        enough = row[0] >= 0.8 * minutes
        buy, sell = row[1] or 0.0, row[2] or 0.0
        out[f"taker_{name}"] = round((buy - sell) / (buy + sell), 4) if enough and buy + sell > 0 else None
        if name != "15m":
            out[f"whale_{name}"] = [round(row[3] or 0.0), round(row[4] or 0.0)] if enough else None
    beat = store.get_state(conn, "heartbeat") or {}
    for name, hours in (("1h", 1), ("4h", 4), ("12h", 12)):
        start = at - hours * 3_600_000
        rows = dict(conn.execute("SELECT side, sum(usd) FROM liquidations WHERE symbol = ? AND time >= ? AND time < ?"
                                 " GROUP BY side", (coin, start, at)).fetchall())
        first = conn.execute("SELECT min(minute) FROM trade_flow WHERE symbol = ?", (coin,)).fetchone()[0]
        covered = first is not None and first <= start and int(beat.get("at", 0)) >= at - 5 * MINUTE_MS
        out[f"liq_{name}"] = [round(rows.get("long", 0.0)), round(rows.get("short", 0.0))] if covered else None
        synced = store.get_state(conn, f"cz_synced_to:{coin}") or 0
        first_cz = store.get_state(conn, f"cz_first:{coin}")
        cz_ok = synced >= at and (first_cz is None or first_cz <= start)
        if cz_ok:
            long_usd, short_usd = conn.execute(
                "SELECT coalesce(sum(long_usd), 0), coalesce(sum(short_usd), 0) FROM cz_liq WHERE symbol = ?"
                " AND time >= ? AND time < ?", (coin, start, at)).fetchone()
            out[f"cz_{name}"] = [round(long_usd), round(short_usd)]
        else:
            out[f"cz_{name}"] = None
    book = conn.execute(
        "SELECT time, bid05, ask05, bid1, ask1, reach_pct, wall_bid_pct, wall_bid_usd, wall_ask_pct, wall_ask_usd"
        " FROM book WHERE symbol = ? AND time <= ? AND time > ? ORDER BY time DESC LIMIT 1",
        (coin, at, at - 3 * MINUTE_MS)).fetchone()
    if book:
        out["book"] = {
            "age_s": round((at - book[0]) / 1000),
            "imb_05": _ratio(book[1], book[2]),
            "imb_1": _ratio(book[3], book[4]) if book[5] >= 1.0 else None,
            "usd_05": [round(book[1] or 0.0), round(book[2] or 0.0)],
            "wall_bid": [round(book[6], 3), round(book[7])] if book[6] is not None else None,
            "wall_ask": [round(book[8], 3), round(book[9])] if book[8] is not None else None,
        }
    else:
        out["book"] = None
    return out
