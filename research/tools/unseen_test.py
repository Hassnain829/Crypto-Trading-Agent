r"""The SMC/pattern candidates on coins never seen (2026-11-13). The plan and the pass rules were fixed before any result:
research/notes/2026-11-13-unseen-coins-plan.md.

- U4: BTC and AVAX, 2022-10..2026-10 (two halves). U1: ADA, BNB, DOGE, LINK, LTC, NEAR, SUI, ZEC, 2025-06..2026-10.
- A: OTE on a 15m leg (smc_mining T12). B: bearish 15m CHoCH at a 4h key level. C: bearish 4h swing failure (k5, k8).
  D: bearish 15m head and shoulders (k5). B-D with the 1.5% minimum stop. E: the 4h sweep as the place for the 15m
  triggers.
- The code of smc_mining.py / smc_patterns.py, unchanged; the chance checks are the mirror and the time-shifted trades.

    .venv\Scripts\python -u research\tools\unseen_test.py          (data/research/unseen_test.txt)
    .venv\Scripts\python -u research\tools\unseen_test.py quick    (BTC from 2025-06 only, a code check)
"""
from __future__ import annotations

import ctypes
import importlib.util
import sys
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sp = _load("smc_patterns")
sm, fb, st, smc, li, it = sp.sm, sp.fb, sp.st, sp.smc, sp.li, sp.it

M15, H = fb.M15, fb.H
LONG4, LONG = fb.LONG4, ROOT / "data" / "research" / "long" / "journal.db"
U4 = ("BTC", "AVAX")
U1 = ("ADA", "BNB", "DOGE", "LINK", "LTC", "NEAR", "SUI", "ZEC")
START4, SPLIT = sp.START, sp.SPLIT  # 2022-10-01, 2024-10-01
START1 = sp.ms_of("2025-06-01")
Z4, Z6 = 4, 6
CANDIDATES = {  # name: (book key, location, stop rule)
    "B bearish 15m CHoCH at a 4h key level": (("4h>15m", "S3 CHoCH", -1), Z6, "b"),
    "C bearish 4h swing failure k5": (("1d>4h", "S2 SFP k5", -1), 0, "b"),
    "C bearish 4h swing failure k8": (("1d>4h", "S2 SFP k8", -1), 0, "b"),
    "D bearish 15m head and shoulders k5": (("4h>15m", "C2 head & shoulders k5", -1), 0, "b"),
}
log = sp.log


def market(sym: str) -> fb.Market:
    fb.LONG4 = LONG4 if sym in U4 else LONG  # fastbt.load reads the module's LONG4
    return fb.Market.of(sym, live_after=False)


def one_coin(ci: int, sym: str, start: int, rows: dict, v4: list, btc5) -> None:
    m = market(sym)
    b15 = st.Bars.of(m.m15)
    bars = {"15m": b15, "4h": st.aggregate(b15, 240), "1d": st.aggregate(b15, 1440)}
    fr = {k: sp.Frame(b, smc.compute(b.t, b.o, b.h, b.l, b.c), sm.ti.atr(b.h, b.l, b.c, 14)) for k, b in bars.items()}
    tape = sp.Tape(m)
    cn = SimpleNamespace(sym=sym, m=m, b=b15, t0=int(m.m1.t[0]))
    log(f"{sym}: candles and SMC ready")
    for s in (1, -1):
        def row(i, real, name, hold):
            rng = np.random.default_rng(zlib.crc32(f"{sym}|{name}|{s}|{i}".encode()))
            return (i, real, tape.mirror(s, real, hold), tape.shifted(s, real, hold, rng),
                    abs(real[3] - real[4]) / real[3] * 100 if real else 0.0)

        def market_rows(b, items, name, hold):
            i0 = int(np.searchsorted(b.t, start))
            return [row(i, tape.at_open(s, int(b.t[i]) + b.step, stop, hold), name, hold)
                    for i, stop in items if i0 <= i < len(b.t)]

        def limit_rows(b, items, name, hold):
            i0 = int(np.searchsorted(b.t, start))
            return [row(i, tape.resting(s, int(b.t[i]) + b.step, int(b.t[i]) + 25 * b.step, price, stop, hold), name, hold)
                    for i, price, stop in items if i >= i0]

        # the 15m triggers (all 33, for E; B and D are among them), located on the 4h
        b, hold = fr["15m"].b, sp.HOLD["15m"]
        ev = {name: market_rows(b, items, name, hold) for name, items in sp.candle_events(b, s).items()}
        ev["S3 CHoCH"] = market_rows(b, sp.choch_events(fr["15m"], s), "S3", hold)
        for k in sp.FRAMES:
            ev |= {name: market_rows(b, items, name, hold) for name, items in sp.chart_events(b, s, k).items()}
            ev[f"S2 SFP k{k}"] = market_rows(b, sp.sfp_events(b, s, k), f"S2 k{k}", hold)
            ev[f"S1 Quasimodo k{k}"] = limit_rows(b, sp.qm_events(b, s, k), f"S1 k{k}", hold)
        Z = sp.locations(fr["4h"], fr["15m"], s)
        for name, items in ev.items():
            rows.setdefault(("4h>15m", name, s), []).extend((ci, Z[i], *rest) for i, *rest in items)

        # C: the 4h swing failure
        b4, hold4 = fr["4h"].b, sp.HOLD["4h"]
        Z4h = sp.locations(fr["1d"], fr["4h"], s)
        for k in (5, 8):
            items = market_rows(b4, sp.sfp_events(b4, s, k), f"S2 4h k{k}", hold4)
            rows.setdefault(("1d>4h", f"S2 SFP k{k}", s), []).extend((ci, Z4h[i], *rest) for i, *rest in items)

        # A: OTE on a 15m leg (smc_mining T12, its own 1.5% minimum stop)
        i0 = int(np.searchsorted(b15.t, start))
        loc0 = np.zeros(len(sp.LOCS), bool)
        loc0[0] = True
        for i, placed, until, price, stop, cancel in sm.ote_orders(cn, s, b15, fr["15m"].v):
            if i < i0:
                continue
            real = sm.resting_limit(cn, s, placed, until, price, stop, cancel)
            rng = np.random.default_rng(zlib.crc32(f"{sym}|T12|{s}|{i}".encode()))
            rows.setdefault(("15m", "A OTE", s), []).append(
                (ci, loc0, real, sm.mirror_of(cn, s, real), tape.shifted(s, real, 72 * H, rng),
                 abs(real[3] - real[4]) / real[3] * 100 if real else 0.0))
    log(f"{sym}: triggers and trades done")

    if sym in U4:  # v4 on the same coin, for the descriptive OTE account
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        v4 += [t for t in fb.run(m, btc5, lg, sh, kl, start=start) if t.status == "closed" and t.taken]
        log(f"{sym}: v4 {len(v4)} trades")


def main() -> None:
    quick = "quick" in sys.argv
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    fb.LONG4 = LONG4
    btc5 = fb.load("BTC", "5m", False, "open, close")
    coins = ("BTC",) if quick else U4 + U1
    rows: dict = {}
    v4: list = []
    for ci, sym in enumerate(coins):
        one_coin(ci, sym, START1 if (quick or sym in U1) else START4, rows, v4, btc5)
        log(f"{sym} done ({time.monotonic() - t0:.0f} s)")
    books = {key: sp.book_of(r) for key, r in rows.items()}
    del rows
    is_u4 = np.array([c in U4 for c in coins])

    def picked(key, loc, rule, which):
        """(coin index, entry, exit, R) of a setup's kept trades."""
        bk = books.get(key)
        if bk is None:
            return np.zeros(0, np.int64), np.zeros(0), np.zeros(0), np.zeros(0)
        e = getattr(bk, which)
        idx = sp.kept(bk, which, loc, rule)
        return bk.coin[idx], e[idx, 0], e[idx, 1], e[idx, 2]

    def pooled(keys, loc, rule, which):
        parts = [picked(k, loc, rule, which) for k in keys]
        return tuple(np.concatenate([p[j] for p in parts]) for j in range(4))

    def groups(co, en, r) -> dict:
        u4 = is_u4[co] if len(co) else np.zeros(0, bool)
        masks = {"U4 H1": u4 & (en < SPLIT), "U4 H2": u4 & (en >= SPLIT), "U1": ~u4, "all": np.ones(len(r), bool)}
        out = {}
        for g, mk in masks.items():
            x = r[mk]
            neg = -x[x < 0].sum()
            out[g] = (int(len(x)), float(x.mean()) if len(x) else 0.0,
                      float(x[x > 0].sum() / neg) if neg > 0 else (9.9 if len(x) else 0.0))
        return out

    def cell(x) -> str:
        return f"{x[0]:5d} {x[1]:+.3f} PF {x[2]:4.2f}" if x[0] else "    0" + " " * 15

    lines = ["SMC/pattern candidates on coins never seen, 2026-11-13 (plan: research/notes/2026-11-13-unseen-coins-plan.md)",
             f"U4 {', '.join(c for c in coins if c in U4)} from 2022-10 (halves at 2024-10); U1 {', '.join(c for c in coins if c in U1)}"
             f" from 2025-06; data to 2026-10-20", "",
             "== 1. Candidates A-D: n, R a trade, PF in U4 H1 | U4 H2 | U1 | all; then mirror and shifted R (all)"]
    verdicts = {}
    cand = {"A OTE on a 15m leg (long + short)": ([("15m", "A OTE", 1), ("15m", "A OTE", -1)], 0, "a"),
            "A OTE long": ([("15m", "A OTE", 1)], 0, "a"), "A OTE short": ([("15m", "A OTE", -1)], 0, "a")}
    cand |= {name: ([key], loc, rule) for name, (key, loc, rule) in CANDIDATES.items()}
    for name, (keys, loc, rule) in cand.items():
        co, en, ex, r = pooled(keys, loc, rule, "real")
        g = groups(co, en, r)
        gm = groups(*[a for j, a in enumerate(pooled(keys, loc, rule, "mirror")) if j != 2])
        gs = groups(*[a for j, a in enumerate(pooled(keys, loc, rule, "shift")) if j != 2])
        per_coin = []
        for ci, sym in enumerate(coins):
            x = r[co == ci]
            if len(x):
                per_coin.append((sym, len(x), float(x.mean())))
        enough = [p for p in per_coin if p[1] >= 10]
        share = sum(p[2] > 0 for p in enough) / len(enough) if enough else 0.0
        checks = [g["all"][0] >= 100 and g["all"][1] >= 0.05 and g["all"][2] >= 1.1,
                  g["all"][1] > gm["all"][1] and g["all"][1] > gs["all"][1],
                  share >= 0.6,
                  all(g[k][1] > 0 and g[k][0] > 0 for k in ("U4 H1", "U4 H2", "U1"))]
        verdicts[name] = all(checks)
        lines += [f"-- {name}",
                  "   " + " | ".join(cell(g[k]) for k in ("U4 H1", "U4 H2", "U1", "all")) +
                  f"   mirror {gm['all'][1]:+.3f}  shifted {gs['all'][1]:+.3f}",
                  "   coins: " + ", ".join(f"{s_} {n_} {m_:+.2f}" for s_, n_, m_ in per_coin) +
                  f"  (R > 0 on {share:.0%} of the coins with >= 10 trades)",
                  f"   checks: size/R/PF {'ok' if checks[0] else 'NO'}, above chance {'ok' if checks[1] else 'NO'},"
                  f" coins {'ok' if checks[2] else 'NO'}, periods {'ok' if checks[3] else 'NO'}"
                  f"  ->  {'PASSES' if verdicts[name] else 'fails'}"]

    lines += ["", "== 2. E: the 4h sweep (in the last 3 4h candles) as the place for the 15m triggers; rule (a), long and"
              " short together", "   R a trade without | with the sweep (n), in U4 and in U1; change"]
    triggers = list(dict.fromkeys(trig for pair, trig, _ in books if pair == "4h>15m"))
    deltas = {w: ([], [], 0) for w in ("real", "mirror", "shift")}
    for trig in triggers:
        keys = [("4h>15m", trig, 1), ("4h>15m", trig, -1)]
        res = {}
        for w in ("real", "mirror", "shift"):
            base = groups(*[a for j, a in enumerate(pooled(keys, 0, "a", w)) if j != 2])
            with_ = groups(*[a for j, a in enumerate(pooled(keys, Z4, "a", w)) if j != 2])
            u4b = (base["U4 H1"][0] + base["U4 H2"][0])
            u4w = (with_["U4 H1"][0] + with_["U4 H2"][0])
            mean_u4 = lambda g_: ((g_["U4 H1"][0] * g_["U4 H1"][1] + g_["U4 H2"][0] * g_["U4 H2"][1]) /
                                  max(1, g_["U4 H1"][0] + g_["U4 H2"][0]))
            res[w] = (u4b, mean_u4(base), u4w, mean_u4(with_), base["U1"][0], base["U1"][1], with_["U1"][0], with_["U1"][1])
        rr = res["real"]
        lines.append(f"   {trig:24} U4 {rr[1]:+.3f} | {rr[3]:+.3f} ({rr[2]:4d})  {rr[3] - rr[1]:+.3f}    U1 {rr[5]:+.3f} |"
                     f" {rr[7]:+.3f} ({rr[6]:4d})  {rr[7] - rr[5]:+.3f}")
        for w in ("real", "mirror", "shift"):
            x = res[w]
            if min(x[2], x[6]) < 30:
                continue
            d4, d1, cnt = deltas[w]
            d4.append(x[3] - x[1])
            d1.append(x[7] - x[5])
            deltas[w] = (d4, d1, cnt + int(x[3] > x[1] and x[7] > x[5]))
    for w in ("real", "mirror", "shift"):
        d4, d1, cnt = deltas[w]
        lines.append(f"   {w:7} triggers with >= 30 trades with the sweep in both: {len(d4):2d}; mean change U4"
                     f" {np.mean(d4) if d4 else 0:+.3f}, U1 {np.mean(d1) if d1 else 0:+.3f}; better in both: {cnt}")
    d4, d1, cnt = deltas["real"]
    e_ok = bool(d4) and np.mean(d4) > 0 and np.mean(d1) > 0 and cnt > deltas["mirror"][2] and cnt > deltas["shift"][2]
    verdicts["E 4h sweep as the place"] = e_ok
    lines.append(f"   ->  {'PASSES' if e_ok else 'fails'}")

    if v4:
        lines += ["", "== 3. OTE in an account (descriptive), U4 coins, flat 2%, the user's rules"]
        ote = []
        for s in (1, -1):
            co, en, ex, r = picked(("15m", "A OTE", s), 0, "a", "real")
            ote += [sm.Light(coins[int(c)], "long" if s > 0 else "short", int(a), int(b), float(x))
                    for c, a, b, x in zip(co, en, ex, r) if coins[int(c)] in U4]
        mirror = []
        for s in (1, -1):
            co, en, ex, r = picked(("15m", "A OTE", s), 0, "a", "mirror")
            mirror += [sm.Light(coins[int(c)], "short" if s > 0 else "long", int(a), int(b), float(x))
                       for c, a, b, x in zip(co, en, ex, r) if coins[int(c)] in U4]
        zero = [sm.Light(t.symbol, t.side, t.entry_time, t.exit_time, 0.0) for t in ote]

        def acc(trades, a=START4, b=1 << 62):
            return it.account([t for t in trades if a <= t.entry_time < b])

        for label, tr in (("v4 alone", v4), ("OTE alone", ote), ("v4 + OTE", v4 + ote), ("v4 + OTE with R = 0", v4 + zero),
                          ("v4 + mirrored OTE", v4 + mirror)):
            w_, h1, h2 = acc(tr), acc(tr, START4, SPLIT), acc(tr, SPLIT)
            lines.append(f"   {label:22} ${w_[0]:>8,.0f} (DD {w_[1]:.0%})  halves ${h1[0]:>6,.0f} / ${h2[0]:>6,.0f}")
        lines.append(f"   v4 on these coins: {len(v4)} trades, {np.mean([t.r for t in v4]):+.3f}R a trade")

    lines += ["", "== Verdicts"] + [f"   {k:44} {'PASSES' if v else 'fails'}" for k, v in verdicts.items()]
    lines += ["", f"{time.monotonic() - t0:.0f} s"]
    text = "\n".join(lines)
    print(text)
    (ROOT / "data" / "research" / f"unseen_test{'_quick' if quick else ''}.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
