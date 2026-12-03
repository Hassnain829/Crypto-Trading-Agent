"""Everything the dashboard shows, read from the journal (the UI itself calculates nothing).

The dashboard is a separate process: it opens its own connection, reads while the agent writes (WAL), and
writes only settings, the kill switch and the audit log.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

import psutil

from tradeagent.account.engine import ACCOUNT, AccountEngine
from tradeagent.account.kill_switch import get_kill_switch, set_kill_switch
from tradeagent.account.preview import live_preview
from tradeagent.account.report import account_report
from tradeagent.config import PaperAccountConfig, Settings
from tradeagent.journal import migrate
from tradeagent.market.candles import find_gaps, tf_ms
from tradeagent.settings_store import apply_overrides
from tradeagent.setups.report import baseline_median_entry, summarize, variant_report
from tradeagent.supervisor import Supervisor, wanted_state
from tradeagent.tv.coverage import coverage

log = logging.getLogger("tradeagent.dashboard")

DAY = 86_400_000
SLOW_REBUILD_S = 300  # the variants and the gate take seconds to build; the agent adds trades once every 5 minutes
SLOW_MAX_AGE_S = 1800  # rebuilt at least this often even when no trade closed (days running, today's numbers)
WORKER_TIMEOUT_S = 600


def now_ms() -> int:
    return int(time.time() * 1000)


def day_start(ms: int) -> int:
    return ms - ms % DAY


def stats(values: list[float]) -> dict[str, Any]:
    """Trades, win rate, expectancy, total R and profit factor of a list of net R values."""
    s = summarize(values)
    return {"trades": s["trades"], "win_rate": s["win_rate"], "expectancy_r": s["expectancy_r"],
            "total_r": s["total_r"], "profit_factor": s["profit_factor"]}


class Store:
    """One per dashboard process. Settings = settings.yaml plus the overrides saved from the dashboard."""

    def __init__(self, defaults: Settings) -> None:
        self.defaults = defaults
        path = defaults.resolve(defaults.journal.path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        migrate(self.conn)
        self._path = path
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._running: dict[str, threading.Event] = {}
        self._slow_keys: set[str] = set()
        self._versions: dict[str, tuple[Any, float]] = {}  # report -> (journal version, monotonic time) of its newest build
        self.supervisor: Supervisor | None = None  # set by the app: starts and stops the agent process

    # ---- helpers -----------------------------------------------------------------------------
    def cached(self, key: str, seconds: float, fn) -> Any:
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < seconds:
            return hit[1]
        value = fn()
        self._cache[key] = (time.monotonic(), value)
        return value

    def cached_slow(self, key: str, seconds: float, fn: Callable[[sqlite3.Connection], Any],
                    worker: tuple[str, Settings | None] | None = None) -> Any:
        """A slow report (seconds on a large journal: the gate's account replay, the variant report). Pages get the
        newest finished one at once; only a call before the very first build finished waits for that build.

        With `worker` (the report's name for slow_reports.py and the settings it needs), it is built in its own process
        at below-normal priority: in a thread of this process it held Python's lock for those seconds, and every click in
        the browser waited (2026-10-29). It is then rebuilt only when the journal changed (journal_version) or the
        report is older than SLOW_MAX_AGE_S; it is checked every `seconds`. Without `worker` it is rebuilt in a thread
        whenever it is older than `seconds`."""
        hit = self._cache.get(key)
        if hit is not None and time.monotonic() - hit[0] < seconds:
            return hit[1]
        if hit is not None and worker is not None and self._unchanged(key):
            self._cache[key] = (time.monotonic(), hit[1])  # nothing new in the journal: look again in `seconds`
            return hit[1]
        done = self._rebuild(key, fn, worker)
        if hit is None:
            done.wait(timeout=180)
            hit = self._cache.get(key)
            if hit is None:  # the build failed: build it here once (and show the error like any other)
                value = fn(self.conn)
                self._cache[key] = (time.monotonic(), value)
                return value
        return hit[1]

    def journal_version(self) -> tuple:
        """What the slow reports depend on, read in about a millisecond: the newest closed trade (an index lookup), the
        demo account's trades, the variants, the baseline and the newest setting change."""
        return (self.one("SELECT max(exit_time) FROM trades WHERE book = 'exploration'"),
                self.one("SELECT count(*) FROM account_trades"),
                self.one("SELECT count(*) FROM account_trades WHERE status = 'closed'"),
                self.one("SELECT count(*) FROM variants"), self.baseline_id,
                self.one("SELECT max(id) FROM settings_audit"))

    def _unchanged(self, key: str) -> bool:
        built = self._versions.get(key)
        return built is not None and built[0] == self.journal_version() and time.monotonic() - built[1] < SLOW_MAX_AGE_S

    def _rebuild(self, key: str, fn: Callable[[sqlite3.Connection], Any],
                 worker: tuple[str, Settings | None] | None = None) -> threading.Event:
        self._slow_keys.add(key)
        with self._lock:
            running = self._running.get(key)
            if running is not None:
                return running
            done = self._running[key] = threading.Event()
        version = self.journal_version() if worker is not None else None  # before the build: a change during it counts

        def work() -> None:
            try:
                if worker is None:
                    value = self._build_here(fn)
                else:
                    try:
                        value = self._build_in_worker(*worker)
                    except Exception:  # noqa: BLE001 - slower, but the page still gets its report
                        log.exception("dashboard: building %s in its own process failed; building it here", key)
                        value = self._build_here(fn)
                    self._versions[key] = (version, time.monotonic())
                self._cache[key] = (time.monotonic(), value)
            except Exception:  # noqa: BLE001 - the page falls back to building it itself
                log.exception("dashboard: building %s failed", key)
            finally:
                with self._lock:
                    self._running.pop(key, None)
                done.set()

        threading.Thread(target=work, name=f"dashboard-{key}", daemon=True).start()
        return done

    def _build_here(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = sqlite3.connect(self._path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            return fn(conn)
        finally:
            conn.close()

    def _build_in_worker(self, report: str, settings: Settings | None, **extra: Any) -> Any:
        """One slow report from its own process (python -m tradeagent.dashboard.slow_reports) at below-normal priority.
        This process only waits on the pipe, so its event loop keeps answering clicks."""
        job = {"journal": str(self._path), "root": str(self.defaults.root),
               "settings": json.loads(settings.model_dump_json()) if settings is not None else None, **extra}
        flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        done = subprocess.run([sys.executable, "-m", "tradeagent.dashboard.slow_reports", report], input=json.dumps(job),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=WORKER_TIMEOUT_S, creationflags=flags, cwd=str(self.defaults.root))
        if done.returncode != 0:
            raise RuntimeError(f"slow report {report} exited {done.returncode}: {done.stderr.strip()[-1500:]}")
        return json.loads(done.stdout)

    def warm_up(self) -> None:
        """Start the slow reports when the dashboard starts, so the first page does not wait for them."""
        settings = self.settings
        self._rebuild("gate", lambda conn: account_report(conn, settings), ("gate", settings))
        self._rebuild("variants", self._variants, ("variants", None))

    def invalidate(self) -> None:
        # The slow reports stay on show until their rebuild is done (marked old, not dropped), and are rebuilt at the
        # next look even if no trade closed (a setting or the kill switch changed).
        self._cache = {k: (0.0, hit[1]) for k, hit in self._cache.items() if k in self._slow_keys}
        self._versions.clear()

    @property
    def settings(self) -> Settings:
        def build() -> Settings:
            effective = self.defaults.model_copy(deep=True)
            apply_overrides(effective, self.conn)
            return effective
        return self.cached("settings", 2, build)

    def q(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()) -> Any:
        row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else None

    @property
    def baseline_id(self) -> str | None:
        return self.one("SELECT id FROM variants WHERE role = 'baseline'")

    def baseline_version(self) -> str:
        """The baseline's version name (v2, ...) from baseline_history, or its variant id."""
        bid = self.baseline_id
        version = self.one("SELECT version FROM baseline_history WHERE variant_id = ? ORDER BY adopted_at DESC LIMIT 1",
                           (bid,)) if bid else None
        return version or (bid or "–")

    @property
    def forward_start(self) -> int | None:
        return self.one("SELECT started_at FROM account_state WHERE account = ?", (ACCOUNT,))

    # ---- agent and system state --------------------------------------------------------------
    def agent_status(self) -> dict[str, Any]:
        rows = {r["key"]: (json.loads(r["value_json"]), r["updated_at"]) for r in self.q("SELECT * FROM agent_status")}
        agent = rows.get("agent", ({}, None))[0]
        beat, beat_at = rows.get("heartbeat", ({}, None))
        pid = agent.get("pid")
        alive = False
        if pid:
            try:
                alive = psutil.pid_exists(pid) and "python" in psutil.Process(pid).name().lower()
            except psutil.Error:
                alive = False
        age = (now_ms() - beat_at) / 1000 if beat_at else None
        if not alive:
            state = "stopped"
        elif age is None or (agent.get("started_at") or 0) > (beat_at or 0):
            state = "starting"
        elif age > 11 * 60:
            state = "stalled"
        else:
            state = "running"
        return {"state": state, "pid": pid, "started_at": agent.get("started_at"), "version": agent.get("version"),
                "last_cycle_age_s": age, "heartbeat": beat, "baseline": agent.get("baseline"),
                "wanted": wanted_state(self.conn)}

    def kill_switch(self) -> str:
        return get_kill_switch(self.conn)

    def set_kill_switch(self, mode: str) -> None:
        set_kill_switch(self.conn, mode, "dashboard")
        self.invalidate()

    def health(self) -> dict[str, Any]:
        return self.cached("health", 15, self._health)

    def _health(self) -> dict[str, Any]:
        now = now_ms()
        charts = []
        for symbol in self.settings.exchange.symbols:
            for tf in self.settings.all_timeframes:
                # Newest first along idx_snapshots_chart_read, stopping at the first good read (max() with the
                # problems filter scanned every read of the chart).
                row = self.conn.execute(
                    "SELECT read_at FROM snapshots WHERE symbol = ? AND timeframe = ? AND source = 'live'"
                    " AND problems_json IS NULL ORDER BY read_at DESC LIMIT 1", (symbol, tf)).fetchone()
                read_at = row[0] if row else None
                age = (now - read_at) / 1000 if read_at else None
                limit = tf_ms(tf) / 1000 + 120
                charts.append({"symbol": symbol, "timeframe": tf, "age_s": age,
                               "status": "idle" if age is None else "good" if age <= limit else "warning"})
        # Per coin along the primary key (symbol, timeframe, open_time); "WHERE timeframe = '1m'" alone scanned
        # every candle of every coin (~1 s).
        newest = [self.one("SELECT max(open_time) FROM candles WHERE symbol = ? AND timeframe = '1m'", (s,))
                  for s in self.settings.exchange.symbols]
        candle = max((t for t in newest if t), default=None)
        candle_age = (now - candle - 60_000) / 1000 if candle else None
        resources = self.q("SELECT data_json, ts FROM events WHERE source = 'resources' ORDER BY ts DESC LIMIT 1")
        research_docs = sorted((self.defaults.root / "docs" / "research").glob("*.md"))
        return {
            "charts": charts,
            "binance": {"age_s": candle_age, "status": "idle" if candle_age is None else "good" if candle_age < 300 else "warning"},
            "resources": json.loads(resources[0]["data_json"]) if resources else None,
            "resources_at": resources[0]["ts"] if resources else None,
            "last_research": research_docs[-1].stat().st_mtime * 1000 if research_docs else None,
            "machine": {"ram_used_pct": psutil.virtual_memory().percent, "cpu_pct": psutil.cpu_percent(interval=None)},
        }

    # ---- paper account -----------------------------------------------------------------------
    def paper(self) -> dict[str, Any]:
        settings = self.settings
        rules = settings.paper_account
        state = self.conn.execute("SELECT * FROM account_state WHERE account = ?", (ACCOUNT,)).fetchone()
        balance = state["balance"] if state else rules.starting_balance
        positions = AccountEngine(settings, self.conn).mark_to_market()
        if positions:  # the take-profit lives on the shadow trade the position follows
            ids = [pos["trade_id"] for pos in positions]
            targets = dict(self.conn.execute(f"SELECT id, target FROM trades WHERE id IN ({','.join('?' * len(ids))})",
                                             ids).fetchall())
            positions = [{**pos, "target": targets.get(pos["trade_id"])} for pos in positions]
        unrealized = sum(p["unrealized_usd"] for p in positions)
        today = day_start(now_ms())
        realized_today = self.one("SELECT coalesce(sum(pnl_usd), 0) FROM account_trades WHERE account = ? AND status = 'closed'"
                                  " AND exit_time >= ?", (ACCOUNT, today)) or 0.0
        day_start_balance = state["day_start_balance"] if state and state["day"] == time.strftime(
            "%Y-%m-%d", time.gmtime(today / 1000)) else balance - realized_today
        closed = self.q("SELECT pnl_usd, r_net FROM account_trades WHERE account = ? AND status = 'closed'", (ACCOUNT,))
        s = stats([r["r_net"] for r in closed])
        loss_today = max(0.0, day_start_balance - balance) / day_start_balance if day_start_balance else 0.0
        return {
            "balance": balance, "equity": balance + unrealized, "unrealized": unrealized,
            "start": rules.starting_balance, "return_pct": (balance - rules.starting_balance) / rules.starting_balance * 100,
            "today_pnl": realized_today + unrealized, "today_pct": (realized_today + unrealized) / day_start_balance * 100
            if day_start_balance else 0.0,
            "positions": positions, "closed": s["trades"], "win_rate": s["win_rate"], "expectancy_r": s["expectancy_r"],
            "fees": self.one("SELECT coalesce(sum(fees_usd), 0) FROM account_trades WHERE account = ? AND status = 'closed'",
                             (ACCOUNT,)) or 0.0,
            "daily_stop": rules.daily_loss_stop, "loss_today": loss_today,
            "started_at": state["started_at"] if state else None,
            "rules": rules.model_dump(),
        }

    def equity_curve(self) -> list[tuple[int, float]]:
        start = self.settings.paper_account.starting_balance
        begin = self.forward_start or self.one("SELECT min(entry_time) FROM account_trades WHERE account = ?", (ACCOUNT,))
        points = [(begin or now_ms(), start)]
        points += [(r["exit_time"], r["balance_after"]) for r in self.q(
            "SELECT exit_time, balance_after FROM account_trades WHERE account = ? AND status = 'closed' ORDER BY exit_time, id",
            (ACCOUNT,))]
        return points

    def daily_pnl(self) -> list[tuple[str, float]]:
        return [(r[0], r[1]) for r in self.q(
            "SELECT date(exit_time / 1000, 'unixepoch') d, sum(pnl_usd) FROM account_trades WHERE account = ? AND status = 'closed'"
            " GROUP BY d ORDER BY d", (ACCOUNT,))]

    # ---- strategy (baseline shadow trades) -----------------------------------------------------
    def baseline_trades(self, since: int | None) -> list[sqlite3.Row]:
        if not self.baseline_id:
            return []
        return self.q("SELECT * FROM trades WHERE book = 'exploration' AND variant_id = ? AND taken = 1 AND status = 'closed'"
                      " AND entry_time >= ? ORDER BY entry_time", (self.baseline_id, since or 0))

    def strategy(self, period: str) -> dict[str, Any]:
        # A quarter of a second on the full history (every baseline trade with its context); pages refresh it often.
        return self.cached(f"strategy:{period}", 60, lambda: self._strategy(period))

    def _strategy(self, period: str) -> dict[str, Any]:
        since = self.period_start(period)
        rows = self.baseline_trades(since)
        r = [t["r_net"] for t in rows]
        out = stats(r)
        out["r_values"] = r
        mean = out["expectancy_r"]
        if len(r) > 1 and mean is not None:
            half = 1.96 * statistics.stdev(r) / math.sqrt(len(r))
            out["ci"] = (mean - half, mean + half)
        else:
            out["ci"] = None
        windows = [sum(r[i:i + 50]) / 50 for i in range(0, len(r) - 49)] if len(r) >= 50 else []
        out["positive_windows"] = sum(1 for w in windows if w > 0) / len(windows) if windows else None
        cumulative, total = [], 0.0
        for t in sorted(rows, key=lambda row: (row["exit_time"], row["id"])):
            total += t["r_net"]
            cumulative.append((t["exit_time"], total))
        out["cumulative_r"] = cumulative
        return out

    def period_start(self, period: str) -> int | None:
        if period == "forward":
            return self.forward_start or now_ms()
        if period == "30d":
            return now_ms() - 30 * DAY
        if period == "7d":
            return now_ms() - 7 * DAY
        return None

    def breakdowns(self, period: str) -> dict[str, list[dict[str, Any]]]:
        return self.cached(f"breakdowns:{period}", 60, lambda: self._breakdowns(period))

    def _breakdowns(self, period: str) -> dict[str, list[dict[str, Any]]]:
        rows = self.baseline_trades(self.period_start(period))
        groups: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for t in rows:
            ctx = json.loads(t["context_json"] or "{}")
            trend = "bull" if t["side"] == "long" else "bear"
            hour = time.gmtime(t["entry_time"] / 1000).tm_hour
            groups["Coin"][t["symbol"]].append(t["r_net"])
            groups["Timeframe"][t["timeframe"]].append(t["r_net"])
            groups["Side"][t["side"]].append(t["r_net"])
            groups["Hour (UTC)"][f"{hour // 3 * 3:02d}-{hour // 3 * 3 + 3:02d}"].append(t["r_net"])
            for name in ("1h", "4h"):
                state = (ctx.get("htf") or {}).get(name)
                label = "missing" if state is None else "with trend" if state == trend else "against trend"
                groups[f"{name} trend"][label].append(t["r_net"])
            groups["Exit"][t["exit_reason"] or "-"].append(t["r_net"])
        return {name: [{"group": key, **stats(vals)} for key, vals in sorted(g.items())] for name, g in groups.items()}

    @staticmethod
    def _variants(conn: sqlite3.Connection) -> list[dict[str, Any]]:
        split = baseline_median_entry(conn)
        rows = variant_report(conn, split_time=split)
        started = conn.execute("SELECT started_at FROM account_state WHERE account = ?", (ACCOUNT,)).fetchone()
        fwd = (started[0] if started else None) or now_ms()
        forward = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT variant_id, count(*), avg(r_net) FROM trades WHERE book = 'exploration' AND taken = 1"
            " AND status = 'closed' AND entry_time >= ? GROUP BY variant_id", (fwd,))}
        base = next((r for r in rows if r["role"] == "baseline"), None)
        for r in rows:
            r["name"] = r["variant"].rsplit("-", 1)[0]
            r["forward_trades"], r["forward_expectancy_r"] = forward.get(r["variant"], (0, None))
            r["delta_r"] = (r["expectancy_r"] - base["expectancy_r"]) if base and r["expectancy_r"] is not None \
                and base["expectancy_r"] is not None else None
        return rows

    def variants(self) -> list[dict[str, Any]]:
        # Every variant's statistics over all its trades: seconds on a large journal, so built in its own process and
        # only when a trade closed.
        return self.cached_slow("variants", SLOW_REBUILD_S, self._variants, ("variants", None))

    def gate(self) -> dict[str, Any]:
        # The report replays the demo account (seconds on a large journal); the gate changes slowly.
        settings = self.settings  # resolved here: the build must not use this thread's connection
        return self.cached_slow("gate", SLOW_REBUILD_S, lambda conn: account_report(conn, settings), ("gate", settings))

    def preview(self, rules: PaperAccountConfig, period: str) -> dict[str, Any]:
        return live_preview(self.conn, self.settings, rules, since=self.period_start(period))

    def preview_in_worker(self, settings: Settings, rules: PaperAccountConfig, since: int | None) -> dict[str, Any]:
        """The Settings page's live preview from its own process (the account replay takes seconds and held Python's
        lock in a thread). Call it from a thread (run.io_bound), with the settings read on the event loop: it only
        waits for the worker."""
        return self._build_in_worker("preview", settings, rules=rules.model_dump(mode="json"), since=since)

    # ---- activity ----------------------------------------------------------------------------
    def today(self) -> dict[str, Any]:
        return self.cached("today", 15, self._today)

    def _today(self) -> dict[str, Any]:
        start = day_start(now_ms())
        base = self.baseline_id
        return {
            "snapshots": self.one("SELECT count(*) FROM snapshots WHERE source = 'live' AND read_at >= ?", (start,)) or 0,
            "signals": self.one("SELECT count(*) FROM trades WHERE book = 'exploration' AND variant_id = ? AND entry_time >= ?",
                                (base, start)) or 0,
            "paper_opened": self.one("SELECT count(*) FROM account_trades WHERE account = ? AND status != 'rejected'"
                                     " AND entry_time >= ?", (ACCOUNT, start)) or 0,
            "paper_closed": self.one("SELECT count(*) FROM account_trades WHERE account = ? AND status = 'closed'"
                                     " AND exit_time >= ?", (ACCOUNT, start)) or 0,
            "shadow_opened": self.one("SELECT count(*) FROM trades WHERE book = 'exploration' AND entry_time >= ?", (start,)) or 0,
            "shadow_closed": self.one("SELECT count(*) FROM trades WHERE book = 'exploration' AND status = 'closed'"
                                      " AND exit_time >= ?", (start,)) or 0,
        }

    def feed(self, limit: int = 25) -> list[dict[str, Any]]:
        items = []
        for r in self.q("SELECT a.*, t.target FROM account_trades a JOIN trades t ON t.id = a.trade_id"
                        " WHERE a.account = ? AND a.status != 'rejected' ORDER BY a.id DESC LIMIT ?", (ACCOUNT, limit)):
            items.append({"ts": r["entry_time"], "kind": "open", "icon": "login",
                          "text": f"Demo {r['side']} {r['symbol']} {r['timeframe']} opened at {r['entry_fill']:g}"})
            if r["status"] == "closed":
                items.append({"ts": r["exit_time"], "kind": "win" if r["pnl_usd"] > 0 else "loss", "icon": "logout",
                              "text": f"Demo {r['symbol']} {r['timeframe']} closed ({r['exit_reason']}): "
                                      f"{r['r_net']:+.2f}R, {r['pnl_usd']:+.2f} USDT"})
        for r in self.q("SELECT ts, level, source, message FROM events WHERE level IN ('WARNING', 'ERROR')"
                        " ORDER BY ts DESC LIMIT ?", (limit,)):
            items.append({"ts": r["ts"], "kind": r["level"].lower(), "icon": "warning" if r["level"] == "WARNING" else "error",
                          "text": f"{r['source']}: {r['message']}"})
        names = {"demo": "Binance Demo", "live": "Binance Live"}
        for r in self.q("SELECT * FROM live_trades WHERE status IN ('open', 'closed') ORDER BY id DESC LIMIT ?", (limit,)):
            name = names.get(r["env"], r["env"])
            items.append({"ts": r["entry_time"], "kind": "open", "icon": "login",
                          "text": f"{name} {r['side']} {r['symbol']} {r['timeframe']} opened at {r['entry_fill'] or 0:g}"})
            if r["status"] == "closed" and r["pnl_usd"] is not None:
                items.append({"ts": r["exit_time"], "kind": "win" if r["pnl_usd"] > 0 else "loss", "icon": "logout",
                              "text": f"{name} {r['symbol']} {r['timeframe']} closed ({r['exit_reason']}): "
                                      f"{r['r_net'] or 0:+.2f}R, {r['pnl_usd']:+.2f} USDT"})
        return sorted(items, key=lambda i: i["ts"] or 0, reverse=True)[:limit]

    # ---- trades ------------------------------------------------------------------------------
    def paper_trades(self, coin: str | None, tf: str | None, result: str | None, since: int | None,
                     include_rejected: bool) -> list[dict[str, Any]]:
        clauses, params = ["a.account = ?"], [ACCOUNT]
        if not include_rejected:
            clauses.append("a.status != 'rejected'")
        for col, val in (("a.symbol", coin), ("a.timeframe", tf)):
            if val:
                clauses.append(f"{col} = ?")
                params.append(val)
        if since:
            clauses.append("a.entry_time >= ?")
            params.append(since)
        if result == "win":
            clauses.append("a.pnl_usd > 0")
        elif result == "loss":
            clauses.append("a.pnl_usd <= 0")
        elif result == "open":
            clauses.append("a.status = 'open'")
        rows = self.q("SELECT a.*, t.target FROM account_trades a JOIN trades t ON t.id = a.trade_id WHERE "
                      + " AND ".join(clauses) + " ORDER BY a.entry_time DESC LIMIT 500", tuple(params))
        return [{"id": r["id"], "trade_id": r["trade_id"], "time": r["entry_time"], "coin": r["symbol"], "tf": r["timeframe"],
                 "side": r["side"], "status": r["status"], "entry": r["entry_fill"], "stop": r["stop"], "target": r["target"],
                 "exit_time": r["exit_time"], "exit": r["exit_reason"] or (r["reject_reason"] or ""),
                 "r": r["r_net"], "pnl": r["pnl_usd"], "fees": r["fees_usd"], "size": r["notional"]} for r in rows]

    def shadow_trades(self, coin: str | None, tf: str | None, variant: str | None, result: str | None,
                      since: int | None, taken: str | None) -> list[dict[str, Any]]:
        clauses, params = ["book = 'exploration'"], []
        for col, val in (("symbol", coin), ("timeframe", tf), ("variant_id", variant)):
            if val:
                clauses.append(f"{col} = ?")
                params.append(val)
        if since:
            clauses.append("entry_time >= ?")
            params.append(since)
        if taken == "taken":
            clauses.append("taken = 1")
        elif taken == "filtered":
            clauses.append("taken = 0")
        if result == "win":
            clauses.append("r_net > 0")
        elif result == "loss":
            clauses.append("r_net <= 0")
        elif result == "open":
            clauses.append("status = 'open'")
        rows = self.q("SELECT id, variant_id, symbol, timeframe, side, entry_time, entry_ref, stop_initial, target, status,"
                      " exit_time, exit_reason, r_net, taken, reason FROM trades WHERE " + " AND ".join(clauses)
                      + " ORDER BY entry_time DESC LIMIT 500", tuple(params))
        return [{"id": r["id"], "trade_id": r["id"], "time": r["entry_time"], "variant": r["variant_id"].rsplit("-", 1)[0],
                 "coin": r["symbol"], "tf": r["timeframe"], "side": r["side"], "status": r["status"], "entry": r["entry_ref"],
                 "stop": r["stop_initial"], "target": r["target"], "exit_time": r["exit_time"], "exit": r["exit_reason"] or "",
                 "r": r["r_net"], "taken": "taken" if r["taken"] else f"filtered: {r['reason']}"} for r in rows]

    def trade_detail(self, trade_id: int) -> dict[str, Any] | None:
        t = self.conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
        if t is None:
            return None
        ctx = json.loads(t["context_json"] or "{}")
        state = json.loads(t["state_json"] or "{}")
        paper = self.conn.execute("SELECT * FROM account_trades WHERE trade_id = ? AND account = ?", (trade_id, ACCOUNT)).fetchone()
        end = t["exit_time"] or now_ms()
        span = end - t["entry_time"]
        tf = "1m" if span <= 4 * 3_600_000 else "5m" if span <= 20 * 3_600_000 else "15m"
        step = tf_ms(tf)
        candles = [tuple(r) for r in self.q(
            "SELECT open_time, open, close, low, high FROM candles WHERE symbol = ? AND timeframe = ? AND open_time BETWEEN ? AND ?"
            " ORDER BY open_time", (t["symbol"], tf, t["entry_time"] - 40 * step, end + 20 * step))]
        return {"trade": dict(t), "context": ctx, "legs": state.get("legs", []), "paper": dict(paper) if paper else None,
                "candles": candles, "candle_tf": tf, "variant": t["variant_id"],
                "params": json.loads(self.one("SELECT params_json FROM variants WHERE id = ?", (t["variant_id"],)) or "{}")}

    def signal_record(self) -> dict[str, Any]:
        """The signal card's statistics (setups/card.py) for the Performance page: every group over 4 years and since
        1 Aug; rebuilt at most once an hour."""
        from tradeagent.setups.card import Cards

        return self.cached("signal_record", 3600, lambda: Cards(self.defaults).record(self.conn, self.baseline_id))

    def choices(self) -> dict[str, list[str]]:
        return {"coins": list(self.settings.exchange.symbols), "timeframes": list(self.settings.timeframes.trade),
                "variants": [r[0] for r in self.q("SELECT id FROM variants WHERE role != 'retired'"
                                                  " ORDER BY CASE role WHEN 'baseline' THEN 0 ELSE 1 END, id")]}

    # ---- learning ----------------------------------------------------------------------------
    def learning(self) -> dict[str, Any]:
        def build():
            root = self.defaults.root
            docs = []
            for path in sorted((root / "docs" / "research").glob("*.md"), reverse=True):
                text = path.read_text(encoding="utf-8")
                title = next((line[2:] for line in text.splitlines() if line.startswith("# ")), path.stem)
                docs.append({"title": title, "file": path.name, "text": text})
            lessons_path = root / "research" / "lessons.md"
            return {
                "baseline": self.baseline_params(),
                "history": [dict(r) for r in self.q("SELECT * FROM baseline_history ORDER BY adopted_at")],
                "docs": docs,
                "decisions": self.decision_log(root / "docs" / "REQUIREMENTS.md"),
                "lessons": lessons_path.read_text(encoding="utf-8") if lessons_path.exists() else None,
                "tested": {"variants": self.one("SELECT count(*) FROM variants") or 0,
                           "active": self.one("SELECT count(*) FROM variants WHERE role != 'retired'") or 0,
                           "shadow_trades": self.one("SELECT count(*) FROM trades WHERE book = 'exploration'") or 0,
                           "snapshots": self.one("SELECT count(*) FROM snapshots") or 0},
            }
        return self.cached("learning", 60, build)

    def experiments(self) -> dict[str, Any]:
        """The Experiment Manager's records with their numbers, and the newest research pack."""
        def build():
            from tradeagent.learning import experiments as ex

            settings = self.settings
            rows = ex.summary(self.conn, settings, baseline_id=self.baseline_id)
            pack = self.defaults.root / "research" / "packs" / "latest.md"
            return {
                "rows": rows,
                "counts": {status: sum(1 for r in rows if r["status"] == status) for status in
                           ("screening", "running", "reconfirming", "promoted", "lost", "rejected", "stopped")},
                "rules": settings.learning.model_dump(),
                "pack": {"at": int(pack.stat().st_mtime * 1000), "text": pack.read_text(encoding="utf-8")} if pack.exists() else None,
            }
        return self.cached("experiments", 30, build)

    def baseline_params(self) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT id, params_json FROM variants WHERE role = 'baseline'").fetchone()
        return {"id": row["id"], "params": json.loads(row["params_json"])} if row else None

    @staticmethod
    def decision_log(path: Path) -> list[dict[str, str]]:
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8")
        section = text.split("## 5. Decision log", 1)[-1]
        rows = []
        for line in section.splitlines():
            m = re.match(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(.+?)\s*\|$", line)
            if m:
                rows.append({"date": m.group(1), "text": m.group(2)})
        return rows[::-1]

    # ---- system ------------------------------------------------------------------------------
    def log_lines(self, level: str, search: str, limit: int = 400) -> list[str]:
        path = self.defaults.resolve(self.defaults.logging.file)
        if not path.exists():
            return []
        with path.open(encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-5000:]
        order = ["DEBUG", "INFO", "WARNING", "ERROR"]
        wanted = order[order.index(level):] if level in order else order
        out = [ln.rstrip() for ln in lines if any(f" {lv} " in ln[:40] or f" {lv}  " in ln[:40] for lv in wanted)
               and (not search or search.lower() in ln.lower())]
        return out[-limit:]

    def events(self, level: str | None, source: str | None, limit: int = 300) -> list[dict[str, Any]]:
        clauses, params = ["1 = 1"], []
        if level:
            clauses.append("level = ?")
            params.append(level)
        if source:
            clauses.append("source = ?")
            params.append(source)
        return [dict(r) for r in self.q("SELECT ts, level, source, message FROM events WHERE " + " AND ".join(clauses)
                                        + " ORDER BY ts DESC LIMIT ?", (*params, limit))]

    def coverage(self, hours: float) -> list[dict[str, Any]]:
        end = now_ms()
        return coverage(self.conn, self.settings.exchange.symbols, self.settings.all_timeframes, end - int(hours * 3_600_000), end)

    def gaps(self) -> list[dict[str, Any]]:
        end = now_ms()
        out = []
        for symbol in self.settings.exchange.symbols:
            for first, last in find_gaps(self.conn, symbol, "1m", end - 2 * DAY, end):
                out.append({"symbol": symbol, "from": first, "to": last, "minutes": (last - first) // 60_000 + 1})
        return out

    def indicator_versions(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.q("SELECT signal_version, settings_hash, created_at FROM indicator_settings"
                                        " ORDER BY signal_version DESC")]

    def resources_history(self) -> list[tuple[int, dict[str, Any]]]:
        return [(r["ts"], json.loads(r["data_json"])) for r in self.q(
            "SELECT ts, data_json FROM events WHERE source = 'resources' AND ts >= ? ORDER BY ts", (now_ms() - 7 * DAY,))]

    # ---- the pattern brain (its own database, data/brain.db; read only) -------------------------------------------------
    def _brain_conn(self) -> sqlite3.Connection | None:
        from tradeagent.brain import store as brain_store

        conn = brain_store.read_only(self.settings.resolve(self.settings.brain.db))
        if conn is not None:
            conn.row_factory = sqlite3.Row
        return conn

    def brain_overview(self) -> dict[str, Any] | None:
        def build() -> dict[str, Any] | None:
            conn = self._brain_conn()
            if conn is None:
                return None
            try:
                state = {r["key"]: json.loads(r["value"]) for r in conn.execute("SELECT key, value FROM state")}
                counts = {(r["source"], r["status"]): r["n"] for r in conn.execute(
                    "SELECT source, status, count(*) AS n FROM events GROUP BY source, status")}
                cats = {r["category"]: r["n"] for r in conn.execute(
                    "SELECT category, count(*) AS n FROM scores GROUP BY category")}
                return {"state": state, "counts": counts, "categories": cats, "setups": sum(cats.values())}
            finally:
                conn.close()
        return self.cached("brain_overview", 30, build)

    def brain_notes(self) -> dict[str, dict[str, dict[str, Any]]]:
        def build() -> dict[str, dict[str, dict[str, Any]]]:
            conn = self._brain_conn()
            if conn is None:
                return {}
            try:
                out: dict[str, dict[str, dict[str, Any]]] = {}
                for r in conn.execute("SELECT symbol, tf, candle, lines FROM notes"):
                    out.setdefault(r["symbol"], {})[r["tf"]] = {"candle": r["candle"], "lines": json.loads(r["lines"])}
                return out
            finally:
                conn.close()
        return self.cached("brain_notes", 30, build)

    def brain_events(self, hours: int = 48, coin: str | None = None, tf: str | None = None) -> list[dict[str, Any]]:
        def build() -> list[dict[str, Any]]:
            conn = self._brain_conn()
            if conn is None:
                return []
            try:
                sql = ("SELECT id, symbol, tf, trigger, side, candle, places, kind, status, price, stop, risk_pct, r,"
                       " exit_reason FROM events WHERE source = 'forward' AND candle >= ?")
                params: list[Any] = [now_ms() - hours * 3_600_000]
                if coin:
                    sql += " AND symbol = ?"
                    params.append(coin)
                if tf:
                    sql += " AND tf = ?"
                    params.append(tf)
                return [dict(r) for r in conn.execute(sql + " ORDER BY candle DESC, id DESC LIMIT 500", params)]
            finally:
                conn.close()
        return self.cached(f"brain_events:{hours}:{coin}:{tf}", 30, build)

    def brain_scores(self, pair: str | None, category: str | None, side: int | None, min_n: int, search: str,
                     order: str, limit: int = 300) -> list[dict[str, Any]]:
        def build() -> list[dict[str, Any]]:
            conn = self._brain_conn()
            if conn is None:
                return []
            try:
                sql, params = "SELECT * FROM scores WHERE n_all >= ?", [min_n]
                if pair:
                    sql += " AND pair = ?"
                    params.append(pair)
                if category:
                    sql += " AND category = ?"
                    params.append(category)
                if side:
                    sql += " AND side = ?"
                    params.append(side)
                if search:
                    sql += " AND (trigger LIKE ? OR setup LIKE ?)"
                    params += [f"%{search}%", f"%{search}%"]
                key = {"last12": "coalesce(r_l12, -9) DESC", "forward": "n_fwd > 0 DESC, coalesce(r_fwd, -9) DESC",
                       "all": "r_all DESC", "h2": "r_h2 DESC"}.get(order, "coalesce(r_l12, -9) DESC")
                return [dict(r) for r in conn.execute(f"{sql} ORDER BY {key} LIMIT ?", (*params, limit))]
            finally:
                conn.close()
        return self.cached(f"brain_scores:{pair}:{category}:{side}:{min_n}:{search}:{order}", 60, build)

    # ---- live trading (Phase 6) ----------------------------------------------------------------
    def live(self) -> dict[str, Any]:
        """Both environments: state, open trades with their orders on Binance, decisions, the last Binance Demo check."""
        from tradeagent.live.report import report

        return self.cached("live", 5, lambda: report(self.conn))

    def live_mode(self) -> str:
        from tradeagent.live.store import get_mode

        return get_mode(self.conn)

    def set_live_mode(self, mode: str) -> None:
        """off, demo or live: where new live trades go. Switching on approves the current strategy version for live."""
        from tradeagent.live.store import set_live_approval, set_mode

        if mode in ("demo", "live"):
            row = self.conn.execute("SELECT id, params_hash FROM variants WHERE role = 'baseline'").fetchone()
            if row is None:
                raise ValueError("there is no baseline strategy yet")
            if mode == "live":
                set_live_approval(self.conn, row["id"], row["params_hash"], "dashboard")
        set_mode(self.conn, mode, "dashboard")
        self.invalidate()

    def live_approval_needed(self) -> dict[str, Any] | None:
        """The current baseline when live has approved another version (None when nothing waits)."""
        from tradeagent.live.store import get_live_approval

        row = self.conn.execute("SELECT id, params_hash FROM variants WHERE role = 'baseline'").fetchone()
        approval = get_live_approval(self.conn)
        if row is None or approval is None or approval.get("params_hash") == row["params_hash"]:
            return None
        return {"variant_id": row["id"], "approved": approval.get("variant_id")}

    def approve_strategy_for_live(self) -> None:
        from tradeagent.live.store import set_live_approval

        row = self.conn.execute("SELECT id, params_hash FROM variants WHERE role = 'baseline'").fetchone()
        if row is not None:
            set_live_approval(self.conn, row["id"], row["params_hash"], "dashboard")
            self.invalidate()

    def live_command(self, env: str, trade_id: int, action: str, price: float | None = None) -> int:
        """The user's request for one open live trade (close, stop or target): the dashboard only writes it, the live
        trader does it on Binance within a second or two. Raises ValueError when the trade is no longer open."""
        from tradeagent.live.store import request_command

        command = request_command(self.conn, env, trade_id, action, price)
        self.invalidate()
        return command

    def live_checklist(self, probe: dict[str, Any] | None) -> list[dict[str, Any]]:
        from tradeagent.live.report import switch_checklist

        return switch_checklist(self.conn, self.settings, self.gate(), probe)
