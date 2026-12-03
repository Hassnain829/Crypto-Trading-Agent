"""Sideways markets, pre-registered in research/notes/2026-12-02-sideways-plan.md: v4's trades by the coin's daily
regime (CHOP14, ADX14, ER10) and their place in the 20-day range; four skip rules, half risk in a range, and a
separate daily-range engine (R1). Read-only on the journals; runs at Idle priority.

    .venv\\Scripts\\python research\\tools\\sideways_test.py   (writes data/research/sideways_2026-12-02.txt too)
"""

from __future__ import annotations

import bisect
import ctypes
import io
import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle: the agent's reads come first
except Exception:
    pass

from tradeagent.account.rules import MarketLimits, OpenPosition, check_entry, open_risk, size_position, used_margin  # noqa: E402
from tradeagent.config import load_settings  # noqa: E402

DAY = 86_400_000
M15 = 900_000
H1_END = 1727740800000  # 2024-10-01: the halves of the 4-year history
AUG = 1785542400000  # 2026-08-01: the agent's own v4 trades on its TradingView data
LIVE = 1795844827597  # 2026-11-28 05:47 UTC: Binance Live switched on
MAKER, TAKER, SLIP = 0.0002, 0.0005, 0.0002
LIMITS = MarketLimits(1e-9, 0.0, 0.0, 1.0)
WINDOWS = ("H1", "H2", "Fwd")
OUT = io.StringIO()


def say(text: str = "") -> None:
    print(text)
    OUT.write(text + "\n")


def ro(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{ROOT / path}?mode=ro", uri=True, timeout=60)


def day_of(ms: int) -> int:
    return ms - ms % DAY


def ymd(ms: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


# ---- daily candles and the measures -----------------------------------------------------------------------------
def daily(coin: str) -> dict[str, np.ndarray]:
    """outside.db 1d, then the journal's 1h candles summed to UTC days after its last day (complete days only)."""
    rows = ro("data/research/outside.db").execute(
        "SELECT time, open, high, low, close FROM candles WHERE symbol = ? AND tf = '1d' ORDER BY time", (coin,)).fetchall()
    days = {int(r[0]): tuple(r[1:]) for r in rows}
    agg: dict[int, list] = {}
    for t, o, h, l, c in ro("data/journal.db").execute(
            "SELECT open_time, open, high, low, close FROM candles WHERE symbol = ? AND timeframe = '1h' ORDER BY open_time",
            (coin,)):
        a = agg.get(day_of(t))
        if a is None:
            agg[day_of(t)] = [t, o, h, l, c, 1]
        else:
            a[2], a[3], a[4], a[5] = max(a[2], h), min(a[3], l), c, a[5] + 1
    diffs = []
    for d, a in agg.items():
        if a[5] == 24 and a[0] == d and d in days:
            ref = days[d]
            diffs.append(max(abs(a[i + 1] - ref[i]) / ref[i] for i in range(4)))
    last = max(days)  # outside.db's last day was still forming when it was saved: the journal's full day replaces it
    added = 0
    for d, a in sorted(agg.items()):
        if d >= last and a[5] == 24 and a[0] == d:
            days[d] = (a[1], a[2], a[3], a[4])
            added += 1
    t = np.array(sorted(days), dtype=np.int64)
    ohlc = np.array([days[int(x)] for x in t], dtype=float)
    say(f"  {coin}: {len(t)} days {ymd(int(t[0]))}..{ymd(int(t[-1]))}; {added} days from the journal's 1h "
        f"(overlap check on {len(diffs)} days: max difference {max(diffs) if diffs else 0:.2e})")
    return measures(t, ohlc[:, 0], ohlc[:, 1], ohlc[:, 2], ohlc[:, 3])


def measures(t, o, h, l, c) -> dict[str, np.ndarray]:
    n, N = len(c), 14
    tr = np.empty(n)
    tr[0] = h[0] - l[0]
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    up, dn = np.zeros(n), np.zeros(n)
    up[1:], dn[1:] = h[1:] - h[:-1], l[:-1] - l[1:]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr, adx = np.full(n, np.nan), np.full(n, np.nan)
    s_tr, s_p, s_m = tr[1:N + 1].sum(), pdm[1:N + 1].sum(), mdm[1:N + 1].sum()
    atr[N] = s_tr / N
    dx = np.full(n, np.nan)
    for i in range(N, n):
        if i > N:
            s_tr, s_p, s_m = s_tr - s_tr / N + tr[i], s_p - s_p / N + pdm[i], s_m - s_m / N + mdm[i]
            atr[i] = (atr[i - 1] * (N - 1) + tr[i]) / N
        pdi, mdi = 100 * s_p / s_tr, 100 * s_m / s_tr
        dx[i] = 100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0
        if i == 2 * N - 1:
            adx[i] = np.nanmean(dx[N:2 * N])
        elif i > 2 * N - 1:
            adx[i] = (adx[i - 1] * (N - 1) + dx[i]) / N
    chop, er = np.full(n, np.nan), np.full(n, np.nan)
    h20, l20 = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        if i >= N - 1:
            span = h[i - N + 1:i + 1].max() - l[i - N + 1:i + 1].min()
            chop[i] = 100 * np.log10(tr[i - N + 1:i + 1].sum() / span) / np.log10(N) if span > 0 else np.nan
        if i >= 10:
            path = np.abs(np.diff(c[i - 10:i + 1])).sum()
            er[i] = abs(c[i] - c[i - 10]) / path if path > 0 else 0.0
        if i >= 19:
            h20[i], l20[i] = h[i - 19:i + 1].max(), l[i - 19:i + 1].min()
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "atr": atr, "adx": adx, "chop": chop, "er": er, "h20": h20,
            "l20": l20, "index": {int(x): i for i, x in enumerate(t)}}


def before(d: dict, ms: int) -> int | None:
    """Index of the last daily candle closed before the UTC day of `ms`."""
    i = bisect.bisect_left(d["t"], day_of(ms)) - 1
    return i if i >= 0 else None


# ---- v4's trades --------------------------------------------------------------------------------------------------
def load_trades(daily_by_coin: dict) -> list[dict]:
    out = []
    sources = [("hist", ro("data/replay/journal-news.db"), ("v0-e78944",), 0),
               ("fwd", ro("data/journal.db"), ("v0-d1d9b2", "replay-v0-d1d9b2"), AUG)]
    for src, conn, variants, since in sources:
        marks = ",".join("?" * len(variants))
        for sym, side, T, X, ref, stop, r, ctx in conn.execute(
                f"SELECT symbol, side, entry_time, exit_time, entry_ref, stop_initial, r_net, context_json FROM trades"
                f" WHERE book = 'exploration' AND variant_id IN ({marks}) AND taken = 1 AND status = 'closed'"
                f" AND entry_time >= ? ORDER BY entry_time", (*variants, since)):
            d = daily_by_coin[sym]
            i = before(d, T)
            if i is None or np.isnan(d["chop"][i]) or np.isnan(d["adx"][i]) or np.isnan(d["h20"][i]):
                continue
            span = d["h20"][i] - d["l20"][i]
            p20 = min(max((ref - d["l20"][i]) / span, 0.0), 1.0) if span > 0 else 0.5
            window = "Fwd" if src == "fwd" else ("H1" if T < H1_END else "H2")
            out.append({"window": window, "coin": sym, "side": 1 if side == "long" else -1, "T": T, "X": X or T,
                        "ref": ref, "stop": stop, "r": r, "q": (json.loads(ctx or "{}")).get("quality"),
                        "chop": d["chop"][i], "adx": d["adx"][i], "er": d["er"][i], "p20": p20})
    return out


def stats(rs: list[float]) -> str:
    if not rs:
        return "    0"
    wins, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    pf = f"{wins / losses:.2f}" if losses else "inf"
    return f"{len(rs):5} {np.mean(rs):+.3f}R sum {sum(rs):+7.1f}R PF {pf}"


RULES = {
    "S1 skip CHOP14 >= 61.8": lambda x: x["chop"] >= 61.8,
    "S2 skip ADX14 < 20": lambda x: x["adx"] < 20,
    "S3 skip ER10 < 0.30": lambda x: x["er"] < 0.30,
    "L1 range location (CHOP sideways: longs P20 > 2/3, shorts P20 < 1/3)":
        lambda x: x["chop"] >= 61.8 and ((x["side"] > 0 and x["p20"] > 2 / 3) or (x["side"] < 0 and x["p20"] < 1 / 3)),
}


def describe(trades: list[dict]) -> None:
    say("\n== v4's trades by the daily regime (R a trade; sideways vs not)")
    for w in WINDOWS:
        ts = [x for x in trades if x["window"] == w]
        say(f"\n{w}: all {stats([x['r'] for x in ts])}")
        for name, test in (("M1 CHOP14 >= 61.8", lambda x: x["chop"] >= 61.8), ("M2 ADX14 < 20", lambda x: x["adx"] < 20),
                           ("M3 ER10 < 0.30", lambda x: x["er"] < 0.30)):
            side_ways = [x["r"] for x in ts if test(x)]
            other = [x["r"] for x in ts if not test(x)]
            say(f"  {name:18} sideways {stats(side_ways)} | trending {stats(other)}")
        for label, cond in (("CHOP sideways", lambda x: x["chop"] >= 61.8), ("CHOP trending", lambda x: x["chop"] < 61.8)):
            for side, sname in ((1, "long"), (-1, "short")):
                cells = []
                for lo, hi, b in ((0, 1 / 3, "low"), (1 / 3, 2 / 3, "mid"), (2 / 3, 1.01, "high")):
                    rs = [x["r"] for x in ts if cond(x) and x["side"] == side and lo <= x["p20"] < hi]
                    cells.append(f"{b} {len(rs):4} {np.mean(rs) if rs else 0:+.3f}R")
                say(f"  {label}, {sname:5} by P20: " + " | ".join(cells))


def random_p(window_rs: np.ndarray, k: int, mean: float, rng: np.random.Generator, draws: int = 1000) -> float:
    if k == 0 or k >= len(window_rs):
        return 1.0
    means = np.array([rng.choice(window_rs, k, replace=False).mean() for _ in range(draws)])
    return float((means <= mean).mean())


def account(trades: list[dict], rules, skip=lambda x: False, risk_mult=lambda x: 1.0,
            pause: str | None = None) -> tuple[float, float, int]:
    """$150 under the demo's rules in time order: positions close at their exit before a later entry is decided.
    pause (part 2): "P1" no entries for 24 h after 3 losses in a row; "P2" no trade on a coin for 24 h after 2 of its
    trades stopped within 24 h."""
    bal = peak = 150.0
    dd, taken = 0.0, 0
    held: list[tuple[int, dict, OpenPosition]] = []
    day, day_start = None, bal
    streak, paused_until = 0, 0
    stops: dict[str, list[int]] = {}
    coin_paused: dict[str, int] = {}
    for x in sorted(trades, key=lambda y: y["T"]):
        for item in sorted([h for h in held if h[0] <= x["T"]], key=lambda h: h[0]):
            bal += item[2].risk_usd * item[1]["r"]
            peak = max(peak, bal)
            dd = max(dd, 1 - bal / peak)
            held.remove(item)
            streak = streak + 1 if item[1]["r"] < 0 else 0
            if pause == "P1" and streak >= 3:
                paused_until, streak = item[0] + DAY, 0
            if pause == "P2" and item[1]["r"] < 0:
                recent = [t for t in stops.get(item[1]["coin"], []) if t > item[0] - DAY] + [item[0]]
                stops[item[1]["coin"]] = recent
                if len(recent) >= 2:
                    coin_paused[item[1]["coin"]], stops[item[1]["coin"]] = item[0] + DAY, []
        if day != day_of(x["T"]):
            day, day_start = day_of(x["T"]), bal
        if skip(x) or x["T"] < paused_until or x["T"] < coin_paused.get(x["coin"], 0):
            continue
        positions = [h[2] for h in held]
        side = "long" if x["side"] > 0 else "short"
        if check_entry(symbol=x["coin"], open_positions=positions, balance=bal, day_start_balance=day_start, rules=rules,
                       kill_switch="off", side=side):
            continue
        sz = size_position(bal, x["ref"], x["stop"], rules, LIMITS, used_margin(positions, rules), x["q"],
                           open_risk(positions))
        if isinstance(sz, str):
            continue
        m = risk_mult(x)
        held.append((x["X"], x, OpenPosition(x["coin"], side, sz.notional * m, sz.risk_usd * m)))
        taken += 1
    for item in sorted(held, key=lambda h: h[0]):
        bal += item[2].risk_usd * item[1]["r"]
        peak = max(peak, bal)
        dd = max(dd, 1 - bal / peak)
    return bal, dd, taken


def rule_tests(trades: list[dict], rules) -> None:
    rng = np.random.default_rng(20261202)
    say("\n== Skip rules (pass: skipped lose in all 3 windows, kept beat all, random p < 0.05, account better, DD <= +5)")
    base = {w: account([x for x in trades if x["window"] == w], rules) for w in WINDOWS}
    say("  baseline account: " + " | ".join(f"{w} ${b:,.0f} DD {dd:.0%} ({n})" for w, (b, dd, n) in base.items()))
    for name, test in RULES.items():
        say(f"\n  {name}")
        ok = True
        for w in WINDOWS:
            ts = [x for x in trades if x["window"] == w]
            rs = np.array([x["r"] for x in ts])
            skipped = [x["r"] for x in ts if test(x)]
            kept = [x["r"] for x in ts if not test(x)]
            p = random_p(rs, len(skipped), float(np.mean(skipped)) if skipped else 0.0, rng)
            bal, dd, n = account(ts, rules, skip=test)
            good = (bool(skipped) and np.mean(skipped) < 0 and np.mean(kept) > rs.mean() and p < 0.05
                    and bal > base[w][0] and dd <= base[w][1] + 0.05)
            ok &= good
            say(f"    {w:3}: skipped {stats(skipped)} | kept {np.mean(kept) if kept else 0:+.3f}R vs all {rs.mean():+.3f}R"
                f" | random p {p:.3f} | account ${bal:,.0f} DD {dd:.0%} ({n}) {'ok' if good else 'FAIL'}")
        say(f"    => {'PASS' if ok else 'fails'}")
    say("\n  H1 half risk when CHOP14 >= 61.8 (account only)")
    ok = True
    for w in WINDOWS:
        ts = [x for x in trades if x["window"] == w]
        bal, dd, n = account(ts, rules, risk_mult=lambda x: 0.5 if x["chop"] >= 61.8 else 1.0)
        good = bal > base[w][0] and dd <= base[w][1] + 0.05
        ok &= good
        say(f"    {w:3}: ${bal:,.0f} DD {dd:.0%} vs ${base[w][0]:,.0f} DD {base[w][1]:.0%} {'ok' if good else 'FAIL'}")
    say(f"    => {'PASS' if ok else 'fails'}")
    for name in ("P1", "P2"):
        what = "24 h after 3 losses in a row" if name == "P1" else "a coin for 24 h after 2 stops on it in 24 h"
        say(f"\n  {name} pause ({what}; part 2)")
        ok = True
        for w in WINDOWS:
            ts = [x for x in trades if x["window"] == w]
            bal, dd, n = account(ts, rules, pause=name)
            good = bal > base[w][0] and dd <= base[w][1] + 0.05
            ok &= good
            say(f"    {w:3}: ${bal:,.0f} DD {dd:.0%} ({n}) vs ${base[w][0]:,.0f} DD {base[w][1]:.0%} {'ok' if good else 'FAIL'}")
        say(f"    => {'PASS' if ok else 'fails'}")


# ---- R1: the daily-range engine ------------------------------------------------------------------------------------
def candles15(conn: sqlite3.Connection, coin: str, start: int, end: int) -> dict[str, np.ndarray]:
    rows = conn.execute("SELECT open_time, open, high, low, close FROM candles WHERE symbol = ? AND timeframe = '15m'"
                        " AND open_time >= ? AND open_time < ? ORDER BY open_time", (coin, start, end)).fetchall()
    a = np.array(rows, dtype=float) if rows else np.zeros((0, 5))
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4]}


def exit_of(c: dict, k: int, side: int, entry: float, stop: float, target: float, until: int) -> tuple[float, int, str]:
    """Walk from the fill candle k: the stop counts first in a candle that reaches both (and in the fill candle the
    target does not count, like the tracker); a gap through the stop exits at the open; the time limit at a close."""
    t, o, h, l, cl = c["t"], c["o"], c["h"], c["l"], c["c"]
    j = k
    while j < len(t) and t[j] < until:
        hit_s = l[j] <= stop if side > 0 else h[j] >= stop
        hit_t = (h[j] >= target if side > 0 else l[j] <= target) and j > k
        if hit_s:
            gap = j > k and (o[j] <= stop if side > 0 else o[j] >= stop)
            px = (o[j] if gap else stop) * (1 - side * SLIP)
            return px, j, "stop"
        if hit_t:
            return target, j, "target"
        j += 1
    j = min(j, len(t) - 1)
    return cl[j] * (1 - side * SLIP), j, "timeout"


def range_engine(coin: str, d: dict, c: dict, start: int, end: int, regime=lambda d, i: d["chop"][i] >= 61.8) -> list[float]:
    out: list[float] = []
    free_from = 0  # no new trade before this time (one position per coin)
    for di in range(1, len(d["t"])):
        D = int(d["t"][di])
        if D < start or D >= end or D < free_from:
            continue
        i = di - 1
        if np.isnan(d["chop"][i]) or np.isnan(d["h20"][i]) or np.isnan(d["atr"][i]) or not regime(d, i):
            continue
        H, L, atr = d["h20"][i], d["l20"][i], d["atr"][i]
        W = H - L
        if W <= 0 or atr <= 0:
            continue
        a, b = np.searchsorted(c["t"], D), np.searchsorted(c["t"], D + DAY)
        if b - a < 90:  # the day's 15m candles must be there
            continue
        day_open = c["o"][a]
        long_px, short_px = L + 0.15 * W, H - 0.15 * W
        want_long, want_short = day_open > long_px, day_open < short_px
        for k in range(a, b):
            fl = want_long and c["l"][k] < long_px
            fs = want_short and c["h"][k] > short_px
            if fl and fs:
                break  # one candle through both limits: no trade that day
            if not (fl or fs):
                continue
            side = 1 if fl else -1
            entry = long_px if fl else short_px
            stop = L - 0.25 * atr if fl else H + 0.25 * atr
            target = L + 0.5 * W if fl else H - 0.5 * W
            risk = abs(entry - stop)
            px, j, why = exit_of(c, k, side, entry, stop, target, int(c["t"][k]) + 5 * DAY)
            fee = MAKER if why == "target" else TAKER
            out.append(side * (px - entry) / risk - (MAKER * entry + fee * px) / risk)
            free_from = int(c["t"][j]) + M15
            break
    return out


def range_tests(daily_by_coin: dict) -> None:
    say("\n== R1: the daily-range engine (CHOP14 >= 61.8; limits at 15% inside the 20-day range, stop 0.25 ATR outside,"
        " target the middle, 5 days)")
    long4, journal = ro("data/research/long4/journal.db"), ro("data/journal.db")
    hist_end = long4.execute("SELECT max(open_time) FROM candles WHERE symbol = 'XRP' AND timeframe = '15m'").fetchone()[0]
    ok = True
    for coins, label in ((["XRP", "SOL", "ETH"], "XRP/SOL/ETH"), (["BTC"], "BTC (unseen)")):
        for regime_name, regime in (("sideways days", lambda d, i: d["chop"][i] >= 61.8),
                                    ("all days (control)", lambda d, i: True)):
            res = {}
            for w, conn, start, end in (("H1", long4, 0, H1_END), ("H2", long4, H1_END, hist_end),
                                        ("Fwd", journal, AUG, 1 << 62)):
                rs = []
                for coin in coins:
                    c = candles15(conn, coin, max(start - DAY, 0), min(end + 6 * DAY, 1 << 62))
                    if len(c["t"]):
                        rs += range_engine(coin, daily_by_coin[coin], c, start, end, regime)
                res[w] = rs
            say(f"  {label}, {regime_name}: " + " | ".join(f"{w} {stats(rs)}" for w, rs in res.items()))
            if regime_name == "sideways days":
                for w, rs in res.items():
                    wins, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
                    if label.startswith("BTC"):
                        ok &= (not rs) or np.mean(rs) >= 0 or w == "Fwd"
                    else:
                        ok &= bool(rs) and np.mean(rs) > 0 and (losses == 0 or wins / losses >= 1.1) and (
                            w == "Fwd" or len(rs) >= 60)
    say(f"  => R1 {'PASS' if ok else 'fails'}")


def now_and_live(daily_by_coin: dict, trades: list[dict]) -> None:
    say("\n== The regime now (the last closed day) and the live period's trades")
    for coin in ("XRP", "SOL", "ETH", "BTC"):
        d = daily_by_coin[coin]
        i = len(d["t"]) - 1
        span = d["h20"][i] - d["l20"][i]
        say(f"  {coin} {ymd(int(d['t'][i]))}: CHOP14 {d['chop'][i]:.1f}, ADX14 {d['adx'][i]:.1f}, ER10 {d['er'][i]:.2f};"
            f" 20-day range {d['l20'][i]:.6g}..{d['h20'][i]:.6g} ({span / d['c'][i]:.1%} wide), close at"
            f" {(d['c'][i] - d['l20'][i]) / span:.0%} of it")
    live = [x for x in trades if x["T"] >= LIVE]
    say(f"  v4 trades since the live switch (shadow book, closed): {stats([x['r'] for x in live])}")
    for x in live:
        flags = [name.split()[0] for name, test in RULES.items() if test(x)]
        say(f"    {x['coin']} {'long ' if x['side'] > 0 else 'short'} {time.strftime('%m-%d %H:%M', time.gmtime(x['T'] / 1000))}"
            f" {x['r']:+.2f}R  CHOP {x['chop']:.1f} ADX {x['adx']:.1f} ER {x['er']:.2f} P20 {x['p20']:.2f}"
            f"  skipped by: {', '.join(flags) or '-'}")


def main() -> None:
    settings = load_settings(ROOT)
    started = time.time()
    say(f"Sideways test {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} (research/notes/2026-12-02-sideways-plan.md)")
    say("Daily candles:")
    daily_by_coin = {coin: daily(coin) for coin in ("XRP", "SOL", "ETH", "BTC")}
    trades = load_trades(daily_by_coin)
    say("Trades: " + ", ".join(f"{w} {sum(1 for x in trades if x['window'] == w)}" for w in WINDOWS))
    describe(trades)
    rule_tests(trades, settings.paper_account)
    range_tests(daily_by_coin)
    now_and_live(daily_by_coin, trades)
    say(f"\n({time.time() - started:.0f} s)")
    (ROOT / "data/research/sideways_2026-12-02.txt").write_text(OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    main()
