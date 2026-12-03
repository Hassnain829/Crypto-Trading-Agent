"""The Zero Lag band break and three chop ideas, pre-registered in research/notes/2026-12-03-zerolag-band-and-chop-plan.md.
Read-only on the journals; Idle priority (through sideways_test).

    .venv\\Scripts\\python research\\tools\\zerolag_chop_test.py   (also writes data/research/zerolag_chop_2026-12-03.txt)
"""

from __future__ import annotations

import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import long_indicators as LI  # noqa: E402
import sideways_test as SW  # noqa: E402  (Idle priority, daily candles, the account, the random draws)
from tradeagent.config import load_settings  # noqa: E402

DAY, M1, M15, H1, H4 = 86_400_000, 60_000, 900_000, 3_600_000, 14_400_000
H1_END, AUG = SW.H1_END, SW.AUG
MAKER, TAKER, SLIP = SW.MAKER, SW.TAKER, SW.SLIP
COINS = ["XRP", "SOL", "ETH"]
WINDOWS = ("H1", "H2", "Fwd")
LIMIT_BARS = {"5m": 288, "15m": 288, "1h": 72, "4h": 30, "1d": 20}
TF_MS = {"5m": 300_000, "15m": M15, "1h": H1, "4h": H4, "1d": DAY}
OUT = io.StringIO()
LONG4 = SW.ro("data/research/long4/journal.db")
JOURNAL = SW.ro("data/journal.db")
LONG4_END = LONG4.execute("SELECT max(open_time) FROM candles WHERE symbol = 'XRP' AND timeframe = '15m'").fetchone()[0]


def say(text: str = "") -> None:
    print(text, flush=True)
    OUT.write(text + "\n")


# ---- candles and Zero Lag --------------------------------------------------------------------------------------------
def bars(conn, coin: str, tf: str, start: int = 0, end: int = 1 << 62) -> dict:
    rows = conn.execute("SELECT open_time, open, high, low, close FROM candles WHERE symbol = ? AND timeframe = ?"
                        " AND open_time >= ? AND open_time < ? ORDER BY open_time", (coin, tf, start, end)).fetchall()
    a = np.array(rows, dtype=float) if rows else np.zeros((0, 5))
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4]}


def aggregate(b: dict, ms: int) -> dict:
    """15m candles summed into `ms` candles; incomplete ones are dropped."""
    key = b["t"] // ms * ms
    uniq, idx, cnt = np.unique(key, return_index=True, return_counts=True)
    full = cnt == ms // M15
    last = idx + cnt - 1
    return {"t": uniq[full], "o": b["o"][idx][full], "c": b["c"][last][full],
            "h": np.maximum.reduceat(b["h"], idx)[full], "l": np.minimum.reduceat(b["l"], idx)[full]}


def zerolag(b: dict, length: int = 70, mult: float = 1.2) -> dict:
    """long_indicators.zerolag with a numpy rolling maximum: basis, band width and trend (1, -1, 0 before the first)."""
    h, l, c = b["h"], b["l"], b["c"]
    n, lag, W = len(c), (length - 1) // 2, length * 3
    shifted = np.full(n, np.nan)
    shifted[lag:] = 2 * c[lag:] - c[:-lag]
    zl = np.array(LI.ema(shifted.tolist(), length))
    atr = np.array(LI.rma(LI.true_range(h.tolist(), l.tolist(), c.tolist(), True), length))
    vol = np.full(n, np.nan)
    if n >= W:
        vol[W - 1:] = sliding_window_view(atr, W).max(axis=1) * mult
    up, dn = zl + vol, zl - vol
    trend = np.zeros(n, dtype=int)
    cur = 0
    for i in range(1, n):
        if not (math.isnan(up[i]) or math.isnan(up[i - 1])):
            if c[i] > up[i] and c[i - 1] <= up[i - 1]:
                cur = 1
            if c[i] < dn[i] and c[i - 1] >= dn[i - 1]:
                cur = -1
        trend[i] = cur
    b = dict(b)
    b.update(zl=zl, vol=vol, trend=trend)
    return b


def check_port() -> None:
    b = bars(LONG4, "XRP", "15m", 1700000000000, 1700000000000 + 6000 * M15)
    mine = zerolag(b)["trend"]
    ref = LI.zerolag(b["h"].tolist(), b["l"].tolist(), b["c"].tolist())
    theirs = np.array([1 if z["lower_band"] is not None else -1 if z["upper_band"] is not None else 0 for z in ref])
    say(f"Zero Lag numpy copy vs long_indicators on 6,000 XRP 15m candles: {int((mine == theirs).sum())}/{len(mine)} equal")


def flips(z: dict, colour: bool = True) -> list[tuple[int, int]]:
    """(index, side) of each trend turn; with `colour`, only turns whose candle has the matching colour (the user's
    "red candle closes below the green band")."""
    tr, o, c = z["trend"], z["o"], z["c"]
    out = []
    for i in np.nonzero((tr[1:] != tr[:-1]) & (tr[:-1] != 0) & (tr[1:] != 0))[0] + 1:
        side = int(tr[i])
        if not colour or (c[i] < o[i] if side < 0 else c[i] > o[i]):
            out.append((int(i), side))
    return out


def window_of(t: int, src: str) -> str | None:
    if src == "fwd":
        return "Fwd" if t >= AUG else None
    if t >= LONG4_END:
        return None
    return "H1" if t < H1_END else "H2"


def series(coin: str, tf: str) -> list[tuple[str, dict]]:
    """[(source, candles with Zero Lag)]: long4 for the 4 years and the journal since June (1d: one daily series)."""
    if tf == "1d":
        d = DAILY[coin]
        b = {"t": d["t"], "o": d["o"], "h": d["h"], "l": d["l"], "c": d["c"]}
        return [("daily", zerolag(b))]
    out = []
    for src, conn in (("hist", LONG4), ("fwd", JOURNAL)):
        base = "5m" if tf == "5m" else "15m"
        b = bars(conn, coin, base)
        if not len(b["t"]):
            continue
        if tf in ("1h", "4h"):
            b = aggregate(b, TF_MS[tf])
        out.append((src, zerolag(b)))
    return out


HIST_START = 1663459200000  # 2022-09-18: the 4-year history's first candle (daily breaks before it are not in H1)


def win_daily(t: int) -> list[str]:
    w = []
    if HIST_START <= t < LONG4_END:
        w.append("H1" if t < H1_END else "H2")
    if t >= AUG:
        w.append("Fwd")
    return w


def summary(rs: list[float], pct: bool = False) -> str:
    if not rs:
        return "    0"
    wins, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    pf = wins / losses if losses else float("inf")
    unit = "%" if pct else "R"
    return f"{len(rs):5} won {np.mean([r > 0 for r in rs]):.0%} {np.mean(rs):+.3f}{unit} sum {sum(rs):+8.1f}{unit} PF {pf:.2f}"


def passes(res: dict, coins_btc: dict | None) -> bool:
    ok = True
    for w in WINDOWS:
        rs = res.get(w) or []
        wins, losses = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
        ok &= bool(rs) and np.mean(rs) > 0 and (losses == 0 or wins / losses >= 1.1)
    if coins_btc:
        for w in ("H1", "H2"):
            rs = coins_btc.get(w) or []
            ok &= (not rs) or np.mean(rs) >= 0
    return ok


# ---- Z1: the break on its own -------------------------------------------------------------------------------------------
def plan_trade(z: dict, i: int, side: int, limit: int) -> float | None:
    """Enter at the next open (taker), stop at the basis, target 1.5R, `limit` candles; the stop first in a candle."""
    o, h, l, c = z["o"], z["h"], z["l"], z["c"]
    if i + 1 >= len(o):
        return None
    e = o[i + 1] * (1 + side * SLIP)
    s = z["zl"][i]
    risk = side * (e - s)
    if not risk > 0:
        return None
    target = e + side * 1.5 * risk
    end = min(len(o), i + 1 + limit)
    for k in range(i + 1, end):
        if (l[k] <= s) if side > 0 else (h[k] >= s):
            gap = k > i + 1 and ((o[k] <= s) if side > 0 else (o[k] >= s))
            px = (o[k] if gap else s) * (1 - side * SLIP)
            return side * (px - e) / risk - (TAKER * e + TAKER * px) / risk
        if (h[k] >= target) if side > 0 else (l[k] <= target):
            return side * (target - e) / risk - (TAKER * e + MAKER * target) / risk
    if end - 1 <= i:
        return None
    px = c[end - 1] * (1 - side * SLIP)
    return side * (px - e) / risk - (TAKER * e + TAKER * px) / risk


def z1(tfs: tuple[str, ...] = ("5m", "15m", "1h", "4h", "1d")) -> None:
    say("\n== Z1: the Zero Lag band break (a trend flip on a candle of the matching colour) on its own")
    for tf in tfs:
        started = time.time()
        direction = {w: {H: [] for H in (3, 12, 48)} for w in WINDOWS}
        f2f = {w: [] for w in WINDOWS}
        plan = {w: [] for w in WINDOWS}
        chop = {w: {"chop": [], "trend": []} for w in WINDOWS}
        btc_f2f, btc_plan = {"H1": [], "H2": []}, {"H1": [], "H2": []}
        n_all = n_zb = 0
        for coin in COINS + ["BTC"]:
            for src, z in series_cache(coin, tf):
                c, o, t = z["c"], z["o"], z["t"]
                allf = flips(z, colour=False)
                zb = flips(z)
                if coin != "BTC":
                    n_all += len(allf)
                    n_zb += len(zb)
                flip_idx = [i for i, _ in allf]
                for i, side in zb:
                    closed_at = int(t[i]) + TF_MS[tf]
                    ws = win_daily(closed_at) if src == "daily" else [window_of(closed_at, src)]
                    ws = [w for w in ws if w]
                    if not ws:
                        continue
                    nxt = next((j for j in flip_idx if j > i), None)
                    r_f2f = None
                    if nxt is not None and nxt + 1 < len(o) and i + 1 < len(o):
                        r_f2f = (side * (o[nxt + 1] / o[i + 1] - 1) - 2 * (TAKER + SLIP)) * 100
                    r_plan = plan_trade(z, i, side, LIMIT_BARS[tf])
                    for w in ws:
                        if coin == "BTC":
                            if w in btc_f2f:
                                if r_f2f is not None:
                                    btc_f2f[w].append(r_f2f)
                                if r_plan is not None:
                                    btc_plan[w].append(r_plan)
                            continue
                        for H in (3, 12, 48):
                            if i + H < len(c):
                                direction[w][H].append(side * (c[i + H] - c[i]) > 0)
                        if r_f2f is not None:
                            f2f[w].append(r_f2f)
                        if r_plan is not None:
                            plan[w].append(r_plan)
                            d = DAILY[coin]
                            k = SW.before(d, closed_at)
                            if k is not None and not np.isnan(d["er"][k]):
                                in_chop = d["er"][k] < 0.30 or d["chop"][k] >= 61.8
                                chop[w]["chop" if in_chop else "trend"].append(r_plan)
        base_rates = BASE_RATES[tf]
        say(f"\n  {tf}: {n_zb} breaks with the candle's colour of {n_all} flips on XRP/SOL/ETH ({time.time() - started:.0f} s)")
        for w in WINDOWS:
            hits = " | ".join(f"{H} candles {np.mean(direction[w][H]):.1%} (base {base_rates[w][H]:.1%})"
                              for H in (3, 12, 48) if direction[w][H])
            say(f"    {w:3} direction right after: {hits}")
        say("    (b) flip to flip: " + " | ".join(f"{w} {summary(f2f[w], True)}" for w in WINDOWS))
        say("        BTC: " + " | ".join(f"{w} {summary(btc_f2f[w], True)}" for w in ("H1", "H2")))
        say("    (c) stop at the basis, 1.5R: " + " | ".join(f"{w} {summary(plan[w])}" for w in WINDOWS))
        say("        BTC: " + " | ".join(f"{w} {summary(btc_plan[w])}" for w in ("H1", "H2")))
        say("    (d) (c) in chop days vs trend days: " + " | ".join(
            f"{w} chop {np.mean(chop[w]['chop']) if chop[w]['chop'] else 0:+.3f}R ({len(chop[w]['chop'])}) "
            f"trend {np.mean(chop[w]['trend']) if chop[w]['trend'] else 0:+.3f}R ({len(chop[w]['trend'])})" for w in WINDOWS))
        say(f"    => {tf}: (b) {'PASS' if passes(f2f, btc_f2f) else 'fails'}, (c) {'PASS' if passes(plan, btc_plan) else 'fails'}")


def base_rates() -> dict:
    """The share of candles after which the price moved up (for longs) or down (shorts), per timeframe and window:
    a break must beat these. Both sides averaged by the breaks' side mix is close to 50%; reported as the mean of
    the up and down shares (the side mix of breaks is about even)."""
    out = {}
    for tf in ("5m", "15m", "1h", "4h", "1d"):
        acc = {w: {H: [] for H in (3, 12, 48)} for w in WINDOWS}
        for coin in COINS:
            for src, z in series_cache(coin, tf):
                c, t = z["c"], z["t"]
                for H in (3, 12, 48):
                    if len(c) <= H:
                        continue
                    moved = c[H:] - c[:-H]
                    closes = t[:-H] + TF_MS[tf]
                    for w in WINDOWS:
                        if src == "daily":
                            mask = ((closes >= HIST_START) & (closes < LONG4_END) & ((closes < H1_END) if w == "H1" else (closes >= H1_END))
                                    if w != "Fwd" else (closes >= AUG))
                        else:
                            if (src == "fwd") != (w == "Fwd"):
                                continue
                            mask = (closes >= AUG) if w == "Fwd" else (
                                (closes < H1_END) if w == "H1" else ((closes >= H1_END) & (closes < LONG4_END)))
                        m = moved[mask]
                        if len(m):
                            acc[w][H].append(((m > 0).mean() + (m < 0).mean()) / 2)
        out[tf] = {w: {H: float(np.mean(v)) if v else float("nan") for H, v in hs.items()} for w, hs in acc.items()}
    return out


_CACHE: dict = {}


def series_cache(coin: str, tf: str):
    key = (coin, tf)
    if key not in _CACHE:
        _CACHE[key] = series(coin, tf)
    return _CACHE[key]


# ---- v4's trades and the 1m walk --------------------------------------------------------------------------------------
def v4_trades() -> list[dict]:
    out = []
    for src, conn, variants, since in (("hist", SW.ro("data/replay/journal-news.db"), ("v0-e78944",), 0),
                                       ("fwd", JOURNAL, ("v0-d1d9b2", "replay-v0-d1d9b2"), AUG)):
        marks = ",".join("?" * len(variants))
        for sym, side, T, X, ref, stop, target, r, fr, confirm, ctx in conn.execute(
                f"SELECT symbol, side, entry_time, exit_time, entry_ref, stop_initial, target, r_net, funding_r,"
                f" confirm_time, context_json FROM trades WHERE book = 'exploration' AND variant_id IN ({marks})"
                f" AND taken = 1 AND status = 'closed' AND entry_time >= ? ORDER BY entry_time", (*variants, since)):
            sgn = 1 if side == "long" else -1
            if target is None:
                op = conn.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time = ?",
                                  (sym, confirm + M15)).fetchone()
                if op is None:
                    continue
                target = op[0] + sgn * 1.5 * abs(op[0] - stop)
            w = window_of(T, src)
            if w is None:
                continue
            d = DAILY[sym]
            k = SW.before(d, T)
            if k is None or np.isnan(d["er"][k]):
                continue
            out.append({"src": src, "window": w, "coin": sym, "side": sgn, "T": T, "X": X or T, "ref": ref, "stop": stop,
                        "target": target, "r": r, "funding": fr or 0.0, "q": json.loads(ctx or "{}").get("quality"),
                        "er10": d["er"][k], "chop": d["chop"][k]})
    return out


def minutes(x: dict) -> dict:
    conn = LONG4 if x["src"] == "hist" else JOURNAL
    return bars(conn, x["coin"], "1m", x["T"], x["T"] + 72 * H1 + M1)


def walk(x: dict, c: dict, target: float | None = None, exit_at: int | None = None, be_r: float | None = None):
    """The tracker's rules on 1m: maker entry at the limit, stop first in a minute, no target in the fill minute, maker
    target, taker + slippage stops and exits, 72 h. Returns (R, exit time) or None."""
    side, e, s = x["side"], x["ref"], x["stop"]
    tgt = x["target"] if target is None else target
    t, o, h, l = c["t"], c["o"], c["h"], c["l"]
    if len(t) < 2 or int(t[0]) != x["T"] or side * (e - s) <= 0 or side * (tgt - e) <= 0:
        return None
    risk = abs(e - s)
    n = len(t)
    if exit_at is not None:
        n = min(n, int(np.searchsorted(t, exit_at)))
        if n < 1:
            n = 1
    hit_s = (l[:n] <= s) if side > 0 else (h[:n] >= s)
    hit_t = (h[:n] >= tgt) if side > 0 else (l[:n] <= tgt)
    hit_t[:1] = False
    i_s = int(np.argmax(hit_s)) if hit_s.any() else None
    i_t = int(np.argmax(hit_t)) if hit_t.any() else None
    if be_r is not None:  # the stop moves to the entry from the minute after +be_r was reached
        reach = (h[:n] >= e + be_r * risk) if side > 0 else (l[:n] <= e - be_r * risk)
        reach[:1] = False
        i_b = int(np.argmax(reach)) if reach.any() else None
        first = min(v for v in (i_s, i_t) if v is not None) if (i_s is not None or i_t is not None) else None
        if i_b is not None and (first is None or i_b < first) and i_b + 1 < n:
            back = (l[i_b + 1:n] <= e) if side > 0 else (h[i_b + 1:n] >= e)
            i_e = i_b + 1 + int(np.argmax(back)) if back.any() else None
            if i_e is not None and (i_t is None or i_e <= i_t):
                ref = o[i_e] if (o[i_e] <= e if side > 0 else o[i_e] >= e) else e
                px = ref * (1 - side * SLIP)
                return side * (px - e) / risk - (MAKER * e + TAKER * px) / risk, int(t[i_e])
    if i_s is not None and (i_t is None or i_s <= i_t):
        ref = o[i_s] if (o[i_s] <= s if side > 0 else o[i_s] >= s) else s
        px, fee, at = ref * (1 - side * SLIP), TAKER, int(t[i_s])
    elif i_t is not None:
        px, fee, at = tgt, MAKER, int(t[i_t])
    elif exit_at is not None and n < len(t):
        px, fee, at = o[n] * (1 - side * SLIP), TAKER, int(t[n])
    else:
        px, fee, at = o[n - 1] * (1 - side * SLIP), TAKER, int(t[n - 1])
    return side * (px - e) / risk - (MAKER * e + fee * px) / risk, at


def skip_test(name: str, trades: list[dict], test, rules, rng) -> None:
    say(f"\n  {name}")
    base = {w: SW.account([x for x in trades if x["window"] == w], rules) for w in WINDOWS}
    ok = True
    for w in WINDOWS:
        ts = [x for x in trades if x["window"] == w]
        rs = np.array([x["r"] for x in ts])
        skipped = [x["r"] for x in ts if test(x)]
        kept = [x["r"] for x in ts if not test(x)]
        p = SW.random_p(rs, len(skipped), float(np.mean(skipped)) if skipped else 0.0, rng)
        bal, dd, n = SW.account(ts, rules, skip=test)
        good = (bool(skipped) and np.mean(skipped) < 0 and bool(kept) and np.mean(kept) > rs.mean() and p < 0.05
                and bal > base[w][0] and dd <= base[w][1] + 0.05)
        ok &= good
        say(f"    {w:3}: skipped {summary(skipped)} | kept {np.mean(kept) if kept else 0:+.3f}R vs all {rs.mean():+.3f}R"
            f" | random p {p:.3f} | account ${bal:,.0f} DD {dd:.0%} vs ${base[w][0]:,.0f} DD {base[w][1]:.0%}"
            f" {'ok' if good else 'FAIL'}")
    say(f"    => {'PASS' if ok else 'fails'}")


def variant_test(name: str, trades: list[dict], new: dict, rules, only=None) -> None:
    """`new`: trade index -> (R, exit time) under the variant; trades without one keep the plan's re-walk."""
    say(f"\n  {name}")
    ok = True
    for w in WINDOWS:
        idx = [i for i, x in enumerate(trades) if x["window"] == w and "rw" in x and (only is None or only(x))]
        before = [trades[i]["rw"][0] for i in idx]
        after = [new[i][0] if i in new else trades[i]["rw"][0] for i in idx]
        ts_base = [dict(trades[i], r=trades[i]["rw"][0], X=trades[i]["rw"][1]) for i, x in enumerate(trades)
                   if x["window"] == w and "rw" in x]
        ts_new = [dict(trades[i], r=(new[i] if i in new else trades[i]["rw"])[0], X=(new[i] if i in new else trades[i]["rw"])[1])
                  for i, x in enumerate(trades) if x["window"] == w and "rw" in x]
        b0, d0, _ = SW.account(ts_base, rules)
        b1, d1, _ = SW.account(ts_new, rules)
        good = bool(idx) and np.mean(after) > np.mean(before) and b1 > b0 and d1 <= d0 + 0.05
        ok &= good
        say(f"    {w:3}: {len(idx)} trades {np.mean(before) if idx else 0:+.3f}R -> {np.mean(after) if idx else 0:+.3f}R"
            f" | account ${b0:,.0f} DD {d0:.0%} -> ${b1:,.0f} DD {d1:.0%} {'ok' if good else 'FAIL'}")
    say(f"    => {'PASS' if ok else 'fails'}")


def z2_c3(trades: list[dict], rules) -> None:
    rng = np.random.default_rng(20261203)
    started = time.time()
    flips15, flips1h = {}, {}
    for coin in COINS:
        for src, z in series_cache(coin, "15m"):
            flips15[(coin, src)] = [(int(z["t"][i]) + M15, s) for i, s in flips(z)]
        for src, z in series_cache(coin, "1h"):
            flips1h[(coin, src)] = [(int(z["t"][i]) + H1, s) for i, s in flips(z)]
    daily_trend = {coin: zerolag({k: DAILY[coin][k] for k in ("t", "o", "h", "l", "c")})["trend"] for coin in COINS}
    ex15, ex1h, c3a, c3b = {}, {}, {}, {}
    gaps = []
    for i, x in enumerate(trades):
        c = minutes(x)
        rw = walk(x, c)
        if rw is None:
            continue
        x["rw"] = rw
        gaps.append(abs(rw[0] - (x["r"] + x["funding"])))
        for store, table in ((ex15, flips15), (ex1h, flips1h)):
            opp = next((at for at, s in table.get((x["coin"], x["src"]), []) if at > x["T"] and s == -x["side"]
                        and at < rw[1]), None)
            if opp is not None:
                r = walk(x, c, exit_at=opp)
                if r is not None:
                    store[i] = r
        aligned = any(x["T"] - 8 * H1 < at <= x["T"] and s == x["side"]
                      for table in (flips15, flips1h) for at, s in table.get((x["coin"], x["src"]), []))
        x["zb_aligned"] = aligned
        k = SW.before(DAILY[x["coin"]], x["T"])
        x["d_trend"] = int(daily_trend[x["coin"]][k]) if k is not None else 0
        if x["er10"] < 0.30:
            one_r = x["ref"] + x["side"] * abs(x["ref"] - x["stop"])
            nearer = one_r if x["side"] * (one_r - x["target"]) < 0 else x["target"]
            r = walk(x, c, target=nearer)
            if r is not None:
                c3a[i] = r
            r = walk(x, c, be_r=0.75)
            if r is not None:
                c3b[i] = r
    say(f"\n== Z2 and C3 on v4's trades ({len(gaps)} re-walked on 1m; the re-walk vs the stored R: mean |dR|"
        f" {np.mean(gaps):.4f}; {time.time() - started:.0f} s)")
    variant_test("Z2a exit at the next 15m open after an opposite 15m break", trades, ex15, rules)
    variant_test("Z2a exit at the next 1h open after an opposite 1h break", trades, ex1h, rules)
    say("\n  Z2b same-side break on 15m or 1h in the 8 h before the entry (R a trade):")
    tier_ok = True
    for w in WINDOWS:
        a = [x["rw"][0] for x in trades if x["window"] == w and "rw" in x and x["zb_aligned"]]
        b = [x["rw"][0] for x in trades if x["window"] == w and "rw" in x and not x["zb_aligned"]]
        base_ts = [dict(x, r=x["rw"][0], X=x["rw"][1]) for x in trades if x["window"] == w and "rw" in x]
        tier_ts = [dict(t, q="A" if t["zb_aligned"] else t["q"]) for t in base_ts]
        b0, d0, _ = SW.account(base_ts, rules)
        b1, d1, _ = SW.account(tier_ts, rules)
        good = bool(a) and bool(b) and np.mean(a) > np.mean(b) and b1 > b0 and d1 <= d0 + 0.05
        tier_ok &= good
        say(f"    {w:3}: aligned {summary(a)} | others {summary(b)} | account as tier A ${b1:,.0f} DD {d1:.0%}"
            f" vs ${b0:,.0f} DD {d0:.0%} {'ok' if good else 'FAIL'}")
    say(f"    => {'PASS' if tier_ok else 'fails'}")
    for x in trades:
        if "rw" in x:
            x["r"], x["X"] = x["rw"]
    walked = [x for x in trades if "rw" in x]
    skip_test("Z2c skip trades against the 1D Zero Lag trend", walked, lambda x: x["d_trend"] == -x["side"], rules, rng)
    say("\n== C3: exits in chop only (trades whose day had ER10 < 0.30)")
    variant_test("C3(i) target 1R when nearer", trades, c3a, rules, only=lambda x: x["er10"] < 0.30)
    variant_test("C3(ii) stop to the entry at +0.75R", trades, c3b, rules, only=lambda x: x["er10"] < 0.30)
    return walked, rng


# ---- C2: chop on 4h -------------------------------------------------------------------------------------------------
def c2(walked: list[dict], rules, rng) -> None:
    say("\n== C2: v4's trades by 4h chop (skip rules)")
    feats = {}
    for coin in COINS:
        for src, z in series_cache(coin, "4h"):
            t, h, l, c = z["t"], z["h"], z["l"], z["c"]
            n = len(c)
            tr = np.empty(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
            chop = np.full(n, np.nan)
            er = np.full(n, np.nan)
            pct = np.full(n, np.nan)
            width = np.full(n, np.nan)
            if n > 20:
                win = sliding_window_view(c, 20)
                width[19:] = 4 * win.std(axis=1) / win.mean(axis=1)
            for i in range(n):
                if i >= 13:
                    span = h[i - 13:i + 1].max() - l[i - 13:i + 1].min()
                    chop[i] = 100 * np.log10(tr[i - 13:i + 1].sum() / span) / np.log10(14) if span > 0 else np.nan
                if i >= 12:
                    path = np.abs(np.diff(c[i - 12:i + 1])).sum()
                    er[i] = abs(c[i] - c[i - 12]) / path if path > 0 else 0.0
                if i >= 19 + 119:
                    past = width[i - 119:i + 1]
                    pct[i] = (past < width[i]).mean()
            feats[(coin, src)] = (t + H4, chop, er, pct)
    for x in walked:
        closes, chop, er, pct = feats[(x["coin"], x["src"])]
        k = int(np.searchsorted(closes, x["T"], side="right")) - 1
        x["c4"] = chop[k] if k >= 0 else np.nan
        x["e4"] = er[k] if k >= 0 else np.nan
        x["p4"] = pct[k] if k >= 0 else np.nan
    usable = [x for x in walked if not (np.isnan(x["c4"]) or np.isnan(x["e4"]) or np.isnan(x["p4"]))]
    say(f"  {len(usable)} of {len(walked)} trades have the 4h measures")
    skip_test("C2 skip when 4h CHOP14 >= 61.8", usable, lambda x: x["c4"] >= 61.8, rules, rng)
    skip_test("C2 skip when the 4h Bollinger width is in its lowest 20% (of 120 candles)", usable, lambda x: x["p4"] <= 0.20,
              rules, rng)
    skip_test("C2 skip when the 4h ER12 < 0.20", usable, lambda x: x["e4"] < 0.20, rules, rng)


# ---- C1: the consolidation breakout engine ---------------------------------------------------------------------------
def c1() -> None:
    say("\n== C1: the consolidation breakout engine (7-day box at most 2.5 daily ATR wide; a 15m close outside;"
        " stop at the box middle, 1.5R, 5 days)")
    res = {w: [] for w in WINDOWS}
    btc = {"H1": [], "H2": []}
    for coin in COINS + ["BTC"]:
        d = DAILY[coin]
        for src, conn in (("hist", LONG4), ("fwd", JOURNAL)):
            b = bars(conn, coin, "15m")
            if not len(b["t"]):
                continue
            t, o, h, l, c = b["t"], b["o"], b["h"], b["l"], b["c"]
            free_from = 0
            for di in range(7, len(d["t"])):
                D = int(d["t"][di])
                w = window_of(D, src)
                if w is None or D < free_from:
                    continue
                i = di - 1
                hi, lo, atr = d["h"][i - 6:i + 1].max(), d["l"][i - 6:i + 1].min(), d["atr"][i]
                if np.isnan(atr) or atr <= 0 or hi - lo > 2.5 * atr:
                    continue
                a, z = np.searchsorted(t, D), np.searchsorted(t, D + DAY)
                if z - a < 90:
                    continue
                k = next((k for k in range(a, z - 1) if c[k] > hi or c[k] < lo), None)
                if k is None:
                    continue
                side = 1 if c[k] > hi else -1
                e = o[k + 1] * (1 + side * SLIP)
                s = (hi + lo) / 2
                risk = side * (e - s)
                if not risk > 0:
                    continue
                target = e + side * 1.5 * risk
                end = min(len(t), np.searchsorted(t, int(t[k + 1]) + 5 * DAY))
                r, at = None, None
                for j in range(k + 1, end):
                    if (l[j] <= s) if side > 0 else (h[j] >= s):
                        gap = j > k + 1 and ((o[j] <= s) if side > 0 else (o[j] >= s))
                        px = (o[j] if gap else s) * (1 - side * SLIP)
                        r, at = side * (px - e) / risk - (TAKER * e + TAKER * px) / risk, int(t[j])
                        break
                    if (h[j] >= target) if side > 0 else (l[j] <= target):
                        r, at = side * (target - e) / risk - (TAKER * e + MAKER * target) / risk, int(t[j])
                        break
                if r is None and end - 1 > k:
                    px = c[end - 1] * (1 - side * SLIP)
                    r, at = side * (px - e) / risk - (TAKER * e + TAKER * px) / risk, int(t[end - 1])
                if r is None:
                    continue
                (btc if coin == "BTC" else res).setdefault(w, []).append(r)
                free_from = at + M15
    say("  XRP/SOL/ETH: " + " | ".join(f"{w} {summary(res[w])}" for w in WINDOWS))
    say("  BTC (unseen): " + " | ".join(f"{w} {summary(btc.get(w, []))}" for w in ("H1", "H2")))
    ok = passes(res, btc) and all(len(res[w]) >= 60 for w in ("H1", "H2"))
    say(f"  => C1 {'PASS' if ok else 'fails'}")


def main() -> None:
    global DAILY, BASE_RATES
    started = time.time()
    rules = load_settings(ROOT).paper_account
    say(f"Zero Lag band and chop test {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}"
        " (research/notes/2026-12-03-zerolag-band-and-chop-plan.md)")
    check_port()
    DAILY = {coin: SW.daily(coin) for coin in COINS + ["BTC"]}
    BASE_RATES = base_rates()
    z1()
    trades = v4_trades()
    say(f"\nv4 trades: " + ", ".join(f"{w} {sum(1 for x in trades if x['window'] == w)}" for w in WINDOWS))
    walked, rng = z2_c3(trades, rules)
    c2(walked, rules, rng)
    c1()
    say(f"\n({time.time() - started:.0f} s)")
    (ROOT / "data/research/zerolag_chop_2026-12-03.txt").write_text(OUT.getvalue(), encoding="utf-8")


DAILY: dict = {}
BASE_RATES: dict = {}

if __name__ == "__main__":
    main()
