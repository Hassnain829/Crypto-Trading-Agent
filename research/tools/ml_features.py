"""Step 1 of research/notes/2026-12-03-ml-win-probability-plan.md: the features of every v4 trade, from candles that
closed at or before its entry (asserted), into data/research/ml/features.csv. Read-only; Idle priority.

    .venv\\Scripts\\python research\\tools\\ml_features.py
"""

from __future__ import annotations

import csv
import math
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "research" / "tools"))

import range_and_bias_test as RB  # noqa: E402  (candles with volume, RSI, ADX)
import sideways_test as SW  # noqa: E402  (Idle priority, daily candles and measures)
import zerolag_chop_test as Z  # noqa: E402  (Zero Lag, v4's trades)

DAY, M15, H4 = 86_400_000, 900_000, 14_400_000
AUG = SW.AUG
OUT = ROOT / "data/research/ml/features.csv"
FEATURES = ["side", "is_xrp", "is_sol", "quality_a", "stop_pct", "target_r", "hour_sin", "hour_cos", "weekend",
            "ret_1h", "ret_4h", "ret_24h", "ret_72h", "vol_24h", "volume_ratio", "rsi15", "zl4_trend", "zl4_dist",
            "d_er10", "d_chop14", "d_adx14", "d_p20", "d_zl_trend", "btc_12h", "btc_72h", "fear_greed",
            "last10_won", "last10_r"]


def last_closed(open_times: np.ndarray, tf_ms: int, T: int) -> int:
    """Index of the last candle that closed at or before T (-1 if none)."""
    k = int(np.searchsorted(open_times + tf_ms, T, side="right")) - 1
    if k >= 0:
        assert open_times[k] + tf_ms <= T, "a candle that closes after the entry"
    return k


def btc_4h() -> dict:
    """BTC 4h: outside.db, then the journal's 5m summed to 4h (complete candles) after outside's last candle."""
    rows = SW.ro("data/research/outside.db").execute(
        "SELECT time, close FROM candles WHERE symbol = 'BTC' AND tf = '4h' ORDER BY time").fetchall()
    t = [int(r[0]) for r in rows]
    c = [float(r[1]) for r in rows]
    last = t[-1]
    five = SW.ro("data/journal.db").execute(
        "SELECT open_time, close FROM candles WHERE symbol = 'BTC' AND timeframe = '5m' ORDER BY open_time").fetchall()
    groups: dict[int, list] = {}
    for ot, cl in five:
        groups.setdefault(ot - ot % H4, []).append((ot, cl))
    check = []
    for key in sorted(groups):
        g = groups[key]
        if len(g) != 48:
            continue
        close = max(g)[1]
        if key == last:
            check.append(abs(close / c[-1] - 1))
            t[-1], c[-1] = key, close  # outside's last 4h candle may have been forming when it was saved
        elif key > last:
            t.append(key)
            c.append(close)
    print(f"BTC 4h: {len(t)} candles to {time.strftime('%Y-%m-%d %H:%M', time.gmtime(t[-1] / 1000))}"
          f" (overlap check {check})")
    return {"t": np.array(t, dtype=np.int64), "c": np.array(c)}


def outcomes() -> dict:
    """The exit reason and MFE of every v4 trade, from the same journal rows as zerolag_chop_test.v4_trades."""
    out = {}
    for src, conn, variants in (("hist", SW.ro("data/replay/journal-news.db"), ("v0-e78944",)),
                                ("fwd", Z.JOURNAL, ("v0-d1d9b2", "replay-v0-d1d9b2"))):
        marks = ",".join("?" * len(variants))
        for sym, side, T, stop, reason, mfe in conn.execute(
                f"SELECT symbol, side, entry_time, stop_initial, exit_reason, mfe_r FROM trades WHERE book = 'exploration'"
                f" AND variant_id IN ({marks}) AND taken = 1 AND status = 'closed'", variants):
            key = (src, sym, int(T), 1 if side == "long" else -1, round(float(stop), 10))
            assert key not in out, f"two trades with the key {key}"
            out[key] = (reason, mfe)
    return out


def main() -> None:
    started = time.time()
    daily = {coin: SW.daily(coin) for coin in RB.COINS}
    Z.DAILY = {**daily, "BTC": SW.daily("BTC")}
    trades = Z.v4_trades()
    trades = [x for x in trades if not (x["src"] == "hist" and x["T"] >= AUG)]  # Aug-Oct: the agent's own trades
    print(f"trades: {len(trades)} (history {sum(x['src'] == 'hist' for x in trades)}, agent since 1 Aug "
          f"{sum(x['src'] == 'fwd' for x in trades)})")
    c15, z4 = {}, {}
    for coin in RB.COINS:
        for src, conn in (("hist", Z.LONG4), ("fwd", Z.JOURNAL)):
            b = RB.bars(conn, coin, "15m")
            b["rsi"] = RB.rsi(b["c"])
            b["lr"] = np.diff(np.log(b["c"]), prepend=np.nan)
            c15[(coin, src)] = b
            z4[(coin, src)] = Z.zerolag(RB.aggregate(b, H4))
    zld = {coin: Z.zerolag({k: daily[coin][k] for k in ("t", "o", "h", "l", "c")})["trend"] for coin in RB.COINS}
    btc = btc_4h()
    fg = SW.ro("data/journal.db").execute("SELECT time, value FROM fear_greed ORDER BY time").fetchall()
    fg_t = np.array([int(r[0]) for r in fg], dtype=np.int64)
    fg_v = np.array([float(r[1]) for r in fg])
    exits_of = outcomes()
    timeline = sorted(trades, key=lambda x: x["X"])
    exits = np.array([x["X"] for x in timeline], dtype=np.int64)
    rows, dropped = [], 0
    for x in trades:
        T, side, coin = x["T"], x["side"], x["coin"]
        b = c15[(coin, x["src"])]
        k = last_closed(b["t"], M15, T)
        f: dict[str, float] = {}
        f["side"] = side
        f["is_xrp"], f["is_sol"] = float(coin == "XRP"), float(coin == "SOL")
        f["quality_a"] = float(x["q"] == "A")
        f["stop_pct"] = abs(x["ref"] - x["stop"]) / x["ref"] * 100
        f["target_r"] = abs(x["target"] - x["ref"]) / abs(x["ref"] - x["stop"])
        hour = time.gmtime(T / 1000).tm_hour + time.gmtime(T / 1000).tm_min / 60
        f["hour_sin"], f["hour_cos"] = math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24)
        f["weekend"] = float(time.gmtime(T / 1000).tm_wday >= 5)
        ok = k >= 768
        if ok:
            c = b["c"]
            f["ret_1h"] = side * math.log(c[k] / c[k - 4])
            f["ret_4h"] = side * math.log(c[k] / c[k - 16])
            f["ret_24h"] = side * math.log(c[k] / c[k - 96])
            f["ret_72h"] = side * math.log(c[k] / c[k - 288])
            f["vol_24h"] = float(np.std(b["lr"][k - 95:k + 1]))
            before = b["v"][k - 767:k - 95].sum() / 7
            f["volume_ratio"] = b["v"][k - 95:k + 1].sum() / before if before > 0 else float("nan")
            f["rsi15"] = side * (b["rsi"][k] - 50)
        z = z4[(coin, x["src"])]
        k4 = last_closed(z["t"], H4, T)
        if ok and k4 >= 0 and z["trend"][k4] != 0 and not math.isnan(z["vol"][k4]):
            f["zl4_trend"] = side * z["trend"][k4]
            f["zl4_dist"] = side * (z["c"][k4] - z["zl"][k4]) / z["vol"][k4]
        else:
            ok = False
        d = daily[coin]
        i = SW.before(d, T)
        if ok and i is not None and not any(math.isnan(d[m][i]) for m in ("er", "chop", "adx", "h20")):
            assert d["t"][i] + DAY <= T
            f["d_er10"], f["d_chop14"], f["d_adx14"] = d["er"][i], d["chop"][i], d["adx"][i]
            span = d["h20"][i] - d["l20"][i]
            f["d_p20"] = side * (min(max((x["ref"] - d["l20"][i]) / span, 0.0), 1.0) - 0.5) if span > 0 else 0.0
            f["d_zl_trend"] = side * zld[coin][i]
        else:
            ok = False
        kb = last_closed(btc["t"], H4, T)
        if ok and kb >= 18:
            f["btc_12h"] = side * math.log(btc["c"][kb] / btc["c"][kb - 3])
            f["btc_72h"] = side * math.log(btc["c"][kb] / btc["c"][kb - 18])
        else:
            ok = False
        j = int(np.searchsorted(fg_t, T - T % DAY, side="left")) - 1  # the last value before the entry's day
        if ok and j >= 0:
            assert fg_t[j] < T - T % DAY
            f["fear_greed"] = fg_v[j]
        else:
            ok = False
        n_prior = int(np.searchsorted(exits, T, side="left"))  # trades that closed before the entry
        prior = timeline[max(0, n_prior - 10):n_prior]
        assert all(p["X"] < T for p in prior)
        f["last10_won"] = float(np.mean([p["r"] > 0 for p in prior])) if prior else 0.5
        f["last10_r"] = float(sum(p["r"] for p in prior))
        if not ok or any(isinstance(v, float) and math.isnan(v) for v in f.values()):
            dropped += 1
            continue
        reason, mfe = exits_of[(x["src"], coin, T, side, round(float(x["stop"]), 10))]
        assert reason in ("stop", "target", "timeout") and mfe is not None
        rows.append({"src": x["src"], "coin": coin, "T": T, "X": x["X"], "ref": x["ref"], "stop": x["stop"],
                     "q": x["q"] or "", "r": x["r"], "y": int(x["r"] > 0), "exit": reason, "mfe": mfe,
                     **{n: f[n] for n in FEATURES}})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} trades written, {dropped} without the full history for every feature ({time.time() - started:.0f} s)")
    print("C5, the feature means, history vs the agent's own data since 1 Aug:")
    for n in FEATURES:
        a = [r[n] for r in rows if r["src"] == "hist"]
        b = [r[n] for r in rows if r["src"] == "fwd"]
        print(f"  {n:13} {np.mean(a):+10.4f} {np.mean(b):+10.4f}")


if __name__ == "__main__":
    main()
