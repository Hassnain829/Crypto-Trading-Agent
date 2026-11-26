"""The pattern brain's scoreboard: every setup's paper results over the history (the backfill) and forward, with the
chance copies beside them, so a lucky setup is not mistaken for a good one.

The rules are those of research/notes/2026-11-13-smc-patterns-plan.md:
- one position at a time per coin and side for a setup
- H1 = 2022-10..2024-09, H2 = 2024-10..now, the last 12 months, each calendar year, forward = since the brain started
- **robust:** n >= 60, R >= +0.05 and PF >= 1.1 in both halves, and R > 0 in the last 12 months
- **works now:** in H2 n >= 80, R >= +0.10, PF >= 1.2, and R > 0 in the last 12 months
- **worked before:** in H1 n >= 80, R >= +0.10, PF >= 1.2, and R <= 0 in H2
A category says what happened, not what will happen: in the 11-13 research the real setups were robust as often as
their chance copies (57 vs 56/57).
"""

from __future__ import annotations

import json
import sqlite3
import time

import numpy as np

from tradeagent.brain.library import LOCS, PAIRS, RULES, has_place, pair_name, setup_key

SPLIT = 1727740800000  # 2024-10-01
YEAR_MS = 365 * 86_400_000

# Research verdicts shown next to a setup (research/notes/2026-11-13-*.md).
UNSEEN = "unseen coins 11-13: fails"
MARKS: dict[str, str] = {
    "4h>15m|F1 OTE|L0|b|long": UNSEEN, "4h>15m|F1 OTE|L0|b|short": UNSEEN,
    "1h>15m|F1 OTE|L0|b|long": UNSEEN, "1h>15m|F1 OTE|L0|b|short": UNSEEN,
    "4h>15m|S3 CHoCH|Z6|b|short": UNSEEN,
    "1d>4h|S2 SFP k5|L0|b|short": UNSEEN, "1d>4h|S2 SFP k8|L0|b|short": UNSEEN,
    "4h>15m|C2 head & shoulders k5|L0|b|short": UNSEEN,
    "4h>1h|E5 Elliott wave 5 k3|L0|a|short": UNSEEN, "4h>1h|E5 Elliott wave 5 k5|L0|a|short": UNSEEN,
    "1d>4h|V2 value-area breakout|L0|a|short": UNSEEN,
}


def mark_of(setup: str) -> str | None:
    if setup in MARKS:
        return MARKS[setup]
    if setup.startswith("4h>15m|") and "|Z4|" in setup:
        return "4h sweep as the place, unseen coins 11-13: no better than chance"
    return None


def kept(coin: np.ndarray, entry: np.ndarray, exit_: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """One position at a time per coin: idx in coin and entry order, without the trades that start before the
    previous one ended."""
    if not len(idx):
        return idx
    idx = idx[np.lexsort((entry[idx], coin[idx]))]
    out, last_coin, last_exit = [], -1, -1
    for j, co, en, ex in zip(idx.tolist(), coin[idx].tolist(), entry[idx].tolist(), exit_[idx].tolist()):
        if co != last_coin:
            last_coin, last_exit = co, -1
        if en >= last_exit:
            out.append(j)
            last_exit = ex
    return np.array(out, dtype=np.int64)


def _stats(r: np.ndarray) -> tuple[int, float, float]:
    if not len(r):
        return 0, 0.0, 0.0
    neg = -r[r < 0].sum()
    return int(len(r)), float(r.mean()), float(r[r > 0].sum() / neg) if neg > 0 else 9.9


def category(h1, h2, l12) -> str:
    if (h1[0] >= 60 and h1[1] >= 0.05 and h1[2] >= 1.1 and h2[0] >= 60 and h2[1] >= 0.05 and h2[2] >= 1.1
            and l12[0] > 0 and l12[1] > 0):
        return "robust"
    if h2[0] >= 80 and h2[1] >= 0.10 and h2[2] >= 1.2 and l12[0] > 0 and l12[1] > 0:
        return "now"
    if h1[0] >= 80 and h1[1] >= 0.10 and h1[2] >= 1.2 and h2[1] <= 0:
        return "before"
    return ""


def compute(conn: sqlite3.Connection, now_ms: int | None = None) -> int:
    """Rebuild the scores table from the closed events. Returns the number of setups."""
    now_ms = now_ms or int(time.time() * 1000)
    rows = conn.execute("SELECT symbol, tf, trigger, side, places, entry_time, exit_time, r, risk_pct, mirror_r,"
                        " shift_r, source FROM events WHERE status = 'closed' AND r IS NOT NULL").fetchall()
    if not rows:
        return 0
    sym = np.array([r[0] for r in rows])
    coin = np.unique(sym, return_inverse=True)[1]
    tf = np.array([r[1] for r in rows])
    trig = np.array([r[2] for r in rows])
    side = np.array([r[3] for r in rows], dtype=np.int64)
    bits = np.array([r[4] for r in rows], dtype=np.int64)
    entry = np.array([r[5] for r in rows], dtype=np.int64)
    exit_ = np.array([r[6] for r in rows], dtype=np.int64)
    rr = np.array([r[7] for r in rows], dtype=float)
    risk = np.array([r[8] if r[8] is not None else 0.0 for r in rows], dtype=float)
    mir = np.array([r[9] if r[9] is not None else np.nan for r in rows], dtype=float)
    shf = np.array([r[10] if r[10] is not None else np.nan for r in rows], dtype=float)
    fwd = np.array([r[11] == "forward" for r in rows])
    years = sorted({time.gmtime(int(t) / 1000).tm_year for t in entry})
    year_of = np.array([time.gmtime(int(t) / 1000).tm_year for t in entry])
    l12_from = now_ms - YEAR_MS
    out = []
    keys = sorted(set(zip(tf.tolist(), trig.tolist(), side.tolist())))
    groups: dict = {}
    for j, key in enumerate(zip(tf.tolist(), trig.tolist(), side.tolist())):
        groups.setdefault(key, []).append(j)
    for key in keys:
        t_, name, s = key
        g = np.array(groups[key], dtype=np.int64)
        for p in range(len(PAIRS[t_])):
            for loc in range(len(LOCS)):
                at = g[has_place(bits[g], p, loc)]
                for rule, floor in RULES.items():
                    idx = kept(coin, entry, exit_, at[risk[at] >= floor])
                    if not len(idx):
                        continue
                    e, r = entry[idx], rr[idx]
                    h1, h2 = _stats(r[e < SPLIT]), _stats(r[e >= SPLIT])
                    l12 = _stats(r[e >= l12_from])
                    whole, fw = _stats(r), _stats(r[fwd[idx]])
                    yrs = {y: list(_stats(r[year_of[idx] == y])[:2]) for y in years if (year_of[idx] == y).any()}
                    with np.errstate(invalid="ignore"):
                        ch = [float(np.nanmean(x[idx][m])) if np.isfinite(x[idx][m]).any() else None
                              for x in (mir, shf) for m in (e < SPLIT, e >= SPLIT)]
                    pair = pair_name(t_, p)
                    sk = setup_key(pair, name, loc, rule, s)
                    out.append((sk, pair, t_, name, loc, rule, s, category(h1, h2, l12), *whole, h1[0], h1[1], h2[0],
                                h2[1], *l12, fw[0], fw[1], *ch, json.dumps(yrs), mark_of(sk)))
    with conn:
        conn.execute("DELETE FROM scores")
        conn.executemany("INSERT INTO scores (setup, pair, tf, trigger, place, rule, side, category, n_all, r_all, pf_all,"
                         " n_h1, r_h1, n_h2, r_h2, n_l12, r_l12, pf_l12, n_fwd, r_fwd, mirror_h1, mirror_h2, shift_h1,"
                         " shift_h2, years, mark) VALUES (" + ", ".join("?" * 26) + ")", out)
    return len(out)
