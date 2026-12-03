"""Step 2 of research/notes/2026-12-03-ml-win-probability-plan.md: walk-forward training and prediction. Runs in the
research venv (scikit-learn is never installed into the agent's .venv):

    data\\research\\mlvenv\\Scripts\\python research\\tools\\ml_walkforward.py

Reads data/research/ml/features.csv, writes data/research/ml/predictions.csv and prints the skill checks."""

from __future__ import annotations

import csv
import ctypes
import sys
import time
from calendar import timegm
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[2]
DAY = 86_400_000
EMBARGO = 3 * DAY
AUG = 1785542400000
FEATURES = ["side", "is_xrp", "is_sol", "stop_pct", "target_r", "hour_sin", "hour_cos", "weekend",
            "ret_1h", "ret_4h", "ret_24h", "ret_72h", "vol_24h", "volume_ratio", "rsi15", "zl4_trend", "zl4_dist",
            "d_er10", "d_chop14", "d_adx14", "d_p20", "d_zl_trend", "btc_12h", "btc_72h", "fear_greed",
            "last10_won", "last10_r"]  # quality_a left out (check C5, see the plan's deviation note)


def ms(y: int, m: int) -> int:
    return timegm((y, m, 1, 0, 0, 0)) * 1000


def models():
    return {
        "M1 logistic": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=5000)),
        "M2 boosting": lambda: HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                              min_samples_leaf=50, l2_regularization=1.0,
                                                              early_stopping=False, random_state=0),
    }


def auc_ci(y: np.ndarray, p: np.ndarray, rng: np.random.Generator, n: int = 1000) -> tuple[float, float, float]:
    base = roc_auc_score(y, p)
    boots = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            boots.append(roc_auc_score(y[i], p[i]))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return base, lo, hi


def main() -> None:
    started = time.time()
    rows = list(csv.DictReader((ROOT / "data/research/ml/features.csv").open(encoding="utf-8")))
    X = np.array([[float(r[f]) for f in FEATURES] for r in rows])
    y = np.array([int(r["y"]) for r in rows])
    R = np.array([float(r["r"]) for r in rows])
    T = np.array([int(r["T"]) for r in rows], dtype=np.int64)
    EX = np.array([int(r["X"]) for r in rows], dtype=np.int64)
    src = np.array([r["src"] for r in rows])
    assert ((y == 1) == (R > 0)).all()
    blocks, s = [], ms(2023, 10)
    while s < AUG:
        y_, m_ = time.gmtime(s / 1000).tm_year, time.gmtime(s / 1000).tm_mon
        e = min(ms(y_ + (m_ + 2) // 12, (m_ + 2) % 12 + 1), AUG)
        blocks.append((f"hist {time.strftime('%Y-%m', time.gmtime(s / 1000))}", (src == "hist") & (T >= s) & (T < e),
                       (src == "hist") & (EX < s - EMBARGO)))
        s = e
    blocks.append(("agent since 1 Aug", src == "fwd", (src == "hist") & (EX < AUG - EMBARGO)))
    window = np.full(len(rows), "", dtype=object)
    window[(src == "hist") & (T >= ms(2023, 10)) & (T < ms(2024, 10))] = "T1"
    window[(src == "hist") & (T >= ms(2024, 10)) & (T < AUG)] = "T2"
    window[src == "fwd"] = "Fwd"
    preds = {k: np.full(len(rows), np.nan) for k in
             ["p_m1", "p_m2", "shuf_m1", "shuf_m2", "canary_m2", "q30_m1", "q33_m1", "q67_m1", "q30_m2", "q33_m2", "q67_m2"]}
    rng = np.random.default_rng(20261203)
    print(f"{len(rows)} trades, {len(FEATURES)} features; {len(blocks)} test blocks")
    for name, test, train in blocks:
        # The embargo and the split, checked: every training trade closed 3 days before the block's first entry.
        assert not (test & train).any()
        assert EX[train].max() < T[test].min() - EMBARGO + 1
        for key, make in models().items():
            tag = "m1" if key.startswith("M1") else "m2"
            model = make().fit(X[train], y[train])
            preds[f"p_{tag}"][test] = model.predict_proba(X[test])[:, 1]
            p_train = model.predict_proba(X[train])[:, 1]
            for q in (30, 33, 67):
                preds[f"q{q}_{tag}"][test] = np.percentile(p_train, q)
            shuffled = make().fit(X[train], rng.permutation(y[train]))  # C2: labels shuffled inside the training set
            preds[f"shuf_{tag}"][test] = shuffled.predict_proba(X[test])[:, 1]
            if tag == "m2":  # C3: a canary feature that holds the trade's own result plus noise
                noise_sd = R[train].std()
                canary_train = np.c_[X[train], R[train] + rng.normal(0, noise_sd, train.sum())]
                canary_test = np.c_[X[test], R[test] + rng.normal(0, noise_sd, test.sum())]
                preds["canary_m2"][test] = make().fit(canary_train, y[train]).predict_proba(canary_test)[:, 1]
        print(f"  {name:18} train {int(train.sum()):5}  test {int(test.sum()):4}  win rate train {y[train].mean():.1%}"
              f" test {y[test].mean():.1%}")
    tested = window != ""
    assert not np.isnan(preds["p_m1"][tested]).any() and not np.isnan(preds["p_m2"][tested]).any()
    print("\nSkill: out-of-sample AUC with the bootstrap 95% range (0.50 = a coin flip)")
    for w in ("T1", "T2", "Fwd"):
        i = window == w
        line = [f"{w:3} n {int(i.sum()):4} won {y[i].mean():.1%}"]
        for key in ("p_m1", "p_m2", "shuf_m1", "shuf_m2", "canary_m2"):
            a, lo, hi = auc_ci(y[i], preds[key][i], rng)
            line.append(f"{key} {a:.3f} [{lo:.3f}-{hi:.3f}]")
        print("  " + " | ".join(line))
    print("\nCalibration, all tested trades: predicted win chance in tenths vs the actual share won")
    for key in ("p_m1", "p_m2"):
        p = preds[key][tested]
        yy = y[tested]
        edges = np.percentile(p, np.linspace(0, 100, 11))
        cells = []
        for a, b in zip(edges[:-1], edges[1:]):
            m = (p >= a) & (p <= b)
            cells.append(f"{p[m].mean():.2f}->{yy[m].mean():.2f}")
        print(f"  {key}: " + "  ".join(cells))
    model = models()["M1 logistic"]().fit(X[src == "hist"], y[src == "hist"])
    coefs = model[-1].coef_[0]
    order = np.argsort(-np.abs(coefs))
    print("\nM1 trained on all the history, standardized weights (largest first; for reading only):")
    print("  " + ", ".join(f"{FEATURES[k]} {coefs[k]:+.3f}" for k in order[:12]))
    with (ROOT / "data/research/ml/predictions.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["row", "window", *preds])
        for i in np.nonzero(tested)[0]:
            w.writerow([i, window[i], *[f"{preds[k][i]:.6f}" for k in preds]])
    print(f"\n({time.time() - started:.0f} s)")


if __name__ == "__main__":
    sys.exit(main())
