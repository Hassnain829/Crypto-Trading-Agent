"""Runs the pattern brain.

- `step` (after each agent cycle, in its own process at idle priority): reads the newest closed candles of every coin,
  records the setups that fired as paper trades, moves the open paper trades forward on 1m candles, writes the chart
  notes, and rebuilds the scoreboard every few hours.
- `backfill` (once, by hand): the same setups over the research history from 2022-10, with the chance copies, so the
  scoreboard has years behind it from the first day.

The brain only reads the trading journal. It writes to its own database (brain.db) and never places a demo or live
trade.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import time
import zlib
from pathlib import Path

import numpy as np

from tradeagent.brain import library, reading, scores, store, trades
from tradeagent.brain.frames import TIMEFRAMES, Tape, frames_from_15m, load_15m, ro
from tradeagent.config import Settings

log = logging.getLogger("tradeagent.brain")

HISTORY_START = 1664582400000  # 2022-10-01, as the research
CUT = 1792454400000  # 2026-10-20: the research journal's candles before this, the live journal's from it
DAY = 86_400_000
FORWARD_DAYS = 200        # 15m history the forward step reads (the 4h/1d structure needs months)
FORWARD_15M = 3000        # the 15m window for SMC and triggers (about 31 days)
FORWARD_1H = 3000
SCORES_EVERY_MS = 6 * 3_600_000


def idle_priority() -> None:
    """Run below everything else (the agent and TradingView first)."""
    if os.name == "nt":
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)


def brain_db(settings: Settings) -> Path:
    return settings.resolve(settings.brain.db)


def costs_of(settings: Settings) -> trades.Costs:
    c = settings.costs
    return trades.Costs(c.maker_fee, c.taker_fee, c.slippage)


def coins_of(settings: Settings) -> list[str]:
    return list(settings.brain.coins or settings.paper_account.symbols)


def make_rows(symbol: str, frames: dict, tf: str, since: int, source: str) -> list[dict]:
    """The events of every trigger on candles from `since` on, as pending paper trades."""
    f = frames[tf]
    rows = []
    for s in (1, -1):
        evs = library.triggers(f, s, since)
        if not evs:
            continue
        bits = library.place_bits(frames, tf, s, np.array([e.i for e in evs], dtype=np.int64))
        for e, b in zip(evs, bits.tolist()):
            close = int(f.t[e.i]) + f.step
            limit = e.kind == "l"
            rows.append({"symbol": symbol, "tf": tf, "trigger": e.trigger, "side": s, "candle": int(f.t[e.i]),
                         "places": int(b), "kind": e.kind, "order_time": close,
                         "until": close + e.valid * f.step if limit else None, "price": e.price if limit else None,
                         "stop": e.stop, "cancel": e.cancel, "status": "pending", "source": source})
    return rows


def resolve(ev: dict, tape: Tape, costs: trades.Costs, chance: bool) -> dict:
    """The changes to a pending or open paper trade that the 1m candles decide (empty while undecided)."""
    s, hold = int(ev["side"]), library.HOLD[ev["tf"]]
    upd: dict = {}
    status = ev["status"]
    if status == "pending":
        if ev["kind"] == "m":
            res = trades.fill_market(tape, s, int(ev["order_time"]), float(ev["stop"]))
            if res is None:
                return upd
            what, price = res
            entry_time = int(ev["order_time"])
        else:
            res = trades.fill_limit(tape, s, int(ev["order_time"]), int(ev["until"]), float(ev["price"]),
                                    float(ev["stop"]), ev["cancel"])
            if res is None:
                return upd
            what, entry_time = res
            price = float(ev["price"])
        if what != "filled":
            return {"status": what}
        risk_pct = s * (price - float(ev["stop"])) / price * 100
        upd = {"entry_time": entry_time, "price": price, "risk_pct": risk_pct}
        if risk_pct < library.RULES["a"]:
            upd["status"] = "skipped"  # costs would decide a stop this close
            return upd
        upd["status"] = status = "open"
        ev = {**ev, **upd}
    if status == "open":
        w = trades.walk(tape, s, int(ev["entry_time"]), float(ev["price"]), float(ev["stop"]), hold, costs)
        if w is None:
            return upd
        upd.update(status="closed", exit_time=w[0], r=w[1], exit_reason=w[2])
        if chance:
            m = trades.mirror(tape, s, int(ev["entry_time"]), float(ev["price"]), float(ev["stop"]), hold, costs)
            rng = np.random.default_rng(zlib.crc32(f"{ev['symbol']}|{ev['tf']}|{ev['trigger']}|{s}|{ev['candle']}".encode()))
            sh = trades.shifted(tape, s, int(ev["entry_time"]), float(ev["price"]), float(ev["stop"]), hold, costs, rng,
                                HISTORY_START)
            upd["mirror_r"] = m[1] if m else None
            upd["shift_r"] = sh[1] if sh else None
    return upd


# ---- the forward step ----------------------------------------------------------------------------------------------------

def step(settings: Settings, now_ms: int | None = None) -> dict:
    now_ms = now_ms or int(time.time() * 1000)
    t0 = time.monotonic()
    journal = ro(settings.resolve(settings.journal.path))
    bconn = store.connect(brain_db(settings))
    counts = {"events": 0, "notes": 0, "resolved": 0, "scores": 0}
    try:
        for sym in coins_of(settings):
            newest = journal.execute("SELECT max(open_time) FROM candles WHERE symbol = ? AND timeframe = '15m'",
                                     (sym,)).fetchone()[0]
            if newest is None or newest == store.get_state(bconn, f"seen15:{sym}"):
                continue  # no new 15m candle since the last step: only the paper trades move
            f15 = load_15m([(journal, now_ms - FORWARD_DAYS * DAY, now_ms)], sym)
            if len(f15) < 500:
                log.info("brain: %s has %d 15m candles, too few to read", sym, len(f15))
                continue
            frames = frames_from_15m(f15, FORWARD_15M, FORWARD_1H)
            rows = []
            for tf in library.TRIGGER_TFS:
                f = frames[tf]
                if len(f) < 100:
                    continue
                key = f"last:{sym}:{tf}"
                last = store.get_state(bconn, key)
                if last is None:  # the first step without a backfill: record from now on
                    last = int(f.t[-1])
                since = int(np.searchsorted(f.t, last, side="right"))
                if since < len(f.t):
                    rows += make_rows(sym, frames, tf, since, "forward")
                store.set_state(bconn, key, int(f.t[-1]))
            with bconn:
                counts["events"] += store.insert_events(bconn, rows)
            for tf in TIMEFRAMES:
                f = frames[tf]
                if len(f) < 60:
                    continue
                old = bconn.execute("SELECT candle FROM notes WHERE symbol = ? AND tf = ?", (sym, tf)).fetchone()
                if old and old[0] == int(f.t[-1]):
                    continue
                rd = reading.read(f)
                with bconn:
                    bconn.execute("INSERT INTO notes (symbol, tf, candle, reading, lines) VALUES (?, ?, ?, ?, ?)"
                                  " ON CONFLICT (symbol, tf) DO UPDATE SET candle = excluded.candle, reading ="
                                  " excluded.reading, lines = excluded.lines",
                                  (sym, tf, int(f.t[-1]), json.dumps(rd), json.dumps(reading.lines(rd, tf))))
                counts["notes"] += 1
            with bconn:
                store.set_state(bconn, f"seen15:{sym}", int(newest))
        counts["resolved"] = advance(bconn, journal, costs_of(settings), now_ms)
        with bconn:
            store.set_state(bconn, "moon", reading.moon_now(now_ms))
            store.set_state(bconn, "step_at", now_ms)
            if store.get_state(bconn, "forward_from") is None:
                store.set_state(bconn, "forward_from", now_ms)
        if now_ms - (store.get_state(bconn, "scores_at", 0) or 0) >= SCORES_EVERY_MS:
            counts["scores"] = scores.compute(bconn, now_ms)
            with bconn:
                store.set_state(bconn, "scores_at", now_ms)
    finally:
        bconn.close()
        journal.close()
    counts["seconds"] = round(time.monotonic() - t0, 1)
    return counts


def advance(bconn, journal, costs: trades.Costs, now_ms: int, chance: bool = False) -> int:
    """Move the pending and open paper trades forward on the journal's 1m candles."""
    cols = ("id", "symbol", "tf", "trigger", "side", "candle", "kind", "order_time", "until", "price", "stop", "cancel",
            "status", "entry_time")
    rows = [dict(zip(cols, r)) for r in bconn.execute(
        f"SELECT {', '.join(cols)} FROM events WHERE status IN ('pending', 'open')")]
    done = 0
    for sym in sorted({r["symbol"] for r in rows}):
        mine = [r for r in rows if r["symbol"] == sym]
        start = min(int(r["entry_time"] or r["order_time"]) for r in mine)
        tape = Tape.load([(journal, start, now_ms)], sym)
        updates = []
        for r in mine:
            upd = resolve(r, tape, costs, chance)
            if upd:
                updates.append((upd, r["id"]))
        with bconn:
            for upd, i in updates:
                bconn.execute(f"UPDATE events SET {', '.join(f'{k} = ?' for k in upd)} WHERE id = ?", (*upd.values(), i))
        done += sum(1 for upd, _ in updates if upd.get("status") in ("closed", "missed", "skipped"))
    return done


# ---- the history backfill --------------------------------------------------------------------------------------------------

def backfill(settings: Settings, coins: list[str] | None = None, say=print) -> dict:
    """The setups over the history (the research journal to 2026-10-20, then the trading journal), with chance copies.
    Replaces earlier history events of these coins; forward events stay."""
    idle_priority()
    now_ms = int(time.time() * 1000)
    long_path = settings.resolve(settings.learning.long_history) if settings.learning.long_history else None
    if long_path is None or not long_path.exists():
        raise SystemExit("the research history (learning.long_history) is not on this computer")
    research, journal = ro(long_path), ro(settings.resolve(settings.journal.path))
    bconn = store.connect(brain_db(settings))
    costs = costs_of(settings)
    counts: dict = {}
    t0 = time.monotonic()
    try:
        for sym in coins or coins_of(settings):
            sources = [(research, 0, CUT), (journal, CUT, now_ms)]
            f15 = load_15m(sources, sym)
            frames = frames_from_15m(f15)
            tape = Tape.load(sources, sym)
            say(f"{sym}: {len(f15)} 15m candles, {len(tape.t)} 1m candles, SMC done ({time.monotonic() - t0:.0f} s)")
            with bconn:
                bconn.execute("DELETE FROM events WHERE symbol = ? AND source = 'history'", (sym,))
            for tf in library.TRIGGER_TFS:
                f = frames[tf]
                rows = make_rows(sym, frames, tf, int(np.searchsorted(f.t, HISTORY_START)), "history")
                for row in rows:
                    row.update(resolve(row, tape, costs, chance=True))
                with bconn:
                    counts[f"{sym} {tf}"] = store.insert_events(bconn, rows)
                    store.set_state(bconn, f"last:{sym}:{tf}", int(f.t[-1]))
                say(f"{sym} {tf}: {len(rows)} events ({time.monotonic() - t0:.0f} s)")
            del frames, tape, f15
        n = scores.compute(bconn, now_ms)
        with bconn:
            store.set_state(bconn, "scores_at", now_ms)
            store.set_state(bconn, "backfill_at", now_ms)
            if store.get_state(bconn, "forward_from") is None:
                store.set_state(bconn, "forward_from", now_ms)
        say(f"scoreboard: {n} setups ({time.monotonic() - t0:.0f} s)")
    finally:
        bconn.close()
        research.close()
        journal.close()
    return counts
