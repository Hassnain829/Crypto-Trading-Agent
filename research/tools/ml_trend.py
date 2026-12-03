"""Task A of research/notes/2026-12-03-ml-trend-and-60-candles-plan.md: models on v4's trades that know the market
trend (A1 trend features, A2 trained on the same regime only, A3 trend rules without ML, C6 the trend features
shuffled), judged per coin on SL trades and accuracy. Research venv:

    data\\research\\mlvenv\\Scripts\\python research\\tools\\ml_trend.py

Reads data/research/ml/features_trend.csv (ml_trend_data.py); writes data/research/ml/trend_skips.csv and
data/research/ml/trend_2026-12-03.txt."""

from __future__ import annotations

import csv
import ctypes
import io
import sys
import time
from calendar import timegm
from pathlib import Path

import numpy as np

try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "tools"))
import ml_coin_sl as P  # noqa: E402  (the earlier round's models, months and features)
import ml_eval as E  # noqa: E402

DAY = 86_400_000
EMBARGO = 3 * DAY
AUG = 1785542400000
COINS = ("XRP", "SOL", "ETH")
WINDOWS = ("T1", "T2", "Fwd")
VETOES = (20, 30)
TREND_RAW = [p + k for p in ("c_", "b_") for k in ("sma50", "sma200", "slope50", "ret30", "ret90", "zl", "regime")]
TREND = TREND_RAW + ["w" + f for f in TREND_RAW]  # raw, and signed by the side (with the trend = positive)
FEATURES = P.FEATURES + TREND
MIN_REGIME = 60  # A2: fewer training trades in the regime than this -> all training trades
OUT = io.StringIO()


def say(text: str = "") -> None:
    print(text, flush=True)
    OUT.write(text + "\n")


ML = {"M1 logistic": P.logistic, "M2 boosting": P.boosting, "M3 forest": P.forest}
METHODS = {  # name -> (model maker, how): "all" every training trade, "regime" the test trade's regime only
    "A1:M1 logistic": (P.logistic, "all"), "A1:M2 boosting": (P.boosting, "all"), "A1:M3 forest": (P.forest, "all"),
    "A2:M1 regime": (P.logistic, "regime"), "A2:M2 regime": (P.boosting, "regime"),
    "C6:M1 trend shuffled": (P.logistic, "all"), "C6:M2 trend shuffled": (P.boosting, "all"),
}


def main() -> None:
    started = time.time()
    rows = list(csv.DictReader((ROOT / "data/research/ml/features_trend.csv").open(encoding="utf-8")))
    X = np.array([[float(r[f]) for f in FEATURES] for r in rows])
    R = np.array([float(r["r"]) for r in rows])
    y = np.array([int(r["y"]) for r in rows])
    T = np.array([int(r["T"]) for r in rows], dtype=np.int64)
    EX = np.array([int(r["X"]) for r in rows], dtype=np.int64)
    src = np.array([r["src"] for r in rows])
    coin = np.array([r["coin"] for r in rows])
    sl = np.array([r["exit"] for r in rows]) == "stop"
    straight = sl & (np.array([float(r["mfe"]) for r in rows]) < 0.5)
    regime = np.array([float(r["c_regime"]) for r in rows])
    with_coin = np.array([float(r["with_coin"]) for r in rows])
    with_btc = np.array([float(r["with_btc"]) for r in rows])
    assert ((y == 1) == (R > 0)).all() and np.isfinite(X).all()
    assert (with_coin == np.array([float(r["wc_regime"]) for r in rows])).all()
    rng = np.random.default_rng(20261203)
    Xc6 = X.copy()
    cols = [FEATURES.index(f) for f in TREND]
    Xc6[:, cols] = X[rng.permutation(len(X))][:, cols]  # C6: the trend of another trade

    window = np.full(len(rows), "", dtype=object)
    window[(src == "hist") & (T >= P.ms(2023, 10)) & (T < P.ms(2024, 10))] = "T1"
    window[(src == "hist") & (T >= P.ms(2024, 10)) & (T < AUG)] = "T2"
    window[src == "fwd"] = "Fwd"
    blocks, s = [], P.ms(2023, 10)
    while s < AUG:
        e = min(P.next_month(s, 3), AUG)
        blocks.append((time.strftime("hist %Y-%m", time.gmtime(s / 1000)), (src == "hist") & (T >= s) & (T < e),
                       (src == "hist") & (EX < s - EMBARGO)))
        s = e
    s = AUG
    while s <= T.max():
        e = P.next_month(s)
        if ((src == "fwd") & (T >= s) & (T < e)).any():
            blocks.append((time.strftime("agent %Y-%m", time.gmtime(s / 1000)), (src == "fwd") & (T >= s) & (T < e),
                           EX < s - EMBARGO))
        s = e
    say(f"{len(rows)} trades, {len(FEATURES)} features ({len(TREND)} of them the trend), {len(blocks)} test blocks")
    say("\nC1, v4 per coin and window (must equal the 12-03 second round):")
    for c in COINS:
        for w in WINDOWS:
            i = (coin == c) & (window == w)
            say(f"  {c} {w:3} " + E.line(E.stats(R[i], sl[i], straight[i], EX[i])))

    pools = ("all", "coin")
    bad = {(m, p, sh): np.full(len(rows), np.nan) for m in METHODS for p in pools for sh in (False, True)
           if not (sh and m.startswith("C6"))}
    thr = {(m, p, sh, v): np.full(len(rows), np.nan) for (m, p, sh) in bad for v in VETOES}
    canary = np.full(len(rows), np.nan)
    for name, test, train in blocks:
        assert not (test & train).any()
        assert EX[train].max() < T[test].min() - EMBARGO + 1, "the embargo"
        for pool in pools:
            groups = [(test, train)] if pool == "all" else [(test & (coin == c), train & (coin == c)) for c in COINS]
            for te, tr in groups:
                if not te.any():
                    continue
                for (m, p, sh) in bad:
                    if p != pool:
                        continue
                    make, how = METHODS[m]
                    data = Xc6 if m.startswith("C6") else X
                    parts = [(te, tr)] if how == "all" else []
                    if how == "regime":
                        for g in (-1.0, 0.0, 1.0):
                            te_g, tr_g = te & (regime == g), tr & (regime == g)
                            if te_g.any():
                                parts.append((te_g, tr_g if tr_g.sum() >= MIN_REGIME else tr))
                    for te_p, tr_p in parts:
                        yy = rng.permutation(y[tr_p]) if sh else y[tr_p]
                        model = make().fit(data[tr_p], yy)
                        btr = 1 - model.predict_proba(data[tr_p])[:, 1]
                        bad[(m, p, sh)][te_p] = 1 - model.predict_proba(data[te_p])[:, 1]
                        for v in VETOES:
                            thr[(m, p, sh, v)][te_p] = np.percentile(btr, 100 - v)
                if pool == "all":
                    sd = R[tr].std()
                    canary[te] = P.boosting().fit(np.c_[X[tr], R[tr] + rng.normal(0, sd, tr.sum())], y[tr]).predict_proba(
                        np.c_[X[te], R[te] + rng.normal(0, sd, te.sum())])[:, 1]
        say(f"  {name:12} train {int(train.sum()):5}  test {int(test.sum()):4}  ({time.time() - started:.0f} s)")
    tested = window != ""
    for k, v in bad.items():
        assert not np.isnan(v[tested]).any(), k
    say("\nC3, the canary's AUC (must be far above 0.5): " + ", ".join(
        f"{w} {E.auc(canary[window == w], y[window == w]):.3f}" for w in WINDOWS))
    say("C2, the shuffled labels' AUC (about 0.5): " + ", ".join(
        f"{w} {E.auc(-bad[('A1:M1 logistic', 'all', True)][window == w], y[window == w]):.3f}" for w in WINDOWS))

    skips = {}
    for (m, p, sh), b in bad.items():
        for v in VETOES:
            skips[(m, p, sh, v)] = b > thr[(m, p, sh, v)]
    rules = {"A3a against the coin's regime": with_coin == -1, "A3b against BTC's regime": with_btc == -1,
             "A3c against both": (with_coin == -1) & (with_btc == -1)}
    results = {}
    for key, skip in [*skips.items(), *((("rule", r, False, 0), sk) for r, sk in rules.items())]:
        for c in COINS:
            rep = {w: E.skip_report(R[(coin == c) & (window == w)], sl[(coin == c) & (window == w)],
                                    straight[(coin == c) & (window == w)], EX[(coin == c) & (window == w)],
                                    skip[(coin == c) & (window == w)]) for w in WINDOWS}
            h = (coin == c) & ((window == "T1") | (window == "T2"))
            rep["p_hist"] = E.hyper_sf(int(h.sum()), int(sl[h].sum()), int(skip[h].sum()), int((sl & skip)[h].sum()))
            rep["pass"] = all(rep[w]["ok"] for w in WINDOWS) and rep["p_hist"] < 0.05
            results[(*key, c)] = rep

    def block(rep: dict) -> None:
        for w in WINDOWS:
            q = rep[w]
            a, kp, sk = q["all"], q["kept"], q["skipped"]
            if not q["k"]:
                say(f"      {w:3} skipped none")
                continue
            say(f"      {w:3} skip {q['k']:3}/{q['n']:4}: SL {sk['sl'] / sk['n']:4.0%} vs kept {kp['sl'] / max(kp['n'], 1):4.0%}"
                f" | SL avoided {q['sl_skipped']:3}/{q['sl_total']:3}, straight {q['straight_skipped']:3}/{q['straight_total']:3},"
                f" winners lost {q['winners_lost']:3} | won kept {kp['win']:5.1%} vs {a['win']:5.1%}"
                f" | R skip {sk['avg']:+.3f} kept {kp['avg']:+.3f} | net {a['net']:+6.1f} -> {kp['net']:+6.1f}R"
                f" PF {a['pf']:.2f} -> {kp['pf']:.2f} DD {a['dd']:4.1f} -> {kp['dd']:4.1f}R {'ok' if q['ok'] else '--'}")

    for c in COINS:
        say(f"\n{'=' * 118}\n{c}\n{'=' * 118}")
        for w in WINDOWS:
            i = (coin == c) & (window == w)
            say(f"  {w:3} v4: " + E.line(E.stats(R[i], sl[i], straight[i], EX[i])))
        for r in rules:
            rep = results[("rule", r, False, 0, c)]
            say(f"  {r}: {'PASS' if rep['pass'] else 'fail'} (p T1+T2 {rep['p_hist']:.3f})")
            block(rep)
        for m in METHODS:
            for p in pools:
                aucs = " ".join(f"{w} {E.auc(-bad[(m, p, False)][(coin == c) & (window == w)], y[(coin == c) & (window == w)]):.3f}"
                                for w in WINDOWS)
                say(f"  {m} [{p}]  AUC (win): {aucs}")
                for v in VETOES:
                    rep = results[(m, p, False, v, c)]
                    say(f"    skip worst {v}%: {'PASS' if rep['pass'] else 'fail'} (p T1+T2 {rep['p_hist']:.3f})")
                    block(rep)

    say(f"\n{'=' * 118}\nPASS COUNTS (per coin, the rule of the plan)\n{'=' * 118}")
    for fam in ("A1", "A2", "C6"):
        real = [k for k in results if k[0].startswith(fam) and not k[2]]
        shuf = [k for k in results if k[0].startswith(fam) and k[2]]
        say(f"  {fam}: {sum(results[k]['pass'] for k in real)} of {len(real)}"
            + (f"; shuffled labels {sum(results[k]['pass'] for k in shuf)} of {len(shuf)}" if shuf else "")
            + "".join(f"\n     passes: {k[0]} [{k[1]}] skip {k[3]}% on {k[4]}" for k in real if results[k]["pass"]))
        for w in WINDOWS:
            say(f"     {w:3}: skipped worse on SL and R in {sum(results[k][w]['ok'] for k in real)} of {len(real)}"
                + (f" (shuffled {sum(results[k][w]['ok'] for k in shuf)} of {len(shuf)})" if shuf else ""))
    rk = [k for k in results if k[0] == "rule"]
    say(f"  A3 rules: {sum(results[k]['pass'] for k in rk)} of {len(rk)}"
        + "".join(f"\n     passes: {k[1]} on {k[4]}" for k in rk if results[k]["pass"]))

    with (ROOT / "data/research/ml/trend_skips.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        keys = [k for k in skips if not k[2]]
        wr.writerow(["row", "window", *[f"{m}|{p}|{v}" for m, p, _, v in keys], *[f"{r}|rule|0" for r in rules]])
        for i in np.flatnonzero(tested):
            wr.writerow([i, window[i], *[int(skips[k][i]) for k in keys], *[int(rules[r][i]) for r in rules]])
    say(f"\n({time.time() - started:.0f} s)")
    (ROOT / "data/research/ml/trend_2026-12-03.txt").write_text(OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
