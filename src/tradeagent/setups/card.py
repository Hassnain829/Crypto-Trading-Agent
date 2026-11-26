"""The signal card (the user, 2026-11-18: "the agent follows one indicator with its eyes closed; how often were such
signals right?"; research/notes/2026-11-18-new-data-plan.md, part A). Display and record only: no decision uses it.

For a baseline signal the card lists how often the baseline's trades like it won (net R > 0), their average net R and how
many there were:
- over 4 years: the Python replay of v4 on XRP/SOL/ETH (research/signal_card_history.json, built once by
  research/tools/signal_card_history.py)
- since 1 Aug 2026: the agent's own trades on its TradingView data (the replay imported for the gate, then the live
  shadow; the variants with the baseline's rules), rebuilt from the journal once a UTC day
one property at a time: coin and side, the quality tier, the stop's distance, BTC's 12 h move, and the two flags that
passed the new-data tests and are on forward trial:
- B4b: the trade goes against the S&P 500's last daily move before the trade's UTC day
- B3a2: the liquidations of the last two complete 12 h bars (Coinalyze, the Binance perp) are in the top third of the
  last 90 days
The flags come from the market-flow recorder's database (flow/store.py: macro, cz_liq12).

The tests found no mix of these that predicts a single trade better than the overall rate (research/tools/signal_odds.py:
AUC 0.50/0.51 out of sample), so the card shows each group with its trade count and does not add them into one number.
"""

from __future__ import annotations

import bisect
import datetime as dt
import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

import numpy as np

from tradeagent.market.candles import tf_ms

log = logging.getLogger("tradeagent.card")

HISTORY_FILE = "research/signal_card_history.json"  # the 4-year part (research/tools/signal_card_history.py)
AUG = 1785542400000  # 2026-08-01 00:00 UTC: the agent's own TradingView history starts here
H12 = 12 * 3_600_000
DAY_MS = 86_400_000
RECENT_MS = DAY_MS  # cards are made for signals decided in the last day, not for replays of old candles
SPX_STALE_DAYS = 5  # the S&P 500's last close must be at most this many days before the trade's day (weekends, holidays)
LIQ_BARS = 180  # 90 days of 12 h bars
FLAGS_REFRESH_S = 3600

STOP_BANDS = ((0.0, 1.5, "lt1.5"), (1.5, 2.0, "1.5-2"), (2.0, 3.0, "2-3"), (3.0, 5.0, "3-5"), (5.0, float("inf"), "5+"))
LABELS = {
    "all": "All v4 trades",
    "confirmed": "All confirmed signals (taken or filtered)",
    "filtered": "All filtered signals",
    "stop:lt1.5": "Stop under 1.5% from the entry", "stop:1.5-2": "Stop 1.5-2% from the entry",
    "stop:2-3": "Stop 2-3% from the entry", "stop:3-5": "Stop 3-5% from the entry", "stop:5+": "Stop 5% or more",
    "btc:with2": "BTC 12 h: 2%+ the trade's way", "btc:with0": "BTC 12 h: 0-2% the trade's way",
    "btc:against0": "BTC 12 h: 0-2% against the trade", "btc:against2": "BTC 12 h: 2%+ against the trade",
    "spx:against": "S&P 500's last day against the trade (B4b)", "spx:with": "S&P 500's last day with the trade",
    "liq:busy": "Liquidations 24 h busy, top third of 90 days (B3a2)", "liq:normal": "Liquidations 24 h normal",
}
FILTER_NAMES = {"min_stop_pct": "the 1.5% minimum stop", "btc_against": "BTC 2%+ against"}
NOTE = ("Break-even is about 42% won (1.5R target, after costs). In the tests no mix of these predicted a single trade "
        "better than the overall rate; the S&P and liquidation lines are on forward trial.")


# ---- groups -------------------------------------------------------------------------------------------------------

def stop_band(pct: float) -> str:
    return next(name for low, high, name in STOP_BANDS if low <= pct < high)


def btc_band(way: float) -> str:
    """BTC's 12 h change signed the trade's way."""
    return "with2" if way >= 0.02 else "with0" if way >= 0 else "against0" if way > -0.02 else "against2"


def filtered_key(reason: str | None) -> str:
    parts = sorted(p.strip() for p in (reason or "").split(",") if p.strip())
    return "filtered:" + ("+".join(parts) or "other")


def keys_of(coin: str, side: str, quality: str | None, stop_pct: float | None, btc_way: float | None,
            spx_against: bool | None, liq_busy: bool | None) -> list[str]:
    """The groups a taken trade belongs to, "all" first."""
    keys = ["all", f"coin_side:{coin} {side}"]
    if quality in ("A", "B"):
        keys.append(f"tier:{quality}")
    if stop_pct is not None:
        keys.append(f"stop:{stop_band(stop_pct)}")
    if btc_way is not None:
        keys.append(f"btc:{btc_band(btc_way)}")
    if spx_against is not None:
        keys.append("spx:against" if spx_against else "spx:with")
    if liq_busy is not None:
        keys.append("liq:busy" if liq_busy else "liq:normal")
    return keys


def label(key: str) -> str:
    if key in LABELS:
        return LABELS[key]
    dim, _, value = key.partition(":")
    if dim == "coin_side":
        return value
    if dim == "tier":
        return f"Tier {value}"
    if dim == "filtered":
        return "Filtered by " + " and ".join(FILTER_NAMES.get(p, p) for p in value.split("+"))
    return key


def add(groups: dict[str, list], key: str, r: float) -> None:
    """[trades, won (R > 0), sum of R]"""
    g = groups.setdefault(key, [0, 0, 0.0])
    g[0] += 1
    g[1] += int(r > 0)
    g[2] += r


def fmt(g: list | None) -> str:
    if not g or not g[0]:
        return "-"
    return f"{g[1] / g[0]:.0%} {g[2] / g[0]:+.2f}R ({g[0]:,})"


# ---- the two flags on forward trial ---------------------------------------------------------------------------------

class Flags:
    """B4b and B3a2 from daily S&P 500 closes [(day, close)] and 12 h liquidation bars {coin: [(start ms, USD)]}."""

    def __init__(self, spx: list[tuple[str, float]] | None = None,
                 liq: dict[str, list[tuple[int, float]]] | None = None,
                 liq_final_to: dict[str, int] | None = None) -> None:
        rows = sorted(spx or [])
        self.days = [d for d, _ in rows]
        self.closes = [float(v) for _, v in rows]
        self.liq = {coin: (np.array([t for t, _ in bars], dtype=np.int64), np.array([v for _, v in bars], dtype=float))
                    for coin, bars in (liq or {}).items() if bars}
        self.liq_final_to = liq_final_to or {}  # bars that ended after this were read before they were over

    @classmethod
    def from_streams(cls, path: Path) -> Flags:
        from tradeagent.flow import store

        conn = store.read_only(path)
        if conn is None:
            return cls()
        try:
            spx = conn.execute("SELECT day, value FROM macro WHERE series = 'SP500'").fetchall()
            liq: dict[str, list[tuple[int, float]]] = {}
            for coin, t, usd in conn.execute(
                    "SELECT symbol, time, long_usd + short_usd FROM cz_liq12 ORDER BY symbol, time"):
                liq.setdefault(coin, []).append((t, usd))
            final = {coin: store.get_state(conn, f"cz12_read_at:{coin}") for coin in liq}
            return cls(spx, liq, {c: t for c, t in final.items() if t})
        except sqlite3.Error as exc:  # a database from before these tables
            log.debug("signal card flags not read: %s", exc)
            return cls()
        finally:
            conn.close()

    def spx(self, at: int, sign: int) -> dict[str, Any] | None:
        """The S&P 500's last daily move before the trade's UTC day (its close was final by then) and whether the trade
        goes against it. None without a close in the SPX_STALE_DAYS before."""
        day = dt.datetime.fromtimestamp(at / 1000, dt.UTC).date()
        i = bisect.bisect_left(self.days, day.isoformat()) - 1
        if i < 1 or (day - dt.date.fromisoformat(self.days[i])).days > SPX_STALE_DAYS:
            return None
        move = self.closes[i] / self.closes[i - 1] - 1
        return {"day": self.days[i], "move": round(move, 5), "against": None if move == 0 else (move > 0) != (sign > 0)}

    def liq_busy(self, coin: str, at: int) -> dict[str, Any] | None:
        """The liquidations of the last two complete 12 h bars before `at` against the 2/3 quantile of the 179 two-bar sums
        of the last 90 days (as research/tools/newdata_b3.py). None without 90 days of bars or when the newest complete
        bar is missing (the recorder fell behind)."""
        if coin not in self.liq:
            return None
        t, v = self.liq[coin]
        cutoff = min(at, self.liq_final_to.get(coin, at))
        k = int(np.searchsorted(t, cutoff - H12, side="right"))  # the bars that were over (and read after) by then
        if k < LIQ_BARS + 2 or t[k - 1] < at - 2 * H12:
            return None
        window = v[k - LIQ_BARS:k]
        line = float(np.quantile(window[1:] + window[:-1], 2 / 3))
        last = float(v[k - 2] + v[k - 1])
        return {"usd_24h": round(last), "top_third_from": round(line), "busy": last >= line}


# ---- the statistics -----------------------------------------------------------------------------------------------

def since_aug(conn: sqlite3.Connection, baseline_id: str, flags: Flags, since: int = AUG) -> dict[str, Any]:
    """The groups of the baseline rules' closed trades since `since` on the agent's own data: every variant with the
    baseline's params_hash (the replay imported for the gate and the live shadow), one trade per signal, the live one
    first. Taken trades fill the groups; filtered ones (the counterfactual) fill "filtered" and "filtered:<reason>"."""
    row = conn.execute("SELECT params_hash FROM variants WHERE id = ?", (baseline_id,)).fetchone()
    groups: dict[str, list] = {}
    if row is None:
        return {"groups": groups, "since": since, "signals": 0}
    ids = [r[0] for r in conn.execute("SELECT id FROM variants WHERE params_hash = ?", (row[0],))]
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        "SELECT id, variant_id, symbol, timeframe, side, confirm_time, entry_ref, stop_initial, taken, reason, r_net,"
        " json_extract(context_json, '$.quality'), json_extract(context_json, '$.btc_change') FROM trades"
        f" WHERE book = 'exploration' AND status = 'closed' AND r_net IS NOT NULL AND entry_time >= ?"
        f" AND variant_id IN ({marks})", (since, *ids)).fetchall()
    best: dict[tuple, tuple] = {}
    for r in sorted(rows, key=lambda r: (r[1] != baseline_id, r[0])):
        best.setdefault((r[2], r[3], r[4], r[5]), r)
    for _, _, coin, tf, side, confirm, entry, stop, taken, reason, r, quality, btc in best.values():
        add(groups, "confirmed", r)
        if not taken:
            add(groups, "filtered", r)
            add(groups, filtered_key(reason), r)
            continue
        sign = 1 if side == "long" else -1
        order = confirm + tf_ms(tf)
        spx, liq = flags.spx(order, sign), flags.liq_busy(coin, order)
        stop_pct = abs(entry - stop) / entry * 100 if entry and stop else None
        for key in keys_of(coin, side, quality, stop_pct, None if btc is None else sign * btc,
                           None if spx is None else spx["against"], None if liq is None else liq["busy"]):
            add(groups, key, r)
    return {"groups": groups, "since": since, "signals": len(best)}


def make_card(history: dict[str, Any] | None, aug: dict[str, Any], flags: Flags, coin: str, side: str,
              quality: str | None, stop_pct: float | None, btc_change: float | None, taken: bool, reason: str | None,
              at: int, rules_match: bool | None = None) -> dict[str, Any]:
    sign = 1 if side == "long" else -1
    spx, liq = flags.spx(at, sign), flags.liq_busy(coin, at)
    keys = keys_of(coin, side, quality, stop_pct, None if btc_change is None else sign * btc_change,
                   None if spx is None else spx["against"], None if liq is None else liq["busy"])
    if not taken:
        keys.insert(1, filtered_key(reason))
    y4 = (history or {}).get("groups") or {}
    rows = [{"key": k, "y4": (y4.get(k) or {}).get("all"), "aug": aug["groups"].get(k)} for k in keys]
    return {"v": 1, "taken": bool(taken), "rows": rows, "spx": spx, "liq": liq,
            "history": None if history is None else {"built": history.get("built"), "rules_match": rules_match},
            "aug_signals": aug.get("signals")}


def card_text(card: dict[str, Any]) -> str:
    """The card as phone text."""
    lines = ["Signal card: v4's trades like this one, won (R > 0), avg R (trades). 4 years | since 1 Aug"]
    for row in card.get("rows") or []:
        lines.append(f"{label(row['key'])}: {fmt(row.get('y4'))} | {fmt(row.get('aug'))}")
    spx, liq = card.get("spx"), card.get("liq")
    if spx:
        lines.append(f"S&P 500 on {spx['day']}: {spx['move']:+.2%}")
    if liq:
        lines.append(f"Liquidations last 24 h: ${liq['usd_24h']:,.0f} (top third from ${liq['top_third_from']:,.0f})")
    if (card.get("history") or {}).get("rules_match") is False:
        lines.append("The 4-year numbers are for v4; the baseline's rules have changed since.")
    lines.append(NOTE)
    return "\n".join(lines)


class Cards:
    """Signal cards with cached statistics: the 4-year file (read again when it changes), the flags' data (read again
    every hour) and the since-Aug groups (rebuilt with the flags' data, at the latest once a UTC day, and when the
    baseline changes)."""

    def __init__(self, settings: Any, history_path: Path | None = None) -> None:
        self.settings = settings
        self.history_path = history_path or settings.root / HISTORY_FILE
        self._history: tuple[float, dict[str, Any]] | None = None
        self._aug: tuple[tuple[str, str, float], dict[str, Any]] | None = None
        self._flags: tuple[float, Flags] | None = None

    def history(self) -> dict[str, Any] | None:
        try:
            mtime = self.history_path.stat().st_mtime
        except OSError:
            return None
        if self._history is None or self._history[0] != mtime:
            self._history = (mtime, json.loads(self.history_path.read_text(encoding="utf-8")))
        return self._history[1]

    def flags(self) -> Flags:
        if self._flags is None or time.monotonic() - self._flags[0] > FLAGS_REFRESH_S:
            self._flags = (time.monotonic(), Flags.from_streams(self.settings.resolve(self.settings.flow.db)))
        return self._flags[1]

    def since_aug(self, conn: sqlite3.Connection, baseline_id: str) -> dict[str, Any]:
        flags = self.flags()
        assert self._flags is not None
        # once a UTC day, and again when the flags' data was read again (the recorder may have filled it meanwhile)
        key = (time.strftime("%Y-%m-%d", time.gmtime()), baseline_id, self._flags[0])
        if self._aug is None or self._aug[0] != key:
            self._aug = (key, since_aug(conn, baseline_id, flags))
        return self._aug[1]

    def card(self, conn: sqlite3.Connection, baseline_id: str, coin: str, side: str, quality: str | None,
             stop_pct: float | None, btc_change: float | None, taken: bool, reason: str | None, at: int) -> dict[str, Any]:
        history = self.history()
        row = conn.execute("SELECT params_hash FROM variants WHERE id = ?", (baseline_id,)).fetchone()
        match = None if history is None or row is None else history.get("params_hash") == row[0]
        return make_card(history, self.since_aug(conn, baseline_id), self.flags(), coin, side, quality, stop_pct,
                         btc_change, taken, reason, at, match)

    def record(self, conn: sqlite3.Connection, baseline_id: str | None) -> dict[str, Any]:
        """Every group with its 4-year and since-Aug numbers, for the dashboard's signal record."""
        history = self.history()
        aug = since_aug(conn, baseline_id, self.flags()) if baseline_id else {"groups": {}, "signals": 0}
        return {"history": history, "aug": aug}
