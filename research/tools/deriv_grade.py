r"""Stages 1 and 3 of research/notes/2026-11-08-new-info-plan.md: Binance derivatives information as a grade on v4's
signals, alone and in a gradient-boosting model. Research only. Runs in a separate venv with scikit-learn (the agent's
.venv has no scikit-learn and gets none):

    <scratch venv>\Scripts\python -u research\tools\deriv_grade.py

Samples:
- 4 years: v4's trades from fastbt (validated 7606/7606 against the agent's engine), XRP/SOL/ETH, 2022-10 to now, on the
  Python Q-Trend and Klinger copies.
- Since 1 Aug on TradingView: v4's real shadow trades (the gate replay and the live shadow), the agent's own data.

Features at the decision (the order time = the confirming candle's close). A 5m value counts only when its period ended
by the decision (metrics: create_time at least 5 minutes before it; klines: candles closed by then; funding: settled).
"Signed" features are multiplied by the trade's direction, so "with the trade" is positive.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sqlite3
import statistics as st
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DERIV = ROOT / "data" / "research" / "deriv" / "deriv.db"
START, SPLIT, AUG, SWITCH = 1664582400000, 1727740800000, 1785542400000, 1792805400000
M5, M15, H = 300_000, 900_000, 3_600_000


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fb = _load("fastbt")
li = _load("long_indicators")
it = _load("indicator_tournament")


class Deriv:
    """One symbol's 5m metrics, 5m klines and funding as arrays, looked up by time without look-ahead."""

    def __init__(self, conn: sqlite3.Connection, sym: str):
        m = np.array(conn.execute("SELECT time, oi, top_acct_ls, top_pos_ls, global_ls, taker_ls FROM metrics WHERE symbol = ?"
                                  " ORDER BY time", (sym,)).fetchall(), dtype=float)
        self.mt = m[:, 0].astype(np.int64)
        self.oi, self.ls_ta, self.ls_tp, self.ls_g, self.tk = (m[:, k] for k in range(1, 6))
        k = np.array(conn.execute("SELECT open_time, close, volume, taker_buy_volume FROM klines5m WHERE symbol = ? ORDER BY open_time",
                                  (sym,)).fetchall(), dtype=float)
        self.kt = k[:, 0].astype(np.int64)
        self.kc, self.kv, self.kb = k[:, 1], k[:, 2], k[:, 3]
        f = np.array(conn.execute("SELECT time, rate FROM funding WHERE symbol = ? ORDER BY time", (sym,)).fetchall(), dtype=float)
        self.ft, self.fr = f[:, 0].astype(np.int64), f[:, 1]

    def m_idx(self, at: int) -> int:
        """The last metrics row whose 5m period ended by `at` (create_time <= at - 5 min), or -1."""
        return int(np.searchsorted(self.mt, at - M5, side="right")) - 1

    def k_idx(self, at: int) -> int:
        """The last 5m candle closed by `at`, or -1."""
        return int(np.searchsorted(self.kt, at - M5, side="right")) - 1

    def at_or_nan(self, arr: np.ndarray, i: int, back: int, at: int) -> tuple[float, float]:
        """(value now, value `back` rows earlier) if both are there and the newest is fresh (within 30 minutes)."""
        if i < back or i < 0 or at - self.mt[i] > 30 * 60_000:
            return math.nan, math.nan
        return float(arr[i]), float(arr[i - back])


def features(t: "fb.Trade", d: Deriv, btc: Deriv, m: "fb.Market") -> dict:
    s = 1 if t.side == "long" else -1
    at = t.order_time
    f: dict[str, float] = {}
    i = d.m_idx(at)
    for name, back in (("oi_1h", 12), ("oi_4h", 48), ("oi_24h", 288)):
        now, before = d.at_or_nan(d.oi, i, back, at)
        f[name] = now / before - 1 if before and not math.isnan(before) else math.nan
    if i >= 8640 and at - d.mt[i] <= 30 * 60_000:
        w = d.oi[i - 8640:i + 1]
        f["oi_z30"] = float((d.oi[i] - np.nanmean(w)) / (np.nanstd(w) or math.nan))
    else:
        f["oi_z30"] = math.nan
    for name, arr in (("ls_top_acct", d.ls_ta), ("ls_top_pos", d.ls_tp), ("ls_global", d.ls_g)):
        now, before = d.at_or_nan(arr, i, 48, at)
        f[name + "_s"] = s * math.log(now) if now and now > 0 else math.nan
        f[name + "_ch4h_s"] = s * (math.log(now) - math.log(before)) if now and before and now > 0 and before > 0 else math.nan
    for name, back in (("taker_1h_s", 12), ("taker_4h_s", 48)):
        if i >= back and at - d.mt[i] <= 30 * 60_000:
            w = d.tk[i - back + 1:i + 1]
            w = w[(w > 0) & ~np.isnan(w)]
            f[name] = s * float(np.mean(np.log(w))) if len(w) else math.nan
        else:
            f[name] = math.nan
    k = d.k_idx(at)
    for name, back in (("cvd_1h_s", 12), ("cvd_4h_s", 48)):
        if k >= back - 1 and at - (d.kt[k] + M5) <= 30 * 60_000:
            v, b = d.kv[k - back + 1:k + 1], d.kb[k - back + 1:k + 1]
            f[name] = s * float((2 * b.sum() - v.sum()) / v.sum()) if v.sum() > 0 else math.nan
        else:
            f[name] = math.nan
    if k >= 288:
        f["vol_1h_vs_24h"] = float(d.kv[k - 11:k + 1].sum() / (d.kv[k - 287:k + 1].sum() / 24))
    else:
        f["vol_1h_vs_24h"] = math.nan
    j = int(np.searchsorted(d.ft, at, side="right")) - 1
    f["funding_s"] = s * float(d.fr[j]) if j >= 0 and at - d.ft[j] <= 9 * H else math.nan
    ib = btc.m_idx(at)
    now, before = btc.at_or_nan(btc.oi, ib, 48, at)
    f["btc_oi_4h"] = now / before - 1 if before and not math.isnan(before) else math.nan
    kb = btc.k_idx(at)
    if kb >= 143:
        f["btc_ret_1h_s"] = s * float(btc.kc[kb] / btc.kc[kb - 12] - 1)
        f["btc_ret_12h_s"] = s * float(btc.kc[kb] / btc.kc[kb - 144] - 1)
        v, b = btc.kv[kb - 11:kb + 1], btc.kb[kb - 11:kb + 1]
        f["btc_cvd_1h_s"] = s * float((2 * b.sum() - v.sum()) / v.sum()) if v.sum() > 0 else math.nan
    else:
        f["btc_ret_1h_s"] = f["btc_ret_12h_s"] = f["btc_cvd_1h_s"] = math.nan
    # price context from the coin's own 15m candles (the confirming candle is the last one)
    ci = m.m15.idx(t.confirm_time)
    c = m.m15.cols[:, 3]
    if ci is not None and ci >= 96:
        f["ret_1h_s"] = s * float(c[ci] / c[ci - 4] - 1)
        f["ret_4h_s"] = s * float(c[ci] / c[ci - 16] - 1)
        f["ret_24h_s"] = s * float(c[ci] / c[ci - 96] - 1)
        moves = np.abs(np.diff(c[ci - 96:ci + 1]))
        f["er_24h"] = float(abs(c[ci] - c[ci - 96]) / moves.sum()) if moves.sum() > 0 else math.nan
        hh, ll = m.m15.cols[ci - 13:ci + 1, 1], m.m15.cols[ci - 13:ci + 1, 2]
        f["range_14_pct"] = float((hh.max() - ll.min()) / c[ci])
    else:
        f["ret_1h_s"] = f["ret_4h_s"] = f["ret_24h_s"] = f["er_24h"] = f["range_14_pct"] = math.nan
    f["stop_pct"] = abs(t.order_price - t.stop) / t.order_price
    hour = time.gmtime(at / 1000).tm_hour
    f["hour_sin"], f["hour_cos"] = math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24)
    f["long"] = float(s > 0)
    return f


def auc(y: np.ndarray, p: np.ndarray) -> float:
    ok = ~np.isnan(p)
    y, p = y[ok], p[ok]
    pos, neg = p[y == 1], p[y == 0]
    if len(pos) < 5 or len(neg) < 5:
        return math.nan
    order = np.argsort(np.r_[pos, neg], kind="mergesort")
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def main() -> None:
    import ctypes

    from sklearn.ensemble import HistGradientBoostingClassifier

    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal: the agent first
    t0 = time.monotonic()
    conn = sqlite3.connect(f"file:{DERIV.as_posix()}?mode=ro", uri=True)
    btc = Deriv(conn, "BTC")
    btc5 = fb.load("BTC", "5m", True, "open, close")
    rows = []
    for sym in ("XRP", "SOL", "ETH"):
        d = Deriv(conn, sym)
        m = fb.Market.of(sym)
        cols = m.m15.cols
        vals = li.compute([(int(t), *map(float, r)) for t, r in zip(m.m15.t, cols)], with_zerolag=False)
        longs = np.array([v["qtrend"]["buy"] == 1 for v in vals])
        shorts = np.array([v["qtrend"]["sell"] == 1 for v in vals])
        kl = np.array([np.nan if v["klinger"]["hist"] is None else v["klinger"]["hist"] for v in vals], dtype=float)
        for t in fb.run(m, btc5, longs, shorts, kl, start=START):
            if t.status == "closed" and t.taken:
                rows.append((t, features(t, d, btc, m)))
        print(f"{sym}: {sum(1 for t, _ in rows if t.symbol == sym)} v4 trades with features ({time.monotonic() - t0:.0f} s)", flush=True)
    names = sorted(rows[0][1])
    X = np.array([[f[n] for n in names] for _, f in rows], dtype=float)
    y = np.array([float(t.exit_reason == "target") for t, _ in rows])
    r = np.array([t.r for t, _ in rows])
    et = np.array([t.entry_time for t, _ in rows])
    h1, h2 = et < SPLIT, et >= SPLIT
    out = [f"deriv_grade: {len(rows)} v4 trades (2022-10 to now), target rate {y.mean():.1%}, {r.mean():+.3f}R a trade",
           "", "== 1. Each feature alone: AUC for 'target reached' (0.5 = none; below 0.5 = the other way) and R a trade by"
           " quintile (Q1 lowest .. Q5 highest; thresholds from all trades)",
           f"{'feature':20} {'have':>5} {'AUC 22-24':>9} {'AUC 24-now':>10} | R by quintile 2022-24 | R by quintile 2024-now"]
    for k, n in enumerate(names):
        x = X[:, k]
        have = ~np.isnan(x)
        a1, a2 = auc(y[h1], x[h1]), auc(y[h2], x[h2])
        qs = np.nanquantile(x, [0.2, 0.4, 0.6, 0.8]) if have.sum() > 50 else None
        def qline(mask):
            if qs is None:
                return "-"
            b = np.digitize(x, qs)
            return " ".join(f"{r[mask & have & (b == q)].mean():+.2f}" if (mask & have & (b == q)).sum() >= 20 else "  .  " for q in range(5))
        out.append(f"{n:20} {have.mean():5.0%} {a1:9.3f} {a2:10.3f} | {qline(h1)} | {qline(h2)}")

    out += ["", "== 2. Gradient boosting (fixed settings), walk-forward: trained on one half, scored on the other"]
    params = dict(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=50, l2_regularization=1.0, random_state=7)
    score = np.full(len(y), np.nan)
    for train, test in ((h1, h2), (h2, h1)):
        clf = HistGradientBoostingClassifier(**params).fit(X[train], y[train])
        score[test] = clf.predict_proba(X[test])[:, 1]
    out.append(f"   out-of-sample AUC: 2022-24 {auc(y[h1], score[h1]):.3f}, 2024-now {auc(y[h2], score[h2]):.3f}"
               f" (the plan needs >= 0.58 in both)")
    base_geo = np.array([1 / (1 + 1.5) for _ in y])
    # grading: skip the lowest 30% by the score (threshold from the other half's scores)
    trades = [t for t, _ in rows]
    for label, mask in (("2022-24", h1), ("2024-now", h2), ("since Aug", et >= AUG)):
        thr = np.nanquantile(score[~mask & (h1 | h2)], 0.3) if label != "since Aug" else np.nanquantile(score[h1], 0.3)
        keep = mask & (score >= thr)
        out.append(f"   {label:9}: all {mask.sum():4d} trades {r[mask].mean():+.3f}R | kept top 70% {keep.sum():4d} {r[keep].mean():+.3f}R |"
                   f" skipped {(mask & ~keep).sum():4d} {r[mask & ~keep].mean():+.3f}R")
    for label, sel in (("all", np.ones(len(y), bool)), ("2022-24", h1), ("2024-now", h2), ("since Aug", et >= AUG)):
        thr_all = np.full(len(y), np.nan)
        thr_all[h2] = np.nanquantile(score[h1], 0.3)
        thr_all[h1] = np.nanquantile(score[h2], 0.3)
        base = [trades[k] for k in np.nonzero(sel)[0]]
        graded = [trades[k] for k in np.nonzero(sel & (score >= thr_all))[0]]
        b1, b2 = it.account(base), it.account(graded)
        out.append(f"   account (flat 2%) {label:9}: v4 ${b1[0]:,.0f} (DD {b1[1]:.0%}) | skip the lowest 30% ${b2[0]:,.0f} (DD {b2[1]:.0%})")

    # 3. since Aug on the agent's own TradingView trades, scored by a model trained on everything before Aug
    out += ["", "== 3. Since 1 Aug on the agent's TradingView trades (model trained on the 4-year trades before Aug)"]
    live = sqlite3.connect(f"file:{(ROOT / 'data/journal.db').as_posix()}?mode=ro", uri=True)
    live.row_factory = sqlite3.Row
    ids = [x[0] for x in live.execute("SELECT id FROM variants WHERE params_hash = (SELECT params_hash FROM variants WHERE id = 'v0-d1d9b2')")]
    tv = {}
    for row in live.execute(f"SELECT * FROM trades WHERE taken = 1 AND status = 'closed' AND entry_time >= ? AND variant_id IN"
                            f" ({','.join('?' * len(ids))}) ORDER BY variant_id = 'v0-d1d9b2' DESC, id", (AUG, *ids)):
        tv.setdefault((row["symbol"], row["side"], row["confirm_time"]), row)
    markets = {s: fb.Market.of(s) for s in ("XRP", "SOL", "ETH")}
    derivs = {s: Deriv(conn, s) for s in ("XRP", "SOL", "ETH")}
    tv_rows = []
    for row in tv.values():
        t = fb.Trade(row["symbol"], row["side"], row["trigger_time"], row["confirm_time"], row["confirm_time"] + M15,
                     float(markets[row["symbol"]].m1.cols[markets[row["symbol"]].m1.idx(row["confirm_time"] + M15), 0]),
                     row["stop_initial"], row["target"], row["entry_time"], row["entry_ref"])
        t.r, t.exit_reason, t.exit_time, t.status = row["r_net"], row["exit_reason"], row["exit_time"], "closed"
        tv_rows.append((t, features(t, derivs[row["symbol"]], btc, markets[row["symbol"]])))
    Xa = X[et < AUG]
    ya = y[et < AUG]
    clf = HistGradientBoostingClassifier(**params).fit(Xa, ya)
    Xt = np.array([[f[n] for n in names] for _, f in tv_rows], dtype=float)
    yt = np.array([float(t.exit_reason == "target") for t, _ in tv_rows])
    rt = np.array([t.r for t, _ in tv_rows])
    st_ = clf.predict_proba(Xt)[:, 1]
    thr = np.nanquantile(clf.predict_proba(Xa)[:, 1], 0.3)
    keep = st_ >= thr
    out.append(f"   {len(tv_rows)} trades, AUC {auc(yt, st_):.3f}; all {rt.mean():+.3f}R | kept {keep.sum()} {rt[keep].mean():+.3f}R |"
               f" skipped {(~keep).sum()} {rt[~keep].mean() if (~keep).any() else 0:+.3f}R")
    tvt = [t for t, _ in tv_rows]
    a_all, a_keep = it.account(tvt), it.account([t for t, k_ in zip(tvt, keep) if k_])
    out.append(f"   account (flat 2%) since Aug: v4 ${a_all[0]:,.0f} (DD {a_all[1]:.0%}) | graded ${a_keep[0]:,.0f} (DD {a_keep[1]:.0%})")
    out.append(f"\n{time.monotonic() - t0:.0f} s")
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / "deriv_grade.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
