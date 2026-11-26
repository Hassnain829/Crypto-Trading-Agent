r"""The 11-13 tests coin by coin on XRP, SOL and ETH (the user, 11-13: "how did the new tests do on XRP, SOL, ETH?").

- Test 1's candidates and the 4h-sweep place, and test 2's methods, from the pattern brain's history (data/brain.db: the
  same triggers, places, fills and costs as the research, one position at a time per coin and side).
- The 15m RSI divergence as a condition on v4's 4-year trades (fastbt.py), per coin.
H1 = 2022-10..2024-09, H2 = 2024-10..now.

    .venv\Scripts\python -u research\tools\per_coin_1113.py      (data/research/per_coin_1113.txt)
"""
from __future__ import annotations

import ctypes
import importlib.util
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tradeagent.brain.library import has_place  # noqa: E402
from tradeagent.brain.scores import kept  # noqa: E402


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


COINS = ("XRP", "SOL", "ETH")
START, SPLIT = 1664582400000, 1727740800000
METHODS = ("D1", "D2", "E3", "E5", "H1", "H2", "H3", "H4", "O1", "O2", "O3", "V1", "V2", "N1", "N3", "M1")


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    conn = sqlite3.connect(f"file:{(ROOT / 'data' / 'brain.db').as_posix()}?mode=ro", uri=True)
    rows = conn.execute("SELECT symbol, tf, trigger, side, places, entry_time, exit_time, r, risk_pct FROM events"
                        " WHERE status = 'closed' AND r IS NOT NULL AND entry_time >= ?", (START,)).fetchall()
    sym = np.array([r[0] for r in rows])
    tf = np.array([r[1] for r in rows])
    trig = np.array([r[2] for r in rows])
    side = np.array([r[3] for r in rows], dtype=np.int64)
    bits = np.array([r[4] for r in rows], dtype=np.int64)
    entry = np.array([r[5] for r in rows], dtype=np.int64)
    exit_ = np.array([r[6] for r in rows], dtype=np.int64)
    rr = np.array([r[7] for r in rows], dtype=float)
    risk = np.array([r[8] or 0.0 for r in rows], dtype=float)
    coin = np.unique(sym, return_inverse=True)[1]
    print(f"{len(rows)} closed history events ({time.monotonic() - t0:.0f} s)", flush=True)

    def setup(c: str, t: str, name: str, sides, pair: int, loc: int, floor: float) -> np.ndarray:
        """Indices of a setup's kept trades on one coin (both sides each kept on their own)."""
        out = []
        for s in sides:
            idx = np.nonzero((sym == c) & (tf == t) & (trig == name) & (side == s) & (risk >= floor))[0]
            idx = idx[has_place(bits[idx], pair, loc)]
            out.append(kept(coin, entry, exit_, idx))
        return np.concatenate(out) if out else np.zeros(0, np.int64)

    def cell(idx: np.ndarray) -> str:
        e, r = entry[idx], rr[idx]
        parts = []
        for m in (e < SPLIT, e >= SPLIT):
            parts.append(f"{int(m.sum()):4d} {r[m].mean():+.3f}" if m.any() else "   0       ")
        return " | ".join(parts)

    lines = ["The 11-13 tests coin by coin on XRP, SOL and ETH (n and R a trade in 2022-10..2024-09 | 2024-10..now)", "",
             "== 1. Test 1's candidates (they failed on the unseen coins)"]
    cands = [("OTE on a 15m leg, both sides (1.5% stop)", "15m", "F1 OTE", (1, -1), 0, 0, 1.5),
             ("bearish 15m CHoCH at a 4h key level (1.5%)", "15m", "S3 CHoCH", (-1,), 0, 6, 1.5),
             ("bearish 4h swing failure k5 (1.5%)", "4h", "S2 SFP k5", (-1,), 0, 0, 1.5),
             ("bearish 4h swing failure k8 (1.5%)", "4h", "S2 SFP k8", (-1,), 0, 0, 1.5),
             ("bearish 15m head and shoulders k5 (1.5%)", "15m", "C2 head & shoulders k5", (-1,), 0, 0, 1.5)]
    for label, t, name, sides, pair, loc, floor in cands:
        lines.append(f"   {label:44} " + "   ".join(f"{c} {cell(setup(c, t, name, sides, pair, loc, floor))}" for c in COINS))

    lines += ["", "   The 4h liquidity sweep as the place for the 15m triggers (rule a, both sides): mean change of R a trade"
              " against no place, and the triggers better in both halves"]
    names15 = sorted({n for n, t in zip(trig.tolist(), tf.tolist()) if t == "15m" and n[:2] not in METHODS})
    for c in COINS:
        d1, d2, better, n_tr = [], [], 0, 0
        for name in names15:
            base, with_ = setup(c, "15m", name, (1, -1), 0, 0, 0.3), setup(c, "15m", name, (1, -1), 0, 4, 0.3)
            eb, ew = entry[base], entry[with_]
            if min((ew < SPLIT).sum(), (ew >= SPLIT).sum()) < 20:
                continue
            n_tr += 1
            a1, a2 = rr[with_][ew < SPLIT].mean() - rr[base][eb < SPLIT].mean(), rr[with_][ew >= SPLIT].mean() - rr[base][eb >= SPLIT].mean()
            d1.append(a1)
            d2.append(a2)
            better += a1 > 0 and a2 > 0
        lines.append(f"   {c}: {n_tr} triggers, mean change {np.mean(d1):+.3f} / {np.mean(d2):+.3f}, better in both {better}")

    lines += ["", "== 2. Test 2's methods alone (rule a, both sides, no place); per coin the R a trade of every method, "
              "H1 | H2"]
    for t in ("15m", "1h", "4h"):
        names = sorted({n for n, tt in zip(trig.tolist(), tf.tolist()) if tt == t and n[:2] in METHODS})
        lines.append(f"-- {t}")
        for name in names:
            lines.append(f"   {name:30} " + "   ".join(f"{c} {cell(setup(c, t, name, (1, -1), 0, 0, 0.3))}" for c in COINS))
    lines += ["", "   Test 2's three candidates (they failed on the unseen coins)"]
    for label, t, name in (("1h Elliott wave 5 k3, short", "1h", "E5 Elliott wave 5 k3"),
                           ("1h Elliott wave 5 k5, short", "1h", "E5 Elliott wave 5 k5"),
                           ("4h value-area breakout, short", "4h", "V2 value-area breakout")):
        lines.append(f"   {label:32} " + "   ".join(f"{c} {cell(setup(c, t, name, (-1,), 0, 0, 0.3))}" for c in COINS))

    # 3. the 15m RSI divergence on v4's trades, per coin
    sp = _load("smc_patterns")
    ml = _load("methods_lib")
    fb, li = sp.fb, sp.li
    fb.LONG4 = fb.ROOT / "data" / "research" / "long4" / "journal.db"
    btc5 = fb.load("BTC", "5m", True, "open, close")
    lines += ["", "== 3. v4's 4-year trades with a 15m regular RSI divergence the trade's way in the last 12 candles:"
              " R with | without (n with), H1 and H2"]
    for c in COINS:
        m = fb.Market.of(c)
        t15 = m.m15.t
        o, h, l, cl = (m.m15.cols[:, k] for k in range(4))
        r = ml.rsi(cl)
        flag = {s: ml.recent(len(t15), [i for i, _ in ml.divergence(h, l, cl, r, s, 5, False)], 12) for s in (1, -1)}
        vals = li.compute([(int(t), *map(float, x)) for t, x in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        del vals
        trades = [x for x in fb.run(m, btc5, lg, sh, kl, start=START) if x.status == "closed" and x.taken]
        parts = []
        for a, b in ((START, SPLIT), (SPLIT, 1 << 62)):
            w_, o_ = [], []
            for x in trades:
                if not a <= x.entry_time < b:
                    continue
                i = int(np.searchsorted(t15, x.confirm_time))
                (w_ if flag[1 if x.side == "long" else -1][i] else o_).append(x.r)
            parts.append(f"{np.mean(w_) if w_ else 0:+.3f} | {np.mean(o_) if o_ else 0:+.3f} ({len(w_):3d})")
        lines.append(f"   {c}: H1 {parts[0]}   H2 {parts[1]}   ({len(trades)} trades)")
        print(f"{c} v4 done ({time.monotonic() - t0:.0f} s)", flush=True)
        del m

    text = "\n".join(lines + ["", f"{time.monotonic() - t0:.0f} s"])
    print(text)
    (ROOT / "data" / "research" / "per_coin_1113.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
