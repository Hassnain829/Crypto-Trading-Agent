"""Research: how the agent learns and improves its strategy (Learning), and its own chart reading (Brain)."""

from __future__ import annotations

from nicegui import ui

from tradeagent.dashboard.data import Store
from tradeagent.dashboard.pages import brain, learning
from tradeagent.dashboard.widgets import lazy_tab_panels


def build(store: Store, section: str = "learning") -> None:
    with ui.column().classes("gap-1"):
        ui.label("Research").classes("page-title")
    with ui.tabs().props("align=left inline-label no-caps").classes("w-full page-tabs") as tabs:
        t_learning = ui.tab("learning", label="Learning", icon="psychology")
        t_brain = ui.tab("brain", label="Brain", icon="visibility")
    # Each tab is built when first opened (the Brain's chart reading is heavy).
    lazy_tab_panels(tabs, [(t_learning, lambda: learning.build(store, header=False), "p-0 gap-4"),
                           (t_brain, lambda: brain.build(store, header=False), "p-0 gap-4")],
                    t_brain if section == "brain" else t_learning)
