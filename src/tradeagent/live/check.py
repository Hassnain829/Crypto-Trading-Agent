"""The scripted Binance Demo check (`tradeagent live check`): every kind of order the live trader sends, placed, seen,
cancelled and closed on Binance Demo Trading (fake money) in about a minute, so the switch to live is not the first time
an order meets Binance. Each step is stored in live_checks; the dashboard shows the last run.

It trades a few dollars of one coin (XRP by default) and leaves nothing behind: its own orders are cancelled and its
position closed even when a step fails. Its client ids start with CAI-CHK-, which the trader's clean-up leaves alone.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import Callable
from typing import Any

from tradeagent.journal.db import now_ms
from tradeagent.live.exchange import IMMEDIATE_TRIGGER, ExchangeError, Rejected, describe, from_settings, round_step
from tradeagent.live.store import LiveStore

CHECK_PREFIX = "CAI-CHK-"


class _Failed(Exception):
    pass


def run_check(settings: Any, conn: sqlite3.Connection, coin: str = "XRP", env: str = "demo",
              say: Callable[[str], None] = print, exchange: Any = None, pause_s: float = 1.0) -> bool:
    """Run every step; True when all passed. Never on Binance Live (it places real orders)."""
    if env != "demo":
        raise ValueError("the check runs on Binance Demo only")
    ex = exchange or from_settings(settings, env)
    started = now_ms()
    with conn:
        cur = conn.execute("INSERT INTO live_checks (env, started_at, steps_json) VALUES (?, ?, '[]')", (env, started))
    check_id = int(cur.lastrowid)
    store = LiveStore(conn)
    steps: list[dict[str, Any]] = []
    n = [0]

    def cid() -> str:
        n[0] += 1
        return f"{CHECK_PREFIX}{check_id}-{n[0]}"

    def step(name: str, fn: Callable[[], str]) -> None:
        t0 = time.monotonic()
        try:
            detail = fn()
        except Exception as exc:
            steps.append({"name": name, "ok": False, "detail": describe(exc), "ms": int((time.monotonic() - t0) * 1000)})
            say(f"  FAIL  {name}: {describe(exc)}")
            raise _Failed(name) from exc
        steps.append({"name": name, "ok": True, "detail": detail, "ms": int((time.monotonic() - t0) * 1000)})
        say(f"  ok    {name}: {detail}")

    ok = False
    symbol = qty = None
    st: dict[str, Any] = {}
    store.save_state(env, status={"check_running": {"at": started, "coin": coin}})
    try:
        if ex is None:
            steps.append({"name": "keys", "ok": False, "detail": "no Binance Demo Trading key in .env (Settings > Exchanges)"})
            say("  FAIL  keys: no Binance Demo Trading key in .env (dashboard: Settings > Exchanges > Binance Demo Trading)")
            raise _Failed("keys")

        def connect() -> str:
            ex.load()
            offset = ex.time_ms() - int(time.time() * 1000)
            account = ex.account()
            if account.wallet < 10:
                raise ExchangeError(f"the demo wallet has {account.wallet:.2f} USDT; at least 10 are needed")
            return f"connected, clock {offset:+d} ms, demo wallet {account.wallet:.2f} USDT"
        step("connect", connect)
        symbol = ex.symbol_id(settings.market(coin))
        rules = ex.rules(symbol)
        price = ex.price(symbol)
        if not price:
            raise _Failed("price")
        # the smallest order Binance takes, with room: 1.3 x the minimum notional
        qty = max(rules.min_qty, math.ceil(max(rules.min_notional, 5.0) * 1.3 / price / rules.step) * rules.step)
        qty = round_step(qty, rules.step)

        def account_settings() -> str:
            positions = {p.symbol: p.amount for p in ex.positions()}
            if ex.hedge_mode():
                if positions:
                    raise ExchangeError("Binance Demo is in hedge mode with open positions; switch it to one-way")
                ex.set_one_way()
            if positions.get(symbol):
                return f"{symbol} already has a position: margin type left as it is"
            ex.set_isolated(symbol)
            ex.set_leverage(symbol, int(settings.live_account.leverage_cap))
            return f"one-way mode, isolated margin, {int(settings.live_account.leverage_cap)}x on {symbol}"
        step("account settings", account_settings)

        def limit_far() -> str:
            c = cid()
            px = round_step(price * 0.8, rules.tick)
            o = ex.place_order(symbol, "buy", "LIMIT", qty, c, price=px)
            seen = any(x.client_id == c for x in ex.open_orders(symbol))
            ex.cancel_order(symbol, c)
            after = ex.get_order(symbol, c)
            if not seen or after is None or after.status != "canceled":
                raise ExchangeError(f"the limit order was {'not seen' if not seen else after.status if after else 'lost'}")
            return f"limit buy {qty:g} at {px:g} placed (id {o.exchange_id}), seen open, cancelled"
        step("limit order placed and cancelled", limit_far)

        def market_entry() -> str:
            c = cid()
            o = ex.place_order(symbol, "buy", "MARKET", qty, c)
            st["entry"] = o
            time.sleep(pause_s)
            have = {p.symbol: p.amount for p in ex.positions()}.get(symbol, 0.0)
            if have < qty - rules.step / 2:
                raise ExchangeError(f"the position is {have:g} after a market buy of {qty:g}")
            filled = ex.get_order(symbol, c) or o
            st["entry"] = filled
            return f"market buy {qty:g} filled at {filled.avg_price or 0:g}; position {have:g}"
        step("market entry", market_entry)

        def protection() -> str:
            now_px = ex.price(symbol) or price
            st["stop"] = cid()
            st["stop_px"] = round_step(now_px * 0.97, rules.tick, up=True)
            ex.place_stop(symbol, "sell", qty, st["stop_px"], st["stop"])
            st["target"] = cid()
            st["target_px"] = round_step(now_px * 1.03, rules.tick)
            ex.place_order(symbol, "sell", "LIMIT", qty, st["target"], price=st["target_px"], reduce_only=True)
            algos = {o.client_id for o in ex.open_algos(symbol)}
            orders = {o.client_id for o in ex.open_orders(symbol)}
            if st["stop"] not in algos or st["target"] not in orders:
                raise ExchangeError(f"seen: stop {st['stop'] in algos}, take-profit {st['target'] in orders}")
            return (f"stop (algo STOP_MARKET, reduce-only) at {st['stop_px']:g} and take-profit (reduce-only limit) at "
                    f"{st['target_px']:g} placed and seen")
        step("stop-loss and take-profit on Binance", protection)

        def immediate_trigger() -> str:
            now_px = ex.price(symbol) or price
            c = cid()
            try:
                ex.place_stop(symbol, "sell", qty, round_step(now_px * 1.01, rules.tick, up=True), c)
            except Rejected as exc:
                if exc.code == IMMEDIATE_TRIGGER:
                    return "a stop beyond the price is refused with -2021 (the trader then closes at market)"
                raise
            ex.cancel_algo(c)
            raise ExchangeError("Binance took a sell stop above the price (expected -2021)")
        step("a stop beyond the price is refused", immediate_trigger)

        def reconcile() -> str:
            have = {p.symbol: p.amount for p in ex.positions()}.get(symbol, 0.0)
            if abs(have - qty) > rules.step / 2:
                raise ExchangeError(f"position {have:g}, expected {qty:g}")
            return f"position {have:g} = the check's {qty:g}; its stop and take-profit are open"
        step("reconciliation", reconcile)

        def cancel_protection() -> str:
            ex.cancel_order(symbol, st["target"])
            ex.cancel_algo(st["stop"])
            time.sleep(pause_s)
            left = ({o.client_id for o in ex.open_algos(symbol)} | {o.client_id for o in ex.open_orders(symbol)}) & {
                st["stop"], st["target"]}
            if left:
                raise ExchangeError(f"still open after cancelling: {sorted(left)}")
            stop_state = ex.get_algo(st["stop"])
            return f"take-profit and stop cancelled (the stop's algo status: {stop_state.raw_status if stop_state else '-'})"
        step("stop and take-profit cancelled", cancel_protection)

        def close() -> str:
            c = cid()
            o = ex.place_order(symbol, "sell", "MARKET", qty, c, reduce_only=True)
            st["close"] = o
            time.sleep(pause_s)
            have = {p.symbol: p.amount for p in ex.positions()}.get(symbol, 0.0)
            if abs(have) > rules.step / 2:
                raise ExchangeError(f"position {have:g} after the reduce-only close")
            filled = ex.get_order(symbol, c) or o
            st["close"] = filled
            return f"reduce-only market sell {qty:g} filled at {filled.avg_price or 0:g}; flat again"
        step("reduce-only close", close)

        def fills() -> str:
            entry, out = st["entry"], st["close"]
            f_in = ex.fills(symbol, entry.exchange_id)
            f_out = ex.fills(symbol, out.exchange_id)
            if not f_in or not f_out:
                raise ExchangeError(f"fills read: entry {len(f_in)}, close {len(f_out)}")
            fee = sum(f.fee for f in f_in + f_out)
            notional = sum(f.price * f.qty for f in f_in + f_out)
            assets = {f.fee_asset for f in f_in + f_out}
            return (f"fills read back: {len(f_in)} + {len(f_out)}, fees {fee:.6f} {'/'.join(sorted(assets))} "
                    f"({fee / notional * 100:.3f}% of the traded value)")
        step("fills and fees read back", fills)
        ok = True
    except _Failed:
        ok = False
    finally:
        if ex is not None and symbol is not None:
            _clean_up(ex, symbol, check_id, qty, say)
        store.save_state(env, status={"check_running": None})
        with conn:
            conn.execute("UPDATE live_checks SET finished_at = ?, ok = ?, steps_json = ? WHERE id = ?",
                         (now_ms(), int(ok), json.dumps(steps), check_id))
    say(f"Binance Demo check {'PASSED' if ok else 'FAILED'} ({sum(s['ok'] for s in steps)}/{len(steps)} steps).")
    return ok


def _clean_up(ex: Any, symbol: str, check_id: int, qty: float | None, say: Callable[[str], None]) -> None:
    """Nothing of the check may stay on Binance: its open orders are cancelled, its position closed."""
    mine = f"{CHECK_PREFIX}{check_id}-"
    try:
        for o in ex.open_orders(symbol):
            if o.client_id.startswith(mine):
                ex.cancel_order(symbol, o.client_id)
        for o in ex.open_algos(symbol):
            if o.client_id.startswith(mine):
                ex.cancel_algo(o.client_id)
        have = {p.symbol: p.amount for p in ex.positions()}.get(symbol, 0.0)
        if qty and have > 0 and abs(have - qty) <= ex.rules(symbol).step / 2:
            ex.place_order(symbol, "sell", "MARKET", have, f"{mine}cleanup", reduce_only=True)
            say(f"  clean-up: closed the check's {have:g} {symbol}")
    except ExchangeError as exc:
        say(f"  clean-up problem: {describe(exc)}: look at Binance Demo's {symbol} orders and position")


def last_check(conn: sqlite3.Connection, env: str = "demo") -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM live_checks WHERE env = ? AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1",
                       (env,)).fetchone()
    if row is None:
        return None
    return {**dict(row), "steps": json.loads(row["steps_json"] or "[]")}


def last_passed(conn: sqlite3.Connection, env: str = "demo") -> int | None:
    """When the newest passed check finished (ms), or None."""
    row = conn.execute("SELECT max(finished_at) FROM live_checks WHERE env = ? AND ok = 1", (env,)).fetchone()
    return row[0] if row and row[0] else None
