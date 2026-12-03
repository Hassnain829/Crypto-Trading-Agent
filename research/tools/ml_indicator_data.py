r"""Task 2 data of research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md: every buy / sell signal of Q-Trend,
Klinger, Squeeze and Zero Lag on XRP/SOL/ETH 15m graded right or wrong, their track records, and the indicators' state
at two decision populations:
- B1: every Q-Trend arrow traded at once (fastbt, no confirmation, no filter), data/research/ml/ind_b1.csv
- B2: v4's confirmed signals (Klinger + candle, v4's entry), taken or not, data/research/ml/ind_b2.csv
The research journal's Python indicators (2022-09..2026-10-20) and fastbt (equal to the agent engine 7606/7606).
Read-only; Idle priority.

    .venv\Scripts\python -u research\tools\ml_indicator_data.py
"""
from __future__ import annotations

import csv
import ctypes
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import fastbt as fb  # noqa: E402
import signal_odds as so  # noqa: E402  (rel_volume)

try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle: the agent's reads come first
except Exception:
    pass

COINS = ("XRP", "SOL", "ETH")
START = 1664582400000  # 2022-10-01
END = fb.CUT  # 2026-10-20: the Python indicator replay ends here
AUG = 1785542400000
T1_START, T2_START = 1696118400000, 1727740800000  # 2023-10-01, 2024-10-01
M1, M15 = fb.M1, fb.M15
BARRIER = 0.015  # right = 1.5% the signal's way before 1.5% against
HORIZON = 1440  # minutes (24 h)
N_TRACK = 20
SQZ_ON = 5
INDICATORS = ("qt", "kl", "sq", "zl")
NAMES = {"qt": "Q-Trend arrow", "kl": "Klinger histogram crosses 0", "sq": "Squeeze momentum crosses 0",
         "zl": "Zero Lag trend flip"}
OUT = ROOT / "data" / "research" / "ml"


def num(x) -> float:
    return np.nan if x is None else float(x)


def values(symbol: str, t15: np.ndarray) -> dict[str, np.ndarray]:
    """The research journal's Python indicator values per 15m candle; the last snapshot of a candle wins, as in
    fastbt.snapshot_flags."""
    n = len(t15)
    v = {k: np.full(n, np.nan) for k in ("buy", "sell", "sbuy", "ssell", "qline", "kl", "mom", "sqst", "zlb", "zlt")}
    pos = {int(t): k for k, t in enumerate(t15)}
    for bar, vj in fb.ro(fb.LONG4).execute(
            "SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m' AND problems_json IS NULL"
            " ORDER BY bar_time, signal_version, id", (symbol,)):
        k = pos.get(bar)
        if k is None:
            continue
        d = json.loads(vj)
        q, kl, sq, zl = (d.get(x) or {} for x in ("qtrend", "klinger", "squeeze", "zerolag"))
        v["buy"][k], v["sell"][k] = float(q.get("buy") == 1), float(q.get("sell") == 1)
        v["sbuy"][k], v["ssell"][k] = float(q.get("strong_buy") == 1), float(q.get("strong_sell") == 1)
        v["qline"][k], v["kl"][k] = num(q.get("trend_line")), num(kl.get("hist"))
        v["mom"][k], v["sqst"][k] = num(sq.get("momentum")), num(sq.get("state"))
        v["zlb"][k] = num(zl.get("basis"))
        v["zlt"][k] = 1.0 if zl.get("lower_band") is not None else -1.0 if zl.get("upper_band") is not None else 0.0
    return v


def signal_sides(v: dict) -> dict[str, np.ndarray]:
    """Each indicator's own buy (+1) / sell (-1) signal per candle, 0 for none."""
    def crosses(x: np.ndarray, zero_up: bool) -> np.ndarray:
        s = np.where(np.isnan(x), 0, np.where(x >= 0, 1, -1) if zero_up else np.sign(x)).astype(int)
        out = np.zeros(len(x), int)
        flip = (s[1:] != 0) & (s[:-1] != 0) & (s[1:] != s[:-1])
        out[1:][flip] = s[1:][flip]
        return out
    qt = np.where((v["buy"] == 1) & ~(v["sell"] == 1), 1, np.where((v["sell"] == 1) & ~(v["buy"] == 1), -1, 0))
    zlt = np.nan_to_num(v["zlt"]).astype(int)
    zl = np.zeros(len(zlt), int)
    flip = (zlt[1:] != 0) & (zlt[:-1] != 0) & (zlt[1:] != zlt[:-1])
    zl[1:][flip] = zlt[1:][flip]
    return {"qt": qt, "kl": crosses(v["kl"], True), "sq": crosses(v["mom"], False), "zl": zl}


def grade(m: fb.Market, side: int, entry: int) -> tuple[int, int] | None:
    """(right 1 / 0, the time it is known): 1.5% the signal's way before 1.5% against from the 1m open at `entry`;
    both in one minute = wrong; neither in 24 h = the sign of the move to the 1m open 24 h later. None at the data's end."""
    j = m.m1.idx(entry)
    if j is None or j + HORIZON >= len(m.m1.t):
        return None
    ref = m.m1.cols[j, 0]
    hi, lo = m.m1.cols[j:j + HORIZON, 1], m.m1.cols[j:j + HORIZON, 2]
    up, dn = ref * (1 + BARRIER), ref * (1 - BARRIER)
    good = (hi >= up) if side > 0 else (lo <= dn)
    bad = (lo <= dn) if side > 0 else (hi >= up)
    ig = int(np.argmax(good)) if good.any() else None
    ib = int(np.argmax(bad)) if bad.any() else None
    if ib is not None and (ig is None or ib <= ig):
        return 0, int(m.m1.t[j + ib]) + M1
    if ig is not None:
        return 1, int(m.m1.t[j + ig]) + M1
    return int(side * (m.m1.cols[j + HORIZON, 0] - ref) > 0), entry + HORIZON * M1


class Track:
    """Signals ordered by the time their result became known; rate(D) = the share right of the last N_TRACK known at D."""

    def __init__(self, known: list[int], right: list[int], side: list[int]):
        o = np.argsort(np.array(known, dtype=np.int64), kind="stable")
        self.known = np.array(known, dtype=np.int64)[o]
        self.right = np.array(right, dtype=float)[o]
        sd = np.array(side, dtype=int)[o]
        self.by_side = {s: (self.known[sd == s], self.right[sd == s]) for s in (1, -1)}

    def rate(self, D: int, side: int | None = None) -> float:
        known, right = (self.known, self.right) if side is None else self.by_side[side]
        k = int(np.searchsorted(known, D, side="right"))
        if k < N_TRACK:
            return np.nan
        assert known[k - 1] <= D, "a track record used a result not known at the decision"
        return float(right[k - N_TRACK:k].mean())


def mfe(m: fb.Market, x: fb.Trade) -> float:
    i0, i1 = m.m1.idx(x.entry_time), m.m1.idx(x.exit_time)
    risk = abs(x.entry_ref - x.stop)
    if x.sign > 0:
        return float((m.m1.cols[i0:i1 + 1, 1].max() - x.entry_ref) / risk)
    return float((x.entry_ref - m.m1.cols[i0:i1 + 1, 2].min()) / risk)


def window(D: int) -> str:
    return "train" if D < T1_START else "T1" if D < T2_START else "T2" if D < AUG else "Fwd"


def main() -> None:
    t0 = time.monotonic()
    btc5 = fb.load("BTC", "5m", True, "open, close")
    rows1, rows2 = [], []
    funnel = {"arrows": 0, "at_once": [], "confirmed": 0, "conf_closed": [], "taken": []}
    for coin in COINS:
        m = fb.Market.of(coin)
        t15 = m.m15.t
        o15, h15, l15, c15, v15 = (m.m15.cols[:, k] for k in range(5))
        v = values(coin, t15)
        longs, shorts, kl = fb.snapshot_flags(coin, t15)
        assert (longs == (v["buy"] == 1)).all() and (shorts == (v["sell"] == 1)).all(), "C1: the loader vs fastbt"
        assert np.array_equal(np.isnan(kl), np.isnan(v["kl"])) and np.allclose(kl[~np.isnan(kl)], v["kl"][~np.isnan(kl)])
        sides = signal_sides(v)
        # each indicator's own signals, right or wrong
        tracks, counts = {}, {}
        for ind in INDICATORS:
            known, right, sd = [], [], []
            for i in np.flatnonzero(sides[ind]):
                if t15[i] < START - 30 * 86_400_000 or t15[i] + M15 >= END:
                    continue
                g = grade(m, int(sides[ind][i]), int(t15[i]) + M15)
                if g is None:
                    continue
                right.append(g[0])
                known.append(g[1])
                sd.append(int(sides[ind][i]))
                counts.setdefault((ind, int(sides[ind][i]), window(int(t15[i]) + M15)), []).append(g[0])
            tracks[ind] = Track(known, right, sd)
        print(f"{coin}: each indicator's own signals graded ({time.monotonic() - t0:.0f} s)")
        for ind in INDICATORS:
            parts = []
            for w in ("T1", "T2", "Fwd"):
                b, s = counts.get((ind, 1, w), []), counts.get((ind, -1, w), [])
                parts.append(f"{w} buy {len(b):5} {np.mean(b) if b else np.nan:5.1%} sell {len(s):5} {np.mean(s) if s else np.nan:5.1%}")
            print(f"   {NAMES[ind]:28} right: " + " | ".join(parts))
        n_arrows = int(((longs | shorts) & (t15 >= START) & (t15 < END)).sum())
        funnel["arrows"] += n_arrows
        raw = fb.run(m, None, longs, shorts, kl, use_klinger=False, candle=False, dip_minutes=0, min_stop_pct=0,
                     start=START, end=END)
        v4 = fb.run(m, btc5, longs, shorts, kl, start=START, end=END)
        funnel["confirmed"] += len(v4)
        raw_closed = [x for x in raw if x.status == "closed" and x.trigger_time >= START]
        v4_closed = [x for x in v4 if x.status == "closed"]
        funnel["at_once"] += [x.r for x in raw_closed]
        funnel["conf_closed"] += [x.r for x in v4_closed]
        funnel["taken"] += [x.r for x in v4_closed if x.taken]
        taken_by_trigger = {(x.side, x.trigger_time) for x in v4_closed if x.taken}
        qt_track = Track([x.exit_time + M1 for x in raw_closed], [int(x.r > 0) for x in raw_closed],
                         [x.sign for x in raw_closed])
        conf_track = Track([x.exit_time + M1 for x in v4_closed], [int(x.r > 0) for x in v4_closed],
                           [x.sign for x in v4_closed])
        pos = {int(t): k for k, t in enumerate(t15)}
        ds = np.array(sorted({x.order_time for x in raw_closed} | {x.order_time for x in v4_closed}), dtype=np.int64)
        rel = {blk: dict(zip(ds.tolist(), so.rel_volume(t15, v15, blk, ds))) for blk in (4, 16)}  # last full 1h / 4h

        def features(x: fb.Trade, k: int, trig: int, D: int) -> dict:
            assert int(t15[k]) + M15 == D, "a feature candle that closes after the decision"
            s = x.sign
            f = {"side": s, "is_xrp": float(coin == "XRP"), "is_sol": float(coin == "SOL")}
            for ind in INDICATORS:
                f[f"tr_{ind}"] = tracks[ind].rate(D)
                f[f"tr_{ind}_side"] = tracks[ind].rate(D, s)
            f["tr_qt_trade"], f["tr_qt_trade_side"] = qt_track.rate(D), qt_track.rate(D, s)
            hist = v["kl"][max(0, k - 2879):k + 1]
            sd = np.nanstd(hist) if np.sum(~np.isnan(hist)) >= 1000 else np.nan
            f["kl_sign"] = s * (1.0 if v["kl"][k] >= 0 else -1.0) if not np.isnan(v["kl"][k]) else np.nan
            f["kl_size"] = s * v["kl"][k] / sd if sd and not np.isnan(sd) else np.nan
            f["sq_mom"] = s * v["mom"][k] / c15[k] * 100
            f["sq_on"] = float(v["sqst"][k] == SQZ_ON) if not np.isnan(v["sqst"][k]) else np.nan
            f["zl_trend"] = s * v["zlt"][k] if v["zlt"][k] != 0 else np.nan
            f["zl_dist"] = s * (c15[k] - v["zlb"][k]) / c15[k] * 100
            f["qt_strong"] = v["sbuy"][trig] if s > 0 else v["ssell"][trig]
            f["qt_line"] = s * (c15[k] - v["qline"][k]) / c15[k] * 100
            f["vol_trig"] = v15[trig] / v15[trig - 20:trig].mean() if trig >= 20 else np.nan
            f["vol_1h"], f["vol_4h"] = float(rel[4][D]), float(rel[16][D])
            f["stop_pct"] = abs(x.order_price - x.stop) / x.order_price * 100
            return f

        for x in raw_closed:
            k = pos[x.trigger_time]
            D = x.order_time
            f = features(x, k, k, D)
            rows1.append({"coin": coin, "D": D, "X": x.exit_time, "window": window(D), "r": x.r, "y": int(x.r > 0),
                          "exit": x.exit_reason, "mfe": mfe(m, x), "v4": int((x.side, x.trigger_time) in taken_by_trigger),
                          **f})
        for x in v4_closed:
            k, trig = pos[x.confirm_time], pos[x.trigger_time]
            D = x.order_time
            f = features(x, k, trig, D)
            f["tr_conf"], f["tr_conf_side"] = conf_track.rate(D), conf_track.rate(D, x.sign)
            rows2.append({"coin": coin, "D": D, "X": x.exit_time, "window": window(D), "r": x.r, "y": int(x.r > 0),
                          "exit": x.exit_reason, "mfe": mfe(m, x), "v4": x.taken, **f})
        print(f"{coin}: {n_arrows} arrows, {len(raw_closed)} traded at once, {len(v4)} confirmed ({len(v4_closed)} closed,"
              f" {sum(x.taken for x in v4_closed)} taken) ({time.monotonic() - t0:.0f} s)", flush=True)
        del m
    a, c, t = (np.array(funnel[k]) for k in ("at_once", "conf_closed", "taken"))
    print(f"\nC1 against data/research/signal_odds.txt (8450 arrows, 7587 confirmed; at once 7410 42.1% -0.025R;"
          f" confirmed closed 6564 41.6% -0.023R; taken 3045 43.4% +0.041R):")
    print(f"   now: {funnel['arrows']} arrows, {funnel['confirmed']} confirmed; at once {len(a)} {np.mean(a > 0):.1%}"
          f" {a.mean():+.3f}R; confirmed closed {len(c)} {np.mean(c > 0):.1%} {c.mean():+.3f}R; taken {len(t)}"
          f" {np.mean(t > 0):.1%} {t.mean():+.3f}R")
    for rows, name in ((rows1, "ind_b1.csv"), (rows2, "ind_b2.csv")):
        with (OUT / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"{name}: {len(rows)} rows")
    print(f"({time.monotonic() - t0:.0f} s)")


if __name__ == "__main__":
    main()
