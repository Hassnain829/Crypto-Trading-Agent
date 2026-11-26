r"""Indicator tournament (2026-11-08, research/notes/2026-11-08-new-info-plan.md, stage 4): Q-Trend replaced by each
open-source trigger, everything else in v4 the same, run with fastbt (validated 7606/7606 against the agent's engine).

XRP/SOL/ETH, 15m candles from the 4-year research journal and then the live journal (2022-10 to now). The indicators
are computed on closed candles only. Confirmation (Klinger and the candle), the 10-candle swing stop with the 1.5%
minimum, the BTC 12 h skip, the 5m dip entry and the 1.5R target are v4's.
Reported for the taken trades: trades, a day, won, R a trade, PF, both halves, since Aug and since 10-24, and the plain
account at the user's rules with a flat 2% risk a trade (so every trigger is sized the same).

    .venv\Scripts\python -u research\tools\indicator_tournament.py
"""
from __future__ import annotations

import importlib.util
import json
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
ti = _load("tournament_indicators")
li = _load("long_indicators")

START = 1664582400000  # 2022-10-01
SPLIT = 1727740800000  # 2024-10-01
AUG = 1785542400000  # 2026-08-01
SWITCH = 1792805400000  # 2026-10-24 01:30


def account(trades: list, risk: float = 0.02) -> tuple[float, float]:
    """The user's rules in a plain account (as opposite_recheck.py): 12% open-risk budget (made smaller to fit), max 5
    open with the first position of a coin always allowed, max 2 a coin, opposite signals skipped."""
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
        open_.append((t, min(bal * risk, room)))
    for p in sorted(open_, key=lambda p: p[0].exit_time):
        bal += p[1] * p[0].r
        peak = max(peak, bal)
        dd = max(dd, 1 - bal / peak)
    return bal, dd


def summary(trades: list) -> dict:
    rs = [t.r for t in trades]
    if not rs:
        return {"n": 0}
    w, lo = [x for x in rs if x > 0], [-x for x in rs if x < 0]
    days = (max(t.entry_time for t in trades) - min(t.entry_time for t in trades)) / 86_400_000 or 1
    return {"n": len(rs), "day": len(rs) / days, "won": len(w) / len(rs), "r": st.mean(rs), "pf": sum(w) / sum(lo) if lo else 9.9,
            "total": sum(rs)}


def main() -> None:
    import ctypes

    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    data = {}
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        cols = m.m15.cols
        rows = [(int(t), *map(float, r)) for t, r in zip(m.m15.t, cols)]
        vals = li.compute(rows)
        qt = [v["qtrend"] for v in vals]
        base = {
            "o": cols[:, 0], "h": cols[:, 1], "l": cols[:, 2], "c": cols[:, 3], "v": cols[:, 4],
            "klinger": np.array([np.nan if v["klinger"]["hist"] is None else v["klinger"]["hist"] for v in vals], dtype=float),
            "q_long": np.array([q["buy"] == 1 for q in qt]), "q_short": np.array([q["sell"] == 1 for q in qt]),
            "sqz": np.array([np.nan if v["squeeze"]["momentum"] is None else v["squeeze"]["momentum"] for v in vals], dtype=float),
            "zl": np.array([1 if v["zerolag"]["lower_band"] is not None else (-1 if v["zerolag"]["upper_band"] is not None else 0) for v in vals]),
        }
        # check: the same Q-Trend and Klinger as the research journal's snapshots (the agent engine's 4-year input)
        sl, ss, sk = fb.snapshot_flags(sym, m.m15.t)
        upto = m.m15.t < fb.CUT
        has = upto & ~np.isnan(sk)
        same_q = np.mean((sl[has] == base["q_long"][has]) & (ss[has] == base["q_short"][has]))
        same_k = np.nanmean(np.isclose(sk[has], base["klinger"][has], rtol=1e-6, atol=1e-6))
        print(f"{sym}: {len(rows):,} 15m candles to {time.strftime('%Y-%m-%d %H:%M', time.gmtime(m.m15.t[-1] / 1000))};"
              f" Q-Trend flags as the engine's input {same_q:.4%}, Klinger {same_k:.4%} ({time.monotonic() - t0:.0f} s)", flush=True)
        data[sym] = (m, base)

    def triggers(base: dict, name: str, fn=None, kw=None):
        if name == "Q-Trend (now)":
            return base["q_long"], base["q_short"]
        if name == "Squeeze zero cross":
            return ti.squeeze_zero(base["o"], base["h"], base["l"], base["c"], base["v"], momentum=base["sqz"])
        if name == "Zero Lag 70/1.2 flip":
            return ti.zerolag_flip(base["o"], base["h"], base["l"], base["c"], base["v"], trend=base["zl"])
        f = fn or ti.TRIGGERS[name]
        return f(base["o"], base["h"], base["l"], base["c"], base["v"], **(kw or {}))

    def evaluate(name: str, fn=None, kw=None) -> dict:
        taken = []
        for sym, (m, base) in data.items():
            lg, sh = triggers(base, name, fn, kw)
            for t in fb.run(m, btc5, lg, sh, base["klinger"], start=START):
                if t.status == "closed" and t.taken:
                    taken.append(t)
        res = {"name": name, "all": summary(taken),
               "h1": summary([t for t in taken if t.entry_time < SPLIT]), "h2": summary([t for t in taken if t.entry_time >= SPLIT]),
               "aug": summary([t for t in taken if t.entry_time >= AUG]), "fwd": summary([t for t in taken if t.entry_time >= SWITCH])}
        res["acct"] = account(taken)
        res["acct1"] = account([t for t in taken if t.entry_time < SPLIT])
        res["acct2"] = account([t for t in taken if t.entry_time >= SPLIT])
        res["acct_aug"] = account([t for t in taken if t.entry_time >= AUG])
        return res

    names = ["Q-Trend (now)", *ti.TRIGGERS]
    results = []
    for name in names:
        results.append(evaluate(name))
        r = results[-1]
        print(f"   {name:24} done ({r['all'].get('n', 0)} trades, {r['all'].get('r', 0):+.3f}R; {time.monotonic() - t0:.0f} s)", flush=True)

    fmt = lambda s: f"{s['n']:5d} {s['r']:+.3f}R" if s.get("n") else "    0      -  "
    out = ["", "== Indicator tournament: v4 with the trigger replaced (XRP/SOL/ETH, 2022-10 to now; taken trades, after costs)",
           f"{'trigger':24} {'trades':>6} {'a day':>5} {'won':>4} {'R/trade':>8} {'PF':>5} | {'2022-24':>14} | {'2024-now':>14} |"
           f" {'since Aug':>14} | {'since 10-24':>14} | account flat 2%: all / 2022-24 / 2024-now / since Aug"]
    q = results[0]
    for r in sorted(results, key=lambda r: -(r["all"].get("r") or -9)):
        a = r["all"]
        out.append(f"{r['name']:24} {a['n']:6d} {a['day']:5.1f} {a['won']:4.0%} {a['r']:+8.3f} {a['pf']:5.2f} | {fmt(r['h1']):>14} |"
                   f" {fmt(r['h2']):>14} | {fmt(r['aug']):>14} | {fmt(r['fwd']):>14} | ${r['acct'][0]:,.0f} (DD {r['acct'][1]:.0%})"
                   f" / ${r['acct1'][0]:,.0f} / ${r['acct2'][0]:,.0f} / ${r['acct_aug'][0]:,.0f}")
    out.append("")
    out.append("== The plan's pass rule against Q-Trend (R a trade higher in both halves; account higher with DD at most 5 points"
               " deeper; since Aug not lower; both neighbouring settings also better over 4 years)")
    winners = []
    for r in results[1:]:
        ok_h = r["h1"].get("r", -9) > q["h1"]["r"] and r["h2"].get("r", -9) > q["h2"]["r"]
        ok_a = r["acct"][0] > q["acct"][0] and r["acct"][1] <= q["acct"][1] + 0.05
        ok_aug = r["acct_aug"][0] >= q["acct_aug"][0]
        if ok_h and ok_a and ok_aug:
            winners.append(r["name"])
        out.append(f"   {r['name']:24} halves {'yes' if ok_h else 'no '}, account {'yes' if ok_a else 'no '}, since Aug {'yes' if ok_aug else 'no '}")
    for name in winners:
        nbs = []
        for nb_name, fn, kw in ti.NEIGHBOURS.get(name, []):
            nb = evaluate(nb_name, fn, kw)
            nbs.append(nb)
            out.append(f"      neighbour {nb_name:22} {fmt(nb['all'])} (halves {fmt(nb['h1'])} / {fmt(nb['h2'])}), account ${nb['acct'][0]:,.0f}")
        passed = nbs and all(nb["all"]["r"] > q["all"]["r"] and nb["acct"][0] > q["acct"][0] for nb in nbs)
        out.append(f"   => {name}: {'PASSES' if passed else 'fails the neighbour check'}")
    if not winners:
        out.append("   => no trigger passes the first three checks")
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "indicator_tournament.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
