"""Live entries decided in real time with the shadow engine's own rules.

The setup engine records a trade only after its entry candle has closed, normally one cycle after the entry, which is too
late for a real order. So the planner replays the engine's setup logic in memory on the snapshots the engine has not
handled yet: the triggers, the confirmation window and the confirmation rules (`SetupEngine._on_candle`, without
writing). It then plans every confirmed setup with the engine's own `plan`, `_dip_entry` and `dip_check`, so the live
trade is the trade the shadow book records a few minutes later. The trader compares the two (trader._shadow_check).
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from tradeagent.market.candles import SETTLE_MS, tf_ms
from tradeagent.setups.config import Variant
from tradeagent.setups.engine import DIP_NO_CANDLE, DIP_SUFFIX, Plan, SetupEngine

MINUTE_MS = 60_000
# Binance did not give the open of the entry minute that starts now: the trader asks again for a few seconds
# (2026-11-30 and 12-01: two dip entries were recorded as missed when one read came back empty).
NO_PRICE = "no price for the entry minute yet"


@dataclass
class Signal:
    """A baseline setup confirmed on a snapshot the engine has not handled yet."""

    variant: Variant
    symbol: str
    timeframe: str
    side: str
    trigger_time: int
    confirm_time: int  # the confirming candle's open time (trades.confirm_time)
    order_time: int  # its close: the decision
    row: sqlite3.Row = field(repr=False)
    values: dict[str, Any] = field(repr=False)


@dataclass
class Decision:
    signal: Signal
    status: str  # enter | wait | late | missed | invalid | filtered
    reason: str | None = None
    plan: Plan | None = None
    entry_time: int | None = None  # the minute the entry order works in
    entry_ref: float | None = None  # the limit price (the simulator's entry price)
    target: float | None = None
    dip: tuple[int, bool] | None = None


def progress_key(v: Variant, symbol: str, tf: str) -> str:
    return f"engine:{symbol}:{tf}{DIP_SUFFIX if v.params.entry.dip_5m_minutes else ''}"


def _state(conn: sqlite3.Connection, key: str) -> int:
    row = conn.execute("SELECT value FROM engine_state WHERE key = ?", (key,)).fetchone()
    return int(row[0]) if row else 0


def confirmations(conn: sqlite3.Connection, v: Variant, symbol: str, tf: str, now_ms: int | None = None) -> list[Signal]:
    """The setups of `v` on `symbol` `tf` confirmed on snapshots after the engine's progress, in time order: the engine's
    trigger, expiry and confirmation logic, replayed in memory from its pending setups."""
    p = v.params
    step = tf_ms(tf)
    done = _state(conn, progress_key(v, symbol, tf))
    if not done and p.entry.dip_5m_minutes:
        done = _state(conn, f"engine:{symbol}:{tf}")  # a new dip pass starts where the other variants are (engine)
    if not done:
        return []  # the engine has not run on this chart yet: nothing to replay
    pending = [(r[0], r[1]) for r in conn.execute(
        "SELECT side, trigger_time FROM setups WHERE variant_id = ? AND symbol = ? AND timeframe = ? AND status = 'pending'"
        " ORDER BY trigger_time", (v.id, symbol, tf))]
    rows = conn.execute(
        """
        SELECT s.id, s.bar_time, s.open, s.high, s.low, s.close, s.values_json, s.signal_version
        FROM snapshots s
        WHERE s.symbol = ? AND s.timeframe = ? AND s.bar_time > ? AND s.problems_json IS NULL
          AND s.signal_version = (SELECT max(x.signal_version) FROM snapshots x
                                  WHERE x.symbol = s.symbol AND x.timeframe = s.timeframe
                                    AND x.bar_time = s.bar_time AND x.problems_json IS NULL)
        ORDER BY s.bar_time
        """, (symbol, tf, done)).fetchall()
    newest_1m = conn.execute("SELECT max(open_time) FROM candles WHERE symbol = ? AND timeframe = '1m'",
                             (symbol,)).fetchone()[0] or 0
    out: list[Signal] = []
    for row in rows:
        order_time = row["bar_time"] + step
        # The engine skips a candle without its entry candle only once the synced minutes are SETTLE_MS past it (it
        # records "no_entry_candle"); before that it waits for the candle. At a 5m close the journal's 1m candles end
        # about 5 minutes back (the agent syncs after its read), so "not synced yet" must never count as "missing"
        # (2026-11-27: a SOL dip entry right at the first 5m candle was missed that way).
        if order_time <= newest_1m - SETTLE_MS and conn.execute(
                "SELECT 1 FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                (symbol, order_time)).fetchone() is None:
            continue
        values = json.loads(row["values_json"])
        trigger = values.get(p.trigger.indicator) or {}
        for side, flag in (("long", p.trigger.long), ("short", p.trigger.short)):
            if trigger.get(flag) == 1:
                opposite = "short" if side == "long" else "long"
                pending = [(s, t) for s, t in pending if s != opposite]  # a trigger cancels the other side's setups
                if (side, row["bar_time"]) not in pending:
                    pending.append((side, row["bar_time"]))
        still = []
        sides_confirmed: set[str] = set()
        for side, trigger_time in sorted(pending, key=lambda item: item[1]):
            if row["bar_time"] > trigger_time + p.confirmation.window * step:
                continue  # expired
            if SetupEngine._confirmed(p, side, values, row):
                # Two setups of one side confirming on one candle make one trade (the engine's INSERT OR IGNORE keeps
                # the earlier trigger); both setups are confirmed.
                if side not in sides_confirmed:
                    out.append(Signal(v, symbol, tf, side, trigger_time, row["bar_time"], order_time, row, values))
                    sides_confirmed.add(side)
            else:
                still.append((side, trigger_time))
        pending = still
    return out


def _minute_open_stored(conn: sqlite3.Connection, symbol: str, minute: int) -> float | None:
    row = conn.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                       (symbol, minute)).fetchone()
    return row[0] if row else None


def decide(engine: SetupEngine, sig: Signal, boundary_ms: int,
           minute_open: Callable[[str, int], float | None]) -> Decision:
    """What to do with `sig` at the 5m close `boundary_ms`. `minute_open(coin, t)` gives the open of the minute starting
    at t from Binance (also while it is still forming); stored candles are used where they exist.
    - enter: the entry minute starts now; entry_ref is the limit price and target the take-profit
    - wait: the dip has not come yet (or its candles are not synced); reason NO_PRICE: the entry minute starts now
      but Binance has not given its open yet (entry_time is that minute)
    - late: the entry minute was earlier (nobody placed it then)
    - missed: the engine's dip rules say no entry (stop or target reached while waiting, price outside the plan)
    - invalid / filtered: no trade, or a counterfactual (a filter failed)"""
    v = sig.variant
    p = v.params
    order_price = _minute_open_stored(engine.conn, sig.symbol, sig.order_time)
    if order_price is None and sig.order_time == boundary_ms:
        order_price = minute_open(sig.symbol, sig.order_time)
    if order_price is None:
        if sig.order_time == boundary_ms:
            return Decision(sig, "wait", NO_PRICE, entry_time=sig.order_time)
        return Decision(sig, "wait", "no price at the order time yet")
    plan = engine.plan(v, sig.side, sig.symbol, sig.timeframe, sig.row, sig.values, order_price)
    if plan.problems:
        return Decision(sig, "invalid", "; ".join(plan.problems), plan)
    if plan.failed:
        return Decision(sig, "filtered", ", ".join(plan.failed), plan)
    assert plan.stop is not None and plan.reference is not None
    if plan.planned is not None:  # dip entry
        dip = engine._dip_entry(sig.symbol, sig.side, plan.order_time, p.entry.dip_5m_minutes)
        if dip is None or dip[0] > boundary_ms:
            return Decision(sig, "wait", "waiting for the dip", plan)
        if dip[0] < boundary_ms:
            return Decision(sig, "late", f"the entry minute {_hhmm(dip[0])} UTC has passed", plan, dip[0], dip=dip)
        entry_open = minute_open(sig.symbol, dip[0])
        missed = engine.dip_check(v, sig.symbol, plan, dip[0], entry_open)
        if missed == DIP_NO_CANDLE:  # the minute started seconds ago: its price comes, it is not missing
            return Decision(sig, "wait", NO_PRICE, plan, dip[0], dip=dip)
        if missed:
            return Decision(sig, "missed", missed, plan, dip[0], dip=dip)
        return Decision(sig, "enter", None, plan, dip[0], entry_open, plan.planned[0], dip)
    if plan.order_time > boundary_ms:
        return Decision(sig, "wait", "the entry minute has not started", plan)
    if plan.order_time < boundary_ms:
        return Decision(sig, "late", f"the entry minute {_hhmm(plan.order_time)} UTC has passed", plan, plan.order_time)
    entry_ref = order_price
    if p.entry.mode == "limit" and p.entry.offset_r:
        entry_ref = order_price - plan.sign * p.entry.offset_r * plan.reference
    target = entry_ref + plan.sign * (p.exit.take_profit_r + p.entry.offset_r) * plan.reference
    return Decision(sig, "enter", None, plan, plan.order_time, entry_ref, target)


def unsupported(v: Variant) -> str | None:
    """Why the live trader cannot trade this strategy yet (None = it can): live has the fixed stop and target, a limit
    or market entry (with an optional dip), and the 72-hour time limit."""
    p = v.params
    if p.exit.mode != "fixed":
        return f"its exit mode is {p.exit.mode} (live has the fixed stop and target only)"
    if p.exit.breakeven_r is not None:
        return "it moves the stop to break-even (not built for live)"
    if p.exit.opposite_signal:
        return "it closes on the opposite signal (not built for live)"
    if p.exit.max_candles:
        return "it has a time stop in candles (not built for live)"
    if p.entry.mode not in ("limit", "market"):
        return f"its entry mode is {p.entry.mode}"
    return None


def _hhmm(ms: int) -> str:
    return time.strftime("%H:%M", time.gmtime(ms / 1000))
