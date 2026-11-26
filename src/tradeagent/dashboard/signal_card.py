"""The signal card on the dashboard (setups/card.py): the card recorded with a trade (the trade detail) and the whole
record of every group (the Performance page). Display only."""

from __future__ import annotations

from typing import Any

from nicegui import ui

from tradeagent.dashboard.widgets import column, signed_slot
from tradeagent.setups.card import LABELS, NOTE, label

COLUMNS = [column("group", "Group", sortable=False), column("y4_won", "4 years: won %", "right"),
           column("y4_r", "avg R", "right"), column("y4_n", "trades", "right"),
           column("aug_won", "Since 1 Aug: won %", "right"), column("aug_r", "avg R", "right"),
           column("aug_n", "trades", "right")]
HALF_COLUMNS = [column("h1", "4 years, half 1", "right", False), column("h2", "half 2", "right", False)]
DIMENSIONS = ["confirmed", "all", "filtered", "coin_side", "tier", "stop", "btc", "spx", "liq"]
FUNNEL = (("arrows", "Q-Trend arrow alone, traded at once (no confirmation, no filters)"),
          ("confirmed", "Confirmed by Klinger and the candle (v4's entry)"),
          ("all", "Taken by v4's filters"), ("filtered", "Filtered (skipped) by v4"))


def _cells(prefix: str, g: list | None) -> dict[str, Any]:
    if not g or not g[0]:
        return {f"{prefix}_won": None, f"{prefix}_r": None, f"{prefix}_n": 0}
    return {f"{prefix}_won": round(g[1] / g[0] * 100, 1), f"{prefix}_r": round(g[2] / g[0], 3), f"{prefix}_n": g[0]}


def _half(g: list | None) -> str:
    return "–" if not g or not g[0] else f"{g[2] / g[0]:+.3f}R ({g[0]:,})"


def card_rows(card: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows of a recorded card."""
    return [{"id": i, "group": label(r["key"]), **_cells("y4", r.get("y4")), **_cells("aug", r.get("aug"))}
            for i, r in enumerate(card.get("rows") or [])]


VALUE_ORDER = {"stop": ["lt1.5", "1.5-2", "2-3", "3-5", "5+"], "btc": ["with2", "with0", "against0", "against2"],
               "spx": ["against", "with"], "liq": ["busy", "normal"]}


def _order(key: str) -> tuple:
    dim, _, value = key.partition(":")
    values = VALUE_ORDER.get(dim, [])
    return (DIMENSIONS.index(dim) if dim in DIMENSIONS else len(DIMENSIONS),
            f"{values.index(value):02d}" if value in values else value)


def record_rows(record: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the funnel, every group) of the signal record: the 4-year groups with both halves, and since 1 Aug."""
    history = record.get("history") or {}
    y4 = history.get("groups") or {}
    aug = (record.get("aug") or {}).get("groups") or {}
    funnel_src = history.get("funnel") or {}
    funnel = []
    for i, (key, name) in enumerate(FUNNEL):
        if key == "arrows":
            a = funnel_src.get("arrows") or {}
            since = funnel_src.get("arrows_aug") or {}
            funnel.append({"id": i, "group": name, **_cells("y4", a.get("all")), **_cells("aug", since.get("all"))})
        else:
            funnel.append({"id": i, "group": name, **_cells("y4", (y4.get(key) or {}).get("all")),
                           **_cells("aug", aug.get(key))})
    keys = sorted({k for k in (*y4, *aug) if k not in ("all", "confirmed", "filtered")}, key=_order)
    groups = [{"id": i, "group": label(k), **_cells("y4", (y4.get(k) or {}).get("all")), **_cells("aug", aug.get(k)),
               "h1": _half((y4.get(k) or {}).get("h1")), "h2": _half((y4.get(k) or {}).get("h2"))}
              for i, k in enumerate(keys)]
    return funnel, groups


def _table(rows: list[dict[str, Any]], halves: bool = False) -> None:
    table = ui.table(rows=rows, row_key="id", columns=COLUMNS[:4] + (HALF_COLUMNS if halves else []) + COLUMNS[4:]) \
        .classes("w-full").props("flat dense")
    signed_slot(table, "y4_r", "R", 3)
    signed_slot(table, "aug_r", "R", 3)


def card_panel(card: dict[str, Any]) -> None:
    """A trade's recorded signal card (inside a card of the trade detail)."""
    _table(card_rows(card))
    spx, liq = card.get("spx"), card.get("liq")
    if spx:
        ui.label(f"S&P 500 on {spx['day']}: {spx['move']:+.2%}").classes("text-sm text-2")
    if liq:
        ui.label(f"Liquidations of the last 24 h: ${liq['usd_24h']:,.0f}; the top third of 90 days starts at "
                 f"${liq['top_third_from']:,.0f}").classes("text-sm text-2")
    if (card.get("history") or {}).get("rules_match") is False:
        ui.label("The 4-year numbers are for v4; the baseline's rules have changed since.").classes("text-sm loss")
    ui.label(NOTE).classes("muted text-sm")


def record_view(record: dict[str, Any]) -> None:
    """The Performance page's signal record: the funnel from the arrow to the trade, then every group."""
    funnel, groups = record_rows(record)
    history = record.get("history") or {}
    _table(funnel)
    arrows = (history.get("funnel") or {}).get("arrows_aug") or {}
    notes = [f"4 years: {history.get('period', '')} (half 2 from {history.get('split', '')}); since 1 Aug: "
             f"{(record.get('aug') or {}).get('signals', 0):,} signals of the agent's own data, rebuilt hourly."]
    if arrows:
        notes.append(f"The arrows since 1 Aug are before costs and as of {history.get('built', '')}"
                     f" ({arrows.get('note', '')}).")
    if history.get("liq_period"):
        notes.append(f"{LABELS['liq:busy']}: 4 years means {history['liq_period']} (Coinalyze keeps no older bars); "
                     f"its halves split at {history.get('liq_split', '')}.")
    for line in notes:
        ui.label(line).classes("text-sm text-2")
    ui.label("Every group, one property at a time").classes("card-title mt-2")
    _table(groups, halves=True)
    ui.label(NOTE).classes("muted text-sm")
