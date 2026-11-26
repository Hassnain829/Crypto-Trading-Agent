r"""The untested methods of the video list, alone and as conditions on v4 (2026-11-13). The plan and the pass rules were
fixed before any result: research/notes/2026-11-13-list-methods-plan.md.

- Methods (research/tools/methods_lib.py): RSI divergence (regular, hidden), RSI and stochastic oversold, volume
  profile, moon phases, Renko, Elliott waves 3 and 5 (the video's rules), harmonic Gartley/Bat/Butterfly/Crab.
- Alone: triggers on 15m, 1h and 4h; fills, exits, costs and chance checks as smc_patterns.py. Stage 1 on XRP/SOL/ETH,
  stage 2 (only the candidates the rule picks) on the unseen coins of unseen_test.py.
- On v4: each condition splits v4's 4-year trades (fastbt.py) with/against; 5 label shuffles; then accounts.

    .venv\Scripts\python -u research\tools\list_methods.py          (data/research/list_methods.txt and .json)
    .venv\Scripts\python -u research\tools\list_methods.py quick    (XRP from 2025-06 only, a code check)
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import sys
import time
import zlib
from pathlib import Path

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


ut = _load("unseen_test")
sp, ml = ut.sp, _load("methods_lib")
sm, fb, st, li, it, ms = sp.sm, sp.fb, sp.st, sp.li, sp.it, sp.ms

M15, H = fb.M15, fb.H
START, SPLIT, AUG, END = sp.START, sp.SPLIT, sp.AUG, sp.END
COINS = ("XRP", "SOL", "ETH")
TFS = ("15m", "1h", "4h")
HOLD = {"15m": 72 * H, "1h": 72 * H, "4h": 96 * H}
FRAMES = (3, 5, 8)
L0 = np.zeros(len(sp.LOCS), bool)
L0[0] = True
log = sp.log


# ---- candles -----------------------------------------------------------------------------------------------------------

def frames_of(m) -> dict:
    """{timeframe: (Bars, volume)}: 15m from the market, 1h and 4h aggregated (complete candles only)."""
    b15, v15 = st.Bars.of(m.m15), m.m15.cols[:, 4]
    cs = np.r_[0.0, np.cumsum(v15)]
    out = {"15m": (b15, v15)}
    for name, minutes in (("1h", 60), ("4h", 240)):
        hb = st.aggregate(b15, minutes)
        pos = np.searchsorted(b15.t, hb.t)
        out[name] = (hb, cs[pos + minutes // 15] - cs[pos])
    return out


def profile_through(b, vol) -> tuple:
    """The volume profile of the 96 candles up to and including each candle (poc, val, vah)."""
    pad = lambda x: np.r_[x, x[-1]]
    poc, val, vah = ml.volume_profile(pad(b.h), pad(b.l), pad(vol))
    return poc[1:], val[1:], vah[1:]


# ---- the methods as triggers ---------------------------------------------------------------------------------------------

def method_events(tf: str, b, vol, s: int) -> dict:
    """{name: ("m", [(i, stop)]) | ("l", [(i, price, stop, valid, touch)])}."""
    h, l, c = b.h, b.l, b.c
    r = ml.rsi(c)
    kk, dd = ml.stoch(h, l, c)
    poc, val, vah = ml.volume_profile(h, l, vol)
    ev = {}
    for k in FRAMES:
        zz = ml.zigzag(h, l, k)
        ev[f"D1 RSI divergence k{k}"] = ("m", ml.divergence(h, l, c, r, s, k, False))
        ev[f"D2 hidden divergence k{k}"] = ("m", ml.divergence(h, l, c, r, s, k, True))
        ev[f"E3 Elliott wave 3 k{k}"] = ("m", ml.elliott(zz, c, s, 3))
        ev[f"E5 Elliott wave 5 k{k}"] = ("m", ml.elliott(zz, c, s, 5))
        for name in ml.HARMONICS:
            ev[f"{name} k{k}"] = ("l", ml.harmonic(zz, h, l, s, k, name))
    ev["O1 RSI leaves 30/70"] = ("m", ml.rsi_leaves(h, l, r, s))
    ev["O2 stochastic cross 20/80"] = ("m", ml.stoch_cross(h, l, kk, dd, s))
    ev["O3 stochastic leaves 20/80"] = ("m", ml.stoch_leaves(h, l, kk, s))
    ev["V1 value-area rejection"] = ("m", ml.va_rejection(h, l, c, val, vah, s))
    ev["V2 value-area breakout"] = ("m", ml.va_breakout(c, poc, val, vah, s))
    if tf == "15m":
        ev["N1 Renko 1%"] = ("m", ml.renko_events(c, 1.0, s))
    if tf == "1h":
        ev["N3 Renko 3%"] = ("m", ml.renko_events(c, 3.0, s))
    if tf == "4h":
        ev["M1 moon"] = ("m", ml.moon_events(b.t, h, l, b.step, s))
    return ev


def coin_rows(ci: int, sym: str, m, fr: dict, start: int, rows: dict, only: set | None = None) -> None:
    tape = sp.Tape(m)
    for tf in TFS:
        b, vol = fr[tf]
        hold = HOLD[tf]
        i0 = int(np.searchsorted(b.t, start))
        for s in (1, -1):
            for name, (kind, items) in method_events(tf, b, vol, s).items():
                key = (tf, name, s)
                if only is not None and key not in only:
                    continue
                out = rows.setdefault(key, [])
                for item in items:
                    i = item[0]
                    if not (i0 <= i < len(b.t)):
                        continue
                    placed = int(b.t[i]) + b.step
                    if kind == "m":
                        real = tape.at_open(s, placed, item[1], hold)
                    else:
                        real = tape.resting(s, placed, placed + item[3] * b.step, item[1], item[2], hold)
                    rng = np.random.default_rng(zlib.crc32(f"{sym}|{tf}|{name}|{s}|{i}".encode()))
                    out.append((ci, L0, real, tape.mirror(s, real, hold), tape.shifted(s, real, hold, rng),
                                abs(real[3] - real[4]) / real[3] * 100 if real else 0.0))
        log(f"{sym} {tf}: methods and trades done")


# ---- the conditions on v4 (each a 15m-aligned series: true at the close of 15m candle i, for the side) --------------------

def condition_series(fr: dict, s: int) -> dict:
    b15 = fr["15m"][0]
    n15 = len(b15.t)
    decision = b15.t + M15
    out = {}

    def onto15(tf: str, arr: np.ndarray) -> np.ndarray:
        if tf == "15m":
            return arr
        j = sm.closed_index(fr[tf][0], decision)
        return np.where(j >= 0, arr[np.maximum(j, 0)], False)

    for tf in ("15m", "1h"):
        b, vol = fr[tf]
        h, l, c = b.h, b.l, b.c
        n = len(c)
        r = ml.rsi(c)
        kk, _ = ml.stoch(h, l, c)
        with np.errstate(invalid="ignore"):
            out[f"c-D1 regular RSI divergence {tf}"] = onto15(tf, ml.recent(n, [i for i, _ in ml.divergence(h, l, c, r, s, 5, False)], 12))
            out[f"c-D2 hidden RSI divergence {tf}"] = onto15(tf, ml.recent(n, [i for i, _ in ml.divergence(h, l, c, r, s, 5, True)], 12))
            out[f"c-O1 RSI {'< 30' if s > 0 else '> 70'} (3 candles) {tf}"] = onto15(tf, sm.rolling_any((r < 30) if s > 0 else (r > 70), 3))
            out[f"c-O2 stochastic {'< 20' if s > 0 else '> 80'} (3 candles) {tf}"] = onto15(tf, sm.rolling_any((kk < 20) if s > 0 else (kk > 80), 3))
            poc, _, _ = profile_through(b, vol)
            if tf == "15m":
                cheap = (b15.c < poc) if s > 0 else (b15.c > poc)
            else:
                j = sm.closed_index(b, decision)
                pj = np.where(j >= 0, poc[np.maximum(j, 0)], np.nan)
                cheap = (b15.c < pj) if s > 0 else (b15.c > pj)
            out[f"c-V entry {'below' if s > 0 else 'above'} the POC {tf}"] = onto15("15m", cheap)
            dirs, _ = ml.renko(c, 1.0 if tf == "15m" else 3.0)
            out[f"c-N Renko {'1%' if tf == '15m' else '3%'} brick with {tf}"] = onto15(tf, dirs == s)
        zz = ml.zigzag(h, l, 5)
        touches = [x[4] for name in ml.HARMONICS for x in ml.harmonic(zz, h, l, s, 5, name) if x[4] >= 0]
        out[f"c-H harmonic D filled {tf}"] = onto15(tf, ml.recent(n, touches, 12))
    for tf in ("1h", "4h"):
        b, _ = fr[tf]
        zz = ml.zigzag(b.h, b.l, 5)
        ev = [i for i, _ in ml.elliott(zz, b.c, s, 3)] + [i for i, _ in ml.elliott(zz, b.c, s, 5)]
        out[f"c-E Elliott wave 3/5 setup {tf}"] = onto15(tf, ml.recent(len(b.t), ev, 12))
    new, full = ml.moon_times(int(b15.t[0]) - 40 * 86_400_000, int(b15.t[-1]) + 86_400_000)
    wax = ml.waxing(decision, new, full)
    out["c-M moon waxing (long) / waning (short)"] = wax if s > 0 else ~wax
    for key in out:
        out[key] = np.asarray(out[key], bool)
        assert len(out[key]) == n15, key
    return out


# ---- the report -----------------------------------------------------------------------------------------------------------

def main() -> None:
    quick = "quick" in sys.argv
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    fb.LONG4 = ut.LONG4
    btc5 = fb.load("BTC", "5m", True, "open, close")
    coins = COINS[:1] if quick else COINS
    start = ut.START1 if quick else START
    rows: dict = {}
    v4_4y, v4_tv, conds = [], [], {}
    for ci, sym in enumerate(coins):
        m = fb.Market.of(sym)
        fr = frames_of(m)
        log(f"{sym}: candles ready ({time.monotonic() - t0:.0f} s)")
        coin_rows(ci, sym, m, fr, start, rows)
        conds[sym] = {s: condition_series(fr, s) for s in (1, -1)}
        conds[sym]["t15"] = fr["15m"][0].t
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        v4_4y += [t for t in fb.run(m, btc5, lg, sh, kl, start=start) if t.status == "closed" and t.taken]
        v4_tv += [t for t in fb.run(m, btc5, *ms.tv_flags(sym, m.m15.t), start=AUG) if t.status == "closed" and t.taken]
        log(f"{sym}: conditions and v4 ({len(v4_4y)} / {len(v4_tv)} trades) done ({time.monotonic() - t0:.0f} s)")
        del m, fr
    books = {key: sp.book_of(r) for key, r in rows.items()}
    del rows

    def stats(key, rule, which):
        bk = books[key]
        e = getattr(bk, which)
        idx = sp.kept(bk, which, 0, rule)
        return sp.stats_of(e[idx, 0], e[idx, 2])

    def both_sides(tf, name, rule, which):
        ent, rr = [], []
        for s in (1, -1):
            bk = books.get((tf, name, s))
            if bk is None:
                continue
            e = getattr(bk, which)
            idx = sp.kept(bk, which, 0, rule)
            ent.append(e[idx, 0])
            rr.append(e[idx, 2])
        return sp.stats_of(np.concatenate(ent), np.concatenate(rr)) if ent else None

    def f3(x) -> str:
        return f"{x[0]:5d} {x[1]:+.3f}" if x[0] else "    0       "

    lines = ["The untested methods of the video list, 2026-11-13 (plan: research/notes/2026-11-13-list-methods-plan.md)",
             f"coins {', '.join(coins)} from {time.strftime('%Y-%m', time.gmtime(start / 1000))}; H1 2022-10..2024-09,"
             " H2 2024-10..now, L12 2025-11..now", "",
             "== 1. Each method alone, long and short together; stop rule (a) >= 0.3%",
             "   n and R a trade in H1 | H2 | L12; the R of the mirror and of the shifted trades in H1 / H2;"
             " [rule (b) >= 1.5%: H1 | H2]"]
    names = {tf: list(dict.fromkeys(name for t_, name, _ in books if t_ == tf)) for tf in TFS}
    for tf in TFS:
        lines.append(f"-- {tf}")
        for name in names[tf]:
            a, mi, sh_, b = (both_sides(tf, name, "a", "real"), both_sides(tf, name, "a", "mirror"),
                             both_sides(tf, name, "a", "shift"), both_sides(tf, name, "b", "real"))
            lines.append(f"   {name:30} {f3(a['H1'])} | {f3(a['H2'])} | {f3(a['L12'])}   mirror {mi['H1'][1]:+.3f} /"
                         f" {mi['H2'][1]:+.3f}  shifted {sh_['H1'][1]:+.3f} / {sh_['H2'][1]:+.3f}   [{f3(b['H1'])} |"
                         f" {f3(b['H2'])}]")

    # categories and candidates (by side and stop rule)
    results = {}
    for key in books:
        for rule in ("a", "b"):
            res = {w: stats(key, rule, w) for w in ("real", "mirror", "shift")}
            results[(key, rule)] = res
    cat = {w: {} for w in ("real", "mirror", "shift")}
    for (key, rule), res in results.items():
        for w in ("real", "mirror", "shift"):
            c_ = sp.category(res[w])
            if c_:
                cat[w][c_] = cat[w].get(c_, 0) + 1
    candidates = []
    for (key, rule), res in results.items():
        r_ = res["real"]
        if sp.category(r_) == "robust" and all(r_[p][1] > max(res["mirror"][p][1], res["shift"][p][1]) for p in ("H1", "H2")):
            candidates.append((key, rule))
    lines += ["", "== 2. Categories (setups = method x timeframe x stop rule x side): real (mirror / shifted)"]
    for c_ in ("robust", "now", "before"):
        lines.append(f"   {c_:8} {cat['real'].get(c_, 0):4d} ({cat['mirror'].get(c_, 0):3d} / {cat['shift'].get(c_, 0):3d})")
    side = {1: "long", -1: "short"}

    def setup_line(key, rule) -> str:
        (tf, name, s), r_ = key, results[(key, rule)]["real"]
        return (f"   {tf:4} {name:30} ({rule}) {side[s]:5} " + " ".join(f"{p} {f3(r_[p])}" for p in ("H1", "H2", "L12")) +
                " | years " + " ".join(f"{r_[p][1]:+.2f}" for p in ("Y1", "Y2", "Y3", "Y4")) +
                f"  mirror {results[(key, rule)]['mirror']['H1'][1]:+.2f}/{results[(key, rule)]['mirror']['H2'][1]:+.2f}"
                f" shifted {results[(key, rule)]['shift']['H1'][1]:+.2f}/{results[(key, rule)]['shift']['H2'][1]:+.2f}")

    robust = [(k, r) for (k, r), res in results.items() if sp.category(res["real"]) == "robust"]
    lines += ["", f"== 3. Robust setups: {len(robust)}; candidates (robust and above both chance checks in both halves):"
              f" {len(candidates)}"] + [setup_line(k, r) + ("   <- candidate" if (k, r) in candidates else "")
                                         for k, r in sorted(robust, key=lambda kr: -results[kr]["real"]["H2"][1])]

    # stage 2: the candidates on the unseen coins
    verdict_alone = {}
    if candidates and not quick:
        lines += ["", "== 4. Stage 2: the candidates on the unseen coins (U4 BTC/AVAX 2022-10.., U1 8 coins 2025-06..)"]
        only = {k for k, _ in candidates}
        urows: dict = {}
        ucoins = ut.U4 + ut.U1
        for ci, sym in enumerate(ucoins):
            m = ut.market(sym)
            coin_rows(ci, sym, m, frames_of(m), ut.START4 if sym in ut.U4 else ut.START1, urows, only)
            del m
            log(f"{sym}: stage 2 done ({time.monotonic() - t0:.0f} s)")
        fb.LONG4 = ut.LONG4
        ubooks = {key: sp.book_of(r) for key, r in urows.items()}
        is_u4 = np.array([c in ut.U4 for c in ucoins])
        for key, rule in candidates:
            bk = ubooks.get(key)
            if bk is None:
                lines.append(f"   {key} ({rule}): no trades")
                continue
            g = {}
            for w in ("real", "mirror", "shift"):
                e = getattr(bk, w)
                idx = sp.kept(bk, w, 0, rule)
                co, en, r = bk.coin[idx], e[idx, 0], e[idx, 2]
                u4 = is_u4[co]
                masks = {"U4 H1": u4 & (en < SPLIT), "U4 H2": u4 & (en >= SPLIT), "U1": ~u4, "all": np.ones(len(r), bool)}
                g[w] = {}
                for gname, mk in masks.items():
                    x = r[mk]
                    neg = -x[x < 0].sum()
                    g[w][gname] = (len(x), float(x.mean()) if len(x) else 0.0,
                                   float(x[x > 0].sum() / neg) if neg > 0 else (9.9 if len(x) else 0.0))
                if w == "real":
                    per = [(ucoins[c_], int((co == c_).sum()), float(r[co == c_].mean())) for c_ in np.unique(co)]
            enough = [p for p in per if p[1] >= 10]
            share = sum(p[2] > 0 for p in enough) / len(enough) if enough else 0.0
            ra = g["real"]["all"]
            ok = (ra[0] >= 100 and ra[1] >= 0.05 and ra[2] >= 1.1 and ra[1] > g["mirror"]["all"][1]
                  and ra[1] > g["shift"]["all"][1] and share >= 0.6
                  and all(g["real"][p][0] > 0 and g["real"][p][1] > 0 for p in ("U4 H1", "U4 H2", "U1")))
            verdict_alone[f"{key[0]} {key[1]} ({rule}) {side[key[2]]}"] = ok
            lines += [f"-- {key[0]} {key[1]} ({rule}) {side[key[2]]}",
                      "   " + " | ".join(f"{p} {f3(g['real'][p])}" for p in ("U4 H1", "U4 H2", "U1", "all")) +
                      f"   mirror {g['mirror']['all'][1]:+.3f}  shifted {g['shift']['all'][1]:+.3f}",
                      "   coins: " + ", ".join(f"{a} {b} {c:+.2f}" for a, b, c in per) + f"  ({share:.0%} positive)",
                      f"   ->  {'PASSES' if ok else 'fails'}"]
    elif not candidates:
        lines += ["", "== 4. Stage 2: no candidate, so nothing to test on the unseen coins"]

    # the conditions on v4's trades
    lines += ["", "== 5. Conditions on v4's trades (4 years, Python Q-Trend/Klinger): R a trade with | rest (n with),"
              " in H1 and H2; the gap; shuffles beaten (of 5)"]
    v4w = [t for t in v4_4y if t.entry_time >= start]

    cond_names = list(conds[coins[0]][1].keys())

    def opposite_name(name: str) -> str:
        """The same condition for the other side (the names differ only in the threshold text)."""
        for other in conds[coins[0]][-1]:
            if other.split(" ")[0] == name.split(" ")[0] and other.split(" ")[-1] == name.split(" ")[-1]:
                return other
        return name

    def split(trades, flags) -> dict:
        out = {}
        for p, (a, b) in (("H1", (START, SPLIT)), ("H2", (SPLIT, END))):
            w_ = [t.r for t, f in zip(trades, flags) if f and a <= t.entry_time < b]
            r_ = [t.r for t, f in zip(trades, flags) if not f and a <= t.entry_time < b]
            out[p] = (len(w_), float(np.mean(w_)) if w_ else 0.0, float(np.mean(r_)) if r_ else 0.0)
        return out

    rng = np.random.default_rng(20261113)
    shifts = [{sym: int(rng.integers(1, 31)) * (1 if rng.random() < 0.5 else -1) for sym in coins} for _ in range(5)]
    passed = []
    for name in cond_names:
        flags = []
        for t in v4w:
            c_ = conds[t.symbol]
            s = 1 if t.side == "long" else -1
            i = int(np.searchsorted(c_["t15"], t.confirm_time))
            key = name if s > 0 else opposite_name(name)
            flags.append(bool(c_[s][key][i]))
        sp_ = split(v4w, flags)
        gap = {p: sp_[p][1] - sp_[p][2] for p in ("H1", "H2")}
        score = min(gap.values())
        beaten = 0
        for sh in shifts:
            fl = []
            for t in v4w:
                c_ = conds[t.symbol]
                s = 1 if t.side == "long" else -1
                j = int(np.searchsorted(c_["t15"], t.confirm_time)) + sh[t.symbol] * 96
                key = name if s > 0 else opposite_name(name)
                fl.append(bool(c_[s][key][j]) if 0 <= j < len(c_["t15"]) else False)
            ss = split(v4w, fl)
            beaten += score > min(ss[p][1] - ss[p][2] for p in ("H1", "H2"))
        ok = all(sp_[p][0] >= 100 and gap[p] >= 0.05 for p in ("H1", "H2")) and beaten >= 4
        if ok:
            passed.append(name)
        lines.append(f"   {name:44} H1 {sp_['H1'][1]:+.3f} | {sp_['H1'][2]:+.3f} ({sp_['H1'][0]:4d})  H2 {sp_['H2'][1]:+.3f} |"
                     f" {sp_['H2'][2]:+.3f} ({sp_['H2'][0]:4d})  gap {gap['H1']:+.3f} / {gap['H2']:+.3f}  shuffles {beaten}/5"
                     f"  {'-> step 2' if ok else ''}")

    lines += ["", "== 6. Step 2 accounts for the conditions that passed step 1 ($150, the user's rules; flat 2% v4 vs"
              " 3% when 'with' (tier) / skip 'against' (filter))"]
    acc = it.account

    def halves_acc(trades, risk_of=None):
        f = (lambda tr: st.account_var(tr, risk_of)) if risk_of else acc
        return (f([t for t in trades if t.entry_time >= start]), f([t for t in trades if start <= t.entry_time < SPLIT]),
                f([t for t in trades if t.entry_time >= SPLIT]))

    def has(t, name, side_of_trade: bool = True) -> bool:
        c_ = conds[t.symbol]
        s = 1 if t.side == "long" else -1
        i = int(np.searchsorted(c_["t15"], t.confirm_time))
        if i >= len(c_["t15"]) or int(c_["t15"][i]) != t.confirm_time:
            return False
        ss = s if side_of_trade else -s
        key = name if ss > 0 else opposite_name(name)
        return bool(c_[ss][key][i])

    base = halves_acc(v4w)
    base_aug = acc(v4_tv)
    lines.append(f"   v4 alone: ${base[0][0]:,.0f} (DD {base[0][1]:.0%}), halves ${base[1][0]:,.0f} / ${base[2][0]:,.0f},"
                 f" since Aug ${base_aug[0]:,.0f}")
    verdict_cond = {}
    for name in passed:
        tier = halves_acc(v4w, lambda t, n=name: 0.03 if has(t, n) else 0.02)
        tier_aug = st.account_var(v4_tv, lambda t, n=name: 0.03 if has(t, n) else 0.02)
        filt = halves_acc([t for t in v4w if not has(t, name, False)])
        filt_aug = acc([t for t in v4_tv if not has(t, name, False)])
        for label_, res, aug in (("tier", tier, tier_aug), ("filter", filt, filt_aug)):
            ok = (res[1][0] > base[1][0] and res[2][0] > base[2][0] and res[0][1] <= base[0][1] + 0.05
                  and aug[0] >= base_aug[0])
            verdict_cond[f"{name} as {label_}"] = ok
            lines.append(f"   {name:44} {label_:6} ${res[0][0]:>8,.0f} (DD {res[0][1]:.0%}) halves ${res[1][0]:>6,.0f} /"
                         f" ${res[2][0]:>6,.0f} since Aug ${aug[0]:,.0f}  ->  {'PASSES' if ok else 'fails'}")
    if not passed:
        lines.append("   none passed step 1")

    lines += ["", "== Verdicts", f"   methods alone: {len(candidates)} candidates; " +
              (", ".join(f"{k}: {'PASSES' if v else 'fails'}" for k, v in verdict_alone.items()) or "none on unseen coins"),
              "   conditions: " + (", ".join(f"{k}: {'PASSES' if v else 'fails'}" for k, v in verdict_cond.items())
                                   or "none passed step 1"), "", f"{time.monotonic() - t0:.0f} s"]
    text = "\n".join(lines)
    print(text)
    tag = "_quick" if quick else ""
    (ROOT / "data" / "research" / f"list_methods{tag}.txt").write_text(text + "\n", encoding="utf-8")
    dump = {f"{k[0]}|{k[1]}|{r}|{side[k[2]]}|{w}": res[w] for (k, r), res in results.items() for w in res}
    (ROOT / "data" / "research" / f"list_methods{tag}.json").write_text(json.dumps(dump), encoding="utf-8")


if __name__ == "__main__":
    main()
