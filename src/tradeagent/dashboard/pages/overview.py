"""Home: what the agent is doing now. The money, every open trade (demo account and Binance) with its stop-loss,
take-profit and profit or loss, the agent and the kill switch, and the latest trades and warnings."""

from __future__ import annotations

from nicegui import ui

from tradeagent.dashboard.data import Store, now_ms
from tradeagent.dashboard.pages.live import open_rows
from tradeagent.dashboard.theme import STATUS
from tradeagent.dashboard.widgets import (ChartOrEmpty, Section, Tile, ago, card, column, empty, kpi_grid, line_options,
                                          local_time, money, pct, rr, set_rows, set_series, signed_slot, status_pill,
                                          tz_label, when)

FEED_COLORS = {"win": "profit", "loss": "loss", "warning": "", "error": "loss", "open": ""}
ENV_NAME = {"demo": "Binance Demo", "live": "Binance Live"}


def build(store: Store) -> None:
    with ui.column().classes("gap-1"):
        ui.label("Home").classes("page-title")
        ui.label("The demo account trades every signal of the strategy; Binance trades them too when you switch it on "
                 "(Live page). Every open trade is below with its stop-loss, take-profit and profit now.").classes(
            "page-intro")

    with kpi_grid():
        t_balance = Tile("Demo account", "Realized balance of the simulated demo account; equity adds the open trades.")
        t_today = Tile("Today (UTC)", "The demo account's closed and open trades since 00:00 UTC.")
        t_open = Tile("Open trades", "On the demo account and on Binance.")
        t_binance = Tile("Binance", "Where the agent trades on Binance (switch it on the Live page) and that wallet.")
        t_edge = Tile("Strategy edge", "Average net R per trade of the strategy's shadow trades since the forward test "
                      "started (every signal, after fees, slippage and funding).")

    with ui.row().classes("w-full gap-4 items-stretch"):
        with card("Demo account balance", "After each closed trade", classes="flex-[2] min-w-[420px]"):
            eq = ChartOrEmpty(line_options([{"name": "Balance", "data": []}], "USDT", area=True), "460px",
                              "The curve starts with the first closed demo trade.")
        with ui.column().classes("flex-1 min-w-[320px] gap-4"):
            with card("Agent", classes="w-full"):
                agent_box = Section(ui.column().classes("w-full gap-0"))
                with ui.row().classes("gap-2"):
                    start_btn = ui.button("Start", icon="play_arrow", on_click=lambda: agent_action("start")).props(
                        "outline dense no-caps")
                    stop_btn = ui.button("Stop", icon="stop", on_click=lambda: agent_action("stop")).props(
                        "outline dense no-caps")
                    restart_btn = ui.button("Restart", icon="restart_alt", on_click=lambda: agent_action("restart")).props(
                        "outline dense no-caps")
            with card("Kill switch", "Stops new trades on the demo account and on Binance; Close all also closes every "
                      "open trade. Learning goes on.", classes="w-full"):
                kill_box = Section(ui.column().classes("w-full gap-2"))

    with card("Open trades", "Every open trade with its stop-loss and take-profit. Now = the last price; P/L = the profit "
              "or loss at that price (exit costs included on the demo account). ✓ = the order sits on Binance.",
              classes="w-full"):
        positions = ui.table(rows=[], row_key="id", columns=[
            column("account", "Account"), column("coin", "Coin"), column("tf", "TF"), column("side", "Side"),
            column("opened", f"Opened ({tz_label()})"), column("entry", "Entry", "right"),
            column("stop", "Stop-loss", "right"), column("target", "Take-profit", "right"), column("now", "Now", "right"),
            column("pnl", "P/L $", "right"), column("r", "R", "right"),
        ]).classes("w-full").props("flat dense")
        signed_slot(positions, "pnl")
        signed_slot(positions, "r", "R")
        positions.add_slot("body-cell-account", f"""
            <q-td :props="props">
              <span class="pill" :style="props.value === 'Binance Live' ? 'color:{STATUS['critical']}' :
                (props.value === 'Binance Demo' ? 'color:{STATUS['warning']}' : '')">{{{{ props.value }}}}</span>
            </q-td>""")
        no_positions = Section()

    with card("Recent activity", "Trades opened and closed, and the agent's warnings", classes="w-full"):
        feed_box = Section(ui.column().classes("w-full gap-0"))

    def confirm_kill(mode: str) -> None:
        texts = {"off": "Resume trading: the demo account and Binance (when switched on) take new signals again.",
                 "pause": "Pause: no new trades. Open trades keep running to their stop-loss or take-profit.",
                 "close_all": "Close all: every open demo trade is closed at the last price in the next cycle, every "
                              "Binance trade is closed at market within seconds and its orders cancelled, then new "
                              "trades stay paused."}
        with ui.dialog() as dialog, ui.card().classes("card gap-3 min-w-[380px]"):
            ui.label("Kill switch").classes("card-title")
            ui.label(texts[mode]).classes("text-sm")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

                def go() -> None:
                    store.set_kill_switch(mode)
                    dialog.close()
                    ui.notify(f"Kill switch set to {mode.replace('_', ' ')}", type="positive")
                    if mode == "off" and store.supervisor:  # resuming needs a running agent
                        if store.supervisor.start_agent() == "started":
                            ui.notify("Agent starting; TradingView opens in debug mode if needed", type="info")
                    refresh()
                ui.button("Confirm", on_click=go).props(
                    "unelevated no-caps color=negative" if mode == "close_all" else "unelevated no-caps")
        dialog.open()

    def agent_action(action: str) -> None:
        sup = store.supervisor
        if sup is None:
            ui.notify("Agent control is not available in this dashboard process", type="warning")
            return
        if action == "start":
            result = sup.start_agent()
            ui.notify("Agent is already running" if result == "already running"
                      else "Agent starting; TradingView opens in debug mode if needed", type="positive")
            refresh()
            return
        texts = {"stop": "Stop the agent: no TradingView reads, no trades and no learning until you press Start. "
                         "It stays stopped after a dashboard restart. It finishes the current step first (a few seconds).",
                 "restart": "Restart the agent: it finishes the current step, stops, and starts again within a minute."}
        with ui.dialog() as dialog, ui.card().classes("card gap-3 min-w-[380px]"):
            ui.label(f"{action.title()} the agent").classes("card-title")
            ui.label(texts[action]).classes("text-sm")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

                def go() -> None:
                    sup.stop_agent() if action == "stop" else sup.restart_agent()
                    dialog.close()
                    ui.notify("Stop requested" if action == "stop" else "Restart requested", type="positive")
                    refresh()
                ui.button("Confirm", on_click=go).props(
                    "unelevated no-caps color=negative" if action == "stop" else "unelevated no-caps")
        dialog.open()

    def refresh() -> None:
        paper = store.paper()
        gate = store.gate()
        status = store.agent_status()
        health = store.health()
        live = store.live()
        mode = live["mode"]

        t_balance.set(money(paper["balance"]), f"equity {money(paper['equity'])} · "
                      f"{pct(paper['return_pct'] / 100, 1, sign=True)} since the start")
        t_today.set(money(paper["today_pnl"], sign=True), pct(paper["today_pct"] / 100, 2, sign=True),
                    "profit" if paper["today_pnl"] > 0 else "loss" if paper["today_pnl"] < 0 else "")
        live_rows = {env: open_rows(live["envs"][env]) for env in ENV_NAME}
        counts = [f"{len(paper['positions'])} demo account"] + [f"{len(rows)} {ENV_NAME[env]}"
                                                                 for env, rows in live_rows.items() if rows]
        t_open.set(str(len(paper["positions"]) + sum(len(rows) for rows in live_rows.values())), " · ".join(counts))
        if mode in ENV_NAME:
            state = live["envs"][mode]["state"]
            t_binance.set(money(state["wallet"]) if state["wallet"] is not None else "–",
                          f"{ENV_NAME[mode]} is trading" + (" · real money" if mode == "live" else " · fake money"))
        else:
            t_binance.set("Off", "switch it on the Live page")
        exp = gate["strategy_expectancy_r"]
        t_edge.set(rr(exp), f"{gate['strategy_trades']} shadow trades · win {pct(gate['strategy_win_rate'])}",
                   "profit" if exp and exp > 0 else "loss" if exp and exp < 0 else "")

        curve = store.equity_curve()
        set_series(eq.chart, [[t, round(v, 2)] for t, v in curve])  # only a new closed trade redraws the chart
        eq.show(len(curve) > 1)

        rows = [{"id": f"paper-{x['id']}", "account": "Demo account", "coin": x["symbol"], "tf": x["timeframe"],
                 "side": x["side"].title(), "opened": when(x["entry_time"]), "entry": f"{x['entry_fill']:g}",
                 "stop": f"{x['stop']:g}", "target": f"{x['target']:g}" if x.get("target") else "–",
                 "now": f"{x['last_price']:g}" if x["last_price"] else "–",
                 "pnl": round(x["unrealized_usd"], 2), "r": round(x["unrealized_r"], 2)} for x in paper["positions"]]
        for env, items in live_rows.items():
            rows += [{"id": f"{env}-{x['id']}", "account": ENV_NAME[env], "coin": x["coin"], "tf": x["tf"],
                      "side": x["side"], "opened": x["opened"], "entry": x["entry"], "stop": x["stop"],
                      "target": x["target"], "now": x["now"], "pnl": x["pnl"], "r": x["r"]} for x in items]
        set_rows(positions, rows)
        positions.set_visibility(bool(rows))
        no_positions.show(bool(rows), lambda: None if rows else empty(
            "No open trade. New signals appear here as soon as the agent takes them.", "inbox"))

        labels = {"running": ("good", "Running"), "starting": ("warning", "Starting"),
                  "stalled": ("serious", "No cycle for a while"), "stopped": ("critical", "Stopped")}
        st, text = labels[status["state"]]
        if status["state"] == "stopped" and status["wanted"] == "stopped":
            text = "Stopped by you (press Start)"
        elif status["state"] == "stopped":
            text = "Stopped: the dashboard starts it again within a minute"
        elif status["state"] == "starting":  # the first read is at the next 5-minute candle close
            first_read = (now_ms() // 300_000 + 1) * 300_000
            text = f"Starting: first read at {local_time(first_read).strftime('%H:%M')}"
        beat = status["heartbeat"] or {}
        offset = beat.get("clock_offset_ms")
        late = [f"{c['symbol']} {c['timeframe']}" for c in health["charts"] if c["status"] != "good"]
        fresh = len(health["charts"]) - len(late)
        reads = f"{fresh}/{len(health['charts'])} up to date" + (f" · late: {', '.join(late[:3])}" if late else "")
        rows_kv = (("Last cycle", ago(status["last_cycle_age_s"])),
                   ("TradingView charts", reads),
                   (f"{store.settings.venue} 1m candles", ago(health["binance"]["age_s"])),
                   ("Strategy", f"{store.baseline_version()} ({store.baseline_id or '–'})"),
                   ("Running since", when(status["started_at"]) if status["state"] != "stopped" else "–"),
                   ("RAM / CPU", f"{health['machine']['ram_used_pct']:.0f}% / {health['machine']['cpu_pct']:.0f}%"))
        clock_off = offset is not None and abs(offset) > 1000

        def agent_view() -> None:
            with ui.row().classes("pb-2"):
                status_pill(st, text)
            for k, v in rows_kv:
                with ui.element("div").classes("kv-row w-full"):
                    ui.label(k).classes("text-2")
                    ui.label(v).classes("num text-right")
            if clock_off:
                ui.label(f"This computer's clock is {-offset / 1000:+.1f} s off; the agent corrects for it with the "
                         "exchange's time.").classes("muted text-xs pt-1")
        agent_box.show((st, text, rows_kv, clock_off), agent_view)
        running = status["state"] != "stopped"
        start_btn.set_enabled(not running)  # unchanged values send nothing
        stop_btn.set_enabled(running)
        restart_btn.set_enabled(running)

        kill = store.kill_switch()

        def kill_view() -> None:  # rebuilt only when the switch changes, so a click on these buttons is never lost
            names = {"off": ("good", "Trading"), "pause": ("warning", "Paused: no new trades"),
                     "close_all": ("serious", "Closing everything")}
            status_pill(*names.get(kill, ("idle", kill)))
            with ui.row().classes("gap-2"):
                ui.button("Resume", icon="play_arrow", on_click=lambda: confirm_kill("off")).props(
                    "outline dense no-caps").set_enabled(kill != "off")
                ui.button("Pause", icon="pause", on_click=lambda: confirm_kill("pause")).props(
                    "outline dense no-caps").set_enabled(kill != "pause")
                ui.button("Close all", icon="stop", on_click=lambda: confirm_kill("close_all")).props(
                    "outline dense no-caps color=negative")
        kill_box.show(kill, kill_view)

        items = store.feed(15)

        def feed_view() -> None:
            if not items:
                empty("Nothing yet. Trades and warnings show up here.", "notifications_none")
            for item in items:
                with ui.row().classes("feed-row w-full items-start gap-3 no-wrap"):
                    ui.icon(item["icon"], size="18px").classes(FEED_COLORS.get(item["kind"], "") or "muted")
                    ui.label(item["text"]).classes(f"text-sm flex-1 {FEED_COLORS.get(item['kind'], '')}")
                    ui.label(when(item["ts"])).classes("muted text-xs num")
        feed_box.show(tuple((i["ts"], i["kind"], i["text"]) for i in items), feed_view)

    refresh()
    ui.timer(15.0, refresh)  # the agent writes once per 5-minute cycle; faster refreshes only load the VPS

