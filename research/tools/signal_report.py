r"""How often was Q-Trend right? (2026-11-18, the user: "the agent follows one indicator with its eyes closed; how many of
its signals were right and how many wrong, and what are the chances that a signal works?") Read-only on data/journal.db.

From the agent's own TradingView 15m snapshots since DATE (default 2026-08-10) on XRP, SOL and ETH:
- every Q-Trend arrow (buy / sell flag), and what it did if traded at once: the next 1m open, the 10-candle swing stop,
  a 1.5R target, the first of them on 1m candles within 72 h (no fees: the arrow alone);
- the arrows Klinger and the candle confirmed within 3 candles (v4's confirmation), and what v4's shadow trades of them
  did: the replayed v4 trades before the switch (replay-v0-d1d9b2) and the live ones after it (v0-d1d9b2), taken by the
  filters or skipped (counterfactual), with fees, the dip entry and the 72 h exit;
- the hit rate (target first) needed to break even at 1.5R: 1 / (1 + 1.5) = 40%, about 42% with costs.

    .venv\Scripts\python research\tools\signal_report.py [2026-08-10]
"""
from __future__ import annotations

import ctypes
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
M1, M15, H = 60_000, 900_000, 3_600_000
SWITCH = 1792805539811  # v4 adopted (2026-10-24 01:32 UTC)
COINS = ("XRP", "SOL", "ETH")


def ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def ts(t: int) -> str:
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%m-%d %H:%M")


def at_once(c: sqlite3.Connection, sym: str, side: str, t: int) -> tuple[str, float | None, float]:
    """The arrow traded at once: (outcome, R before costs, stop %)."""
    s = 1 if side == "long" else -1
    row = c.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                    (sym, t + M15)).fetchone()
    if row is None:
        return "no data", None, float("nan")
    entry = row[0]
    rec = c.execute("SELECT high, low FROM candles WHERE symbol = ? AND timeframe = '15m' AND open_time <= ?"
                    " ORDER BY open_time DESC LIMIT 10", (sym, t)).fetchall()
    stop = min(r[1] for r in rec) if s > 0 else max(r[0] for r in rec)
    risk = s * (entry - stop)
    if risk <= 0:
        return "invalid", None, float("nan")
    target = entry + s * 1.5 * risk
    for _, hi, lo in c.execute("SELECT open_time, high, low FROM candles WHERE symbol = ? AND timeframe = '1m'"
                               " AND open_time >= ? AND open_time < ? ORDER BY open_time", (sym, t + M15, t + M15 + 72 * H)):
        if (lo <= stop) if s > 0 else (hi >= stop):
            return "stop", -1.0, risk / entry * 100
        if (hi >= target) if s > 0 else (lo <= target):
            return "target", 1.5, risk / entry * 100
    last = c.execute("SELECT close, open_time FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time < ?"
                     " ORDER BY open_time DESC LIMIT 1", (sym, t + M15 + 72 * H)).fetchone()
    if last[1] < t + M15 + 72 * H - M1:
        return "open", None, risk / entry * 100
    return "timeout", s * (last[0] - entry) / risk, risk / entry * 100


def line(label: str, rs: list) -> str:
    done = [r for r in rs if r is not None]
    if not done:
        return f"  {label:46} n {len(rs):4}"
    won = sum(1 for r in done if r > 0)
    return (f"  {label:46} n {len(rs):4}  closed {len(done):4}  won (R > 0) {won / len(done):5.1%}  avg {sum(done) / len(done):+.3f}R"
            f"  total {sum(done):+7.1f}R")


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    since = ms(sys.argv[1] if len(sys.argv) > 1 else "2026-08-10")
    c = sqlite3.connect(f"file:{(ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    trades = {}
    for r in c.execute("SELECT variant_id, symbol, side, trigger_time, taken, reason, status, exit_reason, r_net,"
                       " context_json, confirm_time FROM trades WHERE book = 'exploration' AND trigger_time >= ? AND"
                       " (variant_id = 'replay-v0-d1d9b2' OR variant_id = 'v0-d1d9b2')", (since,)):
        if (r[0] == "replay-v0-d1d9b2") == (r[10] < SWITCH):
            trades[(r[1], r[2], r[3])] = r
    arrows = defaultdict(list)  # group -> R list
    v4 = defaultdict(list)
    counts = defaultdict(int)
    for sym in COINS:
        snaps = {}
        for bt, o, cl, vals in c.execute("SELECT bar_time, open, close, values_json FROM snapshots WHERE symbol = ? AND"
                                         " timeframe = '15m' AND bar_time >= ? AND problems_json IS NULL ORDER BY bar_time,"
                                         " signal_version", (sym, since)):
            snaps[bt] = (o, cl, json.loads(vals))
        times = sorted(snaps)
        print(f"{sym}: 15m snapshots {ts(times[0])} .. {ts(times[-1])} ({len(times)})")
        for t in times:
            for side, flag, other in (("long", "buy", "sell"), ("short", "sell", "buy")):
                if (snaps[t][2].get("qtrend") or {}).get(flag) != 1:
                    continue
                counts["arrows"] += 1
                out, r, stop_pct = at_once(c, sym, side, t)
                arrows["all arrows"].append(r)
                arrows[f"  {sym}"].append(r)
                arrows[f"  {side}"].append(r)
                band = "stop < 1.5%" if stop_pct < 1.5 else "stop >= 1.5%"
                arrows[f"  {band}"].append(r)
                conf = None
                for j in range(4):
                    o, cl, v = snaps.get(t + j * M15, (None, None, None))
                    if v is None or (j and (v.get("qtrend") or {}).get(other) == 1):
                        break
                    k = (v.get("klinger") or {}).get("hist")
                    if k is not None and (k >= 0 if side == "long" else k < 0) and (cl > o if side == "long" else cl < o):
                        conf = t + j * M15
                        break
                arrows["  confirmed by Klinger + candle" if conf else "  not confirmed (expired)"].append(r)
                tr = trades.get((sym, side, t))
                if conf and tr is None:
                    counts["confirmed, no shadow trade"] += 1
                if tr is None:
                    continue
                counts["confirmed"] += 1
                status, reason, rn, ctx = tr[6], tr[5] or "", tr[8], json.loads(tr[9])
                rr = rn if status == "closed" else None
                if status != "closed":
                    counts[f"v4 {status}"] += 1
                grp = "taken by v4's filters" if tr[4] else (
                    "skipped: 1.5% minimum stop" if "min_stop_pct" in reason and "btc" not in reason else
                    "skipped: BTC against" if "btc" in reason and "min_stop" not in reason else "skipped: both")
                v4[grp].append(rr)
                v4["all confirmed (v4 entry and exits)"].append(rr)
                if tr[4]:
                    v4[f"  taken {sym}"].append(rr)
                    v4[f"  taken {side}"].append(rr)
                    v4[f"  taken tier {ctx.get('quality') or '?'}"].append(rr)
                    v4[f"  taken {'before' if tr[10] < SWITCH else 'after'} the v4 switch"].append(rr)
    print(f"\nsince {ts(since)}: {counts['arrows']} Q-Trend arrows; {counts['confirmed']} confirmed with a v4 shadow trade"
          f" ({counts['confirmed, no shadow trade']} confirmed without one); not closed: "
          + ", ".join(f"{k[3:]} {v}" for k, v in counts.items() if k.startswith("v4 ")))
    print("\n== 1. every Q-Trend arrow traded at once (next 1m open, 10-candle swing stop, 1.5R target, 72 h, no costs)")
    for k in ("all arrows", "  XRP", "  SOL", "  ETH", "  long", "  short", "  stop < 1.5%", "  stop >= 1.5%",
              "  confirmed by Klinger + candle", "  not confirmed (expired)"):
        print(line(k, arrows[k]))
    print("\n== 2. the confirmed arrows as v4's shadow trades (dip entry, fees, 72 h exit)")
    for k in ("all confirmed (v4 entry and exits)", "taken by v4's filters", "  taken XRP", "  taken SOL", "  taken ETH",
              "  taken long", "  taken short", "  taken tier A", "  taken tier B", "  taken before the v4 switch",
              "  taken after the v4 switch", "skipped: 1.5% minimum stop", "skipped: BTC against", "skipped: both"):
        print(line(k, v4[k]))
    print("\nbreak-even hit rate at a 1.5R target: 40% before costs, about 42% after them")


if __name__ == "__main__":
    main()
