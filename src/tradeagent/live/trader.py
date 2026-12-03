"""The live trader (Phase 6): real orders on Binance for the baseline's signals, in its own thread of the agent.

Every tick (about twice a second):
- at each 5m close + live.entry_delay_s: sync the newest 1m and 5m candles of coins with a waiting setup, decide the
  entries of the minute that just started (planner.py, the engine's own rules) and place them: a GTC limit at the
  minute's open, cancelled at the end of the minute (the simulator's limit_minutes)
- working entries are read every live.poll_entry_s; every fill gets its stop (an algo STOP_MARKET, reduce-only) and its
  target (a reduce-only limit) at once; a stop that cannot be placed closes the position at market
- live.chase: once the minute has traded through the limit (the shadow book's fill rule) and the limit has not filled
  (it reached Binance seconds after the minute opened), the rest goes at market, so live takes the demo's trade
- an entry minute whose open Binance has not given yet is asked for again every few seconds up to live.late_entry_s
  (2026-11-30 and 12-01: one empty read made two dip entries "missed")
- open trades are read every live.poll_open_s: a filled target cancels its stop and the other way round; the time limit
  (shadow.max_hold_hours) closes at market
- reconciliation every live.reconcile_s; the kill switch at every tick; the check against the shadow book every minute
- the user's requests from the dashboard (live_commands) at every tick: close one trade, or move its stop-loss or
  take-profit; the agent keeps the user's prices from then on
Errors never stop the loop; the phone hears about the ones that matter. docs/phases/phase-6-live-trading.md.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from tradeagent.account.kill_switch import get_kill_switch
from tradeagent.account.rules import MarketLimits, OpenPosition, check_entry, open_risk, size_position, used_margin
from tradeagent.config import Settings
from tradeagent.journal import log_event
from tradeagent.journal.db import now_ms as wall_ms
from tradeagent.live import ENVS, messages
from tradeagent.live.exchange import (IMMEDIATE_TRIGGER, REDUCE_ONLY_REJECTED, AuthError, ExchangeError, Fill, OrderState,
                                      Rejected, Unreachable, describe, from_settings, round_step)
from tradeagent.live.planner import NO_PRICE, Decision, confirmations, decide, unsupported
from tradeagent.live.store import (ACTIVE, COMMAND_MAX_AGE_MS, PREFIX, LiveStore, client_id, current_stop,
                                   get_live_approval, get_mode, mode_since, utc_day)
from tradeagent.market.candles import sync_candles, tf_ms
from tradeagent.setups.config import SetupParams, Variant
from tradeagent.setups.engine import SetupEngine

log = logging.getLogger("tradeagent.live")

M5 = 300_000
TICK_S = 0.5
IDLE_TICK_S = 2.0  # while the live mode is off and no live trade is open
BACKOFF_MS = 10_000  # after Binance did not answer, wait this long before the next calls
CONNECT_EVERY_S = 30  # a client that could not start is tried again this often
RETRY_S = 0.3  # between attempts to place a stop or a take-profit
RETRY_PRICE_S = 2.0  # between reads of an entry minute's open that Binance has not given yet
MANUAL_PREFIX = "a manual"  # a position on one of the agent's coins that the agent did not open
NO_POSITION_WAIT_MS = 60_000  # after Binance had nothing to close, the trader does not try again before this
SETTINGS_EVERY_S = 30
KEY_CHECK_EVERY_S = 3600
SHADOW_EVERY_S = 60
WORKING = ("sending", "new", "partially_filled", "unknown")
NAMES = {"demo": "BINANCE DEMO", "live": "LIVE"}


def env_name(env: str) -> str:
    return NAMES.get(env, env.upper())


def _price(value: float | None) -> str:
    return f"{value:.6g}" if value is not None else "-"


def _hhmm(ms: int | None) -> str:
    return time.strftime("%H:%M", time.gmtime(ms / 1000)) if ms else "-"


class LiveTrader:
    """Trades the baseline on Binance Demo or Live (live_mode). One per agent; run() in its own thread, or tick() from a
    test with a fake exchange, market and clock."""

    def __init__(self, settings: Settings, conn: sqlite3.Connection | None = None, *,
                 exchange_factory: Callable[[str], Any] | None = None, market: Any = None,
                 now_ms: Callable[[], int] | None = None, alerter: Any = None) -> None:
        self.settings = settings.model_copy(deep=True)  # its own copy; dashboard overrides are re-applied every 30 s
        self.settings._root = settings.root
        self.settings._secrets = settings.secrets
        self.conn = conn
        self.exchange_factory = exchange_factory or (lambda env: from_settings(self.settings, env))
        self.market = market  # public Binance candles (venues.MarketData), created in the thread when None
        self.now_ms = now_ms or wall_ms
        self.alerter = alerter
        self.store: LiveStore | None = LiveStore(conn) if conn is not None else None
        self._ex: dict[str, Any] = {}
        self._ex_problem: dict[str, str] = {}
        self._due: dict[str, float] = {}
        self._handled: dict[str, int] = {}  # phase -> the 5m close whose entries were decided
        self._ready: int | None = None  # the 5m close whose snapshots the agent has stored
        self._retry: int | None = None  # the 5m close with an entry waiting for its minute's open from Binance
        self._outbox: list[tuple[str, dict[str, Any] | None, str | None]] | None = None  # phone messages held back
        self._cards: Any = None  # setups.card.Cards, made at the first signal card
        self._prepared: dict[str, set[str]] = defaultdict(set)  # env -> symbols set to one-way, isolated, leverage
        self._notes: dict[str, str] = {}
        self._problems: dict[str, str] = {}
        self._unreachable_since: dict[str, int] = {}
        self._backoff: dict[str, int] = {}  # env -> no calls to Binance before this time (after no answer)
        self._no_position: dict[int, int] = {}  # live trade id -> when Binance had no position left to close for it
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_error: str | None = None

    # ---- thread ----------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run, name="live-trader", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def snapshots_ready(self, boundary_ms: int) -> None:
        """The agent stored this 5m close's snapshots: entries that need them (no dip wait) can be decided now."""
        self._ready = boundary_ms

    def run(self) -> None:
        from tradeagent.journal import connect

        own = self.conn is None
        if own:
            self.conn = connect(self.settings.resolve(self.settings.journal.path))
            self.store = LiveStore(self.conn)
        if self.market is None:
            from tradeagent.venues import market_data

            self.market = market_data(self.settings)
        log.info("live trader started (mode %s)", get_mode(self.conn))
        try:
            while not self._stop.is_set():
                busy = True
                try:
                    busy = self.tick()
                    self.last_error = None
                except Exception as exc:  # never die: log, tell, go on
                    if str(exc) != self.last_error:
                        log.exception("live trader tick failed")
                        self._event("ERROR", f"live trader step failed: {describe(exc)}")
                    self.last_error = str(exc)
                self._stop.wait(TICK_S if busy else IDLE_TICK_S)
        finally:
            log.info("live trader stopped")
            if own and self.conn is not None:
                self.conn.close()

    # ---- the loop ----------------------------------------------------------------------------------
    def tick(self) -> bool:
        """One step. Returns False when there is nothing to do (no mode on, no live trade open)."""
        assert self.conn is not None and self.store is not None
        now = self.now_ms()
        if self._due_now("settings", SETTINGS_EVERY_S, now):
            self._refresh_settings()
        mode = get_mode(self.conn)
        if mode not in ENVS and not any(self.store.trades(env) for env in ENVS):
            return False
        for env in ENVS:
            if env != mode and not self.store.trades(env):
                continue
            if now < self._backoff.get(env, 0):
                continue
            ex = self._exchange(env, now)
            if ex is None:
                continue
            try:
                self._kill_switch(env, ex, now)
                self._commands(env, ex, now)
                self._manage_entries(env, ex, now)
                if self.store.trades(env) and self._due_now(f"open:{env}", self.settings.live.poll_open_s, now):
                    self._manage_open(env, ex, now)
                if self._due_now(f"reconcile:{env}", self.settings.live.reconcile_s, now):
                    self._reconcile(env, ex, now)
                self._reachable(env)
            except Unreachable as exc:
                self._unreachable(env, now, exc)
            except AuthError as exc:
                self._problem(f"auth:{env}", f"{env_name(env)}: Binance refused the API key ({describe(exc)}). "
                                             "Open trades keep their stop and target on Binance; check the key and its IP.")
        if mode in ENVS:
            boundary = now - now % M5
            if now >= boundary + self.settings.live.entry_delay_s * 1000 and self._handled.get("early") != boundary:
                self._handled["early"] = boundary
                self._entries(mode, boundary, now)
            if self._ready == boundary and self._handled.get("late") != boundary:
                self._handled["late"] = boundary
                self._entries(mode, boundary, now)
            if self._retry == boundary and self._due_now("retry", RETRY_PRICE_S, now):
                self._entries(mode, boundary, now, sync=False)
        if self._due_now("shadow", SHADOW_EVERY_S, now):
            self._shadow_check(now)
        return True

    def _due_now(self, key: str, every_s: float, now: int) -> bool:
        last = self._due.get(key)
        if last is not None and now - last < every_s * 1000:
            return False
        self._due[key] = now
        return True

    def _refresh_settings(self) -> None:
        from tradeagent.settings_store import apply_overrides

        apply_overrides(self.settings, self.conn)

    def _exchange(self, env: str, now: int) -> Any:
        ex = self._ex.get(env)
        if ex is not None:
            return ex
        if not self._due_now(f"connect:{env}", CONNECT_EVERY_S, now):
            return None
        try:
            ex = self.exchange_factory(env)
        except Exception as exc:
            self._problem(f"keys:{env}", f"{env_name(env)}: the Binance client could not start: {describe(exc)}")
            return None
        if ex is None:
            what = "Binance Demo Trading" if env == "demo" else "Binance"
            self._problem(f"keys:{env}", f"{env_name(env)} is on, but the {what} API key is missing: paste it in the "
                                         "dashboard (Settings > Exchanges).")
            return None
        try:
            ex.load()
        except ExchangeError as exc:
            self._problem(f"keys:{env}", f"{env_name(env)}: Binance did not answer at start ({describe(exc)}); trying again.")
            return None
        self._solved(f"keys:{env}", f"{env_name(env)}: connected to Binance.")
        self._ex[env] = ex
        return ex

    # ---- entries ---------------------------------------------------------------------------------
    def _baseline(self) -> Variant | None:
        row = self.conn.execute("SELECT id, params_json FROM variants WHERE role = 'baseline'").fetchone()
        if row is None:
            return None
        v = Variant(row["id"].rsplit("-", 1)[0], SetupParams.model_validate(json.loads(row["params_json"])), "baseline")
        return v if v.id == row["id"] else None

    def strategy_problem(self, env: str, v: Variant) -> str | None:
        """Why the current baseline may not trade on `env` (None = it may)."""
        why = unsupported(v)
        if why:
            return f"the strategy {v.id} cannot trade live: {why}"
        if env == "live":
            approval = get_live_approval(self.conn)
            if approval is None or approval.get("params_hash") != v.params_hash:
                return (f"the strategy changed to {v.id}: live waits until you approve it (Live page > Binance Live "
                        "> Approve for live)")
        return None

    def _entries(self, env: str, boundary: int, now: int, sync: bool = True) -> None:
        """Decide and place the entries of the 5m close `boundary`. `sync` False: a retry for an entry minute whose
        open Binance has not given yet (the coins' candles were synced at the first look)."""
        v = self._baseline()
        if v is None:
            return
        problem = self.strategy_problem(env, v)
        if problem:
            self._note(f"strategy:{env}", f"{env_name(env)}: no new trades: {problem}")
            return
        self._notes.pop(f"strategy:{env}", None)
        coins = self.settings.live_account.symbols or list(self.settings.exchange.symbols)
        coins = [c for c in self.settings.exchange.symbols if c in coins]
        wait_ms = (v.params.entry.dip_5m_minutes or 0) * 60_000
        signals = []
        for coin in coins:
            for tf in sorted(v.params.timeframes, key=tf_ms):
                for sig in confirmations(self.conn, v, coin, tf, now):
                    if sig.order_time + wait_ms + M5 < boundary:
                        continue  # its entry minute is long past
                    if not self.store.decided(env, v.id, coin, tf, sig.side, sig.confirm_time):
                        signals.append(sig)
        if not signals:
            if self._retry == boundary:
                self._retry = None
            return
        if sync:
            for coin in dict.fromkeys(s.symbol for s in signals):
                self._sync(coin, now)
        engine = SetupEngine(self.settings, [v], self.conn)
        since = mode_since(self.conn) or 0
        waiting = False
        self._outbox = []  # phone messages go after the last order (a signal card takes a moment to make)
        try:
            for sig in signals:
                d = decide(engine, sig, boundary, self._minute_open)
                if d.status in ("invalid", "filtered") or (d.status == "wait" and d.reason != NO_PRICE):
                    continue
                if (d.entry_time or 0) < since:
                    continue  # it would have entered before this mode was switched on
                if d.status == "wait":  # the entry minute has started, but Binance has not given its open yet
                    if now - boundary <= self.settings.live.late_entry_s * 1000:
                        waiting = True
                    else:
                        self._record(env, v, d, "missed", f"Binance gave no price for the {_hhmm(boundary)} UTC entry "
                                                          f"minute within {self.settings.live.late_entry_s:g} s")
                elif d.status == "late":
                    self._record(env, v, d, "missed", f"{d.reason}: the live trader was not running then")
                elif d.status == "missed":
                    self._record(env, v, d, "missed", d.reason)
                else:
                    self._enter(env, v, d, now)
        finally:
            self._flush()
        if waiting and self._retry != boundary:
            self._due["retry"] = now  # the next read in RETRY_PRICE_S
        self._retry = boundary if waiting else None

    def _sync(self, coin: str, now: int) -> None:
        """The coin's newest closed 1m and 5m candles into the journal (the agent's cycle syncs them a little later)."""
        market = self.settings.market(coin)
        for tf in ("1m", "5m"):
            try:
                sync_candles(self.conn, self.market, coin, market, tf, now, self.settings.market_data.history_days,
                             backfill_pages=0)  # only the newest candles: older history is the agent's job
            except Exception as exc:  # the decision then waits (and is late if this persists)
                log.warning("live: %s %s candles not synced: %s", coin, tf, describe(exc))

    def _minute_open(self, coin: str, minute: int) -> float | None:
        """The open of the minute starting at `minute` on Binance (the real market, also for Binance Demo)."""
        for _ in range(3):
            try:
                rows = self.market.fetch_ohlcv(self.settings.market(coin), "1m", since=minute, limit=1)
            except Exception as exc:
                log.warning("live: %s 1m open not read: %s", coin, describe(exc))
                rows = []
            if rows and int(rows[0][0]) == minute:
                return float(rows[0][1])
            time.sleep(0.3)
        return None

    def _base_fields(self, env: str, v: Variant, d: Decision) -> dict[str, Any]:
        s, plan = d.signal, d.plan
        context = {"plan": {"order_price": plan.order_price if plan else None,
                            "reference": plan.reference if plan else None,
                            "quality_reason": plan.quality_reason if plan else None,
                            "htf": plan.htf if plan else None, "btc_change": plan.btc_change if plan else None},
                   "dip": {"entry_time": d.dip[0], "dip_found": d.dip[1]} if d.dip else None,
                   "snapshot_id": s.row["id"]}
        return {"env": env, "variant_id": v.id, "params_hash": v.params_hash, "symbol": s.symbol, "timeframe": s.timeframe,
                "side": s.side, "trigger_time": s.trigger_time, "confirm_time": s.confirm_time,
                "order_time": s.order_time, "entry_time": d.entry_time or s.order_time,
                "quality": plan.quality if plan else None, "entry_ref": d.entry_ref, "stop": plan.stop if plan else None,
                "target": d.target, "context_json": context}

    def _record(self, env: str, v: Variant, d: Decision, status: str, reason: str | None, **extra: Any) -> int:
        fields = {**self._base_fields(env, v, d), "status": status, "reason": reason, **extra}
        tid = self.store.insert_trade(**fields)
        s = d.signal
        if status in ("missed", "rejected"):
            self._tell(messages.skipped(env_name(env), f"{s.symbol} {s.timeframe} {s.side}", reason or "-"),
                       card=self._card_args(self.store.trade(tid)))
        return tid

    def _enter(self, env: str, v: Variant, d: Decision, now: int) -> None:
        s, plan = d.signal, d.plan
        assert plan is not None and d.entry_ref is not None and d.entry_time is not None
        late = now - d.entry_time
        if late > self.settings.live.late_entry_s * 1000:
            self._record(env, v, d, "missed", f"too late: {late / 1000:.0f} s into the entry minute (the limit is "
                                              f"{self.settings.live.late_entry_s:g} s)")
            return
        ex = self._ex.get(env)
        if ex is None:
            self._record(env, v, d, "rejected", "Binance is not connected")
            return
        try:
            self._enter_on(env, ex, v, d, now)
        except Unreachable as exc:
            self._unreachable(env, now, exc)
            if not self.store.decided(env, v.id, s.symbol, s.timeframe, s.side, s.confirm_time):
                self._record(env, v, d, "rejected", f"Binance did not answer: {describe(exc)}")
        except ExchangeError as exc:  # a refused key or request before the order: the decision is still recorded
            if not self.store.decided(env, v.id, s.symbol, s.timeframe, s.side, s.confirm_time):
                self._record(env, v, d, "rejected", f"Binance refused: {describe(exc)}")
            if isinstance(exc, AuthError):
                self._problem(f"auth:{env}", f"{env_name(env)}: Binance refused the API key ({describe(exc)}).")

    def _enter_on(self, env: str, ex: Any, v: Variant, d: Decision, now: int) -> None:
        s, plan = d.signal, d.plan
        rules = self.settings.live_account
        symbol = ex.symbol_id(self.settings.market(s.symbol))
        problem = self.safety_problem(env, ex, s.symbol, symbol, now)
        if problem:
            self._record(env, v, d, "rejected", problem)
            return
        account = ex.account()
        state = self._roll_day(env, account, now)
        active = self.store.trades(env)
        positions = [OpenPosition(t["symbol"], t["side"], t["notional"] or 0.0, t["risk_usd"] or 0.0) for t in active]
        reason = check_entry(symbol=s.symbol, open_positions=positions, balance=account.equity,
                             day_start_balance=state["day_start"] or account.equity, rules=rules,
                             kill_switch=get_kill_switch(self.conn), side=s.side)
        if reason is None and any(t["symbol"] == s.symbol and t["side"] != s.side for t in active):
            reason = f"{s.symbol} has an open {'short' if s.side == 'long' else 'long'}: Binance's one-way mode holds one side"
        if reason:
            self._record(env, v, d, "rejected", reason)
            return
        r = ex.rules(symbol)
        limits = MarketLimits(r.step, r.min_qty, r.min_notional, 1.0)
        sizing = size_position(account.wallet, d.entry_ref, plan.stop, rules, limits, used_margin(positions, rules),
                               plan.quality, open_risk(positions))
        if isinstance(sizing, str):
            self._record(env, v, d, "rejected", sizing)
            return
        sign = plan.sign
        price = round_step(d.entry_ref, r.tick, up=sign < 0)  # never a worse price than the simulator's
        tid = self._record(env, v, d, "entering", None, qty_planned=sizing.qty, risk_usd=sizing.risk_usd,
                           notional=sizing.notional, leverage=sizing.leverage, balance_before=account.wallet,
                           notes="; ".join(sizing.notes) or None)
        try:
            self._prepare(env, ex, symbol, rules.leverage_cap)
        except ExchangeError as exc:
            self.store.update_trade(tid, status="rejected", reason=f"the Binance account settings failed: {describe(exc)}")
            self._tell(f"{env_name(env)} skipped {s.symbol}: the Binance account settings failed: {describe(exc)}")
            return
        market_entry = v.params.entry.mode == "market"
        cid = client_id(env, tid, "entry", self.store.next_n(tid))
        oid = self.store.insert_order(env=env, live_trade_id=tid, role="entry", client_id=cid, kind="order", symbol=symbol,
                                      side="buy" if sign > 0 else "sell", type="MARKET" if market_entry else "LIMIT",
                                      qty=sizing.qty, price=None if market_entry else price, reduce_only=0, status="sending")
        sent = (self.now_ms() - d.entry_time) / 1000  # seconds into the entry minute
        try:
            st = ex.place_order(symbol, "buy" if sign > 0 else "sell", "MARKET" if market_entry else "LIMIT", sizing.qty,
                                cid, price=None if market_entry else price)
        except Rejected as exc:
            self.store.update_order(oid, status="rejected", error=describe(exc))
            self.store.update_trade(tid, status="rejected", reason=f"Binance refused the entry: {describe(exc)}")
            if not exc.ours:
                self._incident(env, f"Binance refused an entry order: {describe(exc)}")
            self._tell(f"{env_name(env)} skipped {s.symbol} {s.timeframe} {s.side}: Binance refused the entry "
                       f"({describe(exc)})")
            return
        except Unreachable as exc:
            self.store.update_order(oid, status="unknown", error=describe(exc))  # the entry check asks Binance for it
            self._unreachable(env, now, exc)
        else:
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status)
        share = sizing.risk_usd / account.wallet * 100 if account.wallet else 0.0
        self._tell(f"{env_name(env)} order {s.symbol} {s.timeframe} {s.side}: {'market' if market_entry else 'limit'} "
                   f"{sizing.qty:g} at {_price(price)} (the {_hhmm(d.entry_time)} UTC minute, sent {sent:.1f} s into it); "
                   f"SL {_price(plan.stop)}, TP {_price(d.target)}; "
                   f"risk {sizing.risk_usd:.2f} USDT = {share:.1f}% (quality {plan.quality})"
                   + (f" ({'; '.join(sizing.notes)})" if sizing.notes else ""), phone=False)  # the phone hears the fill
        self._manage_entry(env, ex, self.store.trade(tid), now)

    def safety_problem(self, env: str, ex: Any, coin: str, symbol: str, now: int) -> str | None:
        """Why no new trade may open on `coin` now (None = it may): docs/phases/phase-6-live-trading.md §5."""
        kill = get_kill_switch(self.conn)
        if kill != "off":
            return f"the kill switch is {kill.replace('_', ' ')}"
        state = self.store.state(env)
        status = state["status"]
        if env == "live":
            keys = self._key_check(env, ex, now)
            if keys:
                return keys
        incident = status.get("incident")
        if incident and now - incident["at"] < self.settings.live.incident_pause_min * 60_000:
            return f"paused after a Binance problem at {_hhmm(incident['at'])} UTC: {incident['text']}"
        blocked = (status.get("blocked") or {}).get(coin)
        if blocked:
            return f"{coin} is blocked by the reconciliation: {blocked}"
        beat = self.conn.execute("SELECT value_json, updated_at FROM agent_status WHERE key = 'heartbeat'").fetchone()
        if beat is None or wall_ms() - beat["updated_at"] > self.settings.live.data_stale_min * 60_000:
            return "the agent's last good cycle is too old (TradingView or the data is late)"
        offset = (json.loads(beat["value_json"]) or {}).get("clock_offset_ms")
        if offset is not None and abs(offset) > self.settings.live.max_clock_offset_ms:
            return f"this computer's clock is {offset / 1000:+.1f} s off the exchange"
        return None

    def _key_check(self, env: str, ex: Any, now: int) -> str | None:
        """Live only: the key must have futures, no withdrawals and an IP restriction (checked hourly)."""
        status = self.store.state(env)["status"]
        checked = status.get("key_check") or {}
        if not checked or now - checked.get("at", 0) > KEY_CHECK_EVERY_S * 1000:
            problem = key_problem(ex.api_restrictions())
            checked = {"at": now, "problem": problem}
            self.store.save_state(env, status={"key_check": checked})
            if problem:
                self._problem(f"key:{env}", f"LIVE: no new trades: {problem}")
            else:
                self._solved(f"key:{env}", "LIVE: the API key's permissions are right.")
        return checked.get("problem")

    def _prepare(self, env: str, ex: Any, symbol: str, leverage: float) -> None:
        """One-way mode, isolated margin and the leverage cap on the symbol (once per run, before its first trade)."""
        if symbol in self._prepared[env]:
            return
        if any(self._symbol_id(ex, t["symbol"]) == symbol and (t["qty"] or 0) > 0 for t in self.store.trades(env)):
            self._prepared[env].add(symbol)  # set up for the position that is already open (margin type is fixed now)
            return
        if ex.hedge_mode():
            ex.set_one_way()
        config = self._safe(lambda: ex.symbol_config(symbol)) or {}  # only what differs is changed
        cross = self.settings.live.margin_mode == "cross"
        if str(config.get("marginType") or "").upper() != ("CROSSED" if cross else "ISOLATED"):
            ex.set_margin(symbol, cross=cross)
        if int(float(config.get("leverage") or 0)) != int(leverage):
            ex.set_leverage(symbol, int(leverage))
        self._prepared[env].add(symbol)

    def _symbol_id(self, ex: Any, coin: str) -> str:
        return ex.symbol_id(self.settings.market(coin))

    def _roll_day(self, env: str, account: Any, now: int) -> dict[str, Any]:
        """The daily loss stop's start: the equity the UTC day began with (or the first look at it that day)."""
        state = self.store.state(env)
        day = utc_day(now)
        if state["day"] != day or state["day_start"] is None:
            self.store.save_state(env, day=day, day_start=account.equity, wallet=account.wallet, equity=account.equity,
                                  available=account.available)
        else:
            self.store.save_state(env, wallet=account.wallet, equity=account.equity, available=account.available)
        return self.store.state(env)

    # ---- the entry order -------------------------------------------------------------------------
    def _manage_entries(self, env: str, ex: Any, now: int) -> None:
        for t in self.store.trades(env, ("entering",)):
            if self._due_now(f"entry:{t['id']}", self.settings.live.poll_entry_s, now):
                self._manage_entry(env, ex, t, now)

    def _manage_entry(self, env: str, ex: Any, t: sqlite3.Row, now: int) -> None:
        entries = self.store.orders(t["id"], "entry")
        if not entries:
            self.store.update_trade(t["id"], status="error", reason="no entry order was recorded")
            return
        order = entries[-1]  # the limit, or the market order that completed it (live.chase)
        symbol = order["symbol"]
        st = ex.get_order(symbol, order["client_id"])
        deadline = t["entry_time"] + self._limit_minutes(t) * 60_000
        if st is None:
            if order["status"] in ("sending", "unknown") and now < deadline + 15_000:
                return  # it may still show up
            self.store.update_order(order["id"], status="rejected", error="not on Binance")
            self.store.update_trade(t["id"], status="not_filled" if not t["qty"] else "open",
                                    reason=None if t["qty"] else "the entry order never reached Binance")
            return
        self._apply_entry(env, ex, t, order, st)
        t = self.store.trade(t["id"])
        if st.status in ("filled", "canceled", "expired", "rejected"):
            self._entry_done(env, ex, t)
        elif len(entries) == 1 and st.status in ("new", "partially_filled"):
            through = self.settings.live.chase != "off" and order["type"] == "LIMIT" and self._traded_through(t)
            if now < deadline and not (through and self._chase_plan(ex, t, through, now)[0]):
                return  # the limit keeps working: its minute is not over, and nothing goes at market yet
            ex.cancel_order(symbol, order["client_id"])
            final = ex.get_order(symbol, order["client_id"]) or st
            self._apply_entry(env, ex, t, order, final)
            sent, why = self._chase(env, ex, self.store.trade(t["id"]), through, now)
            if not sent:
                self._entry_done(env, ex, self.store.trade(t["id"]), why)
        # else: the market order that completes the entry is still settling; the next look reads it again

    def _limit_minutes(self, t: sqlite3.Row) -> int:
        row = self.conn.execute("SELECT params_json FROM variants WHERE id = ?", (t["variant_id"],)).fetchone()
        params = json.loads(row["params_json"]) if row else {}
        return int(((params.get("entry") or {}).get("limit_minutes")) or 1)

    def _traded_through(self, t: sqlite3.Row) -> bool:
        """Whether Binance's market traded strictly through the entry limit in its minute so far: the simulator's fill
        rule, so the shadow book and the demo count the trade as filled. The real market's candles (also for Binance
        Demo), like the plan's prices."""
        minutes = self._limit_minutes(t)
        try:
            rows = self.market.fetch_ohlcv(self.settings.market(t["symbol"]), "1m", since=t["entry_time"], limit=minutes)
        except Exception as exc:  # then no chase before the minute is over (and none at its end if this persists)
            log.warning("live: %s 1m candle not read: %s", t["symbol"], describe(exc))
            return False
        end = t["entry_time"] + minutes * 60_000
        long = t["side"] == "long"
        return any(t["entry_time"] <= int(r[0]) < end and (float(r[3]) < t["entry_ref"] if long else float(r[2]) > t["entry_ref"])
                   for r in rows or [])

    def _chase_plan(self, ex: Any, t: sqlite3.Row, through: bool, now: int) -> tuple[float | None, str | None]:
        """live.chase: the quantity that would complete the entry at market now, or (None, why not). "shadow": once the
        minute traded through the limit, which the shadow book counts as filled (2026-11-27: the SOL short's limit
        reached Binance 6 s into its minute, after the price had traded through 70.88, and missed); "always": also at the
        end of a minute that never did. The stop and target stay the planned prices; the size keeps the planned risk at
        the price now and never exceeds the planned quantity."""
        mode = self.settings.live.chase
        entries = self.store.orders(t["id"], "entry")
        if mode == "off" or len(entries) != 1 or entries[0]["type"] != "LIMIT":
            return None, None
        if not through and (mode != "always" or now < t["entry_time"] + self._limit_minutes(t) * 60_000):
            return None, "the price never traded through it in its minute (the demo account misses it too)"
        symbol = entries[0]["symbol"]
        sign = 1 if t["side"] == "long" else -1
        unit = abs(t["entry_ref"] - t["stop"])
        done = self._entry_totals(t)
        left_qty = (t["qty_planned"] or 0.0) - done["qty"]
        left_risk = (t["qty_planned"] or 0.0) * unit - done["risk_usd"]
        r = ex.rules(symbol)
        if left_qty < r.min_qty or left_risk <= 0:
            return None, None  # it filled after all
        price = self._safe(lambda: ex.price(symbol))
        if price is None:
            return None, "Binance did not tell the price for a market order"
        if sign * (price - t["stop"]) <= 0:
            return None, f"the price {_price(price)} is already beyond the stop"
        if sign * (t["target"] - price) <= 0:
            return None, f"the price {_price(price)} already reached the target"
        ran = sign * (price - t["entry_ref"]) / unit
        cap = self.settings.live.chase_max_r
        if ran > cap:
            return None, f"the price ran {ran:.2f}R past it to {_price(price)} (more than live.chase_max_r {cap:g}R)"
        qty = min(round_step(left_risk / abs(price - t["stop"]), r.step), round_step(left_qty, r.step))
        if qty < r.min_qty or qty * price < r.min_notional:
            return None, "the rest is below Binance's minimum order"
        return qty, None

    def _chase(self, env: str, ex: Any, t: sqlite3.Row, through: bool, now: int) -> tuple[bool, str | None]:
        """Complete the entry at market (live.chase, _chase_plan) after its limit was cancelled. Returns (a market
        order was sent, why not); a sent order settles the trade itself, at once or at the next look."""
        qty, why = self._chase_plan(ex, t, through, now)
        if qty is None:
            return False, why
        limit = self.store.orders(t["id"], "entry")[0]
        symbol, side = limit["symbol"], limit["side"]
        sign = 1 if t["side"] == "long" else -1
        unit = abs(t["entry_ref"] - t["stop"])
        cid = client_id(env, t["id"], "entry", self.store.next_n(t["id"]))
        oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="entry", client_id=cid, kind="order",
                                      symbol=symbol, side=side, type="MARKET", qty=qty, reduce_only=0, status="sending")
        try:
            st = ex.place_order(symbol, side, "MARKET", qty, cid)
        except Unreachable as exc:
            self.store.update_order(oid, status="unknown", error=describe(exc))  # the next look asks Binance for it
            self._unreachable(env, now, exc)
            return True, None
        except ExchangeError as exc:
            self.store.update_order(oid, status="rejected", error=describe(exc))
            if isinstance(exc, Rejected) and not exc.ours:
                self._incident(env, f"Binance refused a market entry: {describe(exc)}")
            return False, f"Binance refused the market order ({describe(exc)})"
        st, fills = self._settled(ex, symbol, cid, st)
        if fills:
            st = replace(st, filled_qty=sum(f.qty for f in fills),
                         avg_price=sum(f.price * f.qty for f in fills) / sum(f.qty for f in fills))
        self._apply_entry(env, ex, t, self.store.order_by_client(cid), st)
        how = ("the price traded through it before it could fill (the demo counts it filled)" if through else
               "it did not fill in its minute (live.chase always)")
        moved = ""
        if st.avg_price:
            worse = sign * (st.avg_price - t["entry_ref"]) / unit
            moved = f" at {_price(st.avg_price)}, {abs(worse):.2f}R {'worse' if worse > 0 else 'better'} than the limit"
        self._tell(f"{env_name(env)} {t['symbol']} {t['timeframe']} {t['side']}: the limit {_price(t['entry_ref'])} "
                   f"missed, {how}; {st.filled_qty or qty:g} {'bought' if sign > 0 else 'sold'} at market{moved}",
                   phone=False)  # the opened message tells it
        if st.status in ("filled", "canceled", "expired", "rejected"):
            self._entry_done(env, ex, self.store.trade(t["id"]))
        return True, None

    def _entry_totals(self, t: sqlite3.Row) -> dict[str, Any]:
        """The trade's fills over its entry orders (the limit, and the market order that completed it): quantity, average
        price, notional and risk. A limit fill risks from the planned price, a market fill from its own price."""
        qty = value = risk = 0.0
        for o in self.store.orders(t["id"], "entry"):
            filled = o["filled_qty"] or 0.0
            if filled <= 0:
                continue
            price = o["avg_price"] or t["entry_ref"]
            qty += filled
            value += filled * price
            risk += filled * abs((t["entry_ref"] if o["type"] == "LIMIT" else price) - t["stop"])
        return {"qty": round(qty, 12), "entry_fill": value / qty if qty else None, "notional": value, "risk_usd": risk}

    def _apply_entry(self, env: str, ex: Any, t: sqlite3.Row, order: sqlite3.Row, st: OrderState) -> None:
        """Record an entry order's fills; protect every new fill at once."""
        before = self.store.order_by_client(order["client_id"])["filled_qty"] or 0.0
        self.store.update_order(order["id"], exchange_id=st.exchange_id or order["exchange_id"], status=st.status,
                                filled_qty=st.filled_qty, avg_price=st.avg_price)
        new = round(st.filled_qty - before, 12)
        if new <= 0:
            return
        t = self.store.trade(t["id"])
        self.store.update_trade(t["id"], remaining=(t["remaining"] or 0.0) + new, **self._entry_totals(t))
        self._protect(env, ex, self.store.trade(t["id"]), new)

    def _entry_done(self, env: str, ex: Any, t: sqlite3.Row, why: str | None = None) -> None:
        """The entry is finished: the trade is open (whatever filled) or was not filled. `why`: why the part the limit
        did not fill was not completed at market (live.chase)."""
        t = self.store.trade(t["id"])
        if t["status"] != "entering":
            return  # already settled (a protective close finished it while the order still worked)
        if not t["qty"]:
            self.store.update_trade(t["id"], status="not_filled",
                                    reason="the limit did not fill in its minute" + (f": {why}" if why else ""))
            self._tell(messages.not_filled(env_name(env), t, why or "the price did not trade at it in the entry minute"))
            return
        for entry in self.store.orders(t["id"], "entry"):
            self._order_fee(ex, entry)
        if why and (t["qty"] or 0) < (t["qty_planned"] or 0):
            self.store.update_trade(t["id"], notes=((t["notes"] + "; ") if t["notes"] else "")
                                    + f"the rest was not completed at market: {why}")
        self.store.update_trade(t["id"], status="open")
        if (t["remaining"] or 0) <= 0:  # already closed again (a protective close while the order still worked)
            self._finish(env, ex, self.store.trade(t["id"]))
            return
        stops = [o for o in self.store.orders(t["id"], "stop") if o["status"] in WORKING]
        targets = [o for o in self.store.orders(t["id"], "target") if o["status"] in WORKING]
        t = self.store.trade(t["id"])
        self._tell(messages.opened(env_name(env), t, stops_ok=bool(stops), targets_ok=bool(targets),
                                   fill=self._fill_story(t, why)), card=self._card_args(t))

    def _fill_story(self, t: sqlite3.Row, why: str | None) -> str | None:
        """How the entry filled when it was not simply the limit (for the opened message): completed at market
        (live.chase), or only partly."""
        sign = 1 if t["side"] == "long" else -1
        unit = abs(t["entry_ref"] - t["stop"]) or 1.0
        lines = []
        for o in self.store.orders(t["id"], "entry")[1:]:
            if o["type"] == "MARKET" and (o["filled_qty"] or 0) > 0:
                worse = sign * ((o["avg_price"] or t["entry_ref"]) - t["entry_ref"]) / unit
                lines.append(f"The limit {_price(t['entry_ref'])} did not fill in time: {o['filled_qty']:g} "
                             f"{'bought' if sign > 0 else 'sold'} at market at {_price(o['avg_price'])}, "
                             f"{abs(worse):.2f}R {'worse' if worse > 0 else 'better'} (the same SL, TP and risk)")
        if t["qty_planned"] and t["qty"] < t["qty_planned"] * 0.999:
            lines.append(f"Filled {t['qty']:g} of {t['qty_planned']:g} ({t['qty'] / t['qty_planned']:.0%})"
                         + (f": {why}" if why else ""))
        return "\n".join(lines) or None

    def _card_args(self, t: sqlite3.Row | None) -> dict[str, Any] | None:
        """What a live trade's signal card needs (setups/card.py, as the engine makes it); None without a stop."""
        if t is None:
            return None
        plan = messages.context(t).get("plan") or {}
        ref = t["entry_ref"] or plan.get("order_price")
        if not ref or t["stop"] is None:
            return None
        return {"baseline_id": t["variant_id"], "coin": t["symbol"], "side": t["side"], "quality": t["quality"],
                "stop_pct": abs(ref - t["stop"]) / ref * 100, "btc_change": plan.get("btc_change"), "taken": True,
                "reason": None, "at": t["entry_time"]}

    # ---- protection ------------------------------------------------------------------------------
    def _protect(self, env: str, ex: Any, t: sqlite3.Row, qty: float) -> None:
        """A stop (algo STOP_MARKET) and a target (reduce-only limit) for `qty` just filled. A stop Binance does not
        take closes that quantity at market at once."""
        symbol = self._symbol_id(ex, t["symbol"])
        r = ex.rules(symbol)
        sign = 1 if t["side"] == "long" else -1
        exit_side = "sell" if sign > 0 else "buy"
        leg = 1 + len({o["leg"] for o in self.store.orders(t["id"], "stop")})
        stop_px = round_step(current_stop(t), r.tick, up=sign > 0)  # toward the entry: never later than planned
        target_px = round_step(t["target"], r.tick, up=sign < 0)  # toward the entry: it fills wherever the plan's would
        placed, last_error = False, None
        for attempt in range(3):
            if attempt:
                time.sleep(RETRY_S)  # Binance may not show the new position for a moment
            cid = client_id(env, t["id"], "stop", self.store.next_n(t["id"]))
            oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="stop", leg=leg, client_id=cid, kind="algo",
                                          symbol=symbol, side=exit_side, type="STOP_MARKET", qty=qty,
                                          trigger_price=stop_px, reduce_only=1, status="sending")
            try:
                st = ex.place_stop(symbol, exit_side, qty, stop_px, cid)
            except Rejected as exc:
                self.store.update_order(oid, status="rejected", error=describe(exc))
                last_error = describe(exc)
                if exc.code == IMMEDIATE_TRIGGER:
                    self._close_qty(env, ex, t, qty, "protective close",
                                    f"the price was already beyond the stop {_price(stop_px)} when the entry filled")
                    return
                continue
            except Unreachable as exc:
                found = self._safe(lambda: ex.get_algo(cid))
                if found is not None:
                    self.store.update_order(oid, exchange_id=found.exchange_id, status=found.status)
                    placed = True
                    break
                self.store.update_order(oid, status="rejected", error=describe(exc))
                last_error = describe(exc)
                continue
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status)
            placed = True
            break
        if not placed:
            self._close_qty(env, ex, t, qty, "protective close", f"Binance did not take the stop ({last_error})")
            self._problem(f"stop:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: the stop could not be placed "
                                                   f"({last_error}); the position was closed at market.")
            return
        for attempt in range(3):
            if attempt:
                time.sleep(RETRY_S)
            cid = client_id(env, t["id"], "target", self.store.next_n(t["id"]))
            oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="target", leg=leg, client_id=cid,
                                          kind="order", symbol=symbol, side=exit_side, type="LIMIT", qty=qty,
                                          price=target_px, reduce_only=1, status="sending")
            try:
                st = ex.place_order(symbol, exit_side, "LIMIT", qty, cid, price=target_px, reduce_only=True)
            except (Rejected, Unreachable) as exc:
                found = self._safe(lambda: ex.get_order(symbol, cid)) if isinstance(exc, Unreachable) else None
                if found is not None:
                    self.store.update_order(oid, exchange_id=found.exchange_id, status=found.status,
                                            filled_qty=found.filled_qty, avg_price=found.avg_price)
                    return
                self.store.update_order(oid, status="rejected", error=describe(exc))
                last_error = describe(exc)
                continue
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status, filled_qty=st.filled_qty,
                                    avg_price=st.avg_price)
            return
        self.store.update_trade(t["id"], notes=((t["notes"] + "; ") if t["notes"] else "")
                                + f"no take-profit order ({last_error}): the trader closes at the target itself")
        self._problem(f"target:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: Binance did not take the take-profit "
                                                 f"({last_error}); the trader watches the target itself.")

    @staticmethod
    def _safe(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ExchangeError:
            return None

    # ---- open trades -----------------------------------------------------------------------------
    def _manage_open(self, env: str, ex: Any, now: int) -> None:
        trades = [t for t in self.store.trades(env) if (t["qty"] or 0) > 0]
        by_symbol: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for t in trades:
            by_symbol[self._symbol_id(ex, t["symbol"])].append(t)
        for symbol, group in by_symbol.items():
            orders = {o.client_id: o for o in ex.open_orders(symbol)}
            algos = {o.client_id: o for o in ex.open_algos(symbol)}
            for t in group:
                self._follow(env, ex, t, symbol, orders, algos, now)

    def _follow(self, env: str, ex: Any, t: sqlite3.Row, symbol: str, orders: dict[str, OrderState],
                algos: dict[str, OrderState], now: int) -> None:
        """Bring one open trade's protection up to date: closed legs, partial targets, lost orders, the time limit."""
        legs: dict[int, dict[str, sqlite3.Row]] = defaultdict(dict)
        for o in self.store.orders(t["id"]):
            if o["role"] in ("stop", "target") and o["status"] in WORKING:
                legs[o["leg"]][o["role"]] = o
        for leg, pair in sorted(legs.items()):
            stop, target = pair.get("stop"), pair.get("target")
            stop_state = algos.get(stop["client_id"]) if stop else None
            if stop is not None and stop_state is None:
                stop_state = ex.get_algo(stop["client_id"])
            target_state = orders.get(target["client_id"]) if target else None
            if target is not None and target_state is None:
                target_state = ex.get_order(symbol, target["client_id"])
            if stop is not None and stop_state is not None and stop_state.status == "triggered":
                self._stop_hit(env, ex, t, stop, stop_state, target, target_state)
            elif target is not None and target_state is not None and target_state.status == "filled":
                self._target_hit(env, ex, t, target, target_state, stop)
            else:
                if target is not None and target_state is not None:
                    self.store.update_order(target["id"], status=target_state.status,
                                            filled_qty=target_state.filled_qty, avg_price=target_state.avg_price)
                    if target_state.filled_qty > (target["filled_qty"] or 0) and stop is not None:
                        self._shrink_stop(env, ex, t, stop, target["qty"] - target_state.filled_qty)
                    self._target_moved(env, ex, t, target, target_state)
                if stop is not None and (stop_state is None or stop_state.status in ("canceled", "expired", "rejected")):
                    self.store.update_order(stop["id"], status=stop_state.status if stop_state else "unknown")
                    self._replace_stop(env, ex, t, stop, target_state)
                if target is not None and target_state is not None and target_state.status in ("canceled", "expired",
                                                                                                "rejected"):
                    if target_state.status == "canceled":  # not by the trader: it marks its own cancels first
                        self._target_cancelled(env, t, target, [*orders.values(), *algos.values()])
                    else:
                        self._replace_target(env, ex, t, target)
            t = self.store.trade(t["id"])
        t = self.store.trade(t["id"])
        if t["status"] in ACTIVE and (t["remaining"] or 0) > 0:
            if now - self._no_position.get(t["id"], -NO_POSITION_WAIT_MS) < NO_POSITION_WAIT_MS:
                return  # Binance had no position to close a moment ago: the reconciliation looks at it first
            user = self.store.context(t).get("user_tp")
            if user is not None and user.get("price") is None:  # the user's own take-profit may come a moment later
                theirs = self._their_target(t, [*orders.values(), *algos.values()])
                if theirs is not None:
                    self._keep_user_target(env, t, theirs.price, theirs.client_id, None)
            self._watch_target(env, ex, t)
            hours = self.settings.live.max_hold_hours  # 72 = the demo's limit; None = no limit
            if hours and now - t["entry_time"] >= hours * 3_600_000:
                self._exit_trade(env, ex, t, "timeout", f"open for {hours:g} hours")

    def _stop_hit(self, env: str, ex: Any, t: sqlite3.Row, stop: sqlite3.Row, st: OrderState,
                  target: sqlite3.Row | None, target_state: OrderState | None) -> None:
        """The leg's stop triggered: the market order it became closed what the target had not."""
        fills: list[Fill] = []
        for attempt in range(6):  # the market order's fills, read again for a moment if not there yet
            if attempt:
                time.sleep(RETRY_S)
            if st.actual_order_id:
                fills = self._safe(lambda: ex.fills(stop["symbol"], st.actual_order_id)) or []
            if fills:
                break
        qty = sum(f.qty for f in fills) or st.filled_qty or stop["qty"]
        price = ((sum(f.price * f.qty for f in fills) / sum(f.qty for f in fills)) if fills else
                 st.avg_price or stop["trigger_price"])
        self.store.update_order(stop["id"], status="triggered", actual_order_id=st.actual_order_id, filled_qty=qty,
                                avg_price=price, fee_usd=self._fees_usd(ex, fills) if fills else None,
                                error=None if fills or st.avg_price else "fill price not read: the trigger price is used")
        done_by_target = 0.0
        if target is not None:
            final = self._cancel(ex, target)
            target_state = final or target_state
            filled = target_state.filled_qty if target_state else (target["filled_qty"] or 0.0)
            if filled > 0:  # part of the leg went at the target first
                done_by_target = self._target_fills(ex, target, target_state, filled)
        self._leg_closed(env, ex, t, qty + done_by_target, "stop" if not done_by_target else "target + stop",
                         max((f.time for f in fills), default=0) or None)

    def _target_hit(self, env: str, ex: Any, t: sqlite3.Row, target: sqlite3.Row, st: OrderState,
                    stop: sqlite3.Row | None) -> None:
        """The leg's take-profit filled completely: its stop is cancelled."""
        if stop is not None:
            final = self._cancel(ex, stop)
            if final is not None and final.status == "triggered":
                self._problem(f"both:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: the take-profit filled and the "
                                                       "stop triggered too (a fast move); check the position on Binance.")
        qty = self._target_fills(ex, target, st, st.filled_qty)
        self.store.update_order(target["id"], status="filled")
        fills = self._safe(lambda: ex.fills(target["symbol"], st.exchange_id or target["exchange_id"])) or []
        self._leg_closed(env, ex, t, qty, "target", max((f.time for f in fills), default=0) or None)

    def _target_fills(self, ex: Any, target: sqlite3.Row, st: OrderState | None, filled: float) -> float:
        """Record what a take-profit order filled (quantity, price, fee); returns the quantity."""
        oid = (st.exchange_id if st else None) or target["exchange_id"]
        fills = (self._safe(lambda: ex.fills(target["symbol"], oid)) or []) if oid else []
        qty = sum(f.qty for f in fills) or filled
        avg = ((sum(f.price * f.qty for f in fills) / sum(f.qty for f in fills)) if fills else
               (st.avg_price if st else None) or target["price"])
        self.store.update_order(target["id"], filled_qty=qty, avg_price=avg,
                                fee_usd=self._fees_usd(ex, fills) if fills else None)
        return qty

    def _cancel(self, ex: Any, order: sqlite3.Row) -> OrderState | None:
        """Cancel one of our orders (it is marked first, so the follow-up never mistakes it for Binance's). Returns
        Binance's final state when it tells something to count: an order cancelled with part filled, or one that was
        no longer open because it had just filled or triggered."""
        self.store.update_order(order["id"], status="canceled")
        try:
            if order["kind"] == "algo":
                if ex.cancel_algo(order["client_id"]):
                    return None  # cancelled while it waited: nothing happened
                return ex.get_algo(order["client_id"])
            st = ex.cancel_order(order["symbol"], order["client_id"])
            return st if st is not None else ex.get_order(order["symbol"], order["client_id"])
        except ExchangeError as exc:
            log.warning("live: cancelling %s failed: %s", order["client_id"], describe(exc))
            return None

    def _shrink_stop(self, env: str, ex: Any, t: sqlite3.Row, stop: sqlite3.Row, qty: float) -> None:
        """Part of a leg's target filled: its stop must only cover what is left (two trades share one position)."""
        if qty <= 0 or abs(qty - stop["qty"]) < 1e-12:
            return
        final = self._cancel(ex, stop)
        if final is not None and final.status == "triggered":
            self._stop_hit(env, ex, t, stop, final, None, None)  # it fired in the meantime: no new stop
            return
        self._place_stop_for(env, ex, t, stop["leg"], qty)

    def _replace_stop(self, env: str, ex: Any, t: sqlite3.Row, stop: sqlite3.Row, target_state: OrderState | None) -> None:
        """A stop that disappeared without triggering (cancelled by someone else) is placed again at once."""
        left = stop["qty"] - (target_state.filled_qty if target_state else 0.0)
        if left > 0:
            self._problem(f"lost-stop:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: the stop order was gone from "
                                                        "Binance; it was placed again.")
            self._place_stop_for(env, ex, t, stop["leg"], left)

    def _target_moved(self, env: str, ex: Any, t: sqlite3.Row, target: sqlite3.Row, st: OrderState) -> None:
        """The user moved the take-profit on Binance (the same order at a new price): the agent keeps the user's price
        (the user's choice, 2026-12-03)."""
        if st.price is None or target["price"] is None or st.status not in ("new", "partially_filled"):
            return
        if abs(st.price - target["price"]) <= ex.rules(self._symbol_id(ex, t["symbol"])).tick / 2:
            return
        self.store.update_order(target["id"], price=st.price)
        self._keep_user_target(env, t, st.price, target["client_id"],
                               f"you moved the take-profit on Binance from {_price(target['price'])} to {_price(st.price)}")

    def _target_cancelled(self, env: str, t: sqlite3.Row, target: sqlite3.Row, open_orders: list[OrderState]) -> None:
        """The take-profit was cancelled on Binance, not by the agent: the user removed it or put their own instead.
        The agent keeps the user's choice and does not put its own back (2026-12-02 19:27 it did, within a second)."""
        self.store.update_order(target["id"], error="cancelled on Binance, not by the agent: not put back")
        theirs = self._their_target(t, open_orders)
        if theirs is not None:
            what = f"you replaced the take-profit on Binance: {_price(target['price'])} -> {_price(theirs.price)}"
            self._keep_user_target(env, t, theirs.price, theirs.client_id, what)
        else:
            self._keep_user_target(env, t, None, None, f"the take-profit {_price(target['price'])} was cancelled on "
                                                        "Binance (no other take-profit seen yet)")

    @staticmethod
    def _their_target(t: sqlite3.Row, open_orders: list[OrderState]) -> OrderState | None:
        """The nearest order on the coin that is not the agent's, closes the trade's side and is on its profit side."""
        sign = 1 if t["side"] == "long" else -1
        entry = t["entry_fill"] or t["entry_ref"]
        theirs = [o for o in open_orders if not o.client_id.startswith(PREFIX) and o.price and entry
                  and o.side == ("sell" if sign > 0 else "buy") and sign * (o.price - entry) > 0]
        return min(theirs, key=lambda o: sign * (o.price - entry)) if theirs else None

    def _keep_user_target(self, env: str, t: sqlite3.Row, price: float | None, order: str | None,
                          what: str | None) -> None:
        """Record the user's take-profit (price None: none) in the trade's context; `what` goes to the phone."""
        t = self.store.trade(t["id"])
        ctx = self.store.context(t)
        ctx["user_tp"] = {"at": self.now_ms(), "price": price, "order": order, "planned": t["target"]}
        self.store.update_trade(t["id"], context_json=json.dumps(ctx, sort_keys=True))
        if what:
            self._tell(f"{env_name(env)} {t['symbol']} {t['timeframe']} {t['side']}: {what}. The agent keeps your "
                       "choice and does not put its own take-profit back; its stop stays.")

    def _replace_target(self, env: str, ex: Any, t: sqlite3.Row, target: sqlite3.Row) -> None:
        left = target["qty"] - (target["filled_qty"] or 0.0)
        if left <= 0:
            return
        symbol = target["symbol"]
        cid = client_id(env, t["id"], "target", self.store.next_n(t["id"]))
        oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="target", leg=target["leg"], client_id=cid,
                                      kind="order", symbol=symbol, side=target["side"], type="LIMIT", qty=left,
                                      price=target["price"], reduce_only=1, status="sending")
        try:
            st = ex.place_order(symbol, target["side"], "LIMIT", left, cid, price=target["price"], reduce_only=True)
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status)
        except ExchangeError as exc:
            self.store.update_order(oid, status="rejected", error=describe(exc))

    def _place_stop_for(self, env: str, ex: Any, t: sqlite3.Row, leg: int, qty: float) -> None:
        symbol = self._symbol_id(ex, t["symbol"])
        sign = 1 if t["side"] == "long" else -1
        stop_px = round_step(current_stop(t), ex.rules(symbol).tick, up=sign > 0)
        cid = client_id(env, t["id"], "stop", self.store.next_n(t["id"]))
        oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="stop", leg=leg, client_id=cid, kind="algo",
                                      symbol=symbol, side="sell" if sign > 0 else "buy", type="STOP_MARKET", qty=qty,
                                      trigger_price=stop_px, reduce_only=1, status="sending")
        try:
            st = ex.place_stop(symbol, "sell" if sign > 0 else "buy", qty, stop_px, cid)
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status)
        except Rejected as exc:
            self.store.update_order(oid, status="rejected", error=describe(exc))
            self._close_qty(env, ex, t, qty, "protective close", f"the stop could not be placed again ({describe(exc)})")

    def _watch_target(self, env: str, ex: Any, t: sqlite3.Row) -> None:
        """A trade without a working take-profit order (Binance refused it) is closed by the trader at the target."""
        if any(o["status"] in WORKING for o in self.store.orders(t["id"], "target")):
            return
        if "user_tp" in self.store.context(t):
            return  # the user's take-profit on Binance (or their choice of none) decides, not the agent's target
        price = self._safe(lambda: ex.price(self._symbol_id(ex, t["symbol"])))
        sign = 1 if t["side"] == "long" else -1
        if price is not None and sign * (price - t["target"]) >= 0:
            self._exit_trade(env, ex, t, "target", "the price reached the target (no take-profit order on Binance)")

    def _leg_closed(self, env: str, ex: Any, t: sqlite3.Row, qty: float, reason: str, at: int | None = None) -> None:
        """`qty` of the trade closed (at Binance's fill time `at`); the trade is finished when nothing is left."""
        t = self.store.trade(t["id"])
        remaining = max(0.0, round((t["remaining"] or 0.0) - qty, 12))
        reasons = set(filter(None, (t["exit_reason"] or "").split(" + "))) | set(reason.split(" + "))
        exit_time = max(t["exit_time"] or 0, at or wall_ms())
        self.store.update_trade(t["id"], remaining=remaining, exit_reason=" + ".join(sorted(reasons)), exit_time=exit_time)
        if remaining <= 1e-12 and not any(o["status"] in WORKING and o["role"] == "entry"
                                           for o in self.store.orders(t["id"])):
            self._finish(env, ex, self.store.trade(t["id"]))

    def _close_qty(self, env: str, ex: Any, t: sqlite3.Row, qty: float, reason: str, why: str) -> None:
        """Close `qty` of the trade at market (reduce-only)."""
        symbol = self._symbol_id(ex, t["symbol"])
        side = "sell" if t["side"] == "long" else "buy"
        cid = client_id(env, t["id"], "exit", self.store.next_n(t["id"]))
        oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="exit", client_id=cid, kind="order",
                                      symbol=symbol, side=side, type="MARKET", qty=qty, reduce_only=1, status="sending")
        try:
            st = ex.place_order(symbol, side, "MARKET", qty, cid, reduce_only=True)
        except ExchangeError as exc:
            self.store.update_order(oid, status="rejected", error=describe(exc))
            if isinstance(exc, Rejected) and exc.code == REDUCE_ONLY_REJECTED:  # Binance holds nothing to close
                self._closed_outside(env, ex, symbol)
                if self.store.trade(t["id"])["status"] not in ACTIVE:
                    return
                self._no_position[t["id"]] = self.now_ms()  # not again every few seconds (2026-12-03: 700 tries)
            self._problem(f"close:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: closing at market failed "
                                                    f"({describe(exc)}). Check the position on Binance now.")
            return
        st, fills = self._settled(ex, symbol, cid, st)
        filled = sum(f.qty for f in fills) or st.filled_qty
        avg = (sum(f.price * f.qty for f in fills) / sum(f.qty for f in fills)) if fills else st.avg_price
        self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status, filled_qty=filled, avg_price=avg,
                                fee_usd=self._fees_usd(ex, fills) if fills else None)
        self._event("WARNING" if reason == "protective close" else "INFO", f"{env_name(env)} {t['symbol']} {reason}: {why}")
        if not filled:
            self._problem(f"close:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: the market close shows no fill yet "
                                                    "(it is checked again); look at the position on Binance.")
            return
        self._leg_closed(env, ex, t, filled, reason, max((f.time for f in fills), default=0) or None)

    def _settled(self, ex: Any, symbol: str, cid: str, st: OrderState) -> tuple[OrderState, list[Fill]]:
        """A market order's final state and fills. Binance's first answer may not show the fill or its average price
        yet (Binance Demo answered "filled at 0"), so the order and its fills are read again for a few seconds."""
        fills: list[Fill] = []
        for attempt in range(8):
            if attempt:
                time.sleep(RETRY_S)
                st = self._safe(lambda: ex.get_order(symbol, cid)) or st
            if st.exchange_id and st.status in ("filled", "partially_filled", "expired", "canceled"):
                fills = self._safe(lambda: ex.fills(symbol, st.exchange_id)) or []
                got = sum(f.qty for f in fills)
                if st.status == "filled" and fills and abs(got - st.filled_qty) < 1e-9:
                    break
                if st.status in ("expired", "canceled") and got >= st.filled_qty - 1e-9:
                    break
        return st, fills

    def _exit_trade(self, env: str, ex: Any, t: sqlite3.Row, reason: str, why: str) -> None:
        """Cancel the trade's orders and close what is left at market. Whatever filled or triggered in the meantime
        is counted first, so the market close takes exactly what is still open."""
        for o in self.store.orders(t["id"], "entry"):
            if o["status"] in WORKING:  # a working entry first: cancelled, then its last fills counted
                final = self._cancel(ex, o)
                if final is not None:
                    new = round(final.filled_qty - (o["filled_qty"] or 0.0), 12)
                    self.store.update_order(o["id"], filled_qty=final.filled_qty, avg_price=final.avg_price)
                    if new > 0:
                        self.store.update_trade(t["id"], remaining=(t["remaining"] or 0.0) + new, **self._entry_totals(t))
                t = self.store.trade(t["id"])
        self._settle_orders(env, ex, t)
        t = self.store.trade(t["id"])
        if t["status"] == "closed":
            return
        if not t["qty"]:
            self.store.update_trade(t["id"], status="not_filled", reason=f"{reason} before the entry filled")
        elif (t["remaining"] or 0) > 0:
            self._close_qty(env, ex, t, t["remaining"], reason, why)
        else:
            self._finish(env, ex, t)

    def _settle_orders(self, env: str, ex: Any, t: sqlite3.Row) -> None:
        """Cancel the trade's working stops and take-profits, counting first what they did on Binance in the meantime
        (a stop that triggered, a take-profit that filled)."""
        for o in self.store.orders(t["id"]):
            if o["status"] in WORKING and o["role"] in ("stop", "target"):
                final = self._cancel(ex, o)
                if final is None:
                    continue
                if o["kind"] == "algo" and final.status == "triggered":
                    self._stop_hit(env, ex, t, o, final, None, None)
                elif o["kind"] == "order" and final.filled_qty > 0:
                    self._leg_closed(env, ex, t, self._target_fills(ex, o, final, final.filled_qty), "target")
                t = self.store.trade(t["id"])

    def _closed_outside(self, env: str, ex: Any, symbol: str) -> bool:
        """Binance holds nothing on `symbol` while the records still have open trades on it: the position was closed
        on Binance, not by the agent (the user in the app, a liquidation). The trades' own stops and take-profits are
        settled first, so their fills are never taken for someone else's; then the newest fills of other orders on
        the closing side close the trades in the records, oldest trade first, with Binance's prices and fees.
        Returns True when the records changed. 2026-12-03: the user closed the ETH short in the app and the
        trader tried to close it again every few seconds for 40 minutes."""
        def open_trades() -> list[sqlite3.Row]:
            return [t for t in self.store.trades(env) if self._symbol_id(ex, t["symbol"]) == symbol
                    and (t["remaining"] or 0) > 0]

        trades = open_trades()
        step = ex.rules(symbol).step
        if not trades or len({t["side"] for t in trades}) != 1 or any(
                o["status"] in WORKING for t in trades for o in self.store.orders(t["id"], "entry")):
            return False  # nothing open, both sides (never in one-way mode), or an entry still filling
        held = self._safe(ex.positions)
        if held is None or any(p.symbol == symbol and abs(p.amount) > step / 2 for p in held):
            return False  # still held, in part: the reconciliation reports the difference
        for t in trades:
            self._settle_orders(env, ex, t)
        trades = open_trades()
        if not trades:
            return True  # the agent's own stop or take-profit had closed it
        ours = {str(x) for o in self.conn.execute("SELECT exchange_id, actual_order_id FROM live_orders WHERE symbol = ?",
                                                    (symbol,)) for x in o if x}
        exit_side = "sell" if trades[0]["side"] == "long" else "buy"
        fills = self._safe(lambda: ex.trades_since(symbol, min(t["entry_time"] for t in trades), self.now_ms() + 60_000))
        outside = sorted((f for f in fills or [] if f.side == exit_side and f.order_id not in ours), key=lambda f: f.time)
        need = sum(t["remaining"] for t in trades)
        taken: list[Fill] = []
        for f in reversed(outside):  # the newest fills: they made the position flat
            if sum(x.qty for x in taken) >= need - step / 2:
                break
            taken.insert(0, f)
        if sum(f.qty for f in taken) < need - step / 2:
            log.warning("live %s: %s is flat on Binance but only %g of %g was closed by other orders", env, symbol,
                        sum(f.qty for f in taken), need)
            return False
        for t in trades:
            want, parts = t["remaining"], []
            while want > step / 2 and taken:
                f = taken[0]
                part = min(f.qty, want)
                parts.append(replace(f, qty=part, fee=f.fee * part / f.qty))
                want = round(want - part, 12)
                if part >= f.qty - 1e-12:
                    taken.pop(0)
                else:
                    taken[0] = replace(f, qty=f.qty - part, fee=f.fee * (f.qty - part) / f.qty)
            qty = sum(p.qty for p in parts)
            avg = sum(p.price * p.qty for p in parts) / qty
            self.store.insert_order(env=env, live_trade_id=t["id"], role="exit",
                                    client_id=f"{t['id']}-outside-{parts[-1].order_id}", exchange_id=parts[-1].order_id,
                                    kind="order", symbol=symbol, side=exit_side, type="MARKET", qty=qty, reduce_only=0,
                                    status="filled", filled_qty=qty, avg_price=avg, fee_usd=self._fees_usd(ex, parts),
                                    error="closed on Binance, not by the agent")
            self._event("WARNING", f"{env_name(env)} {t['symbol']}: the position was closed on Binance, not by the "
                                   f"agent ({qty:g} at {_price(avg)}); the records follow Binance's fills.")
            self._no_position.pop(t["id"], None)
            self._leg_closed(env, ex, t, qty, "manual", max(p.time for p in parts))
        return True

    def _finish(self, env: str, ex: Any, t: sqlite3.Row) -> None:
        """The trade is flat: net PnL from Binance's fills and fees, the funding it paid, R and the balance."""
        for o in self.store.orders(t["id"]):
            if o["status"] in WORKING and o["role"] in ("stop", "target"):
                self._cancel(ex, o)
        sign = 1 if t["side"] == "long" else -1
        exits = [o for o in self.store.orders(t["id"]) if o["role"] in ("stop", "target", "exit")
                 and (o["filled_qty"] or 0) > 0 and o["status"] in ("filled", "triggered", "partially_filled", "canceled")]
        qty_out = sum(o["filled_qty"] for o in exits)
        gross = sum(sign * ((o["avg_price"] or t["entry_fill"]) - t["entry_fill"]) * o["filled_qty"] for o in exits)
        entry = self.store.orders(t["id"], "entry")
        fees = sum(self._order_fee(ex, o) for o in entry) + sum(self._order_fee(ex, o) for o in exits)
        exit_time = t["exit_time"] or max((o["updated_at"] for o in exits), default=wall_ms())
        funding = self._funding(ex, t, exit_time)
        pnl = gross - fees - funding
        exit_fill = sum((o["avg_price"] or 0) * o["filled_qty"] for o in exits) / qty_out if qty_out else None
        account = self._safe(ex.account)
        risk = t["risk_usd"] or (t["qty"] * abs(t["entry_ref"] - t["stop"]))
        self.store.update_trade(t["id"], status="closed", remaining=0.0, exit_time=exit_time, exit_fill=exit_fill,
                                pnl_usd=pnl, fees_usd=fees, funding_usd=funding, r_net=pnl / risk if risk else None,
                                balance_after=account.wallet if account else None)
        if account is not None:
            self.store.save_state(env, wallet=account.wallet, equity=account.equity, available=account.available)
        totals = self.conn.execute("SELECT count(*), coalesce(sum(pnl_usd > 0), 0), coalesce(sum(pnl_usd), 0)"
                                   " FROM live_trades WHERE env = ? AND status = 'closed'", (env,)).fetchone()
        self._tell(messages.closed(env_name(env), self.store.trade(t["id"]), balance=account.wallet if account else None,
                                   totals=(totals[0], totals[1], totals[2]),
                                   who="Live" if env == "live" else "Binance Demo"),
                   tags=messages.result_tags("moneybag" if env == "live" else "test_tube", pnl))

    def _funding(self, ex: Any, t: sqlite3.Row, exit_time: int) -> float:
        """Funding the trade paid (positive) or received: Binance's funding income on the coin while it was open,
        shared by quantity with the other live trades on the coin open at the same funding times."""
        symbol = self._symbol_id(ex, t["symbol"])
        rows = self._safe(lambda: ex.funding(symbol, t["entry_time"], exit_time)) or []
        total = 0.0
        for at, income in rows:
            others = self.conn.execute(
                "SELECT coalesce(sum(qty), 0) FROM live_trades WHERE env = ? AND symbol = ? AND id != ? AND qty > 0"
                " AND entry_time <= ? AND (exit_time IS NULL OR exit_time >= ?)",
                (t["env"], t["symbol"], t["id"], at, at)).fetchone()[0]
            share = t["qty"] / (t["qty"] + others) if t["qty"] else 0.0
            total -= income * share
        return total

    def _order_fee(self, ex: Any, order: sqlite3.Row) -> float:
        """The order's commission in USDT, read from Binance's fills once and kept."""
        if order["fee_usd"] is not None or not (order["filled_qty"] or 0) or not order["exchange_id"]:
            return order["fee_usd"] or 0.0
        oid = order["actual_order_id"] if order["kind"] == "algo" else order["exchange_id"]
        fills = self._safe(lambda: ex.fills(order["symbol"], oid)) if oid else None
        if fills is None:
            return 0.0  # not readable now: the next look tries again
        fee = self._fees_usd(ex, fills)
        self.store.update_order(order["id"], fee_usd=fee)
        return fee

    def _fees_usd(self, ex: Any, fills: list[Fill]) -> float:
        """The fills' commissions in USDT (BNB commissions at BNB's price)."""
        total, bnb = 0.0, None
        for f in fills:
            if f.fee_asset in ("USDT", "USDC", "BUSD"):
                total += f.fee
            elif f.fee_asset == "BNB":
                bnb = bnb if bnb is not None else (self._safe(lambda: ex.price("BNBUSDT")) or 0.0)
                total += f.fee * bnb
        return total

    # ---- reconciliation --------------------------------------------------------------------------
    def _reconcile(self, env: str, ex: Any, now: int) -> None:
        """Binance's positions and our orders against the records (docs/phases/phase-6-live-trading.md §6)."""
        active = self.store.trades(env)
        if any((t["qty"] or 0) > 0 for t in active):
            self._manage_open(env, ex, now)  # closings first, so the comparison sees the newest state
            active = self.store.trades(env)
        coins: dict[str, str] = {}
        for coin in self.settings.live_account.symbols or list(self.settings.exchange.symbols):
            coins[self._symbol_id(ex, coin)] = coin

        def expect(trades: list[sqlite3.Row]) -> dict[str, float]:
            out: dict[str, float] = defaultdict(float)
            for t in trades:
                sym = self._symbol_id(ex, t["symbol"])
                coins[sym] = t["symbol"]
                out[sym] += (1 if t["side"] == "long" else -1) * (t["remaining"] or 0.0)
            return out

        expected = expect(active)
        entering = {self._symbol_id(ex, t["symbol"]) for t in active if t["status"] == "entering"}
        check = self.store.state(env)["status"].get("check_running")
        if check and now - check.get("at", 0) < 10 * 60_000:  # tradeagent live check trades this coin right now
            entering.add(self._symbol_id(ex, check["coin"]))
        held = ex.positions()
        actual = {p.symbol: p.amount for p in held}
        before_suspect = self.store.state(env)["status"].get("suspect") or {}
        flat = [sym for sym, want in expected.items() if sym not in entering and coins.get(sym) in before_suspect
                and abs(want) > ex.rules(sym).step / 2 and abs(actual.get(sym, 0.0)) <= ex.rules(sym).step / 2]
        if flat and any([self._closed_outside(env, ex, sym) for sym in flat]):  # seen twice: closed on Binance
            active = self.store.trades(env)
            expected = expect(active)
            held = ex.positions()
            actual = {p.symbol: p.amount for p in held}
        account = self._safe(ex.account)
        if account is not None:
            self._roll_day(env, account, now)  # the wallet and equity for the dashboard and the daily loss stop
        found: dict[str, str] = {}
        for sym in set(expected) | set(actual):
            coin = coins.get(sym)
            if coin is None or sym in entering:
                continue  # another coin (not the agent's), or an entry order still filling (its check follows the fills)
            have, want = actual.get(sym, 0.0), expected.get(sym, 0.0)
            if abs(have - want) <= ex.rules(sym).step / 2:
                continue
            if want and not have:
                text = (f"Binance has no {coin} position, but the records expect {want:+g}: the trades closed without "
                        "the trader seeing it; check them on Binance")
            elif have and not want:
                text = (f"{MANUAL_PREFIX} {coin} position ({have:+g}) is open: the agent skips {coin} signals until it "
                        "is closed and never touches it")
            else:
                text = f"Binance's {coin} position is {have:+g}, the records expect {want:+g}"
            found[coin] = text
        status = self.store.state(env)["status"]
        before = status.get("blocked") or {}
        suspect = status.get("suspect") or {}
        # A difference counts only when the next reconciliation still sees it (a stop that just triggered is read a
        # few seconds later); until then the coin takes no new trade either.
        blocked = {coin: text for coin, text in found.items() if coin in suspect or coin in before}
        for coin, text in blocked.items():
            if before.get(coin) != text:
                if text.startswith(MANUAL_PREFIX):  # the user's own trade (no sub-account, 2026-11-27): a notice once
                    self._note(f"manual:{env}:{coin}", f"{env_name(env)}: {text}.")
                else:
                    self._problem(f"reconcile:{env}:{coin}",
                                  f"{env_name(env)}: {text}. No new {coin} trades until it matches.")
        for coin, text in before.items():
            if coin not in found:
                if MANUAL_PREFIX in text:
                    if self._notes.pop(f"manual:{env}:{coin}", None) is not None:
                        self._tell(f"{env_name(env)}: the manual {coin} position is closed; the agent trades {coin} again.")
                else:
                    self._solved(f"reconcile:{env}:{coin}", f"{env_name(env)}: {coin} matches Binance again.")
        positions = {coins[p.symbol]: {"amount": p.amount, "entry": p.entry_price, "unrealized": p.unrealized,
                                        "liquidation": p.liquidation, "mark": p.mark} for p in held if p.symbol in coins}
        self.store.save_state(env, status={"blocked": {**blocked, **{c: f"checking: {t}" for c, t in found.items()
                                                                       if c not in blocked}},
                                           "suspect": found, "reconciled_at": now, "positions": positions})
        self._orphans(env, ex, coins)
        for t in active:
            self._ensure_stop(env, ex, t, actual.get(self._symbol_id(ex, t["symbol"]), 0.0))

    def _orphans(self, env: str, ex: Any, coins: dict[str, str]) -> None:
        """Cancel orders with our prefix that belong to no working order of ours (left over from a crash)."""
        mine = f"{PREFIX}{'D' if env == 'demo' else 'L'}-"
        working = {o["client_id"] for o in self.store.working_orders(env)}
        for sym in coins:
            for o in ex.open_orders(sym):
                if o.client_id.startswith(mine) and o.client_id not in working:
                    self._safe(lambda: ex.cancel_order(sym, o.client_id))
                    self._event("WARNING", f"{env_name(env)}: cancelled an orphan order {o.client_id} on {sym}")
            for o in ex.open_algos(sym):
                if o.client_id.startswith(mine) and o.client_id not in working:
                    self._safe(lambda: ex.cancel_algo(o.client_id))
                    self._event("WARNING", f"{env_name(env)}: cancelled an orphan stop {o.client_id} on {sym}")

    def _ensure_stop(self, env: str, ex: Any, t: sqlite3.Row, held: float) -> None:
        """Every open quantity must be covered by a working stop; what is not gets one now. Not while Binance holds
        nothing on the trade's side (`held`, signed): there is nothing to protect, and the reconciliation reports it."""
        t = self.store.trade(t["id"])
        if t["status"] not in ACTIVE or (t["remaining"] or 0) <= 0:
            return
        if (1 if t["side"] == "long" else -1) * held <= ex.rules(self._symbol_id(ex, t["symbol"])).step / 2:
            return
        covered = sum(o["qty"] for o in self.store.orders(t["id"], "stop") if o["status"] in WORKING)
        missing = round(t["remaining"] - covered, 12)
        if missing > ex.rules(self._symbol_id(ex, t["symbol"])).step / 2:
            legs = [o["leg"] for o in self.store.orders(t["id"], "stop")]
            self._problem(f"unprotected:{env}:{t['id']}", f"{env_name(env)} {t['symbol']}: {missing:g} had no stop on "
                                                          "Binance; placing it now.")
            self._place_stop_for(env, ex, t, max(legs, default=0) + 1, missing)

    # ---- the user's requests from the dashboard ---------------------------------------------------
    def _commands(self, env: str, ex: Any, now: int) -> None:
        """Close one trade, or move its stop-loss or take-profit, as the user asked on the dashboard's Live page
        (2026-12-03). Each request is done once; its result, or why not, goes back to the dashboard."""
        for c in self.store.pending_commands(env):
            if now - c["created_at"] > COMMAND_MAX_AGE_MS:
                self.store.finish_command(c["id"], "failed", "not done: the agent did not see it in time; ask again")
                continue
            t = self.store.trade(c["live_trade_id"])
            if t is None or t["env"] != env or t["status"] not in ACTIVE:
                status, result = "failed", "the trade is no longer open"
            else:
                act = {"close": self._user_close, "stop": self._user_stop, "target": self._user_target}[c["action"]]
                try:
                    status, result = act(env, ex, t, c["price"])
                except ExchangeError as exc:  # not tried again by itself: the user sees it and asks again
                    status, result = "failed", f"Binance: {describe(exc)}"
            self.store.finish_command(c["id"], status, result)
            if status == "failed":
                self._event("WARNING", f"{env_name(env)}: the user's request ({c['action']} trade {c['live_trade_id']}) "
                                       f"was not done: {result}")

    def _user_close(self, env: str, ex: Any, t: sqlite3.Row, price: float | None) -> tuple[str, str]:
        """Close the trade at market (a working entry is cancelled first); the phone gets the usual closed message."""
        self._exit_trade(env, ex, t, "dashboard", "you closed it from the dashboard")
        t = self.store.trade(t["id"])
        if t["status"] == "not_filled":
            self.store.update_trade(t["id"], reason="cancelled by you from the dashboard before the entry filled")
            return "done", "the entry order was cancelled before it filled"
        if t["status"] in ACTIVE:
            return "failed", "Binance did not close it; check the position on Binance"
        return "done", f"closed at {_price(t['exit_fill'])}: {t['pnl_usd'] or 0:+.2f} USDT"

    def _user_stop(self, env: str, ex: Any, t: sqlite3.Row, price: float | None) -> tuple[str, str]:
        """The user's stop-loss: a new stop at their price for every leg first, then the old ones are cancelled, so the
        position is never without a stop. The agent keeps the user's price from then on (user_sl), also for a stop it
        has to place again."""
        symbol = self._symbol_id(ex, t["symbol"])
        sign = 1 if t["side"] == "long" else -1
        side = "sell" if sign > 0 else "buy"
        olds = [o for o in self.store.orders(t["id"], "stop") if o["status"] in WORKING]
        if not olds or not (t["remaining"] or 0) > 0:
            return "failed", "the trade has no stop-loss on Binance yet (its entry has not filled)"
        px = round_step(price, ex.rules(symbol).tick, up=sign > 0)
        now_px = ex.price(symbol)
        if not now_px:
            return "failed", "Binance did not give the price now; try again"
        if sign * (now_px - px) <= 0:
            return "failed", (f"the stop-loss must be {'below' if sign > 0 else 'above'} the price now "
                              f"({_price(now_px)}), or it would close the trade at once")
        was = current_stop(t)
        new: dict[int, sqlite3.Row] = {}  # old stop's id -> its replacement
        for o in olds:
            cid = client_id(env, t["id"], "stop", self.store.next_n(t["id"]))
            oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="stop", leg=o["leg"], client_id=cid,
                                          kind="algo", symbol=symbol, side=side, type="STOP_MARKET", qty=o["qty"],
                                          trigger_price=px, reduce_only=1, status="sending")
            try:
                st = ex.place_stop(symbol, side, o["qty"], px, cid)
            except ExchangeError as exc:
                found = self._safe(lambda: ex.get_algo(cid)) if isinstance(exc, Unreachable) else None
                if found is None:
                    self.store.update_order(oid, status="rejected", error=describe(exc))
                    for placed in new.values():  # the new ones placed so far go again; the old stops stay
                        self._cancel(ex, placed)
                    why = ("the price is already beyond it" if isinstance(exc, Rejected) and exc.code == IMMEDIATE_TRIGGER
                           else describe(exc))
                    return "failed", f"Binance did not take the new stop-loss ({why}); the old one {_price(was)} stays"
                st = found
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status)
            new[o["id"]] = self.store.order_by_client(cid)
        ctx = self.store.context(self.store.trade(t["id"]))
        ctx["user_sl"] = {"at": self.now_ms(), "price": px, "planned": t["stop"]}
        self.store.update_trade(t["id"], context_json=json.dumps(ctx, sort_keys=True))
        for o in olds:
            final = self._cancel(ex, o)
            if final is not None and final.status == "triggered":  # the old stop fired meanwhile: its leg is closed
                target = next((x for x in self.store.orders(t["id"], "target")
                               if x["leg"] == o["leg"] and x["status"] in WORKING), None)
                self._cancel(ex, new[o["id"]])
                self._stop_hit(env, ex, self.store.trade(t["id"]), o, final, target, None)
        t = self.store.trade(t["id"])
        if t["status"] not in ACTIVE:
            return "failed", "the old stop-loss triggered before it could be moved"
        entry = t["entry_fill"] or t["entry_ref"]
        risk = max(0.0, sign * (entry - px)) * (t["remaining"] or 0)
        self._tell(f"{env_name(env)} {t['symbol']} {t['timeframe']} {t['side']}: you moved the stop-loss from "
                   f"{_price(was)} to {_price(px)} in the dashboard; the agent keeps it. "
                   + (f"Risk now {risk:.2f} USDT (planned {t['risk_usd'] or 0:.2f})." if risk
                      else "It is at or beyond the entry now."))
        return "done", f"stop-loss {_price(was)} -> {_price(px)}"

    def _user_target(self, env: str, ex: Any, t: sqlite3.Row, price: float | None) -> tuple[str, str]:
        """The user's take-profit: the working take-profits are cancelled (what they filled meanwhile is counted) and
        new ones go at the user's price for what is left of each leg; a take-profit the user had put in the Binance app
        is replaced too. The agent keeps the user's price from then on (user_tp)."""
        symbol = self._symbol_id(ex, t["symbol"])
        r = ex.rules(symbol)
        sign = 1 if t["side"] == "long" else -1
        side = "sell" if sign > 0 else "buy"
        stops = [o for o in self.store.orders(t["id"], "stop") if o["status"] in WORKING]
        if not stops or not (t["remaining"] or 0) > 0:
            return "failed", "the trade has no position on Binance yet (its entry has not filled)"
        px = round_step(price, r.tick, up=sign < 0)
        now_px = ex.price(symbol)
        if not now_px:
            return "failed", "Binance did not give the price now; try again"
        if sign * (px - now_px) <= 0:
            return "failed", (f"the take-profit must be {'above' if sign > 0 else 'below'} the price now "
                              f"({_price(now_px)}); to take the profit now, close the trade")
        user = self.store.context(t).get("user_tp")
        was = _price(user["price"]) if user and user.get("price") else ("none" if user else _price(t["target"]))
        theirs = (user or {}).get("order")
        if theirs and not theirs.startswith(PREFIX):  # the user's own from the Binance app: this one replaces it
            if self._safe(lambda: ex.cancel_order(symbol, theirs)) is None:
                self._safe(lambda: ex.cancel_algo(theirs))
        olds = [o for o in self.store.orders(t["id"], "target") if o["status"] in WORKING]
        left: dict[int, float] = {}  # leg -> what its new take-profit covers
        for o in olds:
            final = self._cancel(ex, o)
            filled = final.filled_qty if final is not None else (o["filled_qty"] or 0.0)
            if final is not None and final.filled_qty > 0:
                self._leg_closed(env, ex, t, self._target_fills(ex, o, final, final.filled_qty), "target")
            left[o["leg"]] = round(o["qty"] - filled, 12)
        if not olds:  # none working (the user removed it, or Binance refused it): one for each leg's stop
            left = {s["leg"]: s["qty"] for s in stops}
        t = self.store.trade(t["id"])
        if t["status"] not in ACTIVE:
            return "failed", "the take-profit filled before it could be moved"
        placed, problem = None, None
        for leg, qty in sorted(left.items()):
            if qty <= r.step / 2:
                continue
            stop = next((s for s in stops if s["leg"] == leg), None)
            if stop is not None and qty < stop["qty"] - r.step / 2:  # part of the leg went at the old take-profit
                self._shrink_stop(env, ex, t, stop, qty)
            cid = client_id(env, t["id"], "target", self.store.next_n(t["id"]))
            oid = self.store.insert_order(env=env, live_trade_id=t["id"], role="target", leg=leg, client_id=cid,
                                          kind="order", symbol=symbol, side=side, type="LIMIT", qty=qty, price=px,
                                          reduce_only=1, status="sending")
            try:
                st = ex.place_order(symbol, side, "LIMIT", qty, cid, price=px, reduce_only=True)
            except ExchangeError as exc:
                found = self._safe(lambda: ex.get_order(symbol, cid)) if isinstance(exc, Unreachable) else None
                if found is None:
                    self.store.update_order(oid, status="rejected", error=describe(exc))
                    problem = describe(exc)
                    old = next((o for o in olds if o["leg"] == leg), None)
                    if old is not None:  # the old take-profit goes back for this leg
                        self._replace_target(env, ex, t, self.store.order_by_client(old["client_id"]))
                    continue
                st = found
            self.store.update_order(oid, exchange_id=st.exchange_id, status=st.status, filled_qty=st.filled_qty,
                                    avg_price=st.avg_price)
            placed = cid
        if problem:
            return "failed", f"Binance did not take the new take-profit ({problem}); the old one {was} stays"
        ctx = self.store.context(self.store.trade(t["id"]))
        ctx["user_tp"] = {"at": self.now_ms(), "price": px, "order": placed, "planned": t["target"], "by": "dashboard"}
        self.store.update_trade(t["id"], context_json=json.dumps(ctx, sort_keys=True))
        self._tell(f"{env_name(env)} {t['symbol']} {t['timeframe']} {t['side']}: you moved the take-profit from {was} to "
                   f"{_price(px)} in the dashboard; the agent keeps it.")
        return "done", f"take-profit {was} -> {_price(px)}"

    # ---- kill switch -----------------------------------------------------------------------------
    def _kill_switch(self, env: str, ex: Any, now: int) -> None:
        """close_all (from the audit log, so the demo account's own switch back to pause cannot hide it): cancel every
        order of ours and close every live position at market."""
        row = self.conn.execute("SELECT max(ts) FROM settings_audit WHERE key = 'kill_switch' AND new_json = '\"close_all\"'"
                                ).fetchone()
        requested = row[0] if row else None
        status = self.store.state(env)["status"]
        if not requested or requested <= status.get("kill_handled", 0):
            return
        if not status.get("kill_handled") and requested < (mode_since(self.conn) or 0):
            self.store.save_state(env, status={"kill_handled": requested})  # from before live trading started
            return
        closed, left = 0, []
        for t in self.store.trades(env):
            self._exit_trade(env, ex, t, "kill switch", "close all pressed in the dashboard")
            if self.store.trade(t["id"])["status"] in ACTIVE:  # 2026-12-03 it said "1 closed" for a close that failed
                left.append(t["symbol"])
            else:
                closed += 1
        coins = {self._symbol_id(ex, c): c for c in self.settings.exchange.symbols}
        self._orphans(env, ex, coins)
        self.store.save_state(env, status={"kill_handled": requested})
        self._tell(f"{env_name(env)} kill switch: {closed} trade(s) closed and their orders cancelled."
                   + (f" NOT closed: {', '.join(left)}; check Binance." if left else ""))

    # ---- the check against the shadow book --------------------------------------------------------
    def _shadow_check(self, now: int) -> None:
        """Every live decision against the shadow trade of the same signal, and every taken shadow signal against a
        live decision."""
        for t in self.conn.execute("SELECT * FROM live_trades WHERE trade_id IS NULL AND status != 'error'").fetchall():
            shadow = self.conn.execute(
                "SELECT * FROM trades WHERE book = 'exploration' AND variant_id = ? AND symbol = ? AND timeframe = ?"
                " AND side = ? AND confirm_time = ?",
                (t["variant_id"], t["symbol"], t["timeframe"], t["side"], t["confirm_time"])).fetchone()
            if shadow is None:
                if now - t["created_at"] > 3 * 3_600_000:
                    self.store.update_trade(t["id"], trade_id=-1, shadow_check="the shadow book has no such trade")
                    self._problem(f"shadow:{t['id']}", f"{env_name(t['env'])} {t['symbol']} {t['side']}: the shadow book "
                                                       "has no trade for this live decision")
                continue
            verdict = shadow_verdict(t, shadow)
            self.store.update_trade(t["id"], trade_id=shadow["id"], shadow_check=verdict)
            if verdict.startswith("MISMATCH"):
                self._problem(f"shadow:{t['id']}", f"{env_name(t['env'])} {t['symbol']} {t['side']}: live and the "
                                                   f"shadow book disagree: {verdict}")
        mode = get_mode(self.conn)
        if mode not in ENVS:
            return
        since = mode_since(self.conn) or now
        v = self._baseline()
        if v is None or self.strategy_problem(mode, v):
            return  # live does not trade this strategy on purpose (it says so once)
        coins = self.settings.live_account.symbols or list(self.settings.exchange.symbols)
        marks = ", ".join("?" * len(coins))
        for s in self.conn.execute(
                f"SELECT * FROM trades WHERE book = 'exploration' AND variant_id = ? AND taken = 1 AND entry_time >= ?"
                f" AND created_at < ? AND symbol IN ({marks}) AND status IN ('open', 'closed', 'missed')"
                " AND NOT EXISTS (SELECT 1 FROM live_trades l WHERE l.env = ? AND l.variant_id = trades.variant_id"
                " AND l.symbol = trades.symbol AND l.timeframe = trades.timeframe AND l.side = trades.side"
                " AND l.confirm_time = trades.confirm_time)",
                (v.id, since, now - 10 * 60_000, *coins, mode)).fetchall():
            reason = "the live trader made no decision on this signal (it was stopped or did not see it)"
            self.store.insert_trade(env=mode, variant_id=s["variant_id"], params_hash=v.params_hash, symbol=s["symbol"],
                                    timeframe=s["timeframe"], side=s["side"], trigger_time=s["trigger_time"],
                                    confirm_time=s["confirm_time"], order_time=s["confirm_time"] + tf_ms(s["timeframe"]),
                                    entry_time=s["entry_time"], status="missed", reason=reason, entry_ref=s["entry_ref"],
                                    stop=s["stop_initial"], target=s["target"], trade_id=s["id"],
                                    shadow_check="no live decision", context_json="{}")
            self._problem(f"nolive:{s['id']}", f"{env_name(mode)} {s['symbol']} {s['side']} at {_hhmm(s['entry_time'])} "
                                               f"UTC: {reason}")

    # ---- problems and messages -------------------------------------------------------------------
    def _unreachable(self, env: str, now: int, exc: Exception) -> None:
        since = self._unreachable_since.setdefault(env, now)
        self._backoff[env] = now + BACKOFF_MS  # do not hammer a Binance that does not answer
        if self._due_now(f"unreachable-log:{env}", 60, now):
            log.warning("live %s: Binance unreachable: %s", env, describe(exc))
        if self.store.trades(env) and now - since > self.settings.live.unreachable_alert_min * 60_000:
            self._problem(f"unreachable:{env}", f"{env_name(env)}: Binance has not answered for {(now - since) / 60_000:.0f}"
                                                " min. Open trades keep their stop and target on Binance.")

    def _reachable(self, env: str) -> None:
        if self._unreachable_since.pop(env, None) is not None:
            self._solved(f"unreachable:{env}", f"{env_name(env)}: Binance answers again.")

    def _incident(self, env: str, text: str) -> None:
        self.store.save_state(env, status={"incident": {"at": self.now_ms(), "text": text}})
        self._problem(f"incident:{env}", f"{env_name(env)}: {text}. No new trades for "
                                         f"{self.settings.live.incident_pause_min:g} min.")

    def _note(self, key: str, text: str) -> None:
        """A notice sent once while it stays the same."""
        if self._notes.get(key) != text:
            self._notes[key] = text
            self._event("WARNING", text)
            if self.alerter:
                self.alerter.notice(text, tags="warning")

    def _problem(self, key: str, text: str) -> None:
        """A problem: logged and sent once while it lasts (the alerter repeats it every alerts.repeat_hours)."""
        if self._problems.get(key) != text:
            self._problems[key] = text
            self._event("WARNING", text)
        if self.alerter:
            self.alerter.problem(key, text)

    def _solved(self, key: str, text: str) -> None:
        if self._problems.pop(key, None) is not None:
            self._event("INFO", text)
        if self.alerter and self.alerter.is_open(key):
            self.alerter.solved(key, text)

    def _tell(self, text: str, card: dict[str, Any] | None = None, tags: str | None = None, phone: bool = True) -> None:
        """A trade message: always to the log; to the phone (`phone`) for real money, and for Binance Demo with
        alerts.trades, with the signal card of `card` (alerts.signal_card). While a 5m close's entries are placed, the
        phone messages wait for the last order (_flush)."""
        log.info("%s", text.replace("\n", " | "))
        if not phone or not self.alerter or not (text.startswith(NAMES["live"]) or self.settings.alerts.trades):
            return
        if self._outbox is not None:
            self._outbox.append((text, card, tags))
        else:
            self._send(text, card, tags)

    def _flush(self) -> None:
        box, self._outbox = self._outbox, None
        for text, card, tags in box or []:
            self._send(text, card, tags)

    def _send(self, text: str, card: dict[str, Any] | None, tags: str | None) -> None:
        if card and self.settings.alerts.signal_card:
            extra = self._card_text(card)
            if extra:
                text = f"{text}\n\n{extra}"
        self.alerter.notice(text, tags=tags or ("moneybag" if text.startswith(NAMES["live"]) else "test_tube"))

    def _card_text(self, card: dict[str, Any]) -> str | None:
        """The signal card as phone text (setups/card.py), like the demo's messages; None when it cannot be made."""
        try:
            from tradeagent.setups.card import Cards, card_text

            if self._cards is None:
                self._cards = Cards(self.settings)
            return card_text(self._cards.card(self.conn, **card))
        except Exception as exc:  # a convenience: the message goes out without it
            log.warning("live: signal card not made: %s", describe(exc))
            return None

    def _event(self, level: str, text: str) -> None:
        try:
            log_event(self.conn, level, "live", text)
        except sqlite3.Error:
            log.warning("live event not stored: %s", text)


def key_problem(restrictions: dict[str, Any] | None) -> str | None:
    """What is wrong with a live API key's permissions (None = right): futures on, withdrawals off, IP-restricted."""
    if restrictions is None:
        return "Binance did not tell the key's permissions"
    if not restrictions.get("enableFutures"):
        return "the API key has no futures permission (open the futures account first, then make a new key)"
    if restrictions.get("enableWithdrawals"):
        return "the API key allows withdrawals: make a key with withdrawals off"
    if not restrictions.get("ipRestrict"):
        return "the API key is not restricted to this VPS's IP"
    if restrictions.get("permitsUniversalTransfer") or restrictions.get("enableInternalTransfer"):
        return "the API key allows transfers: turn them off"
    return None


def shadow_verdict(live: sqlite3.Row, shadow: sqlite3.Row) -> str:
    """'ok', a fill difference, or 'MISMATCH: ...' between a live decision and the shadow trade of the same signal."""
    def close(a: float | None, b: float | None) -> bool:
        return a is not None and b is not None and abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1.0)

    if shadow["status"] == "invalid":
        return f"MISMATCH: the shadow book found no valid trade ({shadow['reason']})"
    if not shadow["taken"]:
        return f"MISMATCH: the shadow book skipped it by a filter ({shadow['reason']})"
    if live["status"] == "missed" and shadow["status"] == "missed":
        return "ok" if (live["reason"] or "") in (shadow["reason"] or "") else (
            f"ok (both missed: live '{live['reason']}', shadow '{shadow['reason']}')")
    if live["status"] == "missed" and shadow["status"] in ("open", "closed"):
        return f"MISMATCH: live did not take a trade the shadow book took ({live['reason']})"
    if shadow["status"] == "missed" and "limit not filled" not in (shadow["reason"] or ""):
        if live["status"] in ("rejected",):
            return f"ok (live rejected it: {live['reason']}; the shadow book missed it: {shadow['reason']})"
        return f"MISMATCH: the shadow book did not enter ({shadow['reason']}) but live did ({live['status']})"
    diffs = []
    if live["entry_time"] != shadow["entry_time"] and not (shadow["status"] == "missed"):
        diffs.append(f"entry minute {_hhmm(live['entry_time'])} vs {_hhmm(shadow['entry_time'])}")
    if live["status"] not in ("missed",) and not close(live["stop"], shadow["stop_initial"]):
        diffs.append(f"stop {_price(live['stop'])} vs {_price(shadow['stop_initial'])}")
    if live["status"] not in ("missed",) and shadow["target"] is not None and not close(live["target"], shadow["target"]):
        diffs.append(f"target {_price(live['target'])} vs {_price(shadow['target'])}")
    if live["status"] not in ("missed",) and shadow["status"] != "missed" and not close(live["entry_ref"], shadow["entry_ref"]):
        diffs.append(f"entry price {_price(live['entry_ref'])} vs {_price(shadow['entry_ref'])}")
    if diffs:
        return "MISMATCH: " + "; ".join(diffs)
    live_filled = (live["qty"] or 0) > 0
    shadow_filled = shadow["status"] in ("open", "closed")
    if live["status"] == "missed":
        return f"ok (live missed it: {live['reason']})"
    if live["status"] == "rejected":
        return f"ok (live rejected it: {live['reason']})"
    if live_filled != shadow_filled:
        return f"fill differs: live {'filled' if live_filled else 'not filled'}, shadow {'filled' if shadow_filled else 'not filled'}"
    return "ok"
