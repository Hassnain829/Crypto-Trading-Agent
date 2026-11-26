r"""Which indicator should confirm Q-Trend's signal? (2026-11-08, the user: which of our indicators could be replaced by a
better one.) Klinger's slot in v4 replaced by each candidate, everything else v4 (fastbt, validated 7606/7606).

Fixed before the results; each keeps v4's candle-direction check unless said otherwise:
  C0  Klinger histogram sign (v4 now)       C6  Chaikin Money Flow 20 sign
  C1  the candle only (no Klinger)          C7  MFI 14 against 50
  C2  no confirmation at all                C8  Squeeze momentum sign
  C3  MACD 12/26/9 histogram sign           C9  taker buying (Binance 5m klines: buy share of the last hour)
  C4  RSI 14 against 50                     C10 Klinger and taker buying together
  C5  OBV against its EMA 20
Pass rule (as the trigger tournament): R a trade above C0's in both halves, the flat-2% account higher with the
drawdown at most 5 points deeper, and since Aug not lower.

    .venv\Scripts\python -u research\tools\confirm_tournament.py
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


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fb = _load("fastbt")
ti = _load("tournament_indicators")
li = _load("long_indicators")
it = _load("indicator_tournament")
START, SPLIT, AUG, SWITCH = it.START, it.SPLIT, it.AUG, it.SWITCH


def obv_vs_ema(c, v, n=20):
    obv = np.cumsum(np.sign(np.diff(c, prepend=c[0])) * v)
    return obv - ti.ema(obv, n)


def cmf(h, l, c, v, n=20):
    rng = np.where(h - l == 0, np.nan, h - l)
    mfv = ((c - l) - (h - c)) / rng * v
    mfv = np.nan_to_num(mfv)
    return ti.sma(mfv, n) / np.where(ti.sma(v, n) == 0, np.nan, ti.sma(v, n))


def mfi(h, l, c, v, n=14):
    tp = (h + l + c) / 3
    raw = tp * v
    up = np.where(tp > np.r_[tp[0], tp[:-1]], raw, 0.0)
    dn = np.where(tp < np.r_[tp[0], tp[:-1]], raw, 0.0)
    pos, neg = ti.sma(up, n) * n, ti.sma(dn, n) * n
    return 100 - 100 / (1 + pos / np.where(neg == 0, np.nan, neg))


def taker_share(t15: np.ndarray, sym: str) -> np.ndarray:
    """The taker buy share of the last hour before each 15m candle closes ((2 x buy - volume) / volume, from Binance's 5m
    klines), NaN without data."""
    d = sqlite3.connect(f"file:{(ROOT / 'data/research/deriv/deriv.db').as_posix()}?mode=ro", uri=True)
    rows = np.array(d.execute("SELECT open_time, volume, taker_buy_volume FROM klines5m WHERE symbol = ? ORDER BY open_time",
                              (sym,)).fetchall(), dtype=float)
    kt, kv, kb = rows[:, 0].astype(np.int64), rows[:, 1], rows[:, 2]
    cv, cb = np.r_[0.0, np.cumsum(kv)], np.r_[0.0, np.cumsum(kb)]
    out = np.full(len(t15), np.nan)
    end = np.searchsorted(kt, t15 + fb.M15, side="left")  # candles opening before the 15m close
    begin = np.searchsorted(kt, t15 + fb.M15 - fb.H, side="left")
    ok = (end - begin == 12)
    vol = cv[end] - cv[begin]
    buy = cb[end] - cb[begin]
    out[ok & (vol > 0)] = ((2 * buy - vol) / vol)[ok & (vol > 0)]
    return out


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # the agent first
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    data = {}
    for sym in ("XRP", "SOL", "ETH"):
        m = fb.Market.of(sym)
        o, h, l, c, v = (m.m15.cols[:, k] for k in range(5))
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, m.m15.cols)], with_zerolag=False)
        lg = np.array([x["qtrend"]["buy"] == 1 for x in vals])
        sh = np.array([x["qtrend"]["sell"] == 1 for x in vals])
        kl = np.array([np.nan if x["klinger"]["hist"] is None else x["klinger"]["hist"] for x in vals], dtype=float)
        sq = np.array([np.nan if x["squeeze"]["momentum"] is None else x["squeeze"]["momentum"] for x in vals], dtype=float)
        macd = ti.ema(c, 12) - ti.ema(c, 26)
        ch = np.diff(c, prepend=c[0])
        up, dn = ti.rma(np.maximum(ch, 0), 14), ti.rma(np.maximum(-ch, 0), 14)
        rsi = 100 - 100 / (1 + up / np.where(dn == 0, np.nan, dn))
        data[sym] = (m, lg, sh, kl, {
            "C3 MACD histogram": macd - ti.ema(macd, 9),
            "C4 RSI 14 vs 50": rsi - 50,
            "C5 OBV vs its EMA 20": obv_vs_ema(c, v),
            "C6 Chaikin Money Flow 20": cmf(h, l, c, v),
            "C7 MFI 14 vs 50": mfi(h, l, c, v) - 50,
            "C8 Squeeze momentum": sq,
            "C9 taker buying (1 h)": taker_share(m.m15.t, sym),
        })
        print(f"{sym} ready ({time.monotonic() - t0:.0f} s)", flush=True)

    def evaluate(label: str, use_klinger=True, candle=True, key: str | None = None, with_klinger_and_taker=False) -> dict:
        taken = []
        for sym, (m, lg, sh, kl, extras) in data.items():
            if with_klinger_and_taker:
                trades = fb.run(m, btc5, lg, sh, kl, start=START, extra=extras["C9 taker buying (1 h)"])
            elif key is not None:
                trades = fb.run(m, btc5, lg, sh, kl, start=START, use_klinger=False, extra=extras[key])
            else:
                trades = fb.run(m, btc5, lg, sh, kl, start=START, use_klinger=use_klinger, candle=candle)
            taken += [t for t in trades if t.status == "closed" and t.taken]
        r = {"name": label, "all": it.summary(taken), "h1": it.summary([t for t in taken if t.entry_time < SPLIT]),
             "h2": it.summary([t for t in taken if t.entry_time >= SPLIT]), "aug": it.summary([t for t in taken if t.entry_time >= AUG]),
             "acct": it.account(taken), "acct1": it.account([t for t in taken if t.entry_time < SPLIT]),
             "acct2": it.account([t for t in taken if t.entry_time >= SPLIT]), "acct_aug": it.account([t for t in taken if t.entry_time >= AUG])}
        print(f"   {label:28} {r['all']['n']} trades {r['all']['r']:+.3f}R ({time.monotonic() - t0:.0f} s)", flush=True)
        return r

    res = [evaluate("C0 Klinger (v4 now)"), evaluate("C1 candle only", use_klinger=False),
           evaluate("C2 no confirmation", use_klinger=False, candle=False)]
    for key in ("C3 MACD histogram", "C4 RSI 14 vs 50", "C5 OBV vs its EMA 20", "C6 Chaikin Money Flow 20", "C7 MFI 14 vs 50",
                "C8 Squeeze momentum", "C9 taker buying (1 h)"):
        res.append(evaluate(key, key=key))
    res.append(evaluate("C10 Klinger + taker buying", with_klinger_and_taker=True))
    q = res[0]
    f = lambda s: f"{s['n']:5d} {s['r']:+.3f}R" if s.get("n") else "    0     -  "
    out = ["", "== Confirmation tournament: Klinger's slot replaced (Q-Trend trigger and everything else v4; 2022-10 to now)",
           f"{'confirmation':28} {'trades':>6} {'won':>4} {'R/trade':>8} {'PF':>5} | {'2022-24':>14} | {'2024-now':>14} | {'since Aug':>14} |"
           " account flat 2%: all / 2022-24 / 2024-now / since Aug"]
    for r in sorted(res, key=lambda r: -r["all"]["r"]):
        a = r["all"]
        out.append(f"{r['name']:28} {a['n']:6d} {a['won']:4.0%} {a['r']:+8.3f} {a['pf']:5.2f} | {f(r['h1']):>14} | {f(r['h2']):>14} |"
                   f" {f(r['aug']):>14} | ${r['acct'][0]:,.0f} (DD {r['acct'][1]:.0%}) / ${r['acct1'][0]:,.0f} / ${r['acct2'][0]:,.0f} /"
                   f" ${r['acct_aug'][0]:,.0f}")
    out.append("")
    out.append("== Pass rule against C0 (R higher in both halves; account higher, DD at most 5 points deeper; since Aug not lower)")
    for r in res[1:]:
        ok_h = r["h1"]["r"] > q["h1"]["r"] and r["h2"]["r"] > q["h2"]["r"]
        ok_a = r["acct"][0] > q["acct"][0] and r["acct"][1] <= q["acct"][1] + 0.05
        ok_aug = r["acct_aug"][0] >= q["acct_aug"][0]
        verdict = "PASSES" if ok_h and ok_a and ok_aug else "fails"
        out.append(f"   {r['name']:28} {verdict}: halves {'yes' if ok_h else 'no'}, account {'yes' if ok_a else 'no'},"
                   f" since Aug {'yes' if ok_aug else 'no'}")
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "confirm_tournament.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
