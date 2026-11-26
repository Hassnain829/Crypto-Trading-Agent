r"""Phase 3: SMC and CRT with and without v4 (2026-11-10). The plan and pass rules were fixed before any result:
research/notes/2026-11-10-smc-crt-plan.md. SMC values come from smc_port.py (identical to TradingView's on the user's
chart, smc_validate.py); v4's trades from fastbt.py; costs, fills and exits as v4 (fastbt.walk).

  A1 CRT 4h + 15m   A2 CRT 1h + 5m   A3 SMC ladder (4h swing trend, 15m internal CHoCH, order block entry, 3R)
  B1 3% when the 4h SMC swing trend agrees   B2 3% after a CRT the trade's way   B3 skip against the 4h trend
  B4 stop at the 15m internal structure level   B5 target at the nearest SMC liquidity (1R..3R)

    .venv\Scripts\python -u research\tools\smc_tests.py
"""
from __future__ import annotations

import ctypes
import importlib.util
import math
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
smc = _load("smc_port")
li = _load("long_indicators")
it = _load("indicator_tournament")
ms = _load("min_stop_sweep")
START, SPLIT, AUG = it.START, it.SPLIT, it.AUG
M1, M5, M15, H = fb.M1, fb.M5, fb.M15, fb.H
COINS = ("XRP", "SOL", "ETH")


# ---- candles -----------------------------------------------------------------------------------------------------------

class Bars:
    """Candles of one timeframe as arrays (time = open time, ms)."""

    def __init__(self, t, o, h, l, c):
        self.t, self.o, self.h, self.l, self.c = (np.asarray(x) for x in (t, o, h, l, c))
        self.step = int(self.t[1] - self.t[0]) if len(self.t) > 1 else 0

    @classmethod
    def of(cls, series) -> "Bars":
        return cls(series.t, *(series.cols[:, k] for k in range(4)))

    def idx(self, t: int) -> int | None:
        k = int(np.searchsorted(self.t, t))
        return k if k < len(self.t) and int(self.t[k]) == t else None


def aggregate(b: Bars, minutes: int) -> Bars:
    """Complete higher-timeframe candles on the UTC grid from contiguous lower-timeframe candles."""
    span = minutes * 60_000
    per = span // b.step
    key = b.t // span * span
    starts = np.r_[0, np.nonzero(np.diff(key))[0] + 1]
    ends = np.r_[starts[1:], len(b.t)]
    full = (ends - starts == per) & (b.t[starts] == key[starts])
    starts, ends = starts[full], ends[full]
    return Bars(key[starts], b.o[starts], np.array([b.h[s:e].max() for s, e in zip(starts, ends)]),
                np.array([b.l[s:e].min() for s, e in zip(starts, ends)]), b.c[ends - 1])


def last_closed(htf: Bars, at: int) -> int | None:
    """Index of the newest higher-timeframe candle that closed at or before `at`."""
    k = int(np.searchsorted(htf.t + htf.step, at, side="right")) - 1
    return k if k >= 0 else None


# ---- trades ------------------------------------------------------------------------------------------------------------

def limit_trade(m, sym: str, side: str, placed: int, until: int, price: float, stop: float, target: float,
                tag: str) -> fb.Trade | None:
    """A limit order placed at `placed` (ms), valid until `until`: it fills in the first minute that trades through the
    price (maker); then fastbt.walk's exits. None when it never fills or the levels are on the wrong side."""
    s = 1 if side == "long" else -1
    if not (s * (price - stop) > 0 and s * (target - price) > 0):
        return None
    a, b = m.m1.idx(placed), m.m1.idx(until - M1)
    if a is None or b is None or b < a:
        return None
    seg = m.m1.cols[a:b + 1]
    hit = (seg[:, 2] < price) if s > 0 else (seg[:, 1] > price)
    if not hit.any():
        return None
    k = a + int(np.argmax(hit))
    tr = fb.Trade(sym, side, placed, placed, placed, price, stop, target=target, entry_time=int(m.m1.t[k]),
                  entry_ref=price)
    tr.reason = tag
    fb.walk(m, tr)
    return tr if tr.status == "closed" else None


def open_custom(m, btc5, side: str, trigger_time: int, i: int, order_time: int, j1: int, stop: float, target: float,
                min_stop_pct: float = 1.5, dip_minutes: int = 60) -> fb.Trade:
    """fastbt.open_trade with a given stop and target (the swing reference is the order price to the stop)."""
    s = 1 if side == "long" else -1
    order_price = float(m.m1.cols[j1, 0])
    tr = fb.Trade(m.symbol, side, trigger_time, int(m.m15.t[i]), order_time, order_price, stop)
    if s * (order_price - stop) <= 0 or s * (target - order_price) <= 0:
        tr.status, tr.reason = "invalid", "levels on the wrong side"
        return tr
    reference = abs(order_price - stop)
    entry_time, entry_ref, missed = order_time, order_price, None
    end = order_time + dip_minutes * M1
    entry_time, tr.dip_found = end, False
    t = order_time
    while t + M5 <= end:
        k = m.m5.idx(t)
        if k is not None and s * (m.m5.cols[k, 1] - m.m5.cols[k, 0]) < 0:
            entry_time, tr.dip_found = t + M5, True
            break
        t += M5
    a, b = m.m1.idx(order_time), m.m1.idx(entry_time)
    if b is None:
        missed = "no 1m candle at the dip entry"
    else:
        if b > a:
            lo, hi = float(m.m1.cols[a:b, 2].min()), float(m.m1.cols[a:b, 1].max())
            if (lo <= stop) if s > 0 else (hi >= stop):
                missed = "stop reached before the dip entry"
            elif (hi >= target) if s > 0 else (lo <= target):
                missed = "target reached before the dip entry"
        if missed is None:
            entry_ref = float(m.m1.cols[b, 0])
            if s * (entry_ref - stop) <= 0 or s * (target - entry_ref) <= 0:
                missed = "the price left the planned range before the dip entry"
    j1 = b if b is not None else j1
    filled = missed is None and ((m.m1.cols[j1, 2] < entry_ref) if s > 0 else (m.m1.cols[j1, 1] > entry_ref))
    if min_stop_pct and reference / order_price * 100 < min_stop_pct:
        tr.failed.append("min_stop_pct")
    if btc5 is not None:
        ch = fb.btc_change(btc5, order_time)
        if ch is not None and -s * ch >= 0.02:
            tr.failed.append("btc_against")
    tr.target, tr.entry_time, tr.entry_ref = target, entry_time, entry_ref
    if missed or not filled:
        tr.status, tr.reason = "missed", ", ".join([*tr.failed, missed or "limit not filled"])
        return tr
    tr.reason = ", ".join(tr.failed) or None
    fb.walk(m, tr)
    return tr


# ---- the strategies without v4 -----------------------------------------------------------------------------------------

def crt_trades(m, sym: str, htf: Bars, ltf: Bars, lo, tag: str) -> list:
    """A1/A2: CRT on `htf`, the structure break and FVG on `ltf` (its SMC values `lo`), entry at the FVG edge."""
    out = []
    span = htf.step
    for j in range(len(htf.t) - 2):
        c1h, c1l = htf.h[j], htf.l[j]
        c2h, c2l, c2c = htf.h[j + 1], htf.l[j + 1], htf.c[j + 1]
        inside = c1l < c2c < c1h
        bear = inside and c2h > c1h and not c2l < c1l
        bull = inside and c2l < c1l and not c2h > c1h
        if not (bear or bull):
            continue
        s = -1 if bear else 1
        c2_start, c3_start = int(htf.t[j + 1]), int(htf.t[j + 2])
        c3_end = c3_start + span
        a, b = ltf.idx(c2_start), ltf.idx(c3_start - ltf.step)
        if a is None or b is None:
            continue
        seg = ltf.h[a:b + 1] if s < 0 else ltf.l[a:b + 1]
        sweep = a + int(np.argmax(seg) if s < 0 else np.argmin(seg))
        last = ltf.idx(c3_end - ltf.step)
        if last is None:
            continue
        broke = None
        for k in range(sweep + 1, last + 1):  # the first internal break against the sweep after it
            if lo["internal_event"][k] * s > 0:
                broke = k
                break
        if broke is None:
            continue
        top, bottom, made = (("bull_fvg_top", "bull_fvg_bottom", "bull_fvg_created") if s > 0 else
                             ("bear_fvg_top", "bear_fvg_bottom", "bear_fvg_created"))
        decide = None
        for k in range(max(broke, b), last + 1):  # the newest gap of the trade's side, formed since C2 opened
            if not math.isnan(lo[made][k]) and lo[made][k] >= a:
                decide = k
                break
        if decide is None:
            continue
        price = lo[top][decide] if s > 0 else lo[bottom][decide]  # the gap edge nearest the price
        stop = c2l if s > 0 else c2h
        target = c1h if s > 0 else c1l
        tr = limit_trade(m, sym, "long" if s > 0 else "short", int(ltf.t[decide]) + ltf.step, c3_end, float(price),
                         float(stop), float(target), tag)
        if tr is not None:
            out.append(tr)
    return out


def ladder_trades(m, sym: str, b15: Bars, v15, h4: Bars, v4h) -> list:
    """A3: 4h swing trend, 15m internal CHoCH the same way, entry at the new internal order block, stop beyond it, 3R."""
    out = []
    for i in np.nonzero(np.abs(v15["internal_event"]) == 2)[0]:
        s = 1 if v15["internal_event"][i] > 0 else -1
        k4 = last_closed(h4, int(b15.t[i]) + M15)
        if k4 is None or v4h["swing_trend"][k4] != s:
            continue
        tag = "bull" if s > 0 else "bear"
        if v15[f"int_{tag}_ob_created"][i] != i:
            continue  # the block stored by this CHoCH is already gone
        top, bottom = v15[f"int_{tag}_ob_top"][i], v15[f"int_{tag}_ob_bottom"][i]
        price, stop = (top, bottom) if s > 0 else (bottom, top)
        target = price + s * 3 * abs(price - stop)
        placed = int(b15.t[i]) + M15
        tr = limit_trade(m, sym, "long" if s > 0 else "short", placed, placed + 12 * M15, float(price), float(stop),
                         float(target), "A3")
        if tr is not None:
            out.append(tr)
    return out


# ---- the accounts and the report ---------------------------------------------------------------------------------------

def account_var(trades: list, risk_of) -> tuple[float, float]:
    """indicator_tournament.account with a risk per trade."""
    bal = peak = 150.0
    dd = 0.0
    open_: list = []
    for t in sorted(trades, key=lambda t: (t.entry_time, t.symbol)):
        for p in sorted([p for p in open_ if p[0].exit_time < t.entry_time], key=lambda p: p[0].exit_time):
            bal += p[1] * p[0].r
            peak = max(peak, bal)
            dd = max(dd, 1 - bal / peak)
            open_.remove(p)
        coin = [p for p in open_ if p[0].symbol == t.symbol]
        if any(p[0].side != t.side for p in coin) or len(coin) >= 2 or (len(open_) >= 5 and coin):
            continue
        room = 0.12 * bal - sum(p[1] for p in open_)
        if room <= 0.001 * bal:
            continue
        open_.append((t, min(bal * risk_of(t), room)))
    for p in sorted(open_, key=lambda p: p[0].exit_time):
        bal += p[1] * p[0].r
        peak = max(peak, bal)
        dd = max(dd, 1 - bal / peak)
    return bal, dd


def stats(trades: list) -> dict:
    halves = ([t for t in trades if t.entry_time < SPLIT], [t for t in trades if t.entry_time >= SPLIT])
    return {"all": it.summary(trades), "h1": it.summary(halves[0]), "h2": it.summary(halves[1]),
            "aug": it.summary([t for t in trades if t.entry_time >= AUG])}


def fmt(s: dict) -> str:
    return f"{s['n']:5d} {s['won']:4.0%} {s['r']:+.3f}R PF {s['pf']:4.2f}" if s.get("n") else "    0"


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    A = {"A1": [], "A2": [], "A3": []}
    v4_4y, v4_tv, b4_4y, b4_tv, b5_4y, b5_tv = [], [], [], [], [], []
    ctx = {}  # id(trade) -> (4h trend agrees, CRT the trade's way in the last two 4h candles)

    for sym in COINS:
        m = fb.Market.of(sym)
        b15 = Bars.of(m.m15)
        v15 = smc.compute(b15.t, b15.o, b15.h, b15.l, b15.c)
        h4, h1 = aggregate(b15, 240), aggregate(b15, 60)
        v4h = smc.compute(h4.t, h4.o, h4.h, h4.l, h4.c)
        d1 = aggregate(b15, 1440)
        print(f"{sym}: 15m/4h SMC ready ({time.monotonic() - t0:.0f} s)", flush=True)
        A["A1"] += crt_trades(m, sym, h4, b15, v15, "A1")
        A["A3"] += ladder_trades(m, sym, b15, v15, h4, v4h)
        s5 = fb.load(sym, "5m", True)
        b5 = Bars.of(s5)
        v5 = smc.compute(b5.t, b5.o, b5.h, b5.l, b5.c)
        A["A2"] += crt_trades(m, sym, h1, b5, v5, "A2")
        del v5, b5, s5
        print(f"{sym}: A1 {len(A['A1'])} A2 {len(A['A2'])} A3 {len(A['A3'])} trades so far ({time.monotonic() - t0:.0f} s)",
              flush=True)

        # CRTs on 4h for B2: the close time of each C2 and the side
        crt_close = {1: [], -1: []}
        for j in range(len(h4.t) - 1):
            c1h, c1l, c2h, c2l, c2c = h4.h[j], h4.l[j], h4.h[j + 1], h4.l[j + 1], h4.c[j + 1]
            inside = c1l < c2c < c1h
            if inside and c2h > c1h and not c2l < c1l:
                crt_close[-1].append(int(h4.t[j + 1]) + 4 * H)
            elif inside and c2l < c1l and not c2h > c1h:
                crt_close[1].append(int(h4.t[j + 1]) + 4 * H)
        crt_close = {k: np.array(v, dtype=np.int64) for k, v in crt_close.items()}

        def context(tr) -> tuple[bool, bool, int]:
            s = 1 if tr.side == "long" else -1
            k4 = last_closed(h4, tr.order_time)
            trend = int(v4h["swing_trend"][k4]) if k4 is not None else 0
            arr = crt_close[s]
            k = int(np.searchsorted(arr, tr.order_time, side="right")) - 1
            crt = k >= 0 and arr[k] >= tr.order_time - 8 * H
            return trend == s, crt, trend

        # v4's signals: 4 years with the Python flags, since Aug with the TradingView flags; every confirmed setup
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        flags = {"4y": (np.array([x["qtrend"]["buy"] == 1 for x in vals]), np.array([x["qtrend"]["sell"] == 1 for x in vals]),
                        np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)),
                 "tv": ms.tv_flags(sym, m.m15.t)}
        for name, (lg, sh, kl) in flags.items():
            start = START if name == "4y" else AUG
            base = fb.run(m, btc5, lg, sh, kl, start=start)  # v4 itself
            taken = [t for t in base if t.status == "closed" and t.taken]
            for t in taken:
                ctx[id(t)] = context(t)
            if name == "4y":  # open_custom with v4's own stop and target must reproduce v4's trade
                diff = 0
                for t in taken:
                    i, j1 = m.m15.idx(t.confirm_time), m.m1.idx(t.order_time)
                    u = open_custom(m, btc5, t.side, t.trigger_time, i, t.order_time, j1, t.stop, t.target)
                    diff += not (u.status == "closed" and abs(u.r - t.r) < 1e-9 and u.entry_time == t.entry_time)
                print(f"{sym}: open_custom reproduces {len(taken) - diff}/{len(taken)} v4 trades", flush=True)
            (v4_4y if name == "4y" else v4_tv).extend(taken)
            # B4 and B5 change the stop or the target of every confirmed setup (v4's minimum stop still applies)
            for t in base:
                if t.status == "invalid":
                    continue
                s = 1 if t.side == "long" else -1
                i = m.m15.idx(t.confirm_time)
                j1 = m.m1.idx(t.order_time)
                level = v15["internal_low"][i] if s > 0 else v15["internal_high"][i]
                if not math.isnan(level) and s * (t.order_price - level) > 0:
                    dist = abs(t.order_price - level)
                    b4 = open_custom(m, btc5, t.side, t.trigger_time, i, t.order_time, j1, float(level),
                                     t.order_price + s * 1.5 * dist)
                else:
                    b4 = t
                if b4.status == "closed" and b4.taken:
                    (b4_4y if name == "4y" else b4_tv).append(b4)
                if not (t.status == "closed" and t.taken):
                    continue
                risk = abs(t.order_price - t.stop)
                kd = last_closed(d1, t.order_time)
                pd_level = (d1.h[kd] if s > 0 else d1.l[kd]) if kd is not None else np.nan
                cands = [v15["internal_high"][i], v15["swing_high"][i], v15["eqh_level"][i], pd_level] if s > 0 else \
                        [v15["internal_low"][i], v15["swing_low"][i], v15["eql_level"][i], pd_level]
                good = [x for x in cands if not math.isnan(x) and s * (x - t.order_price) >= risk and
                        s * (x - t.order_price) <= 3 * risk]
                target = (min(good) if s > 0 else max(good)) if good else t.order_price + s * 1.5 * risk
                b5 = open_custom(m, btc5, t.side, t.trigger_time, i, t.order_time, j1, t.stop, float(target))
                if b5.status == "closed" and b5.taken:
                    (b5_4y if name == "4y" else b5_tv).append(b5)
        print(f"{sym}: v4 {len(v4_4y)} / {len(v4_tv)} trades ({time.monotonic() - t0:.0f} s)", flush=True)
        del vals, v15, v4h

    lines = ["== A. Without v4 (flat 2% account, the user's rules, $150)",
             f"{'':4} {'4 years: trades won R PF':30} | {'2022-24':24} | {'2024-now':24} | {'since Aug':24} | account 4y (DD) / Aug"]
    verdict = []
    for name, trades in A.items():
        st = stats(trades)
        a4, aa = it.account(trades), it.account([t for t in trades if t.entry_time >= AUG])
        lines.append(f"{name:4} {fmt(st['all']):30} | {fmt(st['h1']):24} | {fmt(st['h2']):24} | {fmt(st['aug']):24} |"
                     f" ${a4[0]:,.0f} ({a4[1]:.0%}) / ${aa[0]:,.0f}")
        ok = (st["h1"].get("r", -1) > 0 and st["h2"].get("r", -1) > 0 and st["all"].get("pf", 0) >= 1.1
              and a4[0] > 150 and aa[0] > 150)
        verdict.append(f"   {name}: {'PASSES' if ok else 'fails'}")

    base4, baseA = stats(v4_4y), stats(v4_tv)
    acc4, accA = it.account(v4_4y), it.account(v4_tv)
    lines += ["", "== B. With v4 (v4 = flat 2%)",
              f"v4   4 years {fmt(base4['all'])} | 2022-24 {fmt(base4['h1'])} | 2024-now {fmt(base4['h2'])} |"
              f" account ${acc4[0]:,.0f} (DD {acc4[1]:.0%}) | since Aug {fmt(baseA['all'])} ${accA[0]:,.0f} (DD {accA[1]:.0%})"]

    def tier(name: str, which: int) -> None:
        a = [t for t in v4_4y if ctx[id(t)][which]]
        b = [t for t in v4_4y if not ctx[id(t)][which]]
        sa, sb = stats(a), stats(b)
        risk = lambda t: 0.03 if ctx[id(t)][which] else 0.02
        r4, rA = account_var(v4_4y, risk), account_var(v4_tv, risk)
        lines.append(f"{name} tier A {fmt(sa['all'])} (2022-24 {sa['h1'].get('r', 0):+.3f}, 2024-now {sa['h2'].get('r', 0):+.3f})"
                     f" vs B {fmt(sb['all'])} (2022-24 {sb['h1'].get('r', 0):+.3f}, 2024-now {sb['h2'].get('r', 0):+.3f}) |"
                     f" account ${r4[0]:,.0f} (DD {r4[1]:.0%}) | since Aug ${rA[0]:,.0f} (DD {rA[1]:.0%})")
        ok = (sa["h1"].get("r", -9) > sb["h1"].get("r", 9) and sa["h2"].get("r", -9) > sb["h2"].get("r", 9)
              and r4[0] > acc4[0] and r4[1] <= acc4[1] + 0.05 and rA[0] >= accA[0])
        verdict.append(f"   {name}: {'PASSES' if ok else 'fails'}")

    def change(name: str, t4: list, tA: list) -> None:
        st, sA = stats(t4), stats(tA)
        r4, rA = it.account(t4), it.account(tA)
        lines.append(f"{name} 4 years {fmt(st['all'])} | 2022-24 {st['h1'].get('r', 0):+.3f} | 2024-now {st['h2'].get('r', 0):+.3f} |"
                     f" account ${r4[0]:,.0f} (DD {r4[1]:.0%}) | since Aug {fmt(sA['all'])} ${rA[0]:,.0f} (DD {rA[1]:.0%})")
        ok = (st["h1"].get("r", -9) > base4["h1"]["r"] and st["h2"].get("r", -9) > base4["h2"]["r"]
              and r4[0] > acc4[0] and r4[1] <= acc4[1] + 0.05 and rA[0] >= accA[0])
        verdict.append(f"   {name}: {'PASSES' if ok else 'fails'}")

    tier("B1", 0)
    tier("B2", 1)
    against = lambda t: ctx[id(t)][2] == -(1 if t.side == "long" else -1)
    change("B3", [t for t in v4_4y if not against(t)], [t for t in v4_tv if not against(t)])
    change("B4", b4_4y, b4_tv)
    change("B5", b5_4y, b5_tv)
    lines += ["", "== Pass rule (fixed in the plan)"] + verdict + [f"\n{time.monotonic() - t0:.0f} s"]
    text = "\n".join(lines)
    print(text)
    (ROOT / "data" / "research" / "smc_tests.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
