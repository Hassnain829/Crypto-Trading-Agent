r"""Independent audit of the data and the trade simulation behind the research (2026-11-08; the user doubted the results).

Written fresh, without the tracker's or the earlier walk's code:
1. Candles: missing 1m candles in the 4-year research journal and in the live journal, and the longest gaps.
2. Candles against Binance itself: random 1m candles compared with the public USDT-M klines API.
3. Indicators: the Python Q-Trend and Klinger copies (4-year sample) against TradingView, bar by bar, on the 15m bars
   both have (2026-08-01 to 2026-10-20).
4. Trades: v4's trades in the same window from the Python sample against the TradingView replay (same signals,
   taken/skipped, result).
5. Results: trades re-walked on 1m candles from the rules written out here (fill, stop first, no profit exit in the
   fill minute, 72 h, fees), compared with the stored results; the live forward trades also have their entry, stop and
   target rebuilt from the candles (order price, 10-candle swing, minimum stop, 5m dip, target 1.5R of the swing).

    .venv\Scripts\python -u research\tools\data_audit.py
"""
from __future__ import annotations

import json
import random
import sqlite3
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / "data" / "journal.db"
LONG4 = ROOT / "data" / "research" / "long4" / "journal.db"
NEWS = ROOT / "data" / "replay" / "journal-news.db"
OUT = ROOT / "data" / "research" / "data_audit.txt"
M1, M5, M15, H = 60_000, 300_000, 900_000, 3_600_000
HOLD = 72 * H
MAKER, TAKER, SLIP = 0.0002, 0.0005, 0.0002
A = 1785542400000  # 2026-08-01
B = 1792454400000  # 2026-10-20
SWITCH = 1792805400000  # 2026-10-24 01:30
PAIR = {"XRP": "XRPUSDT", "SOL": "SOLUSDT", "ETH": "ETHUSDT", "BTC": "BTCUSDT"}


def ro(p: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def ts(ms: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ms / 1000))


out: list[str] = []


def say(line: str = "") -> None:
    print(line, flush=True)
    out.append(line)


# ---- 1. missing candles ---------------------------------------------------------------------------------------------

def gaps(conn: sqlite3.Connection, symbol: str, tf: str, step: int, a: int | None = None) -> str:
    rows = conn.execute("SELECT open_time FROM candles WHERE symbol = ? AND timeframe = ?" + (" AND open_time >= ?" if a else "")
                        + " ORDER BY open_time", (symbol, tf, a) if a else (symbol, tf)).fetchall()
    t = [r[0] for r in rows]
    if not t:
        return "none"
    expected = (t[-1] - t[0]) // step + 1
    holes = []
    for x, y in zip(t, t[1:]):
        if y - x > step:
            holes.append(((y - x) // step - 1, x + step))
    holes.sort(reverse=True)
    top = ", ".join(f"{n} from {ts(at)}" for n, at in holes[:3])
    return (f"{ts(t[0])} .. {ts(t[-1])}: {len(t):,} of {expected:,} candles, missing {expected - len(t):,}"
            f" ({(expected - len(t)) / expected:.4%}); longest gaps: {top or 'none'}")


# ---- 2. Binance -----------------------------------------------------------------------------------------------------

def binance_1m(symbol: str, t: int) -> tuple[float, float, float, float] | None:
    url = f"https://fapi.binance.com/fapi/v1/klines?symbol={PAIR[symbol]}&interval=1m&startTime={t}&limit=1"
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.loads(r.read())
    if not data or int(data[0][0]) != t:
        return None
    return tuple(float(x) for x in data[0][1:5])


# ---- 5. the re-walk -------------------------------------------------------------------------------------------------

def rewalk(candles: list[tuple], side: str, entry_time: int, fill: float, ref: float, stop: float, target: float,
           limit_entry: bool = True) -> tuple[str, float]:
    """The trade from its fill to its exit on 1m candles (open_time, open, high, low): a stop is a market exit (taker,
    slippage, at the open when the candle opens beyond it); the target a maker limit exactly at its price; the stop
    counts first when both are in one candle; no profit exit in the minute the limit order filled; after 72 h a market
    exit at the open. R is measured on the planned risk |ref - stop|."""
    s = 1 if side == "long" else -1
    risk = abs(ref - stop)
    for t, o, h, l in candles:
        if t - entry_time >= HOLD:
            px = o * (1 - s * SLIP)
            return "timeout", (s * (o - ref) - s * (o - px) - fill * MAKER - px * TAKER - s * (fill - ref)) / risk
        if (l <= stop) if s > 0 else (h >= stop):
            level = o if ((o <= stop) if s > 0 else (o >= stop)) else stop
            px = level * (1 - s * SLIP)
            return "stop", (s * (level - ref) - s * (level - px) - fill * MAKER - px * TAKER - s * (fill - ref)) / risk
        if t == entry_time and limit_entry:
            continue
        if (h >= target) if s > 0 else (l <= target):
            return "target", (s * (target - ref) - fill * MAKER - target * MAKER - s * (fill - ref)) / risk
    return "open", float("nan")


def main() -> None:
    t0 = time.monotonic()
    live, long4, news = ro(LIVE), ro(LONG4), ro(NEWS)
    say(f"data_audit {time.strftime('%Y-%m-%d %H:%M', time.gmtime())} UTC")

    say("\n== 1. Missing candles")
    for sym in ("XRP", "SOL", "ETH", "BTC"):
        say(f"   4-year research 1m {sym}: {gaps(long4, sym, '1m', M1)}")
    for sym in ("XRP", "SOL", "ETH"):
        say(f"   live 1m {sym}: {gaps(live, sym, '1m', M1)}")
    say(f"   live 5m BTC: {gaps(live, 'BTC', '5m', M5)}")

    say("\n== 2. Random 1m candles against Binance's own API (open, high, low, close must be equal)")
    rng = random.Random(8)
    for label, conn, a, b in (("4-year research", long4, 1664582400000, 1792454400000), ("live", live, 1780704000000, 1794100000000)):
        same = total = 0
        bad = []
        for sym in ("XRP", "SOL", "ETH"):
            for _ in range(12):
                t = a + rng.randrange((b - a) // M1) * M1
                row = conn.execute("SELECT open, high, low, close FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                                   (sym, t)).fetchone()
                if row is None:
                    continue
                try:
                    bn = binance_1m(sym, t)
                except Exception as exc:  # noqa: BLE001
                    bad.append(f"{sym} {ts(t)}: API error {exc}")
                    continue
                total += 1
                if bn and all(abs(x - y) <= 1e-9 * max(1.0, abs(y)) for x, y in zip(tuple(row), bn)):
                    same += 1
                else:
                    bad.append(f"{sym} {ts(t)}: ours {tuple(row)} Binance {bn}")
                time.sleep(0.15)
        say(f"   {label}: {same}/{total} identical" + ("" if not bad else "; " + " | ".join(bad[:4])))

    say("\n== 3. Python indicator copies vs TradingView, 15m bars 2026-08-01 to 2026-10-20")
    for sym in ("XRP", "SOL", "ETH"):
        py = {r["bar_time"]: json.loads(r["values_json"]) for r in long4.execute(
            "SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m' AND bar_time >= ? AND bar_time < ?"
            " ORDER BY id", (sym, A, B))}
        tv = {}
        for r in live.execute("SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m' AND bar_time >= ?"
                              " AND bar_time < ? AND problems_json IS NULL ORDER BY signal_version, id", (sym, A, B)):
            tv[r["bar_time"]] = json.loads(r["values_json"])
        both = sorted(py.keys() & tv.keys())
        flags = {"buy": [0, 0, 0], "sell": [0, 0, 0]}  # both, TradingView only, Python only
        kl_same = kl_n = 0
        near = 0
        for t in both:
            qp, qt = py[t].get("qtrend") or {}, tv[t].get("qtrend") or {}
            for f in ("buy", "sell"):
                a, b = qp.get(f) == 1, qt.get(f) == 1
                if a and b:
                    flags[f][0] += 1
                elif b:
                    flags[f][1] += 1
                    if any((py.get(t + k * M15) or {}).get("qtrend", {}).get(f) == 1 for k in (-1, 1)):
                        near += 1
                elif a:
                    flags[f][2] += 1
            kp, kt = (py[t].get("klinger") or {}).get("hist"), (tv[t].get("klinger") or {}).get("hist")
            if kp is not None and kt is not None:
                kl_n += 1
                kl_same += (kp >= 0) == (kt >= 0)
        say(f"   {sym}: {len(both)} bars in both; Q-Trend buy: both {flags['buy'][0]}, TradingView only {flags['buy'][1]}, Python only"
            f" {flags['buy'][2]}; sell: both {flags['sell'][0]}, TradingView only {flags['sell'][1]}, Python only {flags['sell'][2]};"
            f" TradingView-only flags one bar off in Python: {near}; Klinger sign same {kl_same / kl_n:.1%}")

    say("\n== 4. v4's trades in the same window: Python sample (journal-news v0-e78944) vs TradingView (gate replay + live)")
    q = ("SELECT symbol, side, confirm_time, taken, status, r_net, reason FROM trades WHERE variant_id = ? AND confirm_time >= ?"
         " AND confirm_time < ?")
    py = {(r["symbol"], r["side"], r["confirm_time"]): r for r in news.execute(q, ("v0-e78944", A, B))}
    tv = {}
    for vid in ("replay-v0-d1d9b2", "v0-d1d9b2"):
        for r in live.execute(q, (vid, A, B)):
            tv.setdefault((r["symbol"], r["side"], r["confirm_time"]), r)
    # the Python sample has no BTC skip: compare on the signals both have, and the min-stop decision
    both = py.keys() & tv.keys()
    py_taken = {k for k in py if py[k]["taken"] and py[k]["status"] == "closed"}
    tv_taken = {k for k in tv if tv[k]["taken"] and tv[k]["status"] == "closed"}
    same_min_stop = sum(("min_stop_pct" in (py[k]["reason"] or "")) == ("min_stop_pct" in (tv[k]["reason"] or "")) for k in both)
    closed_both = [k for k in both if py[k]["status"] == tv[k]["status"] == "closed"]
    same_r = sum(abs((py[k]["r_net"] or 0) - (tv[k]["r_net"] or 0)) < 0.05 for k in closed_both)
    sum_py = sum(py[k]["r_net"] for k in py_taken)
    sum_tv = sum(tv[k]["r_net"] for k in tv_taken)
    say(f"   signals: Python {len(py)}, TradingView {len(tv)}, the same signal {len(both)}; same min-stop decision {same_min_stop}/{len(both)};"
        f" same result (within 0.05R) {same_r}/{len(closed_both)} closed in both")
    say(f"   taken and closed: Python {len(py_taken)} trades {sum_py:+.1f}R ({sum_py / max(len(py_taken), 1):+.3f}R a trade, no BTC skip);"
        f" TradingView {len(tv_taken)} trades {sum_tv:+.1f}R ({sum_tv / max(len(tv_taken), 1):+.3f}R, with the BTC skip)")

    say("\n== 5. Results re-walked on 1m candles (fresh code) against the stored results")
    for label, conn, candles_conn, sql, n in (
            ("live forward v4 trades since 10-24 (taken)", live, live,
             "SELECT * FROM trades WHERE variant_id = 'v0-d1d9b2' AND taken = 1 AND status = 'closed'", None),
            ("live skipped signals since 10-24 (counterfactual)", live, live,
             "SELECT * FROM trades WHERE variant_id = 'v0-d1d9b2' AND taken = 0 AND status = 'closed'", None),
            ("4-year design trades (random 400)", news, long4,
             "SELECT * FROM trades WHERE variant_id = 'v0-e78944' AND taken = 1 AND status = 'closed'", 400),
            ("4-year skipped signals (random 300)", news, long4,
             "SELECT * FROM trades WHERE variant_id = 'v0-e78944' AND taken = 0 AND status = 'closed'", 300)):
        rows = conn.execute(sql).fetchall()
        if n:
            rows = rng.sample(rows, min(n, len(rows)))
        same_reason = close = 0
        worst = []
        for r in rows:
            st = json.loads(r["state_json"])
            fill = st.get("entry_fill", r["entry_ref"])
            c = candles_conn.execute("SELECT open_time, open, high, low FROM candles WHERE symbol = ? AND timeframe = '1m'"
                                     " AND open_time >= ? AND open_time <= ? ORDER BY open_time",
                                     (r["symbol"], r["entry_time"], r["entry_time"] + HOLD + M1)).fetchall()
            reason, rr = rewalk([tuple(x) for x in c], r["side"], r["entry_time"], fill, r["entry_ref"], r["stop_initial"], r["target"],
                                limit_entry=st.get("entry_fee_rate") is not None)
            stored = (r["r_net"] or 0) + (r["funding_r"] or 0)  # funding is left out here
            same_reason += reason == r["exit_reason"]
            d = abs(rr - stored)
            close += d < 0.01
            worst.append((d, r["id"], r["exit_reason"], reason, stored, rr))
        worst.sort(reverse=True)
        w = worst[0] if worst else None
        say(f"   {label}: {len(rows)} trades, same exit {same_reason}/{len(rows)}, same R (within 0.01) {close}/{len(rows)}"
            + (f"; largest difference #{w[1]}: stored {w[2]} {w[4]:+.3f}R, re-walk {w[3]} {w[5]:+.3f}R" if w else ""))

    say("\n   the live forward trades rebuilt from the candles (order price, 10-candle 15m swing, minimum stop, 5m dip, target):")
    ok = 0
    rows = live.execute("SELECT * FROM trades WHERE variant_id = 'v0-d1d9b2' AND taken = 1 AND status = 'closed' ORDER BY entry_time").fetchall()
    for r in rows:
        s = 1 if r["side"] == "long" else -1
        order_time = r["confirm_time"] + M15
        order_price = live.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                                   (r["symbol"], order_time)).fetchone()[0]
        bars = live.execute("SELECT high, low FROM candles WHERE symbol = ? AND timeframe = '15m' AND open_time <= ? ORDER BY open_time DESC"
                            " LIMIT 10", (r["symbol"], r["confirm_time"])).fetchall()
        stop = min(b["low"] for b in bars) if s > 0 else max(b["high"] for b in bars)
        ref = abs(order_price - stop)
        target = order_price + s * 1.5 * ref
        t = order_time
        dip = order_time + 60 * M1
        while t + M5 <= order_time + 60 * M1:
            b5 = live.execute("SELECT open, close FROM candles WHERE symbol = ? AND timeframe = '5m' AND open_time = ?", (r["symbol"], t)).fetchone()
            if b5 and s * (b5["close"] - b5["open"]) < 0:
                dip = t + M5
                break
            t += M5
        entry_ref = live.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?", (r["symbol"], dip)).fetchone()[0]
        good = (abs(stop - r["stop_initial"]) < 1e-9 and abs(target - r["target"]) < 1e-6 * target and dip == r["entry_time"]
                and abs(entry_ref - r["entry_ref"]) < 1e-9 and ref / order_price * 100 >= 1.5)
        ok += good
        if not good:
            say(f"      MISMATCH #{r['id']} {r['symbol']} {r['side']}: rebuilt stop {stop} target {target:.6g} entry {ts(dip)} at {entry_ref}"
                f" (min stop {ref / order_price * 100:.2f}%) vs stored stop {r['stop_initial']} target {r['target']:.6g} entry"
                f" {ts(r['entry_time'])} at {r['entry_ref']}")
    say(f"      {ok}/{len(rows)} rebuilt exactly (stop, target, dip entry time and price, stop >= 1.5%)")
    say(f"\n{time.monotonic() - t0:.0f} s")
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
