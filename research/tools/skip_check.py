r"""Why did the agent not trade? (2026-11-10, the user: "no trade for days while BTC crashes; is the v4 code broken?")
Read-only on data/journal.db.

1. Rebuild, without the agent's code: every 15m Q-Trend flip in the TradingView snapshots since DATE, the Klinger and
   candle confirmation within 3 candles (an opposite flag cancels), the order price (the next 1m open) and the 10-candle
   swing stop from the Binance candles; compare with the agent's setups and trades, and list the snapshot gaps.
2. What the signals skipped only by the 1.5% minimum stop made (closed counterfactuals), by period, side and the 1h / 4h
   Zero Lag trend at the order time; the replayed v4 trades (imported) before the switch, the live ones after it.
3. BTC's daily moves and the coins' moves since DATE.

    .venv\Scripts\python research\tools\skip_check.py 2026-11-05
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "v0-d1d9b2"
M15 = 15 * 60_000


def ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def ts(t: int | None) -> str:
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%m-%d %H:%M") if t else "-"


def rebuild(c: sqlite3.Connection, since: int) -> None:
    agent = {(r[0], r[1], r[2]): r for r in c.execute(
        "SELECT symbol, side, trigger_time, status, confirm_time FROM setups WHERE variant_id = ? AND trigger_time >= ?",
        (BASELINE, since))}
    trades = {(r[0], r[1], r[2]): r for r in c.execute(
        "SELECT symbol, side, trigger_time, stop_initial, taken, reason, status, r_net FROM trades WHERE variant_id = ?"
        " AND trigger_time >= ?", (BASELINE, since))}
    differ = 0
    for sym in ("XRP", "SOL", "ETH"):
        snaps = {}
        for bt, o, cl, vals in c.execute(
                "SELECT bar_time, open, close, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m'"
                " AND bar_time >= ? AND problems_json IS NULL ORDER BY bar_time, signal_version", (sym, since - 4 * M15)):
            snaps[bt] = (o, cl, json.loads(vals))  # the newest signal version wins
        times = sorted(snaps)
        gaps = [(ts(a), ts(b)) for a, b in zip(times, times[1:]) if b - a != M15]
        print(f"\n{sym}: {len(times)} 15m snapshots {ts(times[0])} .. {ts(times[-1])}, gaps: {gaps}")
        for t in times:
            if t < since:
                continue
            for side, flag, other in (("long", "buy", "sell"), ("short", "sell", "buy")):
                if (snaps[t][2].get("qtrend") or {}).get(flag) != 1:
                    continue
                conf = None
                for j in range(4):
                    o, cl, v = snaps.get(t + j * M15, (None, None, None))
                    if v is None or (j and (v.get("qtrend") or {}).get(other) == 1):
                        break
                    k = (v.get("klinger") or {}).get("hist")
                    if k is not None and (k >= 0 if side == "long" else k < 0) and (cl > o if side == "long" else cl < o):
                        conf = t + j * M15
                        break
                a = agent.get((sym, side, t))
                line = (f"  {side:5} trigger {ts(t)}: rebuilt {'confirmed' if conf else 'expired':9} {ts(conf)} | agent "
                        f"{a[3] if a else 'NONE':9} {ts(a[4]) if a else ''}")
                bad = a is None or a[3] != ("confirmed" if conf else "expired") or (conf and a[4] != conf)
                if conf:
                    op = c.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                                   (sym, conf + M15)).fetchone()[0]
                    rec = c.execute("SELECT high, low FROM candles WHERE symbol = ? AND timeframe = '15m' AND open_time <= ?"
                                    " ORDER BY open_time DESC LIMIT 10", (sym, conf)).fetchall()
                    swing = max(r[0] for r in rec) if side == "short" else min(r[1] for r in rec)
                    line += f" | order {op:.4f} stop {swing:.4f} = {abs(op - swing) / op * 100:.2f}%"
                    tr = trades.get((sym, side, t))
                    if tr:
                        line += f" | agent stop {tr[3]:.4f}, taken={tr[4]} {tr[5]} {tr[6]} R={None if tr[7] is None else round(tr[7], 2)}"
                        bad = bad or abs(tr[3] - swing) > 1e-9
                    else:
                        bad = True
                differ += bool(bad)
                print(line + ("  <-- DIFFERS" if bad else ""))
    print(f"\nsignals that differ from the agent: {differ}")


def tally(c: sqlite3.Connection, since: int) -> None:
    def rows(variant: str, a: int, b: int | None):
        return c.execute("SELECT side, taken, reason, status, r_net, context_json FROM trades WHERE variant_id = ?"
                         " AND trigger_time >= ? AND trigger_time < ?", (variant, a, b or 1 << 62)).fetchall()

    def agg(sel) -> str:
        rr = [r[4] for r in sel if r[3] == "closed" and r[4] is not None]
        return f"{len(rr):4d} closed {sum(rr):+7.2f}R ({sum(rr) / len(rr) if rr else 0:+.3f} a trade, won {sum(x > 0 for x in rr)})"

    switch = ms("2026-10-24T01:30")
    for variant, label, a, b in ((f"replay-{BASELINE}", "replayed v4 (imported), 08-01 to the switch", ms("2026-08-01"), switch),
                                 (BASELINE, "live v4 since the switch (10-24)", switch, None),
                                 (BASELINE, f"live v4 since {ts(since)}", since, None)):
        rs = rows(variant, a, b)
        skipped = [r for r in rs if r[1] == 0 and (r[2] or "").split(",")[0].strip() == "min_stop_pct"]
        print(f"\n== {label}")
        print(f"  taken by the rules              {agg([r for r in rs if r[1] == 1])}")
        print(f"  skipped by the 1.5% min stop    {agg(skipped)}")
        for side in ("long", "short"):
            print(f"    {side:5}                         {agg([r for r in skipped if r[0] == side])}")
        for tf in ("1h", "4h"):
            def trend(r):
                h = (json.loads(r[5] or "{}").get("htf") or {}).get(tf)
                return "none" if h is None else ("with" if h == ("bull" if r[0] == "long" else "bear") else "against")
            for k in ("with", "against"):
                print(f"    {tf} Zero Lag trend {k:8}       {agg([r for r in skipped if trend(r) == k])}")


def market(c: sqlite3.Connection, since: int) -> None:
    print("\n== BTC by UTC day (5m candles)")
    days: dict[str, list] = {}
    for t, o, h, l, cl in c.execute("SELECT open_time, open, high, low, close FROM candles WHERE symbol = 'BTC'"
                                    " AND timeframe = '5m' AND open_time >= ? ORDER BY open_time", (since,)):
        days.setdefault(ts(t)[:5], []).append((o, h, l, cl))
    for d, rs in days.items():
        print(f"  {d}: {rs[0][0]:,.0f} -> {rs[-1][3]:,.0f} ({rs[-1][3] / rs[0][0] - 1:+.1%}), low {min(r[2] for r in rs):,.0f}")
    first = next(iter(days.values()))[0][0]
    last = list(days.values())[-1][-1][3]
    print(f"  BTC since {ts(since)}: {first:,.0f} -> {last:,.0f} ({last / first - 1:+.1%})")
    for sym in ("XRP", "SOL", "ETH"):
        a = c.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '15m' AND open_time >= ? ORDER BY open_time"
                      " LIMIT 1", (sym, since)).fetchone()[0]
        b = c.execute("SELECT close FROM candles WHERE symbol = ? AND timeframe = '15m' ORDER BY open_time DESC LIMIT 1",
                      (sym,)).fetchone()[0]
        print(f"  {sym} since {ts(since)}: {a} -> {b} ({b / a - 1:+.1%})")


def main() -> None:
    since = ms(sys.argv[1] if len(sys.argv) > 1 else "2026-11-05")
    c = sqlite3.connect(f"file:{(ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    rebuild(c, since)
    tally(c, since)
    market(c, since)


if __name__ == "__main__":
    main()
