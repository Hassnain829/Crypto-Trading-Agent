"""`tradeagent live ...`: status, the Binance Demo check, a read-only comparison with Binance, the mode (off or demo
only: Binance Live is switched on in the dashboard, after its checklist) and recording the user's go-live approval."""

from __future__ import annotations

import time
from typing import Any

from tradeagent.config import load_settings
from tradeagent.journal import connect, migrate


def _conn(settings: Any):
    conn = connect(settings.resolve(settings.journal.path))
    migrate(conn)
    return conn


def _hhmm(ms: int | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ms / 1000)) + " UTC" if ms else "-"


def run(args: Any) -> int:
    settings = load_settings()
    conn = _conn(settings)
    try:
        if args.action == "status":
            return status(conn)
        if args.action == "check":
            from tradeagent.live.check import run_check

            print(f"Binance Demo check on {args.coin} (fake money; a few dollars, cleaned up afterwards):")
            return 0 if run_check(settings, conn, coin=args.coin) else 1
        if args.action == "compare":
            return compare(settings, args.env)
        if args.action == "mode":
            from tradeagent.live.store import get_mode, set_mode

            if args.mode is None:
                print(f"live mode: {get_mode(conn)}")
                return 0
            set_mode(conn, args.mode, "cli")
            print(f"live mode set to {args.mode}" + (" (new trades go to Binance Demo Trading, fake money)"
                                                     if args.mode == "demo" else ""))
            return 0
        if args.action == "approve-gate":
            from tradeagent.live.store import set_gate_approval

            set_gate_approval(conn, args.waive or [], args.note, "user")
            print(f"go-live approval recorded; waived: {', '.join(args.waive or []) or 'nothing'}")
            return 0
    finally:
        conn.close()
    return 2


def status(conn: Any) -> int:
    from tradeagent.live.report import report
    from tradeagent.live.store import current_stop

    r = report(conn)
    approval = r["approval"]
    print(f"live mode: {r['mode']} (since {_hhmm(r['since'])})")
    print(f"strategy approved for live: {approval['variant_id'] if approval else 'none yet'}")
    if r["gate_approval"]:
        g = r["gate_approval"]
        print(f"go-live approval: {_hhmm(g['at'])}, waived: {', '.join(g.get('waived') or []) or 'nothing'}")
    for env, e in r["envs"].items():
        s, state = e["summary"], e["state"]
        print(f"\n{env}: wallet {state['wallet'] if state['wallet'] is not None else '-'} USDT, "
              f"{len(e['active'])} open, {s['closed']} closed, net {s['pnl_usd']:+.2f} USDT"
              + (f", {s['expectancy_r']:+.3f}R a trade" if s["expectancy_r"] is not None else ""))
        status_json = state["status"]
        if status_json.get("blocked"):
            print(f"  blocked: {status_json['blocked']}")
        for t in e["active"]:
            print(f"  open {t['symbol']} {t['timeframe']} {t['side']} {t['remaining']:g} at {t['entry_fill'] or 0:g}: "
                  f"SL {current_stop(t):g} {'on Binance' if t['stop_on_binance'] else 'MISSING'}, "
                  f"TP {t['target']:g} {'on Binance' if t['target_on_binance'] else 'missing'}")
        for t in e["closed"][:10]:
            print(f"  {t['status']:<10} {t['symbol']} {t['side']:<5} {_hhmm(t['entry_time'])}: "
                  + (f"{t['exit_reason']}, {t['r_net']:+.2f}R, {t['pnl_usd']:+.2f} USDT" if t["status"] == "closed"
                     else (t["reason"] or "")))
        if e["last_check"]:
            c = e["last_check"]
            print(f"  last Binance Demo check: {'passed' if c['ok'] else 'FAILED'} at {_hhmm(c['finished_at'])}")
    return 0


def compare(settings: Any, env: str) -> int:
    """Read-only: Binance's positions and open orders of the agent's coins next to the records (nothing is changed)."""
    from tradeagent.live.exchange import ExchangeError, describe, from_settings
    from tradeagent.live.store import ACTIVE, LiveStore

    ex = from_settings(settings, env)
    if ex is None:
        print(f"no {env} key in .env")
        return 1
    conn = _conn(settings)
    try:
        ex.load()
        store = LiveStore(conn)
        positions = {p.symbol: p for p in ex.positions()}
        for coin in settings.exchange.symbols:
            sym = ex.symbol_id(settings.market(coin))
            want = sum((1 if t["side"] == "long" else -1) * (t["remaining"] or 0) for t in store.trades(env, ACTIVE)
                       if t["symbol"] == coin)
            have = positions[sym].amount if sym in positions else 0.0
            orders = [o.client_id for o in ex.open_orders(sym)]
            algos = [o.client_id for o in ex.open_algos(sym)]
            print(f"{coin}: Binance {have:+g}, records {want:+g}{'  <- differs' if abs(have - want) > 1e-9 else ''}; "
                  f"open orders {orders or '-'}; stops {algos or '-'}")
    except ExchangeError as exc:
        print(f"Binance: {describe(exc)}")
        return 1
    finally:
        conn.close()
    return 0
