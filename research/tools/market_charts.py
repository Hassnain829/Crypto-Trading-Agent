r"""Charts of BTC, XRP, SOL and ETH with every v4 signal (taken, or skipped and why, with what it would have made),
read-only from the live journal. Times in Pakistan time (UTC+5). Made for the 2026-11-08 market review
(research/notes/2026-11-08-opposite-plan.md).

Needs matplotlib, so it runs in a separate venv, never the agent's .venv:
    <venv>\Scripts\python -I research\tools\market_charts.py OUT.png [START_ISO_UTC] [15m|1h|4h] [END_ISO_UTC]
"""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT = sys.argv[1]
START = sys.argv[2] if len(sys.argv) > 2 else "2026-11-03T00:00"
TF = sys.argv[3] if len(sys.argv) > 3 else "1h"
END = sys.argv[4] if len(sys.argv) > 4 else None
PKT = timezone(timedelta(hours=5))
conn = sqlite3.connect("file:C:/Crypt-Ai-Trading/data/journal.db?mode=ro", uri=True, timeout=30)
conn.row_factory = sqlite3.Row
ms = lambda iso: int(datetime.fromisoformat(iso).replace(tzinfo=timezone.utc).timestamp() * 1000)
a = ms(START)
b = ms(END) if END else 10**15
step = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}[TF]
LAST_CLOSE = ms("2026-11-05T15:01")

INK, MUTED, GRID = "#1f2328", "#59636e", "#d8dee4"
UP, DOWN = "#1a7f37", "#cf222e"
COL = {"taken": "#0969da", "opposite": "#bf3989", "min_stop": "#9a6700", "btc": "#8250df", "missed": "#59636e"}
LABEL = {"taken": "taken by the demo", "opposite": "skipped: opposite position open", "min_stop": "skipped: stop under 1.5%",
         "btc": "skipped: against BTC's 12h move", "missed": "no fill (no 5m dip)"}


def candles(sym):
    tf, src = ("5m", "5m") if sym == "BTC" else ("1m", "1m")
    df = pd.read_sql_query("SELECT open_time, open, high, low, close FROM candles WHERE symbol=? AND timeframe=? AND open_time >= ? AND open_time < ? "
                           "ORDER BY open_time", conn, params=(sym, tf, a, b))
    k = df["open_time"] // step * step
    return df.groupby(k).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))


acct = {r["trade_id"]: dict(r) for r in conn.execute("SELECT * FROM account_trades WHERE account='paper'")}
sig = conn.execute("SELECT * FROM trades WHERE variant_id='v0-d1d9b2' AND trigger_time >= ? AND trigger_time < ? ORDER BY trigger_time", (a - 3_600_000, b)).fetchall()

coins = ["BTC", "XRP", "SOL", "ETH"]
fig, axes = plt.subplots(len(coins), 1, figsize=(16, 4.2 * len(coins)), sharex=True)
used = set()
for ax, sym in zip(axes, coins):
    c = candles(sym)
    x = [datetime.fromtimestamp(t / 1000, PKT) for t in c.index]
    w = step / 86_400_000 * 0.7
    for xi, (o, h, l, cl) in zip(x, c[["open", "high", "low", "close"]].to_numpy()):
        col = UP if cl >= o else DOWN
        ax.vlines(xi, l, h, color=col, linewidth=0.8)
        ax.bar(xi, max(abs(cl - o), (h - l) * 0.01), bottom=min(o, cl), width=w, color=col, edgecolor=col, linewidth=0.5)
    ax.axvline(datetime.fromtimestamp(LAST_CLOSE / 1000, PKT), color=MUTED, linestyle="--", linewidth=1)
    first, last = c["open"].iloc[0], c["close"].iloc[-1]
    ax.set_title(f"{sym}  {TF} candles   {first:g} -> {last:g} ({last / first - 1:+.1%})", loc="left", color=INK, fontsize=12)
    ax.grid(color=GRID, linewidth=0.6)
    ax.tick_params(colors=MUTED)
    for s in ax.spines.values():
        s.set_color(GRID)
    if sym == "BTC":
        continue
    lo, hi = c["low"].min(), c["high"].max()
    span = hi - lo
    for r in sig:
        if r["symbol"] != sym:
            continue
        reason = r["reason"] or ""
        if r["taken"]:
            at = acct.get(r["id"])
            kind = "opposite" if at and at["status"] == "rejected" and "opposite" in (at["reject_reason"] or "") else "taken"
            if r["status"] == "missed":
                kind = "missed"
        else:
            kind = "min_stop" if "min_stop" in reason else "btc" if "btc" in reason else "missed"
        t_sig = (r["confirm_time"] or r["trigger_time"]) + 900_000
        xi = datetime.fromtimestamp(t_sig / 1000, PKT)
        long = r["side"] == "long"
        y = (c["low"].asof(t_sig // step * step) - span * 0.04) if long else (c["high"].asof(t_sig // step * step) + span * 0.04)
        ax.scatter([xi], [y], marker="^" if long else "v", s=90, color=COL[kind], zorder=5,
                   label=LABEL[kind] if kind not in used else None)
        used.add(kind)
        res = "" if r["r_net"] is None or r["status"] not in ("closed",) else f"{r['r_net']:+.1f}R"
        if r["status"] == "open":
            res = "open"
        ax.annotate(res, (xi, y), textcoords="offset points", xytext=(0, -16 if long else 9), ha="center", fontsize=8, color=INK)
        if r["taken"] and r["status"] == "closed" and r["entry_time"] and r["exit_time"]:
            ax.hlines(r["entry_ref"], datetime.fromtimestamp(r["entry_time"] / 1000, PKT), datetime.fromtimestamp(r["exit_time"] / 1000, PKT),
                      color=COL[kind], linewidth=1.2, alpha=0.7)
axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M", tz=PKT))
axes[-1].set_xlabel("Pakistan time (UTC+5); dashed line = the demo's last closed position (11-05 20:01)", color=MUTED)
handles, labels = [], []
for ax in axes:
    h, l = ax.get_legend_handles_labels()
    handles += h; labels += l
axes[1].legend(handles, labels, loc="upper right", fontsize=9, frameon=False)
fig.tight_layout()
fig.savefig(OUT, dpi=90)
print("saved", OUT)
