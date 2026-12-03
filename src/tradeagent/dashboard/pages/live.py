"""Live: trading on Binance (Phase 6). Two tabs, Binance Demo (fake money) and Binance Live (real money): each shows
its wallet, the open trades with their stop-loss and take-profit on Binance and the profit or loss now, the closed trades
next to the demo trade of the same signal, and the signals it skipped. The mode switch sits at the top. Each open trade
can be closed, or its stop-loss or take-profit moved, from here (2026-12-03): the page writes the request and the live
trader does it on Binance."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from nicegui import run, ui

from tradeagent import exchanges
from tradeagent.dashboard.data import Store
from tradeagent.dashboard.theme import STATUS
from tradeagent.dashboard.widgets import (Section, Tile, card, column, empty, kpi_grid, lazy_expansion, money, pct, rr,
                                          set_rows, signed_slot, status_pill, tz_label, when)
from tradeagent.journal.db import now_ms
from tradeagent.live.report import stop_text, target_text, trade_context
from tradeagent.live.store import COMMAND_MAX_AGE_MS, current_stop

ENV = {"demo": ("Binance Demo", "fake money"), "live": ("Binance Live", "real money")}
MODES = {"off": ("idle", "Live trading is off"), "demo": ("warning", "Binance Demo is trading (fake money)"),
         "live": ("critical", "Binance Live is trading (real money)")}
RESULT = {"target": "Take-profit", "stop": "Stop-loss", "timeout": "Time limit", "kill switch": "Kill switch",
          "protective close": "Protective close", "stop + target": "TP part, then SL",
          "manual": "Closed on Binance (you)", "dashboard": "Closed by you (dashboard)"}
DOING = {"close": "closing…", "stop": "moving SL…", "target": "moving TP…"}  # a request the trader has not done yet


def _run_check(journal: Path, settings: Any, coin: str) -> tuple[bool, list[str]]:
    """The Binance Demo check from its own connection (blocking; run in a thread)."""
    from tradeagent.live.check import run_check

    lines: list[str] = []
    conn = sqlite3.connect(journal, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        return run_check(settings, conn, coin=coin, say=lines.append), lines
    finally:
        conn.close()


def open_rows(env_data: dict[str, Any]) -> list[dict[str, Any]]:
    """The open trades with the price now (Binance's mark price at the last check) and their profit or loss (also
    shown on Home)."""
    held = env_data["state"]["status"].get("positions") or {}
    fresh = now_ms() - COMMAND_MAX_AGE_MS
    pending = {c["live_trade_id"]: c["action"] for c in reversed(env_data.get("commands") or [])
               if c["status"] == "pending" and c["created_at"] >= fresh}
    rows = []
    for t in env_data["active"]:
        pos = held.get(t["symbol"]) or {}
        sign = 1 if t["side"] == "long" else -1
        entry = t["entry_fill"] or t["entry_ref"]
        mark = pos.get("mark")
        if not mark and pos.get("amount") and pos.get("unrealized") is not None and pos.get("entry"):
            mark = pos["entry"] + pos["unrealized"] / pos["amount"]  # from the coin's open profit when no mark is kept
        left = t["remaining"] or 0
        pnl = sign * (mark - entry) * left if mark and entry and left else None
        r = pnl / t["risk_usd"] if pnl is not None and t["risk_usd"] else None
        liq = pos.get("liquidation")
        user_tp = trade_context(t).get("user_tp")
        rows.append({
            "id": t["id"], "coin": t["symbol"], "tf": t["timeframe"], "side": t["side"].title(),
            "size": f"{left:g} · {money(entry * left)}" if entry and left else "–",
            "entry": f"{entry:g}" if entry else "–",
            "stop": stop_text(t).removeprefix("SL "),
            "target": target_text(t).removeprefix("TP "),
            "now": f"{mark:.6g}" if mark else "–",
            "pnl": round(pnl, 2) if pnl is not None else None, "r": round(r, 2) if r is not None else None,
            "liq": f"{liq:.6g}" if liq else "far",
            "opened": when(t["entry_time"]),
            "status": DOING.get(pending.get(t["id"]), "filling" if t["status"] == "entering" else "open"),
            # for the close / SL / TP dialogs
            "env": env_data["env"], "side_key": t["side"], "entry_val": entry, "mark_val": mark, "left": left,
            "risk": t["risk_usd"], "stop_val": current_stop(t),
            "target_val": user_tp.get("price") if user_tp else t["target"],
            "can_edit": bool(left > 0 and t["stop_on_binance"]),
        })
    return rows


def _closed_rows(env_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Closed trades (with a result) and the skipped signals (missed, skipped by a rule, not filled)."""
    closed, skipped = [], []
    for t in env_data["closed"]:
        if t["status"] == "closed":
            closed.append({
                "id": t["id"], "opened": when(t["entry_time"]), "closed": when(t["exit_time"]), "coin": t["symbol"],
                "side": t["side"].title(), "entry": f"{t['entry_fill']:g}" if t["entry_fill"] else "–",
                "exit": f"{t['exit_fill']:.6g}" if t["exit_fill"] else "–", "stop": f"{t['stop']:g}",
                "target": f"{t['target']:g}" if t["target"] else "–",
                "result": RESULT.get(t["exit_reason"] or "", t["exit_reason"] or ""),
                "pnl": round(t["pnl_usd"], 2) if t["pnl_usd"] is not None else None,
                "r": round(t["r_net"], 2) if t["r_net"] is not None else None,
                "fees": f"{t['fees_usd']:.2f}" if t["fees_usd"] is not None else "–",
                "demo": f"{t['demo_r']:+.2f}R" if t.get("demo_r") is not None else "–",
            })
        else:
            skipped.append({"id": t["id"], "time": when(t["entry_time"]), "coin": t["symbol"], "side": t["side"].title(),
                            "status": {"not_filled": "not filled", "missed": "missed", "rejected": "skipped by a rule",
                                       "error": "error"}.get(t["status"], t["status"]),
                            "why": t["reason"] or "", "check": t["shadow_check"] or ""})
    return closed, skipped


def build(store: Store) -> None:
    data = store.live()
    with ui.row().classes("w-full items-start justify-between gap-4"):
        with ui.column().classes("gap-1"):
            ui.label("Live").classes("page-title")
            ui.label("Real orders on Binance for the strategy's signals, with the stop-loss and take-profit sitting on "
                     "Binance. Test on Binance Demo, then switch to Binance Live yourself.").classes("page-intro")
        mode_box = Section(ui.row().classes("items-center gap-3"))

    with ui.tabs().props("align=left inline-label no-caps").classes("w-full page-tabs") as tabs:
        tab = {env: ui.tab(env, label=f"{name} · {kind}", icon="science" if env == "demo" else "rocket_launch")
               for env, (name, kind) in ENV.items()}
    panels: dict[str, dict[str, Any]] = {}
    with ui.tab_panels(tabs, value=tab["live" if data["mode"] == "live" else "demo"]).props("animated=false").classes(
            "w-full"):
        for env in ENV:
            with ui.tab_panel(tab[env]).classes("p-0 gap-4"):
                panels[env] = env_panel(store, env)

    def switch(mode: str) -> None:
        if mode == store.live_mode():  # the shown mode: nothing to do
            return
        if mode == "live":
            live_dialog(store, refresh)
            return
        texts = {"off": "No new live trades. Open live trades keep their stop-loss and take-profit on Binance and are "
                        "still managed until they close. To close them now, use the kill switch (Home > Close all).",
                 "demo": "New trades go to Binance Demo Trading (fake money). The demo account goes on as before."}
        if mode == "demo" and not exchanges.status(store.defaults.root / ".env").get("binance-demo", {}).get("configured"):
            ui.notify("Paste the Binance Demo Trading key first: Settings > Exchanges", type="warning")
            return
        with ui.dialog() as dialog, ui.card().classes("card gap-3 min-w-[420px]"):
            ui.label({"off": "Turn live trading off?", "demo": "Trade on Binance Demo?"}[mode]).classes("card-title")
            ui.label(texts[mode]).classes("text-sm")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

                def go() -> None:
                    store.set_live_mode(mode)
                    dialog.close()
                    ui.notify("Live trading is off" if mode == "off" else "Binance Demo is trading", type="positive")
                    refresh()
                ui.button("Confirm", on_click=go).props("unelevated no-caps")
        dialog.open()

    def refresh() -> None:
        data = store.live()
        mode = data["mode"]

        def mode_view() -> None:
            status_pill(*MODES[mode])
            with ui.element("div").classes("segmented"):
                for m, label, icon in (("off", "Off", "power_settings_new"), ("demo", "Binance Demo", "science"),
                                       ("live", "Binance Live", "rocket_launch")):
                    # No color prop: Quasar's text-primary would paint the label in the selected button's own color.
                    b = ui.button(label, icon=icon, color=None, on_click=lambda _, m=m: switch(m)).props(
                        "flat no-caps dense")
                    b.classes("seg-btn" + (" seg-on" if mode == m else "") + (" seg-live" if m == "live" else ""))
        mode_box.show((mode,), mode_view)
        for env, p in panels.items():
            p["refresh"](data["envs"][env], data)

    refresh()
    ui.timer(10.0, refresh)


def env_panel(store: Store, env: str) -> dict[str, Any]:
    """One environment's tab: its numbers, open trades, closed trades, skipped signals and its own card."""
    name = ENV[env][0]
    with kpi_grid():
        t_wallet = Tile("Wallet", f"{name}'s USDT futures wallet (realized), read at every check")
        t_equity = Tile("Equity", "Wallet plus the open trades' profit or loss")
        t_open = Tile("Open trades")
        t_net = Tile("Closed trades", "Net of Binance's fees and funding")
        t_today = Tile("Today (UTC)", "Closed today")
    notice = Section(ui.column().classes("w-full gap-2"))

    with card("Open trades", "Stop-loss and take-profit: ✓ = the order sits on Binance. P/L is at the last check, "
              "before fees. SL / TP move them on Binance; Close closes the trade at market.", classes="w-full"):
        open_table = ui.table(rows=[], row_key="id", columns=[
            column("coin", "Coin"), column("side", "Side"), column("size", "Size"), column("entry", "Entry", "right"),
            column("stop", "Stop-loss", "right"), column("target", "Take-profit", "right"), column("now", "Now", "right"),
            column("pnl", "P/L $", "right"), column("r", "R", "right"), column("liq", "Liquidation", "right"),
            column("opened", f"Opened ({tz_label()})"), column("status", "Status"),
            column("actions", "", "right", sortable=False),
        ]).classes("w-full").props("flat dense")
        signed_slot(open_table, "pnl")
        signed_slot(open_table, "r", "R")
        open_table.add_slot("body-cell-actions", """
            <q-td :props="props" style="white-space:nowrap">
              <template v-if="props.row.can_edit">
                <q-btn flat dense size="sm" no-caps label="SL" @click="$parent.$emit('edit_stop', props.row)">
                  <q-tooltip>Move the stop-loss</q-tooltip></q-btn>
                <q-btn flat dense size="sm" no-caps label="TP" @click="$parent.$emit('edit_target', props.row)">
                  <q-tooltip>Move the take-profit</q-tooltip></q-btn>
              </template>
              <q-btn flat dense size="sm" no-caps color="negative" label="Close"
                     @click="$parent.$emit('close_trade', props.row)"><q-tooltip>Close this trade at market</q-tooltip></q-btn>
            </q-td>""")
        no_open = Section()
        requests = Section(ui.column().classes("w-full gap-1"))

    def soon() -> None:
        """A request was sent: show the trader's answer without waiting for the 10-second refresh."""
        def again() -> None:
            store.invalidate()
            data = store.live()
            refresh(data["envs"][env], data)
        for delay in (1.5, 4.0):
            ui.timer(delay, again, once=True)

    open_table.on("edit_stop", lambda e: price_dialog(store, e.args, "stop", soon))
    open_table.on("edit_target", lambda e: price_dialog(store, e.args, "target", soon))
    open_table.on("close_trade", lambda e: close_dialog(store, e.args, soon))

    with card("Closed trades", "Each with its result on Binance; Demo = the demo account's trade of the same signal",
              classes="w-full"):
        closed_table = ui.table(rows=[], row_key="id", pagination=15, columns=[
            column("opened", f"Opened ({tz_label()})"), column("closed", "Closed"), column("coin", "Coin"),
            column("side", "Side"), column("entry", "Entry", "right"), column("exit", "Exit", "right"),
            column("stop", "Stop-loss", "right"), column("target", "Take-profit", "right"), column("result", "Result"),
            column("pnl", "P/L $", "right"), column("r", "R", "right"), column("fees", "Fees $", "right"),
            column("demo", "Demo", "right"),
        ]).classes("w-full").props("flat dense")
        signed_slot(closed_table, "pnl")
        signed_slot(closed_table, "r", "R")
        no_closed = Section()

    skipped_box: dict[str, Any] = {}

    def skipped_view() -> None:
        skipped_box["table"] = ui.table(rows=skipped_box.get("rows", []), row_key="id", pagination=10, columns=[
            column("time", f"Entry minute ({tz_label()})"), column("coin", "Coin"), column("side", "Side"),
            column("status", "What"), column("why", "Why"), column("check", "Against the demo")]).classes(
            "w-full").props("flat dense")
    with ui.column().classes("card w-full p-0 gap-0"):
        lazy_expansion("Skipped signals: missed, not filled, or stopped by a safety rule", skipped_view, icon="block")

    extra = demo_check_card(store) if env == "demo" else live_switch_card(store)

    def refresh(env_data: dict[str, Any], all_data: dict[str, Any]) -> None:
        s, state = env_data["summary"], env_data["state"]
        status = state["status"]
        wallet, equity = state["wallet"], state["equity"]
        t_wallet.set(money(wallet) if wallet is not None else "–",
                     f"checked {when(status.get('reconciled_at'))}" if status.get("reconciled_at") else "not connected yet")
        open_pnl = (equity - wallet) if equity is not None and wallet is not None else None
        t_equity.set(money(equity) if equity is not None else "–",
                     f"open trades {money(open_pnl, sign=True)}" if open_pnl is not None else "",
                     "profit" if (open_pnl or 0) > 0 else "loss" if (open_pnl or 0) < 0 else "")
        rows = open_rows(env_data)
        t_open.set(str(len(rows)), "stop-loss and take-profit on Binance" if rows else "none")
        t_net.set(money(s["pnl_usd"], sign=True),
                  f"{s['closed']} trades · {rr(s['expectancy_r'])} · win {pct(s['win_rate'])}" if s["closed"]
                  else "no closed trade yet", "profit" if s["pnl_usd"] > 0 else "loss" if s["pnl_usd"] < 0 else "")
        t_today.set(money(s["today_pnl"], sign=True), "closed today",
                    "profit" if s["today_pnl"] > 0 else "loss" if s["today_pnl"] < 0 else "")
        problems = [text for text in (status.get("blocked") or {}).values()]
        if status.get("incident"):
            problems.append(f"paused: {status['incident']['text']}")
        if (status.get("key_check") or {}).get("problem"):
            problems.append(status["key_check"]["problem"])

        def notice_view() -> None:
            for text in problems:
                with ui.row().classes("notice w-full items-center gap-2 no-wrap"):
                    ui.icon("info" if "manual" in text else "warning", size="18px").style(f"color:{STATUS['warning']}")
                    ui.label(text).classes("text-sm")
        notice.show(tuple(problems), notice_view)
        set_rows(open_table, rows)
        open_table.set_visibility(bool(rows))
        on = all_data["mode"] == env
        no_open.show((bool(rows), on), lambda: None if rows else empty(
            f"No open trade. The strategy's next signal trades here automatically." if on
            else f"No open trade. {name} is not switched on.", "inbox"))
        commands = env_data.get("commands") or []
        fresh = now_ms() - COMMAND_MAX_AGE_MS

        def requests_view() -> None:
            if not commands:
                return
            ui.label("Your requests in the last hour").classes("muted text-xs pt-2")
            for c in commands:
                what = {"close": "close at market", "stop": f"stop-loss to {c['price']:g}" if c["price"] else "stop-loss",
                        "target": f"take-profit to {c['price']:g}" if c["price"] else "take-profit"}[c["action"]]
                waiting = c["status"] == "pending" and c["created_at"] >= fresh
                state, icon = (("warning", "schedule") if waiting else ("good", "check_circle") if c["status"] == "done"
                               else ("critical", "error"))
                result = (c["result"] or "" if c["status"] != "pending" else
                          "waiting for the agent…" if waiting else "not done: the agent did not answer (is it running?)")
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.icon(icon, size="16px").style(f"color:{STATUS[state]}")
                    ui.label(f"{when(c['created_at'])} · {c['symbol'] or ''} {(c['side'] or '').lower()}: {what}").classes(
                        "text-sm")
                    ui.label(result).classes("muted text-xs")
        requests.show(tuple((c["id"], c["status"], c["created_at"] >= fresh) for c in commands), requests_view)
        closed, skipped = _closed_rows(env_data)
        set_rows(closed_table, closed)
        closed_table.set_visibility(bool(closed))
        no_closed.show(bool(closed), lambda: None if closed else empty("No closed trade yet.", "history"))
        skipped_box["rows"] = skipped
        if "table" in skipped_box:
            set_rows(skipped_box["table"], skipped)
        extra(env_data, all_data)

    return {"refresh": refresh}


def price_dialog(store: Store, row: dict[str, Any], what: str, after) -> None:
    """Move one open trade's stop-loss or take-profit. The page checks the price against the last mark price; the
    trader checks it again against Binance's price before it changes anything."""
    is_stop = what == "stop"
    name = "stop-loss" if is_stop else "take-profit"
    sign = 1 if row["side_key"] == "long" else -1
    entry, mark, left = row["entry_val"], row["mark_val"], row["left"] or 0
    current = row["stop_val"] if is_stop else row["target_val"]
    with ui.dialog() as dialog, ui.card().classes("card gap-3 w-[480px] max-w-[95vw]"):
        ui.label(f"Move the {name}: {row['coin']} {row['side_key']}").classes("card-title")
        ui.label(f"Entry {row['entry']} · now {row['now']} · {name} now {f'{current:g}' if current else 'none'}").classes(
            "text-sm text-2")
        price = ui.number(f"New {name}", value=current).classes("w-56").props("autofocus")
        hint = ui.label().classes("text-sm")
        ui.label(f"The agent places the new {name} on Binance within a second or two and keeps it from then on"
                 + (": the new stop goes on first, then the old one is cancelled." if is_stop else ".")).classes(
            "muted text-xs")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            confirm = ui.button(f"Move the {name}").props("unelevated no-caps")

        def problem() -> str | None:
            p = price.value
            if not p or p <= 0:
                return "Type a price."
            if mark and is_stop and sign * (mark - p) <= 0:
                return f"A stop-loss must be {'below' if sign > 0 else 'above'} the price now ({mark:.6g})."
            if mark and not is_stop and sign * (p - mark) <= 0:
                return f"A take-profit must be {'above' if sign > 0 else 'below'} the price now ({mark:.6g})."
            return None

        def update() -> None:
            why = problem()
            confirm.set_enabled(why is None)
            if why:
                hint.set_text(why)
                hint.classes(replace="text-sm loss")
                return
            result = sign * (price.value - entry) * left if entry else None
            if result is None:
                hint.set_text("")
            elif is_stop:
                hint.set_text(f"If it triggers: about {result:+.2f} USDT before fees"
                              + (f" (planned risk {row['risk']:.2f} USDT)." if row.get("risk") else "."))
            else:
                hint.set_text(f"If it fills: about {result:+.2f} USDT before fees"
                              + (f" ({result / row['risk']:+.2f}R)." if row.get("risk") else "."))
            hint.classes(replace="text-sm " + ("profit" if (result or 0) > 0 else "loss" if (result or 0) < 0 else ""))
        price.on_value_change(lambda _: update())
        update()

        def go() -> None:
            if problem():
                return
            try:
                store.live_command(row["env"], row["id"], what, float(price.value))
            except ValueError as exc:
                ui.notify(f"Not sent: {exc}", type="negative")
                return
            dialog.close()
            ui.notify(f"Sent: the agent moves the {name} on Binance now", type="positive")
            after()
        confirm.on_click(go)
    dialog.open()


def close_dialog(store: Store, row: dict[str, Any], after) -> None:
    with ui.dialog() as dialog, ui.card().classes("card gap-3 w-[460px] max-w-[95vw]"):
        ui.label(f"Close {row['coin']} {row['side_key']} at market?").classes("card-title")
        pnl = row.get("pnl")
        ui.label(("The entry order is cancelled; what has filled is closed at market." if row["status"] == "filling"
                  else "The position is closed at market on Binance; its stop-loss and take-profit are cancelled.")
                 + (f" P/L now about {pnl:+.2f} USDT before fees." if pnl is not None else "")).classes("text-sm")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

            def go() -> None:
                try:
                    store.live_command(row["env"], row["id"], "close")
                except ValueError as exc:
                    ui.notify(f"Not sent: {exc}", type="negative")
                    return
                dialog.close()
                ui.notify(f"Sent: the agent closes {row['coin']} now", type="positive")
                after()
            ui.button("Close at market", icon="close", on_click=go).props("unelevated no-caps color=negative")
    dialog.open()


def demo_check_card(store: Store):
    with card("Binance Demo check", "Every kind of order the trader sends, placed, seen, cancelled and closed on "
              "Binance Demo with a few test dollars, in about a minute. Switching to live needs a passed check from the "
              "last 7 days.", classes="w-full"):
        box = Section(ui.column().classes("w-full gap-1"))
        with ui.row().classes("items-center gap-3"):
            btn = ui.button("Run the check now", icon="science").props("outline no-caps")
            out = ui.label().classes("muted text-xs whitespace-pre-wrap")

    async def run_check() -> None:
        if not exchanges.status(store.defaults.root / ".env").get("binance-demo", {}).get("configured"):
            ui.notify("Paste the Binance Demo Trading key first: Settings > Exchanges", type="warning")
            return
        btn.disable()
        out.set_text("Running on Binance Demo...")
        try:
            ok, lines = await run.io_bound(_run_check, store.defaults.resolve(store.defaults.journal.path),
                                           store.settings, "XRP")
        finally:
            btn.enable()
        out.set_text("\n".join(lines))
        ui.notify("Binance Demo check passed" if ok else "Binance Demo check FAILED: see the steps",
                  type="positive" if ok else "negative")
        store.invalidate()
    btn.on_click(run_check)

    def refresh(env_data: dict[str, Any], all_data: dict[str, Any]) -> None:
        last = env_data["last_check"]

        def view() -> None:
            if not last:
                empty("No check yet. Paste the Binance Demo Trading key (Settings > Exchanges), then run it.", "science")
                return
            status_pill("good" if last["ok"] else "critical",
                        f"{'Passed' if last['ok'] else 'Failed'} {when(last['finished_at'])}")
            for s in last["steps"]:
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.icon("check" if s["ok"] else "close", size="16px").style(
                        f"color:{STATUS['good'] if s['ok'] else STATUS['critical']}")
                    ui.label(s["name"]).classes("text-sm w-[280px]")
                    ui.label(s.get("detail") or "").classes("muted text-xs flex-1")
        box.show(repr(last), view)
    return refresh


def live_switch_card(store: Store):
    with card("Switching to Binance Live", "What real-money trading needs; the button opens the checklist",
              classes="w-full"):
        box = Section(ui.column().classes("w-full gap-2"))

    def refresh(env_data: dict[str, Any], all_data: dict[str, Any]) -> None:
        gate = store.gate()
        live_ok = all_data["approval"]
        waiting = store.live_approval_needed()
        key = (gate.get("gate_met"), gate.get("gate_approved"), repr(live_ok), repr(waiting), all_data["mode"])

        def view() -> None:
            with ui.row().classes("w-full items-center gap-3"):
                if gate.get("gate_met"):
                    status_pill("good", "Go-live gate met")
                elif gate.get("gate_approved"):
                    status_pill("good", "Go-live gate approved by you")
                else:
                    status_pill("serious", "Go-live gate not met")
                status_pill("good" if live_ok else "idle",
                            f"Strategy for live: {live_ok['variant_id']}" if live_ok
                            else "Strategy: approved when you switch")
            ui.label("Needed: the real Binance key (Reading + Futures, withdrawals off, IP 185.228.92.43) in Settings > "
                     "Exchanges, $200–250 USDT in the USDT-M futures wallet, Binance in one-way position mode, and a "
                     "passed Binance Demo check.").classes("text-sm text-2")
            with ui.row().classes("gap-2"):
                if waiting:
                    ui.button(f"Approve {waiting['variant_id']} for live", icon="verified",
                              on_click=lambda: approve_dialog(store)).props("outline no-caps")
                if all_data["mode"] != "live":
                    ui.button("Open the checklist and switch to Binance Live", icon="rocket_launch",
                              on_click=lambda: live_dialog(store, lambda: None)).props("unelevated no-caps color=negative")
        box.show(key, view)
    return refresh


def approve_dialog(store: Store) -> None:
    waiting = store.live_approval_needed()
    if not waiting:
        return
    with ui.dialog() as dialog, ui.card().classes("card gap-3 min-w-[420px]"):
        ui.label("Approve the new strategy for live?").classes("card-title")
        ui.label(f"The demo now follows {waiting['variant_id']}; live still trades {waiting['approved']} and takes no "
                 "new trades until you approve.").classes("text-sm")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

            def go() -> None:
                store.approve_strategy_for_live()
                dialog.close()
                ui.notify("Approved for live trading", type="positive")
            ui.button("Approve", on_click=go).props("unelevated no-caps")
    dialog.open()


def live_dialog(store: Store, after) -> None:
    settings = store.settings
    rules = settings.live_account
    with ui.dialog() as dialog, ui.card().classes("card gap-3 w-[680px] max-w-[95vw]"):
        ui.label("Switch to Binance Live: real money").classes("card-title")
        ui.label("From the next signal on, the agent places real orders in your Binance futures account. Open demo "
                 "trades are not copied.").classes("text-sm")
        items_box = ui.column().classes("w-full gap-1")
        with items_box:
            ui.label("Checking your Binance key and wallet...").classes("muted text-sm")
        coins = ", ".join(rules.symbols or list(settings.exchange.symbols))
        budget = f"{rules.max_open_risk:.0%}" if rules.max_open_risk else "none"
        daily = f"{rules.daily_loss_stop:.0%}" if rules.daily_loss_stop else "off"
        hold = f"{settings.live.max_hold_hours} h" if settings.live.max_hold_hours else "none"
        chase = {"shadow": "like the demo", "always": "always", "off": "off"}[settings.live.chase]
        ui.label(f"Rules: risk {rules.risk_per_trade:.0%} a trade"
                 + (f" ({rules.risk_tier_a:.0%} on quality A)" if rules.risk_tier_a else "")
                 + f", open-risk budget {budget}, max {rules.max_positions or '∞'} open "
                 f"({rules.max_positions_per_coin or '∞'} a coin), daily loss stop {daily}, time limit {hold}, "
                 f"missed limits completed at market {chase}, "
                 f"{settings.live.margin_mode} margin, leverage up to {rules.leverage_cap:g}x, coins {coins}. Strategy "
                 f"{store.baseline_version()} ({store.baseline_id}). Change them in Settings > Live limits.").classes(
            "text-sm text-2")
        typed = ui.input("Type LIVE to confirm").classes("w-48")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            confirm = ui.button("Start live trading", icon="rocket_launch").props("unelevated color=negative no-caps")
        confirm.disable()
        ready = {"ok": False}

        def update_button() -> None:
            confirm.set_enabled(ready["ok"] and (typed.value or "").strip() == "LIVE")
        typed.on_value_change(lambda _: update_button())

        def go() -> None:
            if not ready["ok"] or (typed.value or "").strip() != "LIVE":
                return
            store.set_live_mode("live")
            dialog.close()
            ui.notify("Binance Live is on: the next signal trades real money", type="warning")
            after()
        confirm.on_click(go)

        async def probe() -> None:
            from tradeagent.live.report import probe_live

            answer = await run.io_bound(probe_live, settings)
            items = store.live_checklist(answer)
            items_box.clear()
            with items_box:
                for item in items:
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        ui.icon("check_circle" if item["ok"] else "cancel", size="18px").style(
                            f"color:{STATUS['good'] if item['ok'] else STATUS['critical']}")
                        ui.label(item["name"]).classes("text-sm flex-1")
                        ui.label(item["detail"]).classes("muted text-xs text-right")
            ready["ok"] = all(i["ok"] for i in items)
            update_button()
        dialog.open()
        ui.timer(0.1, probe, once=True)
