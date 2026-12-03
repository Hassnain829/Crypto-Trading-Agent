"""Tasks 1 and 3 of research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md: models on v4's trades judged per coin
on accuracy and SL trades (Task 1: M1-M3 learn win / loss), and models trained on the SL trades (Task 3: S1 SL trades
only, S2 similar past trades, S3 straight-to-SL as the label). Runs in the research venv:

    data\\research\\mlvenv\\Scripts\\python research\\tools\\ml_coin_sl.py

Reads data/research/ml/features.csv; writes data/research/ml/coin_sl_skips.csv (the skip flags, for the account step)
and data/research/ml/coin_sl_2026-12-03.txt."""

from __future__ import annotations

import csv
import ctypes
import io
import sys
import time
from calendar import timegm
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import NearestNeighbors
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
VETOES = (20, 30)
FEATURES = ["side", "is_xrp", "is_sol", "stop_pct", "target_r", "hour_sin", "hour_cos", "weekend",
            "ret_1h", "ret_4h", "ret_24h", "ret_72h", "vol_24h", "volume_ratio", "rsi15", "zl4_trend", "zl4_dist",
            "d_er10", "d_chop14", "d_adx14", "d_p20", "d_zl_trend", "btc_12h", "btc_72h", "fear_greed",
            "last10_won", "last10_r"]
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


def logistic():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=5000))


def boosting():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=50,
                                          l2_regularization=1.0, early_stopping=False, random_state=0)


def forest():
    return RandomForestClassifier(n_estimators=500, min_samples_leaf=30, max_features="sqrt", random_state=0, n_jobs=1)


def classifier(make, label: str):
    """A method that learns `label` and scores badness: 1 - P(win) for the win label, P(label) otherwise."""
    def run(Xtr, lab, Xte, rng):
        yy = lab[label] if rng is None else rng.permutation(lab[label])
        m = make().fit(Xtr, yy)
        ptr, pte = m.predict_proba(Xtr)[:, 1], m.predict_proba(Xte)[:, 1]
        return (1 - ptr, 1 - pte) if label == "win" else (ptr, pte)
    return run


def sl_only(Xtr, lab, Xte, rng):
    """S1: an Isolation Forest fitted only on the training SL trades; badness = how typical a trade is of them."""
    sl = lab["sl"]
    pick = np.flatnonzero(sl) if rng is None else rng.choice(len(sl), int(sl.sum()), replace=False)
    m = make_pipeline(StandardScaler(), IsolationForest(n_estimators=300, random_state=0)).fit(Xtr[pick])
    return m.score_samples(Xtr), m.score_samples(Xte)


def neighbours(Xtr, lab, Xte, rng):
    """S2: the SL share of the 50 most similar training trades (the training trades themselves leave themselves out)."""
    sl = (lab["sl"] if rng is None else rng.permutation(lab["sl"])).astype(float)
    sc = StandardScaler().fit(Xtr)
    ztr, zte = sc.transform(Xtr), sc.transform(Xte)
    nn = NearestNeighbors(n_neighbors=51).fit(ztr)
    _, itr = nn.kneighbors(ztr, 51)
    own = np.arange(len(ztr))[:, None]
    bad_tr = np.empty(len(ztr))
    for i in range(len(ztr)):
        row = itr[i][itr[i] != own[i, 0]][:50]
        bad_tr[i] = sl[row].mean()
    _, ite = nn.kneighbors(zte, 50)
    return bad_tr, sl[ite].mean(axis=1)


METHODS = {
    "T1:M1 logistic": classifier(logistic, "win"),
    "T1:M2 boosting": classifier(boosting, "win"),
    "T1:M3 forest": classifier(forest, "win"),
    "T3:S1 SL-only": sl_only,
    "T3:S2 neighbours": neighbours,
    "T3:S3-M1 straight": classifier(logistic, "straight"),
    "T3:S3-M2 straight": classifier(boosting, "straight"),
}


def main() -> None:
    started = time.time()
    rows = list(csv.DictReader((ROOT / "data/research/ml/features.csv").open(encoding="utf-8")))
    X = np.array([[float(r[f]) for f in FEATURES] for r in rows])
    R = np.array([float(r["r"]) for r in rows])
    y = np.array([int(r["y"]) for r in rows])
    T = np.array([int(r["T"]) for r in rows], dtype=np.int64)
    EX = np.array([int(r["X"]) for r in rows], dtype=np.int64)
    src = np.array([r["src"] for r in rows])
    coin = np.array([r["coin"] for r in rows])
    ex = np.array([r["exit"] for r in rows])
    mfe = np.array([float(r["mfe"]) for r in rows])
    sl = ex == "stop"
    straight = sl & (mfe < 0.5)
    assert ((y == 1) == (R > 0)).all()
    assert not (src == "hist")[T >= AUG].any(), "history trades after 1 Aug must be left out"
    lab_all = {"win": y, "sl": sl.astype(int), "straight": straight.astype(int)}

    window = np.full(len(rows), "", dtype=object)
    window[(src == "hist") & (T >= ms(2023, 10)) & (T < ms(2024, 10))] = "T1"
    window[(src == "hist") & (T >= ms(2024, 10)) & (T < AUG)] = "T2"
    window[src == "fwd"] = "Fwd"

    blocks, s = [], ms(2023, 10)
    while s < AUG:
        e = min(next_month(s, 3), AUG)
        blocks.append((time.strftime("hist %Y-%m", time.gmtime(s / 1000)), (src == "hist") & (T >= s) & (T < e),
                       (src == "hist") & (EX < s - EMBARGO)))
        s = e
    s = AUG
    while s <= T.max():
        e = next_month(s)
        if ((src == "fwd") & (T >= s) & (T < e)).any():
            blocks.append((time.strftime("agent %Y-%m", time.gmtime(s / 1000)), (src == "fwd") & (T >= s) & (T < e),
                           EX < s - EMBARGO))
        s = e

    say(f"{len(rows)} trades, {len(FEATURES)} features, {len(blocks)} test blocks;"
        f" straight-to-SL = a stop without +0.5R first ({straight.sum()} of {sl.sum()} SL trades)")
    say("\nC1, v4 per coin and window (the trades every model is judged on):")
    for c in COINS:
        for w in WINDOWS:
            i = (coin == c) & (window == w)
            say(f"  {c} {w:3} " + E.line(E.stats(R[i], sl[i], straight[i], EX[i])))

    pools = ("all", "coin")
    bad = {(m, p, sh): np.full(len(rows), np.nan) for m in METHODS for p in pools for sh in (False, True)}
    thr = {(m, p, sh, v): np.full(len(rows), np.nan) for m in METHODS for p in pools for sh in (False, True)
           for v in VETOES}
    canary = np.full(len(rows), np.nan)
    rng = np.random.default_rng(20261203)
    for name, test, train in blocks:
        assert not (test & train).any()
        assert EX[train].max() < T[test].min() - EMBARGO + 1, "the embargo"
        assert (T[train] < T[test].min()).all()
        for pool in pools:
            groups = [(test, train)] if pool == "all" else [(test & (coin == c), train & (coin == c)) for c in COINS]
            for te, tr in groups:
                if not te.any():
                    continue
                lab = {k: v[tr] for k, v in lab_all.items()}
                for m, fn in METHODS.items():
                    for sh in (False, True):
                        btr, bte = fn(X[tr], lab, X[te], rng if sh else None)
                        bad[(m, pool, sh)][te] = bte
                        for v in VETOES:
                            thr[(m, pool, sh, v)][te] = np.percentile(btr, 100 - v)
                if pool == "all":  # C3: the canary, the trade's own R plus noise as one more feature
                    sd = R[tr].std()
                    ca_tr = np.c_[X[tr], R[tr] + rng.normal(0, sd, tr.sum())]
                    ca_te = np.c_[X[te], R[te] + rng.normal(0, sd, te.sum())]
                    canary[te] = boosting().fit(ca_tr, y[tr]).predict_proba(ca_te)[:, 1]
        say(f"  {name:12} train {int(train.sum()):5}  test {int(test.sum()):4}  ({time.time() - started:.0f} s)")
    tested = window != ""
    for k, v in bad.items():
        assert not np.isnan(v[tested]).any(), k

    say("\nC3, the canary's AUC (must be far above 0.5): " + ", ".join(
        f"{w} {E.auc(canary[window == w], y[window == w]):.3f}" for w in WINDOWS))

    results = {}
    for (m, pool, sh), b in bad.items():
        for v in VETOES:
            skip = b > thr[(m, pool, sh, v)]
            for c in COINS:
                rep = {}
                for w in WINDOWS:
                    i = (coin == c) & (window == w)
                    rep[w] = E.skip_report(R[i], sl[i], straight[i], EX[i], skip[i])
                h = (coin == c) & ((window == "T1") | (window == "T2"))
                p_hist = E.hyper_sf(int(h.sum()), int(sl[h].sum()), int(skip[h].sum()), int((sl & skip)[h].sum()))
                rep["p_hist"] = p_hist
                rep["pass"] = all(rep[w]["ok"] for w in WINDOWS) and p_hist < 0.05
                results[(m, pool, sh, v, c)] = rep

    label_of = {"T1": lambda: y, "T3:S1": lambda: sl, "T3:S2": lambda: sl, "T3:S3": lambda: straight}
    for task in ("T1", "T3"):
        say(f"\n{'=' * 118}\nTASK {task[1]}: " + ("models on v4's trades, label win / loss" if task == "T1" else
                                               "models trained on the SL trades") + "\n" + "=" * 118)
        for c in COINS:
            say(f"\n--- {c} ---")
            for w in WINDOWS:
                i = (coin == c) & (window == w)
                say(f"  {w:3} v4: " + E.line(E.stats(R[i], sl[i], straight[i], EX[i])))
            for m in METHODS:
                if not m.startswith(task):
                    continue
                key = next(k for k in label_of if m.startswith(k))
                target = label_of[key]()
                for pool in pools:
                    score = -bad[(m, pool, False)] if task == "T1" else bad[(m, pool, False)]
                    aucs = " ".join(f"{w} {E.auc(score[(coin == c) & (window == w)], target[(coin == c) & (window == w)]):.3f}"
                                    for w in WINDOWS)
                    say(f"  {m[3:]} [{pool}]  AUC ({'win' if task == 'T1' else 'SL' if key != 'T3:S3' else 'straight'}): {aucs}")
                    for v in VETOES:
                        rep = results[(m, pool, False, v, c)]
                        say(f"    skip worst {v}%: {'PASS' if rep['pass'] else 'fail'} (p T1+T2 {rep['p_hist']:.3f})")
                        for w in WINDOWS:
                            q = rep[w]
                            a, kp, sk = q["all"], q["kept"], q["skipped"]
                            if not q["k"]:
                                say(f"      {w:3} skipped none")
                                continue
                            say(f"      {w:3} skip {q['k']:3}/{q['n']:4}: SL {sk['sl'] / sk['n']:4.0%} vs kept {kp['sl'] / max(kp['n'], 1):4.0%}"
                                f" (all {a['sl'] / a['n']:4.0%}) | SL avoided {q['sl_skipped']:3}/{q['sl_total']:3}, straight"
                                f" {q['straight_skipped']:3}/{q['straight_total']:3}, winners lost {q['winners_lost']:3}"
                                f" | won kept {kp['win']:5.1%} vs {a['win']:5.1%} | R skip {sk['avg']:+.3f} kept {kp['avg']:+.3f}"
                                f" | net {a['net']:+6.1f} -> {kp['net']:+6.1f}R PF {a['pf']:.2f} -> {kp['pf']:.2f}"
                                f" DD {a['dd']:4.1f} -> {kp['dd']:4.1f}R {'ok' if q['ok'] else '--'}")
        real = [k for k in results if k[0].startswith(task) and not k[2]]
        shuf = [k for k in results if k[0].startswith(task) and k[2]]
        say(f"\nTASK {task[1]} PASS COUNT: {sum(results[k]['pass'] for k in real)} of {len(real)} combinations;"
            f" with shuffled training labels {sum(results[k]['pass'] for k in shuf)} of {len(shuf)} (the chance level)")
        for k in real:
            if results[k]["pass"]:
                say(f"  passes: {k[0][3:]} [{k[1]}] skip {k[3]}% on {k[4]}")
        # how often each window's condition held, real vs shuffled
        for w in WINDOWS:
            a = sum(results[k][w]["ok"] for k in real)
            b = sum(results[k][w]["ok"] for k in shuf)
            say(f"  {w:3}: skipped worse on SL and R in {a} of {len(real)} (shuffled {b} of {len(shuf)})")

    with (ROOT / "data/research/ml/coin_sl_skips.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        cols = [(m, p, v) for m in METHODS for p in pools for v in VETOES]
        wr.writerow(["row", "window", *[f"{m}|{p}|{v}" for m, p, v in cols]])
        for i in np.flatnonzero(tested):
            wr.writerow([i, window[i], *[int(bad[(m, p, False)][i] > thr[(m, p, False, v)][i]) for m, p, v in cols]])
    say(f"\n({time.time() - started:.0f} s)")
    (ROOT / "data/research/ml/coin_sl_2026-12-03.txt").write_text(OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
