"""Task B of research/notes/2026-12-03-ml-trend-and-60-candles-plan.md: every indicator signal on 1d, 4h, 1h and 15m,
judged on the 60 candles after it, with the model inputs known at its close (the 60 candles before it, the indicator
states, the trend, the indicators' own track record). Read-only; Idle priority. Agent .venv:

    .venv\\Scripts\\python research\\tools\\ml_sixty_data.py

Writes data/research/ml/sixty_<tf>.csv and prints B1 (how many signals were right, per coin, timeframe, indicator,
side and window)."""

from __future__ import annotations

import csv
import math
import sys
import time
from calendar import timegm
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import long_indicators as LI  # noqa: E402  (the Python ports of the AGENT charts' indicators)
import ml_trend_data as TD  # noqa: E402  (the daily trend measures, BTC's days)
import sideways_test as SW  # noqa: E402  (Idle priority, read-only connections, daily candles)
import zerolag_chop_test as Z  # noqa: E402  (numpy Zero Lag)

M15, H, H4, DAY, WEEK = 900_000, 3_600_000, 14_400_000, 86_400_000, 7 * 86_400_000
N = 60  # the candles after a signal that judge it, and the candles before it the model reads
TRACK = 20  # an indicator's last judged signals in its track record
AUG = SW.AUG
COINS = ("XRP", "SOL", "ETH")
TFS = {"1d": DAY, "4h": H4, "1h": H, "15m": M15}
UP = {"15m": "1h", "1h": "4h", "4h": "1d", "1d": "1w"}  # the next timeframe up, for its trend
INDS = ("qt", "kl", "sq", "zl")
NAMES = {"qt": "Q-Trend arrow", "kl": "Klinger hist crosses 0", "sq": "Squeeze momentum crosses 0",
         "zl": "Zero Lag trend flip"}
FEATURES = ["side", "is_xrp", "is_sol", "is_qt", "is_kl", "is_sq", "is_zl",
            "p_ret", "p_pos", "p_vol", "p_slope", "p_up", "p_volume", "p_dhigh", "p_dlow",
            "kl_sign", "kl_size", "sq_on", "sq_off", "sq_mom", "zl_trend", "zl_dist", "qt_dist",
            "htf_zl", "c_regime", "b_regime", "c_sma200",
            *[f"tr_{k}" for k in INDS], *[f"tr_{k}_side" for k in INDS]]


def ms(y: int, m: int) -> int:
    return timegm((y, m, 1, 0, 0, 0)) * 1000


def window_of(known: int) -> str:
    if known < ms(2023, 10):
        return "train"
    if known < ms(2024, 10):
        return "T1"
    if known < AUG:
        return "T2"
    return "Fwd"


# ---- candles ----------------------------------------------------------------------------------------------------
def rows_of(conn, sql: str, args: tuple) -> list[tuple]:
    return [tuple(float(x) for x in r) for r in conn.execute(sql, args)]


def group(rows: list[tuple], step: int, base: int, align: int = 0) -> list[tuple]:
    """Complete candles of `step` (open, high, low, close, volume) from candles of `base`; `align` shifts the buckets
    (weeks start on Monday: 1970-01-01 was a Thursday)."""
    out, cur, need = [], None, step // base
    for t, o, h, l, c, v in rows:
        k = (int(t) - align) // step * step + align
        if cur is None or cur[0] != k:
            if cur is not None and cur[6] == need:
                out.append(tuple(cur[:6]))
            cur = [k, o, h, l, c, v, 1]
        else:
            cur[2], cur[3], cur[4], cur[5], cur[6] = max(cur[2], h), min(cur[3], l), c, cur[5] + v, cur[6] + 1
    if cur is not None and cur[6] == need:
        out.append(tuple(cur[:6]))
    return out


def splice(a: list[tuple], b: list[tuple], step: int, name: str) -> list[tuple]:
    """a, then b after a's last candle; a's last candle may have been forming when it was saved, so b replaces it.
    Reports the overlap difference and any missing candle."""
    if not b:
        return a
    last = a[-1][0]
    ref = {r[0]: r for r in a}
    diffs = [max(abs(r[i] - ref[r[0]][i]) / ref[r[0]][i] for i in (1, 2, 3, 4)) for r in b if r[0] in ref and r[0] < last]
    out = [r for r in a if r[0] < last] + [r for r in b if r[0] >= last]
    t = np.array([r[0] for r in out], dtype=np.int64)
    gaps = int((np.diff(t) != step).sum())
    assert (np.diff(t) > 0).all(), f"{name}: candles out of order"
    print(f"    {name}: {len(out)} candles {SW.ymd(int(t[0]))}..{SW.ymd(int(t[-1]))}; overlap {len(diffs)} candles,"
          f" max difference {max(diffs) if diffs else 0:.1e}; {gaps} gaps")
    return out


def candles(coin: str, now: int) -> dict[str, list[tuple]]:
    long4, journal, outside = Z.LONG4, Z.JOURNAL, SW.ro("data/research/outside.db")
    q15 = "SELECT open_time, open, high, low, close, volume FROM candles WHERE symbol = ? AND timeframe = '15m' ORDER BY open_time"
    m15 = splice(rows_of(long4, q15, (coin,)), rows_of(journal, q15, (coin,)), M15, f"{coin} 15m")
    m15 = [r for r in m15 if r[0] + M15 <= now]
    out = {"15m": m15, "1h": group(m15, H, M15)}
    qo = "SELECT time, open, high, low, close, volume FROM candles WHERE symbol = ? AND tf = ? ORDER BY time"
    out["4h"] = splice(rows_of(outside, qo, (coin, "4h")), group(m15, H4, M15), H4, f"{coin} 4h")
    out["1d"] = splice(rows_of(outside, qo, (coin, "1d")), group(m15, DAY, M15), DAY, f"{coin} 1d")
    out["1w"] = group(out["1d"], WEEK, DAY, align=4 * DAY)
    for tf in ("4h", "1d"):
        out[tf] = [r for r in out[tf] if r[0] + TFS[tf] <= now]
    return out


# ---- indicators and signals -------------------------------------------------------------------------------------
def arrays(rows: list[tuple]) -> dict[str, np.ndarray]:
    a = np.array(rows, dtype=float)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "v": a[:, 5]}


def indicators(b: dict) -> dict[str, np.ndarray]:
    o, h, l, c, v = (b[k].tolist() for k in ("o", "h", "l", "c", "v"))
    qt = LI.qtrend(o, h, l, c)
    kl = LI.klinger(h, l, c, v)
    sq = LI.squeeze(h, l, c)
    zl = Z.zerolag(b)
    nan = float("nan")
    out = {"qt_buy": np.array([x["buy"] for x in qt]), "qt_sell": np.array([x["sell"] for x in qt]),
           "qt_line": np.array([x["trend_line"] if x["trend_line"] is not None else nan for x in qt]),
           "kl": np.array([x["hist"] for x in kl]),
           "sq": np.array([x["momentum"] if x["momentum"] is not None else nan for x in sq]),
           "sq_state": np.array([x["state"] if x["state"] is not None else 0 for x in sq]),
           "zl_trend": zl["trend"].astype(float), "zl": zl["zl"], "zl_vol": zl["vol"]}
    sd = np.full(len(c), np.nan)  # the Klinger histogram's size against its last 200 values
    if len(c) > 200:
        from numpy.lib.stride_tricks import sliding_window_view
        sd[199:] = sliding_window_view(out["kl"], 200).std(axis=1)
    out["kl_sd"] = sd
    return out


def signals(ind: dict) -> list[tuple[int, str, int]]:
    """(bar, indicator, side) at each bar's close."""
    out = []
    n = len(ind["kl"])
    for i in range(1, n):
        if ind["qt_buy"][i]:
            out.append((i, "qt", 1))
        if ind["qt_sell"][i]:
            out.append((i, "qt", -1))
        a, b = ind["kl"][i - 1], ind["kl"][i]
        if a <= 0 < b:
            out.append((i, "kl", 1))
        elif a >= 0 > b:
            out.append((i, "kl", -1))
        a, b = ind["sq"][i - 1], ind["sq"][i]
        if not (math.isnan(a) or math.isnan(b)):
            if a <= 0 < b:
                out.append((i, "sq", 1))
            elif a >= 0 > b:
                out.append((i, "sq", -1))
        a, b = ind["zl_trend"][i - 1], ind["zl_trend"][i]
        if a != 0 and b != a:
            out.append((i, "zl", int(b)))
    return out


# ---- the rows -----------------------------------------------------------------------------------------------------
def build(coin: str, tf: str, cs: dict, trend: dict, now: int) -> list[dict]:
    step = TFS[tf]
    b = arrays(cs[tf])
    ind = indicators(b)
    up = arrays(cs[UP[tf]])
    up_trend = Z.zerolag(up)["trend"]
    up_close = up["t"] + (WEEK if UP[tf] == "1w" else TFS[UP[tf]])
    t, h, l, c, v = b["t"], b["h"], b["l"], b["c"], b["v"]
    lr = np.diff(np.log(c), prepend=np.nan)
    sigs = signals(ind)
    judged: dict[str, deque] = {k: deque() for k in INDS}  # (known time, side, right), in known-time order
    pending = sorted(((i + N, k, s) for i, k, s in sigs if i + N < len(c)), key=lambda x: x[0])
    rights = {}
    for i, k, s in sigs:
        if i + N < len(c):
            fut_h, fut_l = h[i + 1:i + N + 1].max(), l[i + 1:i + N + 1].min()
            gain, loss = (fut_h - c[i], c[i] - fut_l) if s > 0 else (c[i] - fut_l, fut_h - c[i])
            rights[(i, k, s)] = (int(gain > loss), int(s * (c[i + N] - c[i]) > 0), s * math.log(c[i + N] / c[i]))
    rows, p = [], 0
    history: dict[str, list] = {k: [] for k in INDS}
    xs = np.arange(N, dtype=float)
    for i, k, s in sigs:
        known = int(t[i]) + step
        while p < len(pending) and int(t[pending[p][0]]) + step <= known:  # judged before this signal's close
            j, kk, ss = pending[p]
            history[kk].append((ss, rights[(j - N, kk, ss)][0]))
            p += 1
        if i < 260 or i + N >= len(c) or known > now:
            continue
        f: dict[str, float] = {"side": s, "is_xrp": float(coin == "XRP"), "is_sol": float(coin == "SOL")}
        for kk in INDS:
            f[f"is_{kk}"] = float(kk == k)
        seg_c, seg_h, seg_l = c[i - N + 1:i + 1], h[i - N + 1:i + 1], l[i - N + 1:i + 1]
        hi, lo = seg_h.max(), seg_l.min()
        vol = float(np.std(lr[i - N + 1:i + 1]))
        f["p_ret"] = s * math.log(c[i] / c[i - N])
        f["p_pos"] = s * (((c[i] - lo) / (hi - lo) if hi > lo else 0.5) - 0.5)
        f["p_vol"] = vol
        f["p_slope"] = s * float(np.polyfit(xs, np.log(seg_c), 1)[0]) * N
        f["p_up"] = s * (float(np.mean(np.diff(np.r_[c[i - N], seg_c]) > 0)) - 0.5)
        mv = v[i - N + 1:i + 1].mean()
        f["p_volume"] = math.log(v[i - 9:i + 1].mean() / mv) if mv > 0 and v[i - 9:i + 1].mean() > 0 else 0.0
        f["p_dhigh"], f["p_dlow"] = (hi - c[i]) / c[i], (c[i] - lo) / c[i]
        f["kl_sign"] = s * float(np.sign(ind["kl"][i]))
        f["kl_size"] = s * ind["kl"][i] / ind["kl_sd"][i] if ind["kl_sd"][i] > 0 else float("nan")
        f["sq_on"], f["sq_off"] = float(ind["sq_state"][i] == LI.SQZ_STATE["on"]), float(ind["sq_state"][i] == LI.SQZ_STATE["off"])
        f["sq_mom"] = s * ind["sq"][i] / c[i] * 100
        f["zl_trend"] = s * ind["zl_trend"][i]
        f["zl_dist"] = s * (c[i] - ind["zl"][i]) / ind["zl_vol"][i] if ind["zl_vol"][i] > 0 else float("nan")
        f["qt_dist"] = s * (c[i] - ind["qt_line"][i]) / c[i]
        ku = int(np.searchsorted(up_close, known, side="right")) - 1  # the next timeframe up: its last closed candle
        f["htf_zl"] = s * float(up_trend[ku]) if ku >= 0 else float("nan")
        if ku >= 0:
            assert up_close[ku] <= known
        for prefix, market in (("c_", coin), ("b_", "BTC")):
            d = trend[market]
            kd = int(np.searchsorted(d["t"] + DAY, known, side="right")) - 1  # the last day closed by the signal
            if kd < 0:
                f[prefix + "regime"] = float("nan")
                continue
            assert d["t"][kd] + DAY <= known
            f[prefix + "regime"] = s * float(d["regime"][kd])
            if prefix == "c_":
                f["c_sma200"] = s * float(d["sma200"][kd])
        for kk in INDS:
            last = history[kk][-TRACK:]
            mine = [r for ss, r in history[kk] if ss == s][-TRACK:]
            f[f"tr_{kk}"] = float(np.mean([r for _, r in last])) if len(last) >= 5 else 0.5
            f[f"tr_{kk}_side"] = float(np.mean(mine)) if len(mine) >= 5 else 0.5
        if any(isinstance(x, float) and math.isnan(x) for x in f.values()):
            continue
        right, right2, move = rights[(i, k, s)]
        turn = int(right and s * (c[i] - c[i - N]) < 0)
        rows.append({"coin": coin, "tf": tf, "ind": k, "t": int(t[i]), "K": known, "J": int(t[i + N]) + step,
                     "window": window_of(known), "right": right, "right2": right2, "turn": turn, "move": move,
                     **f})
    return rows


def main() -> None:
    started = time.time()
    now = int(time.time() * 1000)
    trend = {coin: TD.trend_of(SW.daily(coin)) for coin in COINS}
    trend["BTC"] = TD.trend_of(TD.daily_btc())
    data = {}
    for coin in COINS:
        print(f"  {coin}:")
        data[coin] = candles(coin, now)
    for tf in TFS:
        rows = []
        for coin in COINS:
            got = build(coin, tf, data[coin], trend, now)
            rows += got
            print(f"  {tf} {coin}: {len(got)} judged signals ({time.time() - started:.0f} s)")
        with (ROOT / f"data/research/ml/sixty_{tf}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nB1 {tf}: how many signals were right (the next {N} candles went further their way than against;"
              f" in brackets: the close {N} candles later was beyond; turn = after a move the other way)")
        for coin in COINS:
            for k in INDS:
                parts = []
                for wname in ("train", "T1", "T2", "Fwd"):
                    for s, sname in ((1, "buy"), (-1, "sell")):
                        g = [r for r in rows if r["coin"] == coin and r["ind"] == k and r["side"] == s and r["window"] == wname]
                        if not g:
                            parts.append(f"{wname} {sname} -")
                            continue
                        parts.append(f"{wname} {sname} {len(g):4} {np.mean([r['right'] for r in g]):4.0%}"
                                     f" ({np.mean([r['right2'] for r in g]):3.0%}) turn {np.mean([r['turn'] for r in g]):3.0%}")
                print(f"  {coin} {NAMES[k]:27} " + " | ".join(parts))
    print(f"({time.time() - started:.0f} s)")


if __name__ == "__main__":
    main()
