"""Task B of research/notes/2026-12-03-ml-trend-and-60-candles-plan.md: per timeframe (1d, 4h, 1h, 15m), models
learn which indicator signals were right on the next 60 candles (B2-B4), and the 15m model's view of each v4 trade's
trigger vetoes the worst 30% (B5, judged on SL trades). Research venv:

    data\\research\\mlvenv\\Scripts\\python research\\tools\\ml_sixty.py

Reads data/research/ml/sixty_<tf>.csv (ml_sixty_data.py) and features_trend.csv; writes
data/research/ml/sixty_2026-12-03.txt."""

from __future__ import annotations

import csv
import ctypes
import io
import sys
import time
from pathlib import Path

import numpy as np

try:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)  # Idle
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "tools"))
import ml_coin_sl as P  # noqa: E402  (models, months)
import ml_eval as E  # noqa: E402

DAY = 86_400_000
EMBARGO = 3 * DAY
AUG = 1785542400000
COINS = ("XRP", "SOL", "ETH")
WINDOWS = ("T1", "T2", "Fwd")
TFS = ("1d", "4h", "1h", "15m")
INDS = ("qt", "kl", "sq", "zl")
FEATURES = ["side", "is_xrp", "is_sol", "is_qt", "is_kl", "is_sq", "is_zl",
            "p_ret", "p_pos", "p_vol", "p_slope", "p_up", "p_volume", "p_dhigh", "p_dlow",
            "kl_sign", "kl_size", "sq_on", "sq_off", "sq_mom", "zl_trend", "zl_dist", "qt_dist",
            "htf_zl", "c_regime", "b_regime", "c_sma200",
            *[f"tr_{k}" for k in INDS], *[f"tr_{k}_side" for k in INDS]]
MODELS = {"M1 logistic": P.logistic, "M2 boosting": P.boosting}
OUT = io.StringIO()


def say(text: str = "") -> None:
    print(text, flush=True)
    OUT.write(text + "\n")


def hyper_right(right: np.ndarray, keep: np.ndarray) -> float:
    """Exact chance that a random choice of as many signals holds at least as many right ones as the kept."""
    return E.hyper_sf(len(right), int(right.sum()), int(keep.sum()), int(right[keep].sum()))


def timeframe(tf: str, bridge: dict) -> dict:
    started = time.time()
    # only the needed columns, row by row: the 15m file as dicts was too big (12-03, the run was reaped for memory)
    with (ROOT / f"data/research/ml/sixty_{tf}.csv").open(encoding="utf-8") as f:
        rd = csv.reader(f)
        at = {h: i for i, h in enumerate(next(rd))}
        fi = [at[k] for k in FEATURES]
        cols = {k: [] for k in ("right", "move", "K", "J", "coin", "ind", "window")}
        Xl = []
        for r in rd:
            Xl.append([float(r[i]) for i in fi])
            for k, v in cols.items():
                v.append(r[at[k]])
    X = np.array(Xl)
    del Xl
    y = np.array(cols["right"], dtype=np.int64)
    move = np.array(cols["move"], dtype=float)
    K = np.array(cols["K"], dtype=np.int64)
    J = np.array(cols["J"], dtype=np.int64)
    coin = np.array(cols["coin"])
    ind = np.array(cols["ind"])
    window = np.array(cols["window"], dtype=object)
    del cols
    rows = range(len(y))  # only its length is used below
    assert np.isfinite(X).all() and (J > K).all()
    say(f"\n{'=' * 118}\nTASK B, {tf}: {len(rows)} judged signals; right overall {y.mean():.1%}\n{'=' * 118}")
    blocks, s = [], P.ms(2023, 10)
    while s < AUG:
        e = min(P.next_month(s, 3), AUG)
        blocks.append((time.strftime("%Y-%m", time.gmtime(s / 1000)), (K >= s) & (K < e), J < s - EMBARGO))
        s = e
    s = AUG
    while s <= K.max():
        e = P.next_month(s)
        if ((K >= s) & (K < e)).any():
            blocks.append((time.strftime("%Y-%m", time.gmtime(s / 1000)), (K >= s) & (K < e), J < s - EMBARGO))
        s = e
    pools = ("all", "coin")
    pred = {(m, p, sh): np.full(len(rows), np.nan) for m in MODELS for p in pools for sh in (False, True)}
    thr50 = {k: np.full(len(rows), np.nan) for k in pred}
    thr30 = {k: np.full(len(rows), np.nan) for k in pred}
    canary = np.full(len(rows), np.nan)
    rng = np.random.default_rng(20261203)
    for name, test, train in blocks:
        assert not (test & train).any() and J[train].max() < K[test].min() - EMBARGO + 1, "the purge"
        for pool in pools:
            groups = [(test, train)] if pool == "all" else [(test & (coin == c), train & (coin == c)) for c in COINS]
            for te, tr in groups:
                if not te.any() or tr.sum() < 50:
                    continue
                for m, make in MODELS.items():
                    for sh in (False, True):
                        model = make().fit(X[tr], rng.permutation(y[tr]) if sh else y[tr])
                        ptr = model.predict_proba(X[tr])[:, 1]
                        pred[(m, pool, sh)][te] = model.predict_proba(X[te])[:, 1]
                        thr50[(m, pool, sh)][te] = np.median(ptr)
                        thr30[(m, pool, sh)][te] = np.percentile(ptr, 30)
                if pool == "all":
                    sd = move[tr].std()
                    canary[te] = P.boosting().fit(np.c_[X[tr], move[tr] + rng.normal(0, sd, tr.sum())], y[tr]).predict_proba(
                        np.c_[X[te], move[te] + rng.normal(0, sd, te.sum())])[:, 1]
        say(f"  block {name}  train {int(train.sum()):6}  test {int(test.sum()):5}  ({time.time() - started:.0f} s)")
    tested = np.isin(window, WINDOWS)
    covered = ~np.isnan(pred[("M1 logistic", "all", False)])
    say(f"  tested signals {int(tested.sum())}, with a prediction {int((tested & covered).sum())}")
    say("  C3 canary AUC: " + ", ".join(f"{w} {E.auc(canary[(window == w) & covered], y[(window == w) & covered]):.3f}"
                                        for w in WINDOWS)
        + " | C2 shuffled AUC: " + ", ".join(
            f"{w} {E.auc(pred[('M1 logistic', 'all', True)][(window == w) & covered], y[(window == w) & covered]):.3f}"
            for w in WINDOWS))

    results = {}
    for key, pr in pred.items():
        for c in COINS:
            rep = {}
            for w in WINDOWS:
                i = (coin == c) & (window == w) & ~np.isnan(pr)
                keep = pr[i] >= thr50[key][i]
                k_r = y[i][keep].mean() if keep.any() else np.nan
                s_r = y[i][~keep].mean() if (~keep).any() else np.nan
                k_m = move[i][keep].mean() if keep.any() else np.nan
                s_m = move[i][~keep].mean() if (~keep).any() else np.nan
                rep[w] = {"n": int(i.sum()), "kept": int(keep.sum()), "all_r": y[i].mean() if i.any() else np.nan,
                          "k_r": k_r, "s_r": s_r, "k_m": k_m, "s_m": s_m, "auc": E.auc(pr[i], y[i]) if i.any() else np.nan,
                          "ok": bool(keep.any() and (~keep).any() and k_r > s_r and k_m > s_m)}
            h = (coin == c) & np.isin(window, ("T1", "T2")) & ~np.isnan(pr)
            rep["p"] = hyper_right(y[h], pr[h] >= thr50[key][h]) if h.any() else 1.0
            rep["pass"] = all(rep[w]["ok"] for w in WINDOWS) and rep["p"] < 0.05
            results[(*key, c)] = rep
    for c in COINS:
        say(f"\n  --- {tf} {c} ---")
        for w in WINDOWS:
            i = (coin == c) & (window == w)
            say(f"    {w:3} all signals: {int(i.sum()):6}, right {y[i].mean():5.1%}, 60-candle move {move[i].mean() * 100:+.2f}%")
        for m in MODELS:
            for p in pools:
                rep = results[(m, p, False, c)]
                say(f"    {m} [{p}]: {'PASS' if rep['pass'] else 'fail'} (p T1+T2 {rep['p']:.3f})")
                for w in WINDOWS:
                    q = rep[w]
                    say(f"      {w:3} AUC {q['auc']:.3f} | kept {q['kept']:5}/{q['n']:5}: right {q['k_r']:5.1%} vs skipped"
                        f" {q['s_r']:5.1%} (all {q['all_r']:5.1%}) | move kept {q['k_m'] * 100:+.2f}% vs skipped"
                        f" {q['s_m'] * 100:+.2f}% {'ok' if q['ok'] else '--'}")
        # per indicator, the boosting model per coin: right among kept vs skipped in each window
        pr = pred[("M2 boosting", "coin", False)]
        for k in INDS:
            parts = []
            for w in WINDOWS:
                i = (coin == c) & (window == w) & (ind == k) & ~np.isnan(pr)
                keep = pr[i] >= thr50[("M2 boosting", "coin", False)][i]
                if keep.any() and (~keep).any():
                    parts.append(f"{w} kept {int(keep.sum()):4} right {y[i][keep].mean():4.0%} vs skipped {y[i][~keep].mean():4.0%}")
                else:
                    parts.append(f"{w} -")
            say(f"      M2 [coin] {k}: " + " | ".join(parts))
    real = [k for k in results if not k[2]]
    shuf = [k for k in results if k[2]]
    say(f"\n  {tf} PASS COUNT: {sum(results[k]['pass'] for k in real)} of {len(real)}; shuffled labels"
        f" {sum(results[k]['pass'] for k in shuf)} of {len(shuf)}"
        + "".join(f"\n    passes: {k[0]} [{k[1]}] {k[3]}" for k in real if results[k]["pass"]))
    for w in WINDOWS:
        say(f"    {w:3}: kept better on right and move in {sum(results[k][w]['ok'] for k in real)} of {len(real)}"
            f" (shuffled {sum(results[k][w]['ok'] for k in shuf)} of {len(shuf)})")
    if tf == "15m":
        bridge.update(pred=pred, thr30=thr30, K=K, coin=coin, ind=ind,
                      side=X[:, FEATURES.index("side")].astype(int))
    return results


def bridge_v4(b: dict) -> None:
    """B5: the 15m model's P(right) for each v4 trade's trigger (the newest 15m Q-Trend arrow on its side at or
    before the entry) vetoes the worst 30%, judged per coin on SL trades with the pass rule of Task A."""
    rows = list(csv.DictReader((ROOT / "data/research/ml/features_trend.csv").open(encoding="utf-8")))
    R = np.array([float(r["r"]) for r in rows])
    T = np.array([int(r["T"]) for r in rows], dtype=np.int64)
    EX = np.array([int(r["X"]) for r in rows], dtype=np.int64)
    side = np.array([int(float(r["side"])) for r in rows])
    coin = np.array([r["coin"] for r in rows])
    src = np.array([r["src"] for r in rows])
    sl = np.array([r["exit"] for r in rows]) == "stop"
    straight = sl & (np.array([float(r["mfe"]) for r in rows]) < 0.5)
    window = np.full(len(rows), "", dtype=object)
    window[(src == "hist") & (T >= P.ms(2023, 10)) & (T < P.ms(2024, 10))] = "T1"
    window[(src == "hist") & (T >= P.ms(2024, 10)) & (T < AUG)] = "T2"
    window[src == "fwd"] = "Fwd"
    qt = np.flatnonzero(b["ind"] == "qt")
    lag = np.full(len(rows), np.nan)
    link = np.full(len(rows), -1)
    for n in range(len(rows)):
        cand = qt[(b["coin"][qt] == coin[n]) & (b["side"][qt] == side[n]) & (b["K"][qt] <= T[n])]
        if len(cand):
            j = cand[np.argmax(b["K"][cand])]
            link[n], lag[n] = j, (T[n] - b["K"][j]) / 60_000
    tested = window != ""
    say(f"\n{'=' * 118}\nB5: the 15m model on v4's own trades (veto the worst 30% of the trigger's P(right))\n{'=' * 118}")
    say(f"  v4 trades in T1/T2/Fwd: {int(tested.sum())}; a Python Q-Trend arrow found for {int((tested & (link >= 0)).sum())};"
        f" minutes from the arrow's close to the entry: median {np.nanmedian(lag[tested]):.0f},"
        f" within 2 h {np.mean(lag[tested] <= 120):.0%}")
    results = {}
    for key, pr in b["pred"].items():
        p = np.where(link >= 0, pr[np.maximum(link, 0)], np.nan)
        t30 = np.where(link >= 0, b["thr30"][key][np.maximum(link, 0)], np.nan)
        skip = ~np.isnan(p) & (p < t30) & (lag <= 120)  # only a trigger within 2 h of the entry counts
        for c in COINS:
            rep = {w: E.skip_report(R[(coin == c) & (window == w)], sl[(coin == c) & (window == w)],
                                    straight[(coin == c) & (window == w)], EX[(coin == c) & (window == w)],
                                    skip[(coin == c) & (window == w)]) for w in WINDOWS}
            h = (coin == c) & np.isin(window, ("T1", "T2"))
            rep["p"] = E.hyper_sf(int(h.sum()), int(sl[h].sum()), int(skip[h].sum()), int((sl & skip)[h].sum()))
            rep["pass"] = all(rep[w]["ok"] for w in WINDOWS) and rep["p"] < 0.05
            results[(*key, c)] = rep
    for c in COINS:
        say(f"\n  --- B5 {c} ---")
        for (m, p, sh, cc), rep in results.items():
            if cc != c or sh:
                continue
            say(f"    {m} [{p}]: {'PASS' if rep['pass'] else 'fail'} (p T1+T2 {rep['p']:.3f})")
            for w in WINDOWS:
                q = rep[w]
                a, kp, sk = q["all"], q["kept"], q["skipped"]
                if not q["k"]:
                    say(f"      {w:3} skipped none")
                    continue
                say(f"      {w:3} skip {q['k']:3}/{q['n']:4}: SL {sk['sl'] / sk['n']:4.0%} vs kept {kp['sl'] / max(kp['n'], 1):4.0%}"
                    f" | SL avoided {q['sl_skipped']:3}/{q['sl_total']:3}, winners lost {q['winners_lost']:3}"
                    f" | won kept {kp['win']:5.1%} vs {a['win']:5.1%} | R skip {sk['avg']:+.3f} kept {kp['avg']:+.3f}"
                    f" | net {a['net']:+6.1f} -> {kp['net']:+6.1f}R {'ok' if q['ok'] else '--'}")
    real = [k for k in results if not k[2]]
    shuf = [k for k in results if k[2]]
    say(f"\n  B5 PASS COUNT: {sum(results[k]['pass'] for k in real)} of {len(real)}; shuffled"
        f" {sum(results[k]['pass'] for k in shuf)} of {len(shuf)}"
        + "".join(f"\n    passes: {k[0]} [{k[1]}] {k[3]}" for k in real if results[k]["pass"]))


def main() -> None:
    started = time.time()
    bridge: dict = {}
    totals = {}
    tfs = tuple(a for a in sys.argv[1:] if a in TFS) or TFS  # e.g. "15m" alone (12-03: the full run was reaped)
    for tf in tfs:
        res = timeframe(tf, bridge)
        totals[tf] = (sum(v["pass"] for k, v in res.items() if not k[2]), sum(1 for k in res if not k[2]),
                      sum(v["pass"] for k, v in res.items() if k[2]))
    if "15m" in tfs:
        bridge_v4(bridge)
    say(f"\nSUMMARY: " + "; ".join(f"{tf} {a} of {n} pass (shuffled {s})" for tf, (a, n, s) in totals.items()))
    say(f"({time.time() - started:.0f} s)")
    (ROOT / f"data/research/ml/sixty_2026-12-03{'_' + '_'.join(tfs) if tfs != TFS else ''}.txt").write_text(
        OUT.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
