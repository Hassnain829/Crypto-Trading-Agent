"""What the live trader did, for the dashboard, the command line and the phone: per environment its state, open trades
with their orders on Binance, closed trades next to the demo trade of the same signal, and the checklist for switching
to Binance Live."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from tradeagent.journal.db import now_ms
from tradeagent.live import ENVS
from tradeagent.live.check import last_check, last_passed
from tradeagent.live.store import ACTIVE, LiveStore, get_gate_approval, get_live_approval, get_mode, mode_since

DAY = 86_400_000


def env_report(conn: sqlite3.Connection, env: str, closed_limit: int = 50) -> dict[str, Any]:
    store = LiveStore(conn)
    state = store.state(env)
    active = []
    for t in store.trades(env, ACTIVE):
        orders = store.orders(t["id"])
        working = [o for o in orders if o["status"] in ("sending", "new", "partially_filled", "unknown")]
        active.append({**dict(t), "stop_on_binance": any(o["role"] == "stop" for o in working),
                       "target_on_binance": any(o["role"] == "target" for o in working),
                       "orders": [dict(o) for o in orders]})
    closed = [dict(r) for r in conn.execute(
        "SELECT l.*, a.r_net AS demo_r, a.pnl_usd AS demo_pnl, a.status AS demo_status, a.entry_fill AS demo_fill"
        " FROM live_trades l LEFT JOIN account_trades a ON a.trade_id = l.trade_id AND a.account = 'paper'"
        " WHERE l.env = ? AND l.status NOT IN ('entering', 'open') ORDER BY l.entry_time DESC, l.id DESC LIMIT ?",
        (env, closed_limit))]
    done = [t for t in closed if t["status"] == "closed"]
    wins = [t["pnl_usd"] for t in done if (t["pnl_usd"] or 0) > 0]
    losses = [t["pnl_usd"] for t in done if (t["pnl_usd"] or 0) < 0]
    today = now_ms() - now_ms() % DAY
    totals = conn.execute(
        "SELECT count(*), coalesce(sum(pnl_usd), 0), coalesce(sum(fees_usd), 0), coalesce(sum(funding_usd), 0),"
        " avg(r_net) FROM live_trades WHERE env = ? AND status = 'closed'", (env,)).fetchone()
    today_pnl = conn.execute("SELECT coalesce(sum(pnl_usd), 0) FROM live_trades WHERE env = ? AND status = 'closed'"
                             " AND exit_time >= ?", (env, today)).fetchone()[0]
    slippage = [((t["entry_fill"] - t["demo_fill"]) / t["demo_fill"] * (1 if t["side"] == "long" else -1))
                for t in done if t["entry_fill"] and t["demo_fill"]]
    return {
        "env": env, "state": state, "active": active, "closed": closed,
        "summary": {"closed": totals[0], "pnl_usd": totals[1], "fees_usd": totals[2], "funding_usd": totals[3],
                    "expectancy_r": totals[4], "today_pnl": today_pnl,
                    "win_rate": len(wins) / len(done) if done else None,
                    "profit_factor": sum(wins) / -sum(losses) if losses else None,
                    "avg_entry_slippage": sum(slippage) / len(slippage) if slippage else None,
                    "not_filled": sum(1 for t in closed if t["status"] == "not_filled"),
                    "mismatches": sum(1 for t in closed + active if (t.get("shadow_check") or "").startswith("MISMATCH"))},
        "last_check": last_check(conn, env) if env == "demo" else None,
    }


def report(conn: sqlite3.Connection) -> dict[str, Any]:
    return {"mode": get_mode(conn), "since": mode_since(conn), "approval": get_live_approval(conn),
            "gate_approval": get_gate_approval(conn), "envs": {env: env_report(conn, env) for env in ENVS}}


def switch_checklist(conn: sqlite3.Connection, settings: Any, gate: dict[str, Any], live_probe: dict[str, Any] | None
                     ) -> list[dict[str, Any]]:
    """What switching to Binance Live needs (docs/phases/phase-6-live-trading.md §7). `gate` is account_report()'s gate;
    `live_probe` is probe_live()'s answer (None while it has not run)."""
    approval = get_gate_approval(conn)
    gate_ok = gate.get("gate_met") or gate.get("gate_approved")  # an approval covers only the checks it waives
    passed = last_passed(conn, "demo")
    days = settings.live.demo_check_days
    check_ok = not days or (passed is not None and now_ms() - passed <= days * DAY)
    probe = live_probe or {}
    items = [
        {"name": "Go-live gate met or approved by you", "ok": bool(gate_ok),
         "detail": "met" if gate.get("gate_met") else (f"approved by you ({', '.join(approval.get('waived') or [])} waived)"
                                                       if approval else "not met")},
        {"name": f"Binance Demo check passed in the last {days:g} days", "ok": check_ok,
         "detail": "not needed" if not days else ("never passed" if passed is None else
                                                  f"passed {(now_ms() - passed) / DAY:.1f} days ago")},
        {"name": "The real API key: futures on, withdrawals off, IP-restricted", "ok": probe.get("key_ok") is True,
         "detail": probe.get("key_detail") or "checked when you open this dialog"},
        {"name": f"At least {settings.live.min_live_balance:g} USDT in the futures wallet",
         "ok": (probe.get("wallet") or 0) >= settings.live.min_live_balance,
         "detail": f"{probe['wallet']:.2f} USDT" if probe.get("wallet") is not None else "read when you open this dialog"},
        {"name": "Binance in one-way position mode (the agent sets it when no position is open)",
         "ok": probe.get("hedge_ok", False),
         "detail": probe.get("hedge_detail") or "read when you open this dialog"},
        {"name": "Manual positions on the agent's coins (their signals are skipped while open)", "ok": True,
         "detail": ", ".join(probe["foreign"]) if probe.get("foreign") else "none"},
    ]
    return items


def probe_live(settings: Any) -> dict[str, Any]:
    """The real key's permissions, the futures wallet and positions on the agent's coins (blocking; run in a thread)."""
    from tradeagent.live.exchange import ExchangeError, describe, from_settings
    from tradeagent.live.trader import key_problem

    ex = from_settings(settings, "live")
    if ex is None:
        return {"key_ok": False, "key_detail": "no Binance key in .env (Settings > Exchanges > Binance)"}
    try:
        ex.load()
        problem = key_problem(ex.api_restrictions())
        account = ex.account()
        coins = {ex.symbol_id(settings.market(c)): c for c in settings.exchange.symbols}
        held = ex.positions()
        foreign = [f"{coins[p.symbol]} {p.amount:+g}" for p in held if p.symbol in coins]
        hedged = ex.hedge_mode()
    except ExchangeError as exc:
        return {"key_ok": False, "key_detail": describe(exc)}
    hedge_ok = not hedged or not held  # in hedge mode with open positions Binance refuses the switch to one-way
    hedge_detail = ("one-way" if not hedged else "hedge mode, no open position: the agent switches it to one-way"
                    if not held else "hedge mode with open positions: switch Binance Futures to one-way (Preferences > "
                                     "Position Mode) or close them first")
    return {"key_ok": problem is None, "key_detail": problem or "right", "wallet": account.wallet,
            "equity": account.equity, "foreign": foreign, "hedge_ok": hedge_ok, "hedge_detail": hedge_detail}


def status_lines(conn: sqlite3.Connection, prices: dict[str, float] | None = None) -> list[str]:
    """Live positions for the phone's 'status' answer (empty when nothing is live)."""
    lines = []
    for env in ENVS:
        r = env_report(conn, env, closed_limit=0)
        if not r["active"] and get_mode(conn) != env:
            continue
        name = "LIVE" if env == "live" else "BINANCE DEMO"
        wallet = r["state"]["wallet"]
        lines.append(f"\n{name}: {len(r['active'])} open" + (f", wallet {wallet:.2f} USDT" if wallet is not None else ""))
        for t in r["active"]:
            price = (prices or {}).get(t["symbol"])
            pnl = ""
            if price is not None and t["entry_fill"]:
                sign = 1 if t["side"] == "long" else -1
                open_pnl = sign * (price - t["entry_fill"]) * (t["remaining"] or 0)
                pnl = f"\nNow {price:.6g}: {open_pnl:+.2f} USDT ({open_pnl / t['risk_usd']:+.2f}R)" if t["risk_usd"] else ""
            lines.append(f"{t['symbol']} {t['timeframe']} {t['side']} {t['remaining'] or 0:g}: entry {t['entry_fill'] or 0:.6g}, "
                         f"SL {t['stop']:.6g} {'✓' if t['stop_on_binance'] else '✗'}, TP {t['target']:.6g} "
                         f"{'✓' if t['target_on_binance'] else '✗'}{pnl}")
    return lines


def trade_context(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return json.loads(row["context_json"] or "{}")
