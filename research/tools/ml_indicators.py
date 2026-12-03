"""Task 2 of research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md: models that learn from the indicators' own
track records and state decide on (B1) every Q-Trend arrow traded at once and (B2) v4's confirmed signals. Runs in the
research venv:

    data\\research\\mlvenv\\Scripts\\python research\\tools\\ml_indicators.py

Reads data/research/ml/ind_b1.csv and ind_b2.csv (ml_indicator_data.py); writes
data/research/ml/indicators_2026-12-03.txt."""

from __future__ import annotations

import csv
import ctypes
import io
import sys
import time
from calendar import timegm
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "tools"))
import ml_eval as E  # noqa: E402

DAY = 86_400_000
EMBARGO = 3 * DAY
AUG = 1785542400000
COINS = ("XRP", "SOL", "ETH")
WINDOWS = ("T1", "T2", "Fwd")
BASE = ["side", "is_xrp", "is_sol", "tr_qt", "tr_qt_side", "tr_kl", "tr_kl_side", "tr_sq", "tr_sq_side", "tr_zl",
        "tr_zl_side", "tr_qt_trade", "tr_qt_trade_side", "kl_sign", "kl_size", "sq_mom", "sq_on", "zl_trend", "zl_dist",
        "qt_strong", "qt_line", "vol_trig", "vol_1h", "vol_4h", "stop_pct"]
FEATURES = {"B1": BASE, "B2": BASE + ["tr_conf", "tr_conf_side"]}
OUT = io.StringIO()


def say(text: str = "") -> None:
    print(text, flush=True)
    OUT.write(text + "\n")


def ms(y: int, m: int) -> int:
    return timegm((y, m, 1, 0, 0, 0)) * 1000


def next_month(t: int, k: int = 1) -> int:
    g = time.gmtime(t / 1000)
    m = g.tm_mon - 1 + k
    return ms(g.tm_year + m // 12, m % 12 + 1)


MODELS = {
    "M1 logistic": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=5000)),
    "M2 boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                          min_samples_leaf=50, l2_regularization=1.0,
                                                          early_stopping=False, random_state=0),
}


def population(name: str) -> None:
    started = time.time()
    feats = FEATURES[name]
    rows = list(csv.DictReader((ROOT / f"data/research/ml/ind_{name.lower()}.csv").open(encoding="utf-8")))
    full = [r for r in rows if all(r[f] not in ("", "nan") for f in feats)]
    say(f"\n{'=' * 118}\nTASK 2 {name}: " + ("every Q-Trend arrow traded at once" if name == "B1" else
                                            "v4's confirmed signals (Klinger volume + candle), taken or not")
        + f"\n{'=' * 118}\n{len(rows)} rows, {len(full)} with every feature (dropped by window: "
        + ", ".join(f"{w} {sum(r['window'] == w for r in rows) - sum(r['window'] == w for r in full)}"
                    for w in ("train", *WINDOWS)) + ")")
    X = np.array([[float(r[f]) for f in feats] for r in full])
    R = np.array([float(r["r"]) for r in full])
    y = np.array([int(r["y"]) for r in full])
    D = np.array([int(r["D"]) for r in full], dtype=np.int64)
    EX = np.array([int(r["X"]) for r in full], dtype=np.int64)
    coin = np.array([r["coin"] for r in full])
    window = np.array([r["window"] for r in full], dtype=object)
    v4 = np.array([int(r["v4"]) for r in full]).astype(bool)
    ex = np.array([r["exit"] for r in full])
    sl = ex == "stop"
    straight = sl & (np.array([float(r["mfe"]) for r in full]) < 0.5)
    assert ((y == 1) == (R > 0)).all() and np.isfinite(X).all()

    blocks, s = [], ms(2023, 10)
    while s < AUG:
        e = min(next_month(s, 3), AUG)
        blocks.append((time.strftime("%Y-%m", time.gmtime(s / 1000)), (D >= s) & (D < e), EX < s - EMBARGO))
        s = e
    s = AUG
    while s <= D.max():
        e = next_month(s)
        blocks.append((time.strftime("%Y-%m", time.gmtime(s / 1000)), (D >= s) & (D < e), EX < s - EMBARGO))
        s = e
    pools = ("all", "coin")
    p = {(m, pl, sh): np.full(len(full), np.nan) for m in MODELS for pl in pools for sh in (False, True)}
    q = {(m, pl, sh, k): np.full(len(full), np.nan) for m in MODELS for pl in pools for sh in (False, True)
         for k in (30, 50, 70)}
    canary = np.full(len(full), np.nan)
    rng = np.random.default_rng(20261203)
    for bname, test, train in blocks:
        if not test.any():
            continue
        assert not (test & train).any() and EX[train].max() < D[test].min() - EMBARGO + 1, "the embargo"
        for pl in pools:
            groups = [(test, train)] if pl == "all" else [(test & (coin == c), train & (coin == c)) for c in COINS]
            for te, tr in groups:
                if not te.any():
                    continue
                for m, make in MODELS.items():
                    for sh in (False, True):
                        model = make().fit(X[tr], rng.permutation(y[tr]) if sh else y[tr])
                        p[(m, pl, sh)][te] = model.predict_proba(X[te])[:, 1]
                        ptr = model.predict_proba(X[tr])[:, 1]
                        for k in (30, 50, 70):
                            q[(m, pl, sh, k)][te] = np.percentile(ptr, k)
                if pl == "all":
                    sd = R[tr].std()
                    canary[te] = MODELS["M2 boosting"]().fit(
                        np.c_[X[tr], R[tr] + rng.normal(0, sd, tr.sum())], y[tr]).predict_proba(
                        np.c_[X[te], R[te] + rng.normal(0, sd, te.sum())])[:, 1]
        say(f"  block {bname}  train {int(train.sum()):5}  test {int(test.sum()):5}  ({time.time() - started:.0f} s)")
    tested = np.isin(window, WINDOWS)
    for k, v in p.items():
        assert not np.isnan(v[tested]).any(), k
    say("C3, the canary's AUC (must be far above 0.5): " + ", ".join(
        f"{w} {E.auc(canary[window == w], y[window == w]):.3f}" for w in WINDOWS))
    say("C2, the shuffled labels' AUC (about 0.5): " + ", ".join(
        f"{w} {E.auc(p[('M1 logistic', 'all', True)][window == w], y[window == w]):.3f}" for w in WINDOWS))

    results = {}
    for (m, pl, sh), pr in p.items():
        for c in COINS:
            rep = {"alone30": {}, "alone50": {}, "veto30": {}}
            for w in WINDOWS:
                i = (coin == c) & (window == w)
                v4w = i & v4
                for k, key in ((70, "alone30"), (50, "alone50")):
                    pick = i & (pr >= q[(m, pl, sh, k)])
                    sp, sv = E.stats(R[pick], sl[pick], straight[pick], EX[pick]), E.stats(R[v4w], sl[v4w], straight[v4w], EX[v4w])
                    rep[key][w] = {"pick": sp, "v4": sv, "ok": bool(sp["n"] and sv["n"] and sp["win"] > sv["win"]
                                                                   and sp["avg"] > sv["avg"])}
                skip = (pr < q[(m, pl, sh, 30)])[v4w]
                rep["veto30"][w] = E.skip_report(R[v4w], sl[v4w], straight[v4w], EX[v4w], skip)
            h = (coin == c) & np.isin(window, ("T1", "T2")) & v4
            skip_h = (pr < q[(m, pl, sh, 30)])[h]
            rep["veto30"]["p_hist"] = E.hyper_sf(int(h.sum()), int(sl[h].sum()), int(skip_h.sum()), int(sl[h][skip_h].sum()))
            rep["veto30"]["pass"] = all(rep["veto30"][w]["ok"] for w in WINDOWS) and rep["veto30"]["p_hist"] < 0.05
            for key in ("alone30", "alone50"):
                rep[key]["pass"] = all(rep[key][w]["ok"] for w in WINDOWS)
            results[(m, pl, sh, c)] = rep

    for c in COINS:
        say(f"\n--- {name} {c} ---")
        for w in WINDOWS:
            i = (coin == c) & (window == w)
            say(f"  {w:3} every row:   " + E.line(E.stats(R[i], sl[i], straight[i], EX[i])))
            say(f"  {w:3} v4's choice: " + E.line(E.stats(R[i & v4], sl[i & v4], straight[i & v4], EX[i & v4])))
        for m in MODELS:
            for pl in pools:
                pr = p[(m, pl, False)]
                rep = results[(m, pl, False, c)]
                say(f"  {m} [{pl}]  AUC (win): " + " ".join(
                    f"{w} {E.auc(pr[(coin == c) & (window == w)], y[(coin == c) & (window == w)]):.3f}" for w in WINDOWS))
                for key, label in (("alone30", "model alone, best 30%"), ("alone50", "model alone, best 50%")):
                    say(f"    {label}: {'PASS' if rep[key]['pass'] else 'fail'} (must beat v4's choice on win rate AND R)")
                    for w in WINDOWS:
                        say(f"      {w:3} {E.line(rep[key][w]['pick'])}  {'ok' if rep[key][w]['ok'] else '--'}")
                vr = rep["veto30"]
                say(f"    v4 minus the model's worst 30%: {'PASS' if vr['pass'] else 'fail'} (p T1+T2 {vr['p_hist']:.3f})")
                for w in WINDOWS:
                    z = vr[w]
                    a, kp, sk = z["all"], z["kept"], z["skipped"]
                    if not z["k"]:
                        say(f"      {w:3} skipped none")
                        continue
                    say(f"      {w:3} skip {z['k']:3}/{z['n']:4}: SL {sk['sl'] / sk['n']:4.0%} vs kept {kp['sl'] / max(kp['n'], 1):4.0%}"
                        f" | SL avoided {z['sl_skipped']:3}/{z['sl_total']:3}, straight {z['straight_skipped']:3}/{z['straight_total']:3},"
                        f" winners lost {z['winners_lost']:3} | won kept {kp['win']:5.1%} vs {a['win']:5.1%}"
                        f" | R skip {sk['avg']:+.3f} kept {kp['avg']:+.3f} | net {a['net']:+6.1f} -> {kp['net']:+6.1f}R"
                        f" PF {a['pf']:.2f} -> {kp['pf']:.2f} DD {a['dd']:4.1f} -> {kp['dd']:4.1f}R {'ok' if z['ok'] else '--'}")
    for key in ("alone30", "alone50", "veto30"):
        real = [k for k in results if not k[2]]
        shuf = [k for k in results if k[2]]
        say(f"{name} {key} PASS COUNT: {sum(results[k][key]['pass'] for k in real)} of {len(real)};"
            f" shuffled labels {sum(results[k][key]['pass'] for k in shuf)} of {len(shuf)}"
            + "".join(f"\n  passes: {k[0]} [{k[1]}] {k[3]}" for k in real if results[k][key]["pass"]))
    say(f"({time.time() - started:.0f} s)")


def main() -> None:
    for name in ("B1", "B2"):
        population(name)
    (ROOT / "data/research/ml/indicators_2026-12-03.txt").write_text(OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
