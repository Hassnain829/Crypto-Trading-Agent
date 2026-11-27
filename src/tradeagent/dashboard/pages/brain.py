"""Brain: the agent's own chart reading (structure, zones, candle formations, chart patterns, indicator methods), the
setups it sees recorded as paper trades, and the scoreboard of every setup against chance. It never trades."""

from __future__ import annotations

import time

from nicegui import ui

from tradeagent.brain.library import LOCS, PAIRS
from tradeagent.dashboard.data import Store
from tradeagent.dashboard.widgets import (ago, card, chip_slot, column, empty, lazy_tab_panels, set_rows, signed_slot,
                                          tab_shown, tz_label, when)

TF_ORDER = ("1d", "4h", "1h", "15m")
CATEGORY = {"robust": "robust", "now": "works now", "before": "worked before", "": ""}


def build(store: Store, header: bool = True) -> None:
    """The Brain tab of Research (header=False there)."""
    if header:
        ui.label("Brain").classes("page-title")
    with ui.column().classes("gap-1"):
        ui.label("The agent's own chart reading on 1d, 4h, 1h and 15m, from its Binance candles: market structure, order "
                 "blocks and gaps, liquidity, candle formations, chart patterns and indicator methods. Every setup it "
                 "sees (a trigger on a lower timeframe at a place on a higher one) is recorded as a paper trade, and the "
                 "scoreboard shows how each setup did, next to chance. The brain does not trade: v4 trades the demo.").classes(
            "page-intro")
    info = store.brain_overview()
    if info is None:
        with card(classes="w-full"):
            empty("The brain has not run yet. It starts after the agent's next cycle (or run `tradeagent brain step`).")
        return
    with ui.tabs().props("align=left dense").classes("w-full") as tabs:
        t_read = ui.tab("Chart reading", icon="visibility")
        t_seen = ui.tab("Setups seen", icon="bolt")
        t_score = ui.tab("Scoreboard", icon="leaderboard")
        t_how = ui.tab("How it works", icon="help_outline")
    lazy_tab_panels(tabs, [(t_read, lambda: reading_panel(store, tab_shown(tabs, t_read)), "p-0 gap-4"),
                           (t_seen, lambda: seen_panel(store), "p-0"),
                           (t_score, lambda: score_panel(store), "p-0"),
                           (t_how, lambda: how_panel(store), "p-0")], t_read)


def reading_panel(store: Store, visible=lambda: True) -> None:
    info = store.brain_overview() or {"state": {}}
    state = info["state"]
    moon = state.get("moon") or {}
    with ui.row().classes("items-center gap-3"):
        ui.label(f"Last read {ago(time.time() - state['step_at'] / 1000) if state.get('step_at') else 'never'}").classes(
            "muted text-sm")
        if moon:
            ui.label(f"Moon: {'waxing' if moon.get('waxing') else 'waning'}; next new moon {when(moon.get('next_new'))},"
                     f" next full moon {when(moon.get('next_full'))} ({tz_label()})").classes("muted text-sm")
    holder = ui.row().classes("w-full gap-4 items-stretch")

    def load() -> None:
        notes = store.brain_notes()
        holder.clear()
        with holder:
            if not notes:
                empty("No chart notes yet.")
                return
            for sym in sorted(notes):
                with card(sym, "What the brain sees at each timeframe's newest closed candle",
                          classes="flex-1 min-w-[420px]"):
                    for tf in TF_ORDER:
                        note = notes[sym].get(tf)
                        if not note:
                            continue
                        with ui.column().classes("gap-0 w-full"):
                            ui.label(f"{tf} · candle {when(note['candle'])}").classes("text-sm font-bold")
                            for line in note["lines"]:
                                ui.label(line).classes("text-sm")
    load()
    ui.timer(60.0, lambda: visible() and load())


def _places(bits: int, tf: str) -> str:
    names = []
    for p, htf in enumerate(PAIRS.get(tf, ())):
        here = [LOCS[k][:2] for k in range(1, len(LOCS) - 1) if (bits >> (8 * p + k)) & 1]
        if here:
            names.append(f"{htf}: {' '.join(here)}")
    return "; ".join(names) or "–"


def seen_panel(store: Store) -> None:
    with card("Setups the brain saw", "Forward only: every trigger is recorded as a paper trade (v4's fill rule, 1.5R, "
              "72 h on 15m/1h and 96 h on 4h). Places: Z1 order block, Z2 FVG, Z3 discount/premium, Z4 liquidity swept, "
              "Z5 swing trend with, Z6 key level.", classes="w-full"):
        with ui.row().classes("items-center gap-3"):
            hours = ui.toggle({24: "24 hours", 72: "3 days", 168: "7 days"}, value=24).props("no-caps unelevated")
            coin = ui.select({None: "All coins", **{c: c for c in store.settings.paper_account.symbols or []}}, value=None,
                             label="Coin").classes("w-36")
            tf = ui.select({None: "All timeframes", "15m": "15m", "1h": "1h", "4h": "4h"}, value=None,
                           label="Timeframe").classes("w-40")
        table = ui.table(rows=[], row_key="id", pagination=25, columns=[
            column("time", f"Candle ({tz_label()})"), column("coin", "Coin"), column("tf", "TF"),
            column("trigger", "Trigger"), column("side", "Side"), column("places", "Places"),
            column("status", "Status"), column("risk", "Stop %", "right"), column("r", "R", "right")]).classes(
            "w-full").props("flat dense")
        chip_slot(table, "status")
        signed_slot(table, "r", "R")

        def load() -> None:
            rows = []
            for e in store.brain_events(hours.value, coin.value, tf.value):
                rows.append({"id": e["id"], "time": when(e["candle"]), "coin": e["symbol"], "tf": e["tf"],
                             "trigger": e["trigger"], "side": "long" if e["side"] > 0 else "short",
                             "places": _places(e["places"], e["tf"]), "status": e["status"],
                             "risk": f"{e['risk_pct']:.2f}" if e["risk_pct"] is not None else "–", "r": e["r"]})
            set_rows(table, rows)
        for w in (hours, coin, tf):
            w.on_value_change(lambda _: load())
        load()


def score_panel(store: Store) -> None:
    info = store.brain_overview() or {"categories": {}, "setups": 0, "state": {}}
    cats = info["categories"]
    with card("Scoreboard", f"{info['setups']:,} setups (trigger x place x stop rule x side). History from 2022-10 on the "
              "research candles, forward since the brain started. Chance: the same trades reflected (mirror) and moved "
              "1-30 days (shifted). In the 11-13 research, real setups were 'robust' about as often as their chance "
              "copies, so a category is a record, not a promise.", classes="w-full"):
        ui.label(f"Robust {cats.get('robust', 0)} · works now {cats.get('now', 0)} · worked before "
                 f"{cats.get('before', 0)}").classes("muted text-sm")
        with ui.row().classes("items-center gap-3"):
            pair = ui.select({None: "All pairs", **{f"{h}>{t}": f"{h} > {t}" for t, hs in PAIRS.items() for h in hs}},
                             value=None, label="Place > trigger").classes("w-40")
            category = ui.select({None: "All", "robust": "Robust", "now": "Works now", "before": "Worked before"},
                                 value=None, label="Category").classes("w-40")
            side = ui.select({None: "Both sides", 1: "Long", -1: "Short"}, value=None, label="Side").classes("w-36")
            min_n = ui.number("Min trades", value=60, min=0, step=10).classes("w-32")
            search = ui.input("Search", placeholder="e.g. engulfing, SFP, Z4").classes("w-56").props("clearable")
            order = ui.select({"last12": "Last 12 months", "forward": "Forward", "h2": "2024-10 on", "all": "All history"},
                              value="last12", label="Sort by").classes("w-44")
        table = ui.table(rows=[], row_key="setup", pagination=25, columns=[
            column("setup", "Setup"), column("side", "Side"), column("category", "Category"),
            column("n_all", "Trades", "right"), column("r_all", "R all", "right"), column("r_h1", "R 22-24", "right"),
            column("r_h2", "R 24-now", "right"), column("n_l12", "12 m", "right"), column("r_l12", "R 12 m", "right"),
            column("n_fwd", "Fwd", "right"), column("r_fwd", "R fwd", "right"), column("chance", "Chance 24-now"),
            column("mark", "Research")]).classes("w-full").props("flat dense")
        for name in ("r_all", "r_h1", "r_h2", "r_l12", "r_fwd"):
            signed_slot(table, name, "", 3)

        def load() -> None:
            rows = []
            for s in store.brain_scores(pair.value, category.value, side.value, int(min_n.value or 0), search.value or "",
                                        order.value):
                ch = [x for x in (s["mirror_h2"], s["shift_h2"]) if x is not None]
                rows.append({"setup": f"{s['pair']} {s['trigger']} @ {LOCS[s['place']]} ({s['rule']})",
                             "side": "long" if s["side"] > 0 else "short", "category": CATEGORY.get(s["category"], ""),
                             "n_all": s["n_all"], "r_all": s["r_all"], "r_h1": s["r_h1"] if s["n_h1"] else None,
                             "r_h2": s["r_h2"] if s["n_h2"] else None, "n_l12": s["n_l12"],
                             "r_l12": s["r_l12"] if s["n_l12"] else None, "n_fwd": s["n_fwd"],
                             "r_fwd": s["r_fwd"] if s["n_fwd"] else None,
                             "chance": " / ".join(f"{x:+.3f}" for x in ch) or "–", "mark": s["mark"] or ""})
            set_rows(table, rows)
        for w in (pair, category, side, min_n, search, order):
            w.on_value_change(lambda _: load())
        load()


def how_panel(store: Store) -> None:
    info = store.brain_overview() or {"state": {}, "counts": {}}
    st, counts = info["state"], info["counts"]
    total = lambda src: sum(n for (s, _), n in counts.items() if s == src)
    with card("How the brain works", classes="w-full"):
        for text in (
            "Eyes: after every agent cycle the brain reads each coin's newest closed candles on 15m, 1h, 4h and 1d "
            "(built from the agent's Binance candles). It computes the LuxAlgo SMC values with the user's settings "
            "(equal to TradingView on 17,917 of 17,917 values), about 60 candle formations, chart patterns at three "
            "sizes (pivots of 3, 5 and 8 candles: about 60, 100 and 160 candles a pattern), swing failures, Quasimodo, "
            "OTE, RSI divergence, oscillators, the volume profile, Renko, Elliott waves, harmonics and the moon.",
            "Setups: a trigger on 15m, 1h or 4h, at a place on the higher timeframe (none, order block, FVG, "
            "discount/premium, liquidity swept, swing trend, key level, any of them), with stop rule (a) >= 0.3% or (b) "
            ">= 1.5% (v4's), long or short.",
            "Memory: every trigger becomes a paper trade with v4's fill rule and costs, a 1.5R target and a time limit. "
            "Nothing is deleted, so a setup that fits a market that comes back can be seen.",
            "The 11-13 research: no setup beat chance in a way that held on coins it had never seen, and picking last "
            "year's best setups lost in the walk-forward. So the scoreboard is a record. A setup goes to the shadow "
            "records or the demo only by a fixed rule and the user's yes.",
        ):
            ui.label(text).classes("text-sm")
        ui.label(f"History events: {total('history'):,} · forward events: {total('forward'):,} · recording since "
                 f"{when(st.get('forward_from'))} · history built {when(st.get('backfill_at'))} · scoreboard built "
                 f"{when(st.get('scores_at'))} ({tz_label()})").classes("muted text-sm")
