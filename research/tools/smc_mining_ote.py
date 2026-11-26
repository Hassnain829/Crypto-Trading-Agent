r"""Follow-up to smc_mining.py (2026-11-13, descriptive): why v4 + the OTE starts (T12-T14) made far more than either
alone. Every OTE account is run four ways against v4 alone:
- the real OTE trades
- the same trades with R = 0 (they only take slots and risk budget)
- the mirrored trades (the chance check)
It also counts which of v4's trades the combined account skipped (their slots were taken), and what they made.

    .venv\Scripts\python -u research\tools\smc_mining_ote.py
"""
from __future__ import annotations

import ctypes
import importlib.util
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("smc_mining", HERE / "smc_mining.py")
sm = importlib.util.module_from_spec(spec)
sys.modules["smc_mining"] = sm
spec.loader.exec_module(sm)
fb, li, it, ms = sm.fb, sm.li, sm.it, sm.ms
START, CONFIRM, AUG = sm.START, sm.CONFIRM, sm.AUG


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # idle: the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    ote = {name: {"real": [], "mirror": []} for name in ("T12", "T13", "T14")}
    v4_4y, v4_tv = [], []
    for sym in sm.COINS:
        cn = sm.prepare(sym)
        for s in (1, -1):
            side = "long" if s > 0 else "short"
            for name, x, vx in (("T12", cn.b, cn.v), ("T13", cn.h1, cn.v1), ("T14", cn.h4, cn.v4)):
                for i, placed, until, price, stop, cancel in sm.ote_orders(cn, s, x, vx):
                    if i < cn.i0:
                        continue
                    real = sm.resting_limit(cn, s, placed, until, price, stop, cancel)
                    mirror = sm.mirror_of(cn, s, real)
                    for which, tr, sd in (("real", real, side), ("mirror", mirror, "short" if s > 0 else "long")):
                        if tr is not None:
                            ote[name][which].append(sm.Light(sym, sd, int(tr[0]), int(tr[1]), float(tr[2])))
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(cn.m.m15.t, cn.m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        v4_4y += [t for t in fb.run(cn.m, btc5, lg, sh, kl, start=START) if t.status == "closed" and t.taken]
        v4_tv += [t for t in fb.run(cn.m, btc5, *ms.tv_flags(sym, cn.m.m15.t), start=AUG)
                  if t.status == "closed" and t.taken]
        print(f"{sym} done ({time.monotonic() - t0:.0f} s)", flush=True)
        del cn

    def one_at_a_time(trades: list) -> list:
        """smc_mining's rule: one position per coin and side at a time."""
        out, last = [], {}
        for t in sorted(trades, key=lambda t: (t.symbol, t.side, t.entry_time)):
            if t.entry_time >= last.get((t.symbol, t.side), -1):
                out.append(t)
                last[(t.symbol, t.side)] = t.exit_time
        return out

    def acc(trades, a=START, b=1 << 62):
        return it.account([t for t in trades if a <= t.entry_time < b])

    def taken(trades) -> set:
        """it.account's rules, returning the ids of the trades it took."""
        bal, out, open_ = 150.0, set(), []
        for t in sorted(trades, key=lambda t: (t.entry_time, t.symbol)):
            for q in sorted([q for q in open_ if q[0].exit_time < t.entry_time], key=lambda q: q[0].exit_time):
                bal += q[1] * q[0].r
                open_.remove(q)
            coin = [q for q in open_ if q[0].symbol == t.symbol]
            if any(q[0].side != t.side for q in coin) or len(coin) >= 2 or (len(open_) >= 5 and coin):
                continue
            room = 0.12 * bal - sum(q[1] for q in open_)
            if room <= 0.001 * bal:
                continue
            open_.append((t, min(bal * 0.02, room)))
            out.add(id(t))
        return out

    def line(label, trades):
        w, h1, h2 = acc(trades), acc(trades, START, CONFIRM), acc(trades, CONFIRM)
        return f"   {label:44} ${w[0]:>7,.0f} (DD {w[1]:.0%})  halves ${h1[0]:>5,.0f} / ${h2[0]:>6,.0f}"

    lines = ["v4 + OTE accounts ($150, the user's rules, flat 2%), 4 years and halves", line("v4 alone", v4_4y)]
    for name, books in ote.items():
        real, mirror = one_at_a_time(books["real"]), one_at_a_time(books["mirror"])
        zero = [sm.Light(t.symbol, t.side, t.entry_time, t.exit_time, 0.0) for t in real]
        rs = np.array([t.r for t in real])
        lines += [f"{name} {sm.STARTS[name]}: {len(real)} trades, {rs.mean():+.3f}R a trade",
                  line("alone", real),
                  line("v4 + real OTE", v4_4y + real),
                  line("v4 + OTE trades with R = 0 (slots only)", v4_4y + zero),
                  line("v4 + mirrored OTE (chance)", v4_4y + mirror)]
        alone_ids, both_ids = taken(v4_4y), taken(v4_4y + real)
        dropped = [t for t in v4_4y if id(t) in alone_ids and id(t) not in both_ids]
        added = [t for t in v4_4y if id(t) in both_ids and id(t) not in alone_ids]
        used = [t for t in real if id(t) in both_ids]
        lines.append(f"   in v4 + real OTE: {len(used)} OTE trades taken ({sum(t.r for t in used):+.1f}R); v4 trades"
                     f" dropped {len(dropped)} ({sum(t.r for t in dropped):+.1f}R), newly taken {len(added)}"
                     f" ({sum(t.r for t in added):+.1f}R)")
        aug_real = [t for t in real if t.entry_time >= AUG]
        lines.append(f"   since Aug: v4 ${acc(v4_tv, AUG)[0]:,.0f}, v4 + real ${acc(v4_tv + aug_real, AUG)[0]:,.0f},"
                     f" v4 + R=0 ${acc(v4_tv + [sm.Light(t.symbol, t.side, t.entry_time, t.exit_time, 0.0) for t in aug_real], AUG)[0]:,.0f}")
    text = "\n".join(lines + [f"\n{time.monotonic() - t0:.0f} s"])
    print(text)
    (ROOT / "data" / "research" / "smc_mining_ote.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
