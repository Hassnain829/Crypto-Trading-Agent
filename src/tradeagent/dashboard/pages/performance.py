"""Results: one tab each for the demo account's money view, the strategy's statistics and breakdowns, the signal record
and the go-live gate."""

from __future__ import annotations

from nicegui import ui

from tradeagent.dashboard.data import Store
from tradeagent.dashboard.signal_card import record_view
from tradeagent.dashboard.theme import STATUS
from tradeagent.dashboard.widgets import (ChartOrEmpty, Section, Tile, bar_options, card, chart, column, empty,
                                          histogram_options, kpi_grid, lazy_tab_panels, line_options, money, palette, pct,
                                          progress, rr, set_options, set_series, signed_slot, tab_shown, when)

PERIODS = {"forward": "Forward test", "30d": "Last 30 days", "all": "All history"}


def build(store: Store) -> None:
    with ui.column().classes("gap-1"):
        ui.label("Results").classes("page-title")
        ui.label("How the demo account and the strategy did. The strategy's numbers come from its shadow trades: every "
                 "signal, after fees, slippage and funding.").classes("page-intro")
    with ui.tabs().props("align=left inline-label no-caps").classes("w-full page-tabs") as tabs:
        t_demo = ui.tab("demo", label="Demo account", icon="account_balance_wallet")
        t_strategy = ui.tab("strategy", label="Strategy", icon="insights")
        t_record = ui.tab("record", label="Signal record", icon="fact_check")
        t_gate = ui.tab("gate", label="Go-live gate", icon="flag")
    # Each tab is built when first opened, and its timer works only while it is shown.
    lazy_tab_panels(tabs, [(t_demo, lambda: demo_panel(store, tab_shown(tabs, t_demo)), "p-0 gap-4"),
                           (t_strategy, lambda: strategy_panel(store, tab_shown(tabs, t_strategy)), "p-0 gap-4"),
                           (t_record, lambda: record_panel(store, tab_shown(tabs, t_record)), "p-0 gap-4"),
                           (t_gate, lambda: gate_panel(store, tab_shown(tabs, t_gate)), "p-0 gap-4")], t_demo)


def demo_panel(store: Store, visible=lambda: True) -> None:
    with kpi_grid():
        t_pnl, t_ret, t_win = Tile("Net P/L"), Tile("Account %"), Tile("Win rate")
        t_exp, t_pf, t_dd, t_fees = Tile("Expectancy"), Tile("Profit factor"), Tile("Max drawdown"), Tile("Fees paid")

    with ui.row().classes("w-full gap-4 items-stretch"):
        with card("Balance", "Demo balance after each closed trade", classes="flex-1 min-w-[420px]"):
            eq = ChartOrEmpty(line_options([{"name": "Balance", "data": []}], "USDT", area=True), "260px",
                              "Starts with the first closed demo trade.")
        with card("Drawdown", "Distance below the previous balance high", classes="flex-1 min-w-[420px]"):
            dd = ChartOrEmpty(line_options([{"name": "Drawdown", "data": []}], "%", area=True), "260px",
                              "Starts with the first closed demo trade.")
    with card("Daily P/L", "Closed demo trades per UTC day", classes="w-full"):
        daily = ChartOrEmpty(bar_options([], []), "220px", "One bar per day with closed demo trades.")

    def refresh() -> None:
        p = palette()
        paper = store.paper()
        curve = store.equity_curve()
        t_pnl.set(money(paper["balance"] - paper["start"], sign=True), f"{paper['closed']} closed trades",
                  "profit" if paper["balance"] > paper["start"] else "loss" if paper["balance"] < paper["start"] else "")
        t_ret.set(pct(paper["return_pct"] / 100, 2, sign=True), f"from {money(paper['start'])}")
        t_win.set(pct(paper["win_rate"]), "of closed demo trades")
        t_exp.set(rr(paper["expectancy_r"]), "net R per trade")
        gate = store.gate()
        t_pf.set("–" if gate["profit_factor"] is None else f"{gate['profit_factor']:.2f}", "gross wins / gross losses")
        peak, worst, dd_points = None, 0.0, []
        for ts, bal in curve:
            peak = bal if peak is None else max(peak, bal)
            d = (bal - peak) / peak * 100 if peak else 0.0
            worst = min(worst, d)
            dd_points.append([ts, round(d, 2)])
        t_dd.set(f"{abs(worst):.1f}%", "largest drop from a high")
        t_fees.set(money(paper["fees"]), "entry and exit fees")
        set_series(eq.chart, [[ts, round(v, 2)] for ts, v in curve])  # charts redraw only when a trade closed
        eq.show(len(curve) > 1)
        series = dd.chart.options["series"][0]
        series["lineStyle"]["color"] = series["itemStyle"]["color"] = p["loss"]
        series["areaStyle"] = {"color": p["loss"], "opacity": 0.08}
        set_series(dd.chart, dd_points)
        dd.show(len(curve) > 1)
        days = store.daily_pnl()
        set_options(daily.chart, bar_options([d for d, _ in days], [round(v, 2) for _, v in days]))
        daily.show(bool(days))

    refresh()
    ui.timer(30.0, lambda: visible() and refresh())


def strategy_panel(store: Store, visible=lambda: True) -> None:
    with ui.row().classes("w-full items-center justify-between"):
        title = ui.label().classes("card-title")
        period = ui.toggle(PERIODS, value="all").props("no-caps unelevated")
    with kpi_grid():
        s_trades, s_win, s_exp, s_pf = Tile("Shadow trades"), Tile("Win rate"), Tile(
            "Expectancy", "Average net R per trade, with its 95% range."), Tile("Profit factor")
    with ui.row().classes("w-full gap-4 items-stretch"):
        with card("Cumulative R", "Running total of the strategy's net R", classes="flex-1 min-w-[420px]"):
            cum = chart(line_options([{"name": "Total R", "data": []}], "R"), "260px")
        with card("Result per trade", "How many trades ended in each R band", classes="flex-1 min-w-[420px]"):
            hist = chart(histogram_options([], [-1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2]), "260px")

    with card("Breakdowns", "The strategy's shadow trades split by one property at a time", classes="w-full"):
        breakdown_box = Section()
    chosen = {"tab": "Variant"}  # the breakdown tab the user picked: kept when the tables are rebuilt

    def refresh() -> None:
        per = period.value
        title.set_text(f"Strategy shadow trades · {PERIODS[per].lower()}")
        s = store.strategy(per)
        s_trades.set(f"{s['trades']:,}", f"total {s['total_r']:+.1f}R")
        s_win.set(pct(s["win_rate"]), "of closed shadow trades")
        ci = s["ci"]
        s_exp.set(rr(s["expectancy_r"]), f"95% range {ci[0]:+.2f} … {ci[1]:+.2f}R" if ci else "needs more trades",
                  "profit" if (s["expectancy_r"] or 0) > 0 else "loss" if (s["expectancy_r"] or 0) < 0 else "")
        s_pf.set("–" if s["profit_factor"] is None else f"{s['profit_factor']:.2f}",
                 f"positive in {pct(s['positive_windows'], 0)} of 50-trade windows" if s["positive_windows"] is not None else "")
        set_series(cum, [[ts, round(v, 2)] for ts, v in s["cumulative_r"]])
        set_options(hist, histogram_options(s["r_values"], [-1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2]))

        groups = store.breakdowns(per)
        variants = store.variants()
        variant_rows = [{"id": v["variant"], "group": v["name"] + (" (baseline)" if v["role"] == "baseline" else ""),
                         "trades": v["trades"], "win_rate": round((v["win_rate"] or 0) * 100, 1),
                         "expectancy_r": _round(v["expectancy_r"], 3), "total_r": round(v["total_r"], 1),
                         "profit_factor": _round(v["profit_factor"], 2), "delta": _round(v["delta_r"], 3)} for v in variants]
        group_rows = {name: [{"id": g["group"], "group": g["group"], "trades": g["trades"],
                              "win_rate": round((g["win_rate"] or 0) * 100, 1), "expectancy_r": _round(g["expectancy_r"], 3),
                              "total_r": round(g["total_r"], 1), "profit_factor": _round(g["profit_factor"], 2)}
                             for g in items] for name, items in groups.items()}

        def breakdown_view() -> None:
            names = ["Variant"] + list(group_rows)
            with ui.tabs().props("align=left dense no-caps") as tabs:
                tab_items = {n: ui.tab(n) for n in names}
            tabs.on_value_change(lambda e: chosen.update(tab=e.value))
            with ui.tab_panels(tabs, value=tab_items.get(chosen["tab"], tab_items["Variant"])).classes(
                    "w-full bg-transparent"):
                with ui.tab_panel(tab_items["Variant"]).classes("p-0"):
                    _group_table(variant_rows, with_delta=True)
                for name, rows in group_rows.items():
                    with ui.tab_panel(tab_items[name]).classes("p-0"):
                        if rows:
                            _group_table(rows)
                        else:
                            empty("No trades in this period yet.")
            tabs.value = chosen["tab"] if chosen["tab"] in tab_items else "Variant"
        breakdown_box.show((per, repr(variant_rows), repr(group_rows)), breakdown_view)

    period.on_value_change(lambda _: refresh())
    refresh()
    ui.timer(30.0, lambda: visible() and refresh())


def record_panel(store: Store, visible=lambda: True) -> None:
    with card("Signal record", "How often v4's signals were right (won = net R > 0, after costs): 4 years of the Python "
              "replay and since 1 Aug on the agent's own data, one property at a time", classes="w-full"):
        record_box = Section()

    def refresh() -> None:
        record = store.signal_record()
        record_box.show(repr(record), lambda: record_view(record))

    refresh()
    ui.timer(60.0, lambda: visible() and refresh())


def gate_panel(store: Store, visible=lambda: True) -> None:
    with card("Go-live gate", "The checks the demo results must pass before live trading; you still decide",
              classes="w-full"):
        gate_box = Section(ui.column().classes("w-full gap-3"))

    def refresh() -> None:
        gate = store.gate()
        checks = tuple((c["name"], c["ok"], c.get("waived"), c["value"], round(c["progress"], 3)) for c in gate["gate"])
        approval = gate.get("gate_approval")

        def gate_view() -> None:
            met = sum(1 for c in gate["gate"] if c["ok"])
            with ui.row().classes("items-center gap-2"):
                if gate["gate_met"]:
                    ui.label("Gate met: ready for your approval").classes("pill").style(f"color:{STATUS['good']}")
                elif gate.get("gate_approved"):
                    ui.label("Approved by you").classes("pill").style(f"color:{STATUS['good']}")
                ui.label(f"{met} of {len(gate['gate'])} checks met").classes("text-sm font-semibold")
            if approval:
                ui.label(f"Your go-live approval on {when(approval['at'])}: {approval.get('note') or ''}").classes(
                    "muted text-xs")
            for c in gate["gate"]:
                with ui.row().classes("w-full items-center gap-4 no-wrap"):
                    icon = ui.icon("check_circle" if c["ok"] else "verified_user" if c.get("waived") else
                                   "radio_button_unchecked", size="20px")
                    if c.get("waived"):
                        icon.style(f"color:{STATUS['warning']}")
                    else:
                        icon.classes("profit" if c["ok"] else "muted")
                    ui.label(c["name"][:1].upper() + c["name"][1:] + (" (waived by you)" if c.get("waived") else "")).classes(
                        "text-sm w-[300px]")
                    with ui.column().classes("flex-1"):
                        progress(c["progress"], c["ok"])
                    ui.label(c["value"]).classes("text-sm num w-[220px] text-right")
        gate_box.show((checks, gate["gate_met"], repr(approval)), gate_view)

    refresh()
    ui.timer(60.0, lambda: visible() and refresh())


def _round(v: float | None, digits: int) -> float | None:
    return None if v is None else round(v, digits)


def _group_table(rows: list[dict], with_delta: bool = False) -> None:
    cols = [column("group", "Group"), column("trades", "Trades", "right"), column("win_rate", "Win %", "right"),
            column("expectancy_r", "Expectancy", "right"), column("total_r", "Total R", "right"),
            column("profit_factor", "PF", "right")]
    if with_delta:
        cols.append(column("delta", "vs baseline", "right"))
    table = ui.table(rows=rows, columns=cols, row_key="id", pagination=20).classes("w-full").props("flat dense")
    signed_slot(table, "expectancy_r", "R", 3)
    signed_slot(table, "total_r", "R", 1)
    if with_delta:
        signed_slot(table, "delta", "R", 3)
