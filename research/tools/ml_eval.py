"""Shared measures for research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md (numpy only, so both venvs can use
it): the per-group statistics, the skip report with the pass rule, and the exact random-skip probability."""

from __future__ import annotations

from math import comb

import numpy as np


def stats(r: np.ndarray, sl: np.ndarray, straight: np.ndarray, x: np.ndarray) -> dict:
    """Trades, win rate (R > 0), SL and straight-to-SL counts, R a trade, net R, profit factor and the largest drawdown
    in R (cumulative R in exit order)."""
    n = len(r)
    if n == 0:
        return {"n": 0, "win": float("nan"), "sl": 0, "straight": 0, "avg": float("nan"), "net": 0.0,
                "pf": float("nan"), "dd": 0.0}
    eq = np.r_[0.0, np.cumsum(r[np.argsort(x, kind="stable")])]
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    return {"n": n, "win": float(np.mean(r > 0)), "sl": int(sl.sum()), "straight": int(straight.sum()),
            "avg": float(r.mean()), "net": float(r.sum()), "pf": float(gain / loss) if loss > 0 else float("inf"),
            "dd": float(np.max(np.maximum.accumulate(eq) - eq))}


def line(s: dict) -> str:
    if not s["n"]:
        return "n    0"
    return (f"n {s['n']:4} won {s['win']:5.1%} SL {s['sl']:4} straight {s['straight']:4} avg {s['avg']:+.3f}R"
            f" net {s['net']:+7.1f}R PF {s['pf']:.2f} DD {s['dd']:5.1f}R")


def hyper_sf(n: int, good: int, k: int, obs: int) -> float:
    """Exact chance that k trades skipped at random from n (good of them SL) hold at least obs SL trades: the limit of
    the plan's 20,000 random skips."""
    if k == 0:
        return 1.0
    hi = min(good, k)
    if obs > hi:
        return 0.0
    num = sum(comb(good, i) * comb(n - good, k - i) for i in range(max(obs, 0), hi + 1))
    return num / comb(n, k)


def skip_report(r: np.ndarray, sl: np.ndarray, straight: np.ndarray, x: np.ndarray, skip: np.ndarray) -> dict:
    """The user's measures for one skip decision in one window. ok = the window's part of the pass rule: the skipped
    trades hit SL more often AND make less R a trade than the kept ones."""
    keep = ~skip
    k = int(skip.sum())
    out = {"all": stats(r, sl, straight, x), "kept": stats(r[keep], sl[keep], straight[keep], x[keep]),
           "skipped": stats(r[skip], sl[skip], straight[skip], x[skip]), "k": k, "n": len(r),
           "sl_total": int(sl.sum()), "sl_skipped": int(sl[skip].sum()),
           "winners_lost": int((r[skip] > 0).sum()), "straight_skipped": int(straight[skip].sum()),
           "straight_total": int(straight.sum())}
    if k == 0 or k == len(r):
        out["ok"], out["p"] = False, 1.0
        return out
    sl_skip, sl_keep = sl[skip].mean(), sl[keep].mean()
    out["ok"] = bool(sl_skip > sl_keep and r[skip].mean() < r[keep].mean())
    out["p"] = hyper_sf(len(r), int(sl.sum()), k, int(sl[skip].sum()))
    return out


def auc(score: np.ndarray, label: np.ndarray) -> float:
    """Rank AUC (ties averaged): the chance a random positive scores above a random negative."""
    label = label.astype(bool)
    if label.all() or not label.any():
        return float("nan")
    order = np.argsort(score, kind="stable")
    ranks = np.empty(len(score))
    s = score[order]
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    pos = label.sum()
    return float((ranks[label].sum() - pos * (pos + 1) / 2) / (pos * (~label).sum()))
