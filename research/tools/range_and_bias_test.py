"""Two tasks, pre-registered in research/notes/2026-12-03-range-strategies-and-htf-bias-plan.md:
1. range strategies on their own (A: the 4h box, B: the Bollinger return on 1h, C: RSI on 1h), then together with v4;
2. the volume-confirmed Zero Lag break on 4h / 1D as v4's direction.
Read-only on the journals; Idle priority (through sideways_test).

    .venv\\Scripts\\python research\\tools\\range_and_bias_test.py   (also writes data/research/range_and_bias_2026-12-03.txt)
"""

from __future__ import annotations

import io
import math
import sys
import time
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import sideways_test as SW  # noqa: E402  (Idle priority, daily candles, v4's trades, the account)
import zerolag_chop_test as Z  # noqa: E402  (Zero Lag, flips, windows)
from tradeagent.config import load_settings  # noqa: E402

DAY, M15, H1, H4 = 86_400_000, 900_000, 3_600_000, 14_400_000
MAKER, TAKER, SLIP = SW.MAKER, SW.TAKER, SW.SLIP
COINS = ["XRP", "SOL", "ETH"]
WINDOWS = ("H1", "H2", "Fwd")
OUT = io.StringIO()


def say(text: str = "") -> None:
    print(text, flush=True)
    OUT.write(text + "\n")


# ---- candles with volume ---------------------------------------------------------------------------------------------
def bars(conn, coin: str, tf: str) -> dict:
    rows = conn.execute("SELECT open_time, open, high, low, close, volume FROM candles WHERE symbol = ? AND timeframe = ?"
                        " ORDER BY open_time", (coin, tf)).fetchall()
    a = np.array(rows, dtype=float) if rows else np.zeros((0, 6))
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "v": a[:, 5]}


def aggregate(b: dict, ms: int) -> dict:
    key = b["t"] // ms * ms
    uniq, idx, cnt = np.unique(key, return_index=True, return_counts=True)
    full = cnt == ms // M15
    last = idx + cnt - 1
    return {"t": uniq[full], "o": b["o"][idx][full], "c": b["c"][last][full], "h": np.maximum.reduceat(b["h"], idx)[full],
            "l": np.minimum.reduceat(b["l"], idx)[full], "v": np.add.reduceat(b["v"], idx)[full]}


def daily_v(coin: str) -> dict:
    """1D with volume: outside.db, then the journal's 1h summed to complete UTC days (as sideways_test.daily)."""
    days = {int(r[0]): tuple(r[1:]) for r in SW.ro("data/research/outside.db").execute(
        "SELECT time, open, high, low, close, volume FROM candles WHERE symbol = ? AND tf = '1d'", (coin,))}
    agg: dict[int, list] = {}
    for t, o, h, l, c, v in SW.ro("data/journal.db").execute(
            "SELECT open_time, open, high, low, close, volume FROM candles WHERE symbol = ? AND timeframe = '1h'"
            " ORDER BY open_time", (coin,)):
        d = t - t % DAY
        a = agg.get(d)
        if a is None:
            agg[d] = [t, o, h, l, c, v, 1]
        else:
            a[2], a[3], a[4], a[5], a[6] = max(a[2], h), min(a[3], l), c, a[5] + v, a[6] + 1
    last = max(days)
    for d, a in agg.items():
        if d >= last and a[6] == 24 and a[0] == d:
            days[d] = tuple(a[1:6])
    t = np.array(sorted(days), dtype=np.int64)
    x = np.array([days[int(k)] for k in t], dtype=float)
    return {"t": t, "o": x[:, 0], "h": x[:, 1], "l": x[:, 2], "c": x[:, 3], "v": x[:, 4]}


def wilder(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) <= n:
        return out
    out[n] = np.nanmean(x[1:n + 1])
    for i in range(n + 1, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def adx_atr(b: dict, n: int = 14) -> tuple[np.ndarray, np.ndarray]:
    h, l, c = b["h"], b["l"], b["c"]
    m = len(c)
    tr, up, dn = np.zeros(m), np.zeros(m), np.zeros(m)
    if m < 2:
        return np.full(m, np.nan), np.full(m, np.nan)
    tr[0] = h[0] - l[0]
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    up[1:], dn[1:] = h[1:] - h[:-1], l[:-1] - l[1:]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr, sp, sm = wilder(tr, n), wilder(pdm, n), wilder(mdm, n)
    with np.errstate(invalid="ignore", divide="ignore"):
        pdi, mdi = 100 * sp / atr, 100 * sm / atr
        dx = 100 * np.abs(pdi - mdi) / (pdi + mdi)
    adx = np.full(m, np.nan)
    if m > 2 * n:
        adx[2 * n] = np.nanmean(dx[n + 1:2 * n + 1])
        for i in range(2 * n + 1, m):
            adx[i] = (adx[i - 1] * (n - 1) + dx[i]) / n
    return adx, atr


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = wilder(np.maximum(d, 0), n), wilder(np.maximum(-d, 0), n)
    with np.errstate(invalid="ignore", divide="ignore"):
        return 100 - 100 / (1 + up / dn)


def walk(b: dict, k: int, side: int, e: float, stop: float, target: float, limit: int, maker_entry: bool):
    """Walk candles from the entry candle k: the stop first in a candle; a limit entry's own candle takes no target;
    a gap through the stop exits at the open; the time limit at a close. Returns (R, exit time) or None."""
    o, h, l, c, t = b["o"], b["h"], b["l"], b["c"], b["t"]
    risk = side * (e - stop)
    if not risk > 0 or not side * (target - e) > 0:
        return None
    fee_in = (MAKER if maker_entry else TAKER) * e
    end = min(len(o), k + limit)
    for j in range(k, end):
        if (l[j] <= stop) if side > 0 else (h[j] >= stop):
            gap = j > k and ((o[j] <= stop) if side > 0 else (o[j] >= stop))
            px = (o[j] if gap else stop) * (1 - side * SLIP)
            return side * (px - e) / risk - (fee_in + TAKER * px) / risk, int(t[j])
        if (j > k or not maker_entry) and ((h[j] >= target) if side > 0 else (l[j] <= target)):
            return side * (target - e) / risk - (fee_in + MAKER * target) / risk, int(t[j])
    if end - 1 < k:
        return None
    px = c[end - 1] * (1 - side * SLIP)
    return side * (px - e) / risk - (fee_in + TAKER * px) / risk, int(t[end - 1])


def trade(src: str, coin: str, side: int, T: int, X: int, e: float, stop: float, r: float) -> dict | None:
    w = Z.window_of(T, src)
    if w is None:
        return None
    return {"window": w, "coin": coin, "side": side, "T": T, "X": X, "ref": e, "stop": stop, "r": r, "q": None}


# ---- task 1: the range strategies -------------------------------------------------------------------------------------
def engine_a(src: str, coin: str, b15: dict) -> list[dict]:
    b4 = aggregate(b15, H4)
    adx, atr = adx_atr(b4)
    out, free_from = [], 0
    t15 = b15["t"]
    for i in range(30, len(b4["t"])):
        start = int(b4["t"][i]) + H4
        if start < free_from or not adx[i] < 20 or math.isnan(atr[i]):
            continue
        H, L = b4["h"][i - 29:i + 1].max(), b4["l"][i - 29:i + 1].min()
        W = H - L
        long_px, short_px = L + 0.15 * W, H - 0.15 * W
        want_long, want_short = b4["c"][i] > long_px, b4["c"][i] < short_px
        a, z = np.searchsorted(t15, start), np.searchsorted(t15, start + H4)
        for k in range(a, z):
            fl = want_long and b15["l"][k] < long_px
            fs = want_short and b15["h"][k] > short_px
            if fl and fs:
                break
            if not (fl or fs):
                continue
            side = 1 if fl else -1
            e = long_px if fl else short_px
            stop = L - 0.25 * atr[i] if fl else H + 0.25 * atr[i]
            res = walk(b15, k, side, e, stop, L + 0.5 * W, 3 * 96, maker_entry=True)
            if res:
                x = trade(src, coin, side, int(t15[k]), res[1], e, stop, res[0])
                if x:
                    out.append(x)
                free_from = res[1] + M15
            break
    return out


def engine_b(src: str, coin: str, b1: dict) -> list[dict]:
    adx, _ = adx_atr(b1)
    c = b1["c"]
    mid, lo, up = (np.full(len(c), np.nan) for _ in range(3))
    if len(c) >= 20:
        win = sliding_window_view(c, 20)
        m, s = win.mean(axis=1), win.std(axis=1)
        mid[19:], lo[19:], up[19:] = m, m - 2 * s, m + 2 * s
    out, free_from = [], 0
    for i in range(21, len(c) - 1):
        if int(b1["t"][i + 1]) < free_from or not adx[i] < 20:
            continue
        side = 1 if c[i - 1] < lo[i - 1] and c[i] > lo[i] else -1 if c[i - 1] > up[i - 1] and c[i] < up[i] else 0
        if not side:
            continue
        e = b1["o"][i + 1] * (1 + side * SLIP)
        stop = b1["l"][i - 2:i + 1].min() if side > 0 else b1["h"][i - 2:i + 1].max()
        target = mid[i]
        if not side * (e - stop) > 0 or side * (target - e) < side * (e - stop):
            continue  # the middle band under 1R away
        res = walk(b1, i + 1, side, e, stop, target, 24, maker_entry=False)
        if res:
            x = trade(src, coin, side, int(b1["t"][i + 1]), res[1], e, stop, res[0])
            if x:
                out.append(x)
            free_from = res[1] + H1
    return out


def engine_c(src: str, coin: str, b1: dict) -> list[dict]:
    adx, atr = adx_atr(b1)
    r = rsi(b1["c"])
    out, free_from = [], 0
    for i in range(30, len(b1["c"]) - 1):
        if int(b1["t"][i + 1]) < free_from or not adx[i] < 20 or math.isnan(atr[i]):
            continue
        side = 1 if r[i - 1] < 30 <= r[i] else -1 if r[i - 1] > 70 >= r[i] else 0
        if not side:
            continue
        e = b1["o"][i + 1] * (1 + side * SLIP)
        res = walk(b1, i + 1, side, e, e - side * 1.5 * atr[i], e + side * 1.5 * atr[i], 24, maker_entry=False)
        if res:
            x = trade(src, coin, side, int(b1["t"][i + 1]), res[1], e, e - side * 1.5 * atr[i], res[0])
            if x:
                out.append(x)
            free_from = res[1] + H1
    return out


def task1(v4: list[dict], rules) -> None:
    say("\n== Task 1: range strategies (each trades only while its own ADX14 < 20)")
    engines = {"A the 4h box": ("4h", engine_a), "B the Bollinger return on 1h": ("1h", engine_b),
               "C RSI 30/70 on 1h": ("1h", engine_c)}
    regime: dict = {}  # (engine tf, coin, src) -> (close times, adx)
    results: dict = {}
    for name, (tf, fn) in engines.items():
        trades, btc = [], []
        for coin in COINS + ["BTC"]:
            for src, conn in (("hist", Z.LONG4), ("fwd", Z.JOURNAL)):
                b15 = bars(conn, coin, "15m")
                if not len(b15["t"]):
                    continue
                bx = b15 if fn is engine_a else aggregate(b15, H1)
                got = fn(src, coin, bx)
                (btc if coin == "BTC" else trades).extend(got)
                if coin != "BTC" and (tf, coin, src) not in regime:
                    bt = aggregate(b15, H4 if tf == "4h" else H1)
                    regime[(tf, coin, src)] = (bt["t"] + (H4 if tf == "4h" else H1), adx_atr(bt)[0])
        results[name] = trades
        per = {w: [x["r"] for x in trades if x["window"] == w] for w in WINDOWS}
        pb = {w: [x["r"] for x in btc if x["window"] == w] for w in ("H1", "H2")}
        ok = Z.passes(per, pb) and all(len(per[w]) >= 60 for w in ("H1", "H2"))
        say(f"\n  {name}")
        say("    XRP/SOL/ETH: " + " | ".join(f"{w} {Z.summary(per[w])}" for w in WINDOWS))
        say("    BTC (unseen): " + " | ".join(f"{w} {Z.summary(pb[w])}" for w in ("H1", "H2")))
        say(f"    => alone: {'PASS' if ok else 'fails'}")
        for w in WINDOWS:
            base = [x for x in v4 if x["window"] == w]
            eng = [x for x in trades if x["window"] == w]

            def ranging(x, tf=tf):
                closes, adx = regime[(tf, x["coin"], "fwd" if x["window"] == "Fwd" else "hist")]
                k = int(np.searchsorted(closes, x["T"], side="right")) - 1
                return k >= 0 and adx[k] < 20

            b0, d0, n0 = SW.account(base, rules)
            b1, d1, n1 = SW.account(base + eng, rules)
            b2, d2, n2 = SW.account([x for x in base if not ranging(x)] + eng, rules)
            say(f"    {w:3} account: v4 alone ${b0:,.0f} DD {d0:.0%} ({n0}) | v4 + {name[0]} ${b1:,.0f} DD {d1:.0%} ({n1})"
                f" {'ok' if b1 > b0 and d1 <= d0 + 0.05 else 'FAIL'} | v4 paused in range + {name[0]} ${b2:,.0f}"
                f" DD {d2:.0%} ({n2}) {'ok' if b2 > b0 and d2 <= d0 + 0.05 else 'FAIL'}")


# ---- task 2: the volume-confirmed Zero Lag direction ------------------------------------------------------------------
def zl_series(coin: str, tf: str) -> list[tuple[str, dict]]:
    if tf == "1d":
        return [("daily", Z.zerolag(daily_v(coin)))]
    out = []
    for src, conn in (("hist", Z.LONG4), ("fwd", Z.JOURNAL)):
        b15 = bars(conn, coin, "15m")
        if len(b15["t"]):
            out.append((src, Z.zerolag(aggregate(b15, H4))))
    return out


def vol_ratio(z: dict, i: int) -> float:
    if i < 20:
        return float("nan")
    m = z["v"][i - 20:i].mean()
    return z["v"][i] / m if m > 0 else float("nan")


def task2(v4: list[dict], rules) -> None:
    say("\n== Task 2: the Zero Lag break with high volume on 4h / 1D as the direction")
    rng = np.random.default_rng(20261204)
    biases: dict = {}
    for tf in ("4h", "1d"):
        step = H4 if tf == "4h" else DAY
        direction = {(w, kind): {H: [] for H in (3, 12, 48)} for w in WINDOWS for kind in ("k1.5", "k2.0", "low")}
        plan = {(w, kind): [] for w in WINDOWS for kind in ("k1.5", "k2.0", "low")}
        btc = {kind: [] for kind in ("k1.5", "k2.0")}
        for coin in COINS + ["BTC"]:
            for src, z in zl_series(coin, tf):
                events = []
                for i, side in Z.flips(z):
                    ratio = vol_ratio(z, i)
                    if math.isnan(ratio):
                        continue
                    closed = int(z["t"][i]) + step
                    events.append((closed, side, ratio))
                    ws = Z.win_daily(closed) if src == "daily" else [Z.window_of(closed, src)]
                    kinds = [k for k, thr in (("k1.5", 1.5), ("k2.0", 2.0)) if ratio >= thr] or ["low"]
                    r = Z.plan_trade(z, i, side, Z.LIMIT_BARS[tf])
                    for w in [w for w in ws if w]:
                        for kind in kinds:
                            if coin == "BTC":
                                if kind in btc and w != "Fwd" and r is not None:
                                    btc[kind].append(r)
                                continue
                            for H in (3, 12, 48):
                                if i + H < len(z["c"]):
                                    direction[(w, kind)][H].append(side * (z["c"][i + H] - z["c"][i]) > 0)
                            if r is not None:
                                plan[(w, kind)].append(r)
                for thr in (1.5, 2.0):
                    state, times, sides = 0, [], []
                    for closed, side, ratio in events:
                        if ratio >= thr and side != state:
                            state = side
                            times.append(closed)
                            sides.append(side)
                    biases[(tf, thr, coin, src)] = (np.array(times, dtype=np.int64), np.array(sides))
        say(f"\n  {tf}: direction after a break (share on the break's side; base about 50%), and the 12-03 plan trade")
        for w in WINDOWS:
            parts = []
            for kind, label in (("k2.0", "volume ≥ 2x"), ("k1.5", "volume ≥ 1.5x"), ("low", "volume < 1.5x")):
                d = direction[(w, kind)]
                if d[3]:
                    parts.append(f"{label}: n {len(d[3])}, " + "/".join(f"{np.mean(d[H]):.0%}" for H in (3, 12, 48) if d[H])
                                 + f", plan {np.mean(plan[(w, kind)]) if plan[(w, kind)] else 0:+.2f}R")
            say(f"    {w:3} " + " | ".join(parts))
        say("    BTC plan: " + " | ".join(f"{k} {Z.summary(v)}" for k, v in btc.items()))

    def bias_at(x: dict, tf: str, thr: float) -> int:
        src = "daily" if tf == "1d" else ("fwd" if x["window"] == "Fwd" else "hist")
        times, sides = biases.get((tf, thr, x["coin"], src), (np.array([]), np.array([])))
        k = int(np.searchsorted(times, x["T"], side="right")) - 1
        return int(sides[k]) if k >= 0 else 0

    say("\n  2b/2c: v4 with the volume-confirmed direction")
    for tf in ("4h", "1d"):
        for thr in (1.5, 2.0):
            against = lambda x, tf=tf, thr=thr: bias_at(x, tf, thr) == -x["side"]
            Z.skip_test(f"2b skip v4 trades against the {tf} bias (volume ≥ {thr}x)", v4, against, rules, rng)
            ok = True
            parts = []
            for w in WINDOWS:
                ts = [x for x in v4 if x["window"] == w]
                b0, d0, _ = SW.account(ts, rules)
                b1, d1, _ = SW.account(ts, rules, risk_mult=lambda x, a=against: 0.5 if a(x) else 1.0)
                good = b1 > b0 and d1 <= d0 + 0.05
                ok &= good
                parts.append(f"{w} ${b1:,.0f} DD {d1:.0%} vs ${b0:,.0f} DD {d0:.0%} {'ok' if good else 'FAIL'}")
            say(f"    2c half risk against it: " + " | ".join(parts) + f" => {'PASS' if ok else 'fails'}")


def main() -> None:
    started = time.time()
    Z.say = say  # skip_test's lines go into this run's file too
    rules = load_settings(ROOT).paper_account
    say(f"Range strategies and the higher-timeframe direction {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}"
        " (research/notes/2026-12-03-range-strategies-and-htf-bias-plan.md)")
    daily = {coin: SW.daily(coin) for coin in COINS}
    Z.DAILY = {**daily, "BTC": SW.daily("BTC")}
    v4 = SW.load_trades(daily)
    say("v4 trades: " + ", ".join(f"{w} {sum(1 for x in v4 if x['window'] == w)}" for w in WINDOWS))
    task1(v4, rules)
    task2(v4, rules)
    say(f"\n({time.time() - started:.0f} s)")
    (ROOT / "data/research/range_and_bias_2026-12-03.txt").write_text(OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    main()
