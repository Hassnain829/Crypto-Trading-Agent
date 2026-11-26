r"""Adaptive selection (2026-11-10, the user: "use what works now, remember the rest"). Plan, fixed before the results:
research/notes/2026-11-10-adaptive-plan.md. Every quarter the playbook with the best risk-weighted R over the trailing
12 (S12) or 24 (S24) months is traded for the next quarter; compared with v4 (P0) over the same period.

    .venv\Scripts\python -u research\tools\adaptive_select.py
"""
from __future__ import annotations

import ctypes
import importlib.util
import sys
import time
from datetime import datetime, timezone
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
it = _load("indicator_tournament")
ms = _load("min_stop_sweep")
ct = _load("confirm_tournament")
st = _load("smc_tests")
START, AUG = it.START, it.AUG
H = fb.H
NAMES = ("P0 v4", "P1 candle only", "P2 MFI", "P3 CRT tier", "P4 min stop 1.25%", "P5 no dip")


def ms_of(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def quarters(first: str, last_ms: int) -> list[tuple[int, int]]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while True:
        a = ms_of(f"{y:04d}-{m:02d}-01")
        if a >= last_ms:
            break
        m2, y2 = (m + 3, y) if m <= 9 else (m - 9, y + 1)
        out.append((a, ms_of(f"{y2:04d}-{m2:02d}-01")))
        y, m = y2, m2
    return out


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    books = {"4y": {n: [] for n in NAMES}, "tv": {n: [] for n in NAMES}}
    tier = {}  # id(trade) -> True when a 4h CRT the trade's way closed in the last two 4h candles (P3's 3%)
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        b15 = st.Bars.of(m.m15)
        h4 = st.aggregate(b15, 240)
        crt_close = {1: [], -1: []}
        for j in range(len(h4.t) - 1):
            c1h, c1l, c2h, c2l, c2c = h4.h[j], h4.l[j], h4.h[j + 1], h4.l[j + 1], h4.c[j + 1]
            inside = c1l < c2c < c1h
            if inside and c2h > c1h and not c2l < c1l:
                crt_close[-1].append(int(h4.t[j + 1]) + 4 * H)
            elif inside and c2l < c1l and not c2h > c1h:
                crt_close[1].append(int(h4.t[j + 1]) + 4 * H)
        crt_close = {k: np.array(v, dtype=np.int64) for k, v in crt_close.items()}

        def crt_agrees(tr) -> bool:
            arr = crt_close[1 if tr.side == "long" else -1]
            k = int(np.searchsorted(arr, tr.order_time, side="right")) - 1
            return k >= 0 and arr[k] >= tr.order_time - 8 * H

        o, h, l, c, v = (m.m15.cols[:, k] for k in range(5))
        mfi = ct.mfi(h, l, c, v) - 50
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        flags = {"4y": (np.array([x["qtrend"]["buy"] == 1 for x in vals]), np.array([x["qtrend"]["sell"] == 1 for x in vals]),
                        np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)),
                 "tv": ms.tv_flags(sym, m.m15.t)}
        for name, (lg, sh, kl) in flags.items():
            start = START if name == "4y" else AUG
            runs = {
                "P0 v4": fb.run(m, btc5, lg, sh, kl, start=start),
                "P1 candle only": fb.run(m, btc5, lg, sh, kl, start=start, use_klinger=False),
                "P2 MFI": fb.run(m, btc5, lg, sh, kl, start=start, use_klinger=False, extra=mfi),
                "P4 min stop 1.25%": fb.run(m, btc5, lg, sh, kl, start=start, min_stop_pct=1.25),
                "P5 no dip": fb.run(m, btc5, lg, sh, kl, start=start, dip_minutes=0),
            }
            runs["P3 CRT tier"] = runs["P0 v4"]
            for n, trades in runs.items():
                taken = [t for t in trades if t.status == "closed" and t.taken]
                books[name][n] += taken
                if n == "P0 v4":
                    for t in taken:
                        tier[id(t)] = crt_agrees(t)
        print(f"{sym} done ({time.monotonic() - t0:.0f} s)", flush=True)

    def weight(name: str, t) -> float:
        return 1.5 if name == "P3 CRT tier" and tier.get(id(t)) else 1.0

    def risk_of(name: str):
        return lambda t: 0.03 if name == "P3 CRT tier" and tier.get(id(t)) else 0.02

    def score(name: str, a: int, b: int) -> float:
        return sum(t.r * weight(name, t) for t in books["4y"][name] if a <= t.entry_time and t.exit_time < b)

    def account(trades_with_name, a: int, b: int | None = None) -> tuple[float, float]:
        chosen = [(n, t) for n, t in trades_with_name if t.entry_time >= a and (b is None or t.entry_time < b)]
        risk = {id(t): risk_of(n)(t) for n, t in chosen}
        return st.account_var([t for _, t in chosen], lambda t: risk[id(t)])

    now = max(t.entry_time for t in books["4y"]["P0 v4"]) + 1
    lines = ["== Adaptive selection: every quarter the best playbook over the trailing window (risk-weighted R) is traded",
             "   playbooks: " + ", ".join(NAMES)]
    verdicts = []
    for label, months, first, halves in (("S12", 12, "2023-10-01", ("2025-04-01",)), ("S24", 24, "2024-10-01", ("2025-10-01",))):
        qs = quarters(first, now)
        picks = []
        for a, b in qs:
            scores = {n: score(n, a - months * 30 * 86_400_000, a) for n in NAMES}
            best = max(scores, key=scores.get)
            picks.append((a, b, best))
        lines.append(f"\n{label} ({months} months back) picks: " + ", ".join(
            f"{datetime.fromtimestamp(a / 1000, timezone.utc).strftime('%Y-%m')} {p.split()[0]}" for a, _, p in picks))
        adaptive = [(p, t) for a, b, p in picks for t in books["4y"][p] if a <= t.entry_time < b]
        fixed = [("P0 v4", t) for t in books["4y"]["P0 v4"]]
        e0 = ms_of(first)
        mid = ms_of(halves[0])
        rows = []
        for tag, rng in (("whole", (e0, None)), ("half 1", (e0, mid)), ("half 2", (mid, None))):
            ad, fx = account(adaptive, *rng), account(fixed, *rng)
            rows.append((tag, ad, fx))
            lines.append(f"   {tag:7} adaptive ${ad[0]:,.0f} (DD {ad[1]:.0%})  vs  v4 ${fx[0]:,.0f} (DD {fx[1]:.0%})")
        # since Aug on TradingView flags: the quarters' picks applied to the TradingView trades
        ad_tv = [(p, t) for a, b, p in picks for t in books["tv"][p] if a <= t.entry_time < b]
        fx_tv = [("P0 v4", t) for t in books["tv"]["P0 v4"]]
        adA, fxA = account(ad_tv, AUG), account(fx_tv, AUG)
        lines.append(f"   since Aug (TradingView flags): adaptive ${adA[0]:,.0f} (DD {adA[1]:.0%})  vs  v4 ${fxA[0]:,.0f} (DD {fxA[1]:.0%})")
        whole, h1, h2 = rows
        ok = (whole[1][0] > whole[2][0] and whole[1][1] <= whole[2][1] + 0.05 and h1[1][0] > h1[2][0]
              and h2[1][0] > h2[2][0] and adA[0] >= fxA[0])
        verdicts.append(f"   {label}: {'PASSES' if ok else 'fails'}")
    lines.append("\n== Each playbook alone, flat 2% (P3 with its 3% tier), from 2023-10 / 2024-10 / since Aug (TradingView)")
    for n in NAMES:
        acc = [account([(n, t) for t in books["4y"][n]], ms_of(d)) for d in ("2023-10-01", "2024-10-01")]
        accA = account([(n, t) for t in books["tv"][n]], AUG)
        lines.append(f"   {n:20} ${acc[0][0]:,.0f} (DD {acc[0][1]:.0%}) | ${acc[1][0]:,.0f} (DD {acc[1][1]:.0%}) |"
                     f" ${accA[0]:,.0f} (DD {accA[1]:.0%})")
    lines += ["\n== Pass rule (fixed in the plan)"] + verdicts + [f"\n{time.monotonic() - t0:.0f} s"]
    text = "\n".join(lines)
    print(text)
    (ROOT / "data" / "research" / "adaptive_select.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
