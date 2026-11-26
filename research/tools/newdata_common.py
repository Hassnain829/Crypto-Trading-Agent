"""Shared parts of the new-data tests (research/notes/2026-11-18-new-data-plan.md): v4's 4-year trades and the
pre-registered factor and signal checks. Research only."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "research" / "orderflow"
DB = OUT / "orderflow.db"
COINS = ("XRP", "SOL", "ETH")
MIN = 60_000
H = 3_600_000
SPLIT_4Y = 1727740800000  # 2024-10-01: the halves of the 4-year tests
COST = 0.0014  # a round trip at market: 2 x (0.05% fee + 0.02% slippage)


def ro() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def v4_trades(taken_only: bool = True) -> list[dict]:
    """newdata_trades.py's CSV: v4's closed trades 2022-10..2026-10 (taken, unless taken_only is False)."""
    out = []
    with (OUT / "v4_trades_4y.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if taken_only and r["taken"] != "1":
                continue
            d = {k: (int(v) if k.endswith("_time") or k == "taken" else float(v) if k in (
                "order_price", "stop", "target", "entry_ref", "r") else v) for k, v in r.items()}
            d["sign"] = 1 if d["side"] == "long" else -1
            out.append(d)
    return out


def factor_test(name: str, trades: list[dict], flag: np.ndarray, split: int, lines: list[str], shuffles: int = 100,
                seed: int = 7) -> bool:
    """The pre-registered factor rule: 'with' (flag True) beats the rest by >= 0.05R in both halves (same direction),
    the same sign on each coin, and above the 95th percentile of label shuffles. Trades without a value (NaN flags are
    passed as a separate mask by the caller) are left out before calling."""
    r = np.array([t["r"] for t in trades])
    t_ = np.array([t["order_time"] for t in trades])
    coin = np.array([t["coin"] for t in trades])
    h2 = t_ >= split
    diffs = []
    out = [f"  {name}: n {len(r)} (with {int(flag.sum())})"]
    for label, sel in (("H1", ~h2), ("H2", h2)):
        a, b = flag & sel, ~flag & sel
        d = r[a].mean() - r[b].mean() if a.any() and b.any() else float("nan")
        diffs.append(d)
        out.append(f"    {label}: with {r[a].mean() if a.any() else np.nan:+.3f}R ({a.sum()}) | rest {r[b].mean() if b.any() else np.nan:+.3f}R"
                   f" ({b.sum()})  diff {d:+.3f}")
    per_coin = {c: r[flag & (coin == c)].mean() - r[~flag & (coin == c)].mean() for c in COINS}
    whole = r[flag].mean() - r[~flag].mean()
    rng = np.random.default_rng(seed)
    sh = np.array([(lambda f: r[f].mean() - r[~f].mean())(rng.permutation(flag)) for _ in range(shuffles)])
    same_dir = np.sign(diffs[0]) == np.sign(diffs[1]) and min(abs(diffs[0]), abs(diffs[1])) >= 0.05
    coins_ok = all(np.sign(v) == np.sign(whole) for v in per_coin.values())
    above = whole > np.quantile(sh, 0.95) if whole > 0 else whole < np.quantile(sh, 0.05)
    passed = bool(same_dir and coins_ok and above)
    out.append("    per coin: " + "  ".join(f"{c} {v:+.3f}" for c, v in per_coin.items())
               + f" | whole {whole:+.3f}, shuffles 5-95% {np.quantile(sh, 0.05):+.3f}..{np.quantile(sh, 0.95):+.3f}"
               + f" -> {'PASS' if passed else 'fail'}"
               + ("" if passed else f" ({'halves' if not same_dir else ''}{' coins' if not coins_ok else ''}{' shuffles' if not above else ''})"))
    lines += out
    return passed


def signal_test(name: str, pred: np.ndarray, ret: np.ndarray, times: np.ndarray, coins: np.ndarray, split: int,
                lines: list[str], shuffles: int = 100, seed: int = 7) -> bool:
    """The pre-registered standalone rule on the direction: hit rate >= 52% pooled, > 50% in both halves and on each
    coin, above the 95th percentile of shuffled predictions. pred and ret are signs (+1/-1; 0 = no call / no move)."""
    ok = (pred != 0) & (ret != 0)
    p, y, t, c = pred[ok], ret[ok], times[ok], coins[ok]
    hit = p == y
    h2 = t >= split
    rng = np.random.default_rng(seed)
    sh = np.array([np.mean(rng.permutation(p) == y) for _ in range(shuffles)])
    pooled = hit.mean()
    halves = [hit[~h2].mean(), hit[h2].mean()]
    per_coin = {k: hit[c == k].mean() for k in COINS if (c == k).any()}
    passed = bool(pooled >= 0.52 and min(halves) > 0.5 and min(per_coin.values()) > 0.5 and pooled > np.quantile(sh, 0.95))
    lines.append(f"  {name}: n {len(hit)}  hit {pooled:.1%} (H1 {halves[0]:.1%}, H2 {halves[1]:.1%}; "
                 + ", ".join(f"{k} {v:.1%}" for k, v in per_coin.items())
                 + f"; shuffles 95% {np.quantile(sh, 0.95):.1%}) -> {'PASS' if passed else 'fail'}")
    return passed


def cost_check(name: str, rets: np.ndarray, times: np.ndarray, split: int, lines: list[str]) -> bool:
    """The after-cost check: the mean return a trade (costs taken off) is positive in both halves."""
    net = rets - COST
    h2 = times >= split
    m1, m2 = net[~h2].mean() if (~h2).any() else np.nan, net[h2].mean() if h2.any() else np.nan
    passed = bool(m1 > 0 and m2 > 0)
    lines.append(f"  {name}: n {len(net)} (H1 {int((~h2).sum())}, H2 {int(h2.sum())}); mean after costs H1 {m1:+.3%},"
                 f" H2 {m2:+.3%}; won {np.mean(net > 0):.1%} -> {'PASS' if passed else 'fail'}")
    return passed
