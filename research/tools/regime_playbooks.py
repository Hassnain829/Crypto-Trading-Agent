r"""Stage 2 of research/notes/2026-11-08-new-info-plan.md: plays for market states, with the rules fixed in the plan.

  2a trend pullback (a new trade source): a 1h trend (close beyond the 1h EMA 50, EMA 20 beyond EMA 50 the same way); a
     15m candle touches the 1h EMA 20, the next 15m candle closes in the trend's direction; entry at the next 1m open
     (the limit fill rule), the 10-candle 15m swing stop (skip under 1.5%), target 1.5R, one open trade a coin, 72 h.
  2b tight range, stand aside (a filter on v4): skip a v4 signal when the coin's 24 h efficiency ratio (net move / sum of
     15m moves) is below 0.2.
  2c post-crash bounce (a new trade source): after a closed BTC 1h candle of -2% or worse, buy each coin at the next 1m
     open; stop below its lowest low of the last 2 hours, 1.5% to 5% away; target 1.5R; market exit after 12 h; one
     entry a coin a shock, none while one is open.

All on fastbt's validated rules and costs, XRP/SOL/ETH, 2022-10 to now; accounts are the plain account at the user's
rules with a flat 2% (v4 alone against v4 with the new source in the same account).

    .venv\Scripts\python -u research\tools\regime_playbooks.py
"""
from __future__ import annotations

import importlib.util
import statistics as st
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fb = _load("fastbt")
li = _load("long_indicators")
ti = _load("tournament_indicators")
it = _load("indicator_tournament")
START, SPLIT, AUG, SWITCH = it.START, it.SPLIT, it.AUG, it.SWITCH
M1, M5, M15, H = fb.M1, fb.M5, fb.M15, fb.H


def walk_hold(m: "fb.Market", tr: "fb.Trade", hold_ms: int) -> None:
    """fastbt.walk with another holding limit."""
    saved = fb.HOLD
    fb.HOLD = hold_ms
    try:
        fb.walk(m, tr)
    finally:
        fb.HOLD = saved


def hourly(m15_t: np.ndarray, c: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """1h closes (and their close times) from complete groups of four 15m candles."""
    hours = m15_t // H * H
    keys, first = np.unique(hours, return_index=True)
    out_t, out_c = [], []
    for k, (h, a) in enumerate(zip(keys, first)):
        b = first[k + 1] if k + 1 < len(first) else len(m15_t)
        if b - a == 4:
            out_t.append(h + H)
            out_c.append(c[b - 1])
    return np.array(out_t, dtype=np.int64), np.array(out_c)


def pullback_trades(m: "fb.Market") -> list:
    t15 = m.m15.t
    o, h, l, c = (m.m15.cols[:, k] for k in range(4))
    ht, hc = hourly(t15, c)
    e20, e50 = ti.ema(hc, 20), ti.ema(hc, 50)
    # for each 15m candle: the last 1h candle closed by its close
    k = np.searchsorted(ht, t15 + M15, side="right") - 1
    valid = k >= 50
    kk = np.clip(k, 0, len(ht) - 1)
    up = valid & (hc[kk] > e50[kk]) & (e20[kk] > e50[kk])
    dn = valid & (hc[kk] < e50[kk]) & (e20[kk] < e50[kk])
    ema20 = e20[kk]
    out, busy_until = [], 0
    first = int(np.searchsorted(t15, START))
    for i in range(max(first, 1), len(t15)):
        order_time = int(t15[i]) + M15
        if order_time <= busy_until:
            continue
        side = None
        if up[i] and up[i - 1] and l[i - 1] <= ema20[i - 1] and c[i] > o[i]:
            side = "long"
        elif dn[i] and dn[i - 1] and h[i - 1] >= ema20[i - 1] and c[i] < o[i]:
            side = "short"
        if side is None:
            continue
        j1 = m.m1.idx(order_time)
        if j1 is None:
            continue
        tr = fb.open_trade(m, None, side, int(t15[i - 1]), i, order_time, j1, 1.5, 0, 1.5, 10)
        out.append(tr)
        if tr.status == "closed" and tr.taken:
            busy_until = tr.exit_time
    return out


def bounce_trades(markets: dict, btc5: "fb.Series") -> list:
    t5, c5, o5 = btc5.t, btc5.cols[:, 1], btc5.cols[:, 0]
    hours = t5 // H * H
    keys, first = np.unique(hours, return_index=True)
    shocks = []
    for k, (hh, a) in enumerate(zip(keys, first)):
        b = first[k + 1] if k + 1 < len(first) else len(t5)
        if b - a == 12 and hh + H >= START and c5[b - 1] / o5[a] - 1 <= -0.02:
            shocks.append(int(hh + H))
    out = []
    for sym, m in markets.items():
        busy_until = 0
        for t in shocks:
            if t <= busy_until:
                continue
            j = m.m1.idx(t)
            a = m.m1.idx(t - 2 * H)
            if j is None or a is None:
                continue
            entry = float(m.m1.cols[j, 0])
            low2h = float(m.m1.cols[a:j, 2].min())
            dist = min(max((entry - low2h) / entry, 0.015), 0.05)
            stop = entry * (1 - dist)
            tr = fb.Trade(sym, "long", t, t - M15, t, entry, stop, entry + 1.5 * (entry - stop), t, entry)
            if not m.m1.cols[j, 2] < entry:
                tr.status, tr.reason = "missed", "limit not filled"
                out.append(tr)
                continue
            walk_hold(m, tr, 12 * H)
            out.append(tr)
            if tr.status == "closed":
                busy_until = tr.exit_time
    return out


def line(label: str, trades: list) -> str:
    s = it.summary(trades)
    if not s.get("n"):
        return f"   {label:34} no trades"
    h1 = it.summary([t for t in trades if t.entry_time < SPLIT])
    h2 = it.summary([t for t in trades if t.entry_time >= SPLIT])
    au = it.summary([t for t in trades if t.entry_time >= AUG])
    f = lambda x: f"{x['n']} {x['r']:+.3f}R" if x.get("n") else "0"
    return (f"   {label:34} {s['n']:5d} trades ({s['day']:.2f} a day), won {s['won']:.0%}, {s['r']:+.3f}R, PF {s['pf']:.2f} |"
            f" 2022-24 {f(h1)} | 2024-now {f(h2)} | since Aug {f(au)}")


def accounts(label: str, trades: list) -> str:
    cells = []
    for lo, hi in ((START, 10**15), (START, SPLIT), (SPLIT, 10**15), (AUG, 10**15)):
        b, d = it.account([t for t in trades if lo <= t.entry_time < hi])
        cells.append(f"${b:,.0f} (DD {d:.0%})")
    return f"   {label:34} " + " | ".join(cells)


def main() -> None:
    import ctypes

    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    markets, v4, er = {}, [], {}
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        markets[sym] = m
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([v["qtrend"]["buy"] == 1 for v in vals])
        sh = np.array([v["qtrend"]["sell"] == 1 for v in vals])
        kl = np.array([np.nan if v["klinger"]["hist"] is None else v["klinger"]["hist"] for v in vals], dtype=float)
        c = m.m15.cols[:, 3]
        for t in fb.run(m, btc5, lg, sh, kl, start=START):
            if t.status == "closed" and t.taken:
                i = m.m15.idx(t.confirm_time)
                moves = np.abs(np.diff(c[i - 96:i + 1]))
                er[id(t)] = abs(c[i] - c[i - 96]) / moves.sum() if moves.sum() > 0 else np.nan
                v4.append(t)
        print(f"{sym}: v4 ready ({time.monotonic() - t0:.0f} s)", flush=True)
    out = ["", "== v4 alone (the reference)", line("v4", v4), "",
           "   accounts (flat 2%):                 all | 2022-24 | 2024-now | since Aug", accounts("v4", v4)]

    out += ["", "== 2b. Tight range, stand aside: skip v4 signals with a 24 h efficiency ratio under 0.2"]
    low = [t for t in v4 if er[id(t)] < 0.2]
    kept = [t for t in v4 if not er[id(t)] < 0.2]
    out += [line("v4 signals with ER < 0.2 (skipped)", low), line("v4 with the filter", kept), accounts("v4 with the filter", kept)]

    out += ["", "== 2a. Trend pullback (a new trade source)"]
    pb = []
    for sym, m in markets.items():
        pb += [t for t in pullback_trades(m) if t.status == "closed" and t.taken]
    out += [line("pullback trades", pb), accounts("pullback alone", pb), accounts("v4 + pullback, one account", v4 + pb)]

    out += ["", "== 2c. Post-crash bounce (a new trade source)"]
    bo = [t for t in bounce_trades(markets, btc5) if t.status == "closed"]
    out += [line("bounce trades", bo), accounts("bounce alone", bo), accounts("v4 + bounce, one account", v4 + bo)]
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "regime_playbooks.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
