r"""The account test of a factor that passed its split (research/notes/2026-11-18-new-data-plan.md): the agent's own
AccountEngine with the user's rules (as opposite_test.py: $150, max 5, max 2 a coin, opposite skipped, the first
position a coin always, A 3% / B 2%, 12% budget), on v4's trades over 4 years (journal-news.db, tier A = a or c or d)
and since 1 Aug (the agent's TradingView data). Each factor is tried as a filter (only the trades with it) and as a 3%
tier (the trades with it become tier A). Pass: better than today's rules in both halves, not worse since Aug, and the
4-year drawdown at most 5 points worse. Read-only; below-normal priority.

    .venv\Scripts\python -u research\tools\newdata_account.py b4b      (data/research/newdata_account_b4b.txt)
"""
from __future__ import annotations

import bisect
import copy
import datetime as dt
import importlib.util
import json
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import newdata_common as nc  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ot = _load("opposite_test")


def spx_against_yesterday() -> callable:
    """B4b (passed reversed): True when the trade goes against the S&P 500's last daily move before the trade's day."""
    rows = nc.ro().execute("SELECT day, value FROM macro WHERE series = 'SP500' ORDER BY day").fetchall()
    days, vals = [r[0] for r in rows], [r[1] for r in rows]

    def flag(row: dict) -> bool | None:
        day = dt.datetime.fromtimestamp(row["entry_time"] / 1000, dt.UTC).date().isoformat()
        i = bisect.bisect_left(days, day) - 1
        if i < 1:
            return None
        move = vals[i] - vals[i - 1]
        sign = 1 if row["side"] == "long" else -1
        return move != 0 and (move > 0) != (sign > 0)

    return flag


def liq_busy() -> callable:
    """B3a2 (passed): the liquidations of the two complete 12h bars before the order (Coinalyze, Binance perp) in the
    top third of the trailing 90 days. None before 2024-10-26 + 90 days (no data)."""
    import numpy as np

    hist = {}
    for coin in nc.COINS:
        rows = nc.ro().execute("SELECT t, long_usd + short_usd FROM cz_liq WHERE symbol = ? AND interval = '12hour'"
                               " ORDER BY t", (coin,)).fetchall()
        hist[coin] = (np.array([r[0] * 1000 for r in rows], dtype=np.int64), np.array([r[1] for r in rows], dtype=float))

    def flag(row: dict) -> bool | None:
        t, v = hist[row["symbol"]]
        order = row["confirm_time"] + 15 * 60_000
        k = int(np.searchsorted(t, order - 12 * nc.H, side="right"))
        if k < 182:
            return None
        sums = v[k - 180:k][1:] + v[k - 180:k][:-1]
        return bool(v[k - 2] + v[k - 1] >= np.quantile(sums, 2 / 3))

    return flag


FACTORS = {"b4b": ("B4b: against the S&P 500's previous-day move", spx_against_yesterday, None),
           "b3a2": ("B3a2: 24h liquidations in the top third of 90 days", liq_busy,
                    (1729900800000 + 91 * 86_400_000, 1761955200000))}  # data from 2024-10-26 (+90 days); split 2025-11-01


def variant_sample(sample, flag, mode: str):
    """A copy of the sample: 'filter' keeps the trades with the factor; 'tier' makes them tier A."""
    rows = []
    for r in sample.rows:
        f = flag(r)
        if mode == "filter" and not f:
            continue
        r = dict(r)
        if mode == "tier" and f:
            ctx = json.loads(r["context_json"] or "{}")
            ctx["quality"] = "A"
            r["context_json"] = json.dumps(ctx)
        rows.append(r)
    new = copy.copy(sample)
    new.rows = sorted(rows, key=lambda r: (r["entry_time"], r["id"]))
    new.info = {k: v for k, v in sample.info.items()}
    if mode == "tier":
        for r in new.rows:
            if flag(r):
                new.info[r["id"]] = copy.copy(sample.info[r["id"]])
                new.info[r["id"]].quality = "A"
    return new


def main() -> None:
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    key = sys.argv[1]
    title, make, period = FACTORS[key]
    flag = make()
    t0 = time.monotonic()
    settings = ot.load_settings(ot.ROOT)
    live = ot.ro(ot.LIVE)
    market_info = [dict(r) for r in live.execute("SELECT * FROM market_info")]
    four = ot.sample_4y(market_info)
    tv = ot.sample_tv(live, market_info)
    lines = [f"Account test, {title} (pre-registered, research/notes/2026-11-18-new-data-plan.md)", "",
             f"4 years: {len(four.rows)} trades, {sum(bool(flag(r)) for r in four.rows)} with the factor;"
             f" since Aug: {len(tv.rows)}, {sum(bool(flag(r)) for r in tv.rows)} with it"]
    if period is None:
        windows = (("4 years 2022-10..2026-10", four, None, None), ("half 1 2022-10..2024-09", four, None, nc.SPLIT_4Y),
                   ("half 2 2024-10..2026-10", four, nc.SPLIT_4Y, None), ("since 1 Aug (TradingView)", tv, None, None))
    else:  # the factor's own period and halves (its data starts later)
        a, split = period
        windows = (("4 years 2022-10..2026-10", four, a, None), ("half 1 2022-10..2024-09", four, a, split),
                   ("half 2 2024-10..2026-10", four, split, None), ("since 1 Aug (TradingView)", tv, None, None))
        lines.append(f"  (windows: whole = from {dt.datetime.fromtimestamp(a / 1000, dt.UTC):%Y-%m-%d}, half 1 to"
                     f" {dt.datetime.fromtimestamp(split / 1000, dt.UTC):%Y-%m-%d}, half 2 after; the labels keep the"
                     f" 4-year names)")
    res: dict[tuple[str, str], dict] = {}
    for mode in ("today", "filter", "tier"):
        for label, sample, since, until in windows:
            s = sample if mode == "today" else variant_sample(sample, flag, mode)
            r = ot.account(s, settings, "skip", since, until)
            res[(mode, label)] = r
            lines.append(f"  {mode:6} {label:28} ${r['balance']:>9,.2f} DD {r['dd']:5.1%} | {r['closed']} closed,"
                         f" won {r['won']:.0%}, {r['avg_r']:+.3f}R ({time.monotonic() - t0:.0f} s)")
            print(lines[-1], flush=True)
    for mode in ("filter", "tier"):
        b = lambda label: res[(mode, label)]["balance"]
        base = lambda label: res[("today", label)]["balance"]
        halves = b("half 1 2022-10..2024-09") > base("half 1 2022-10..2024-09") and \
            b("half 2 2024-10..2026-10") > base("half 2 2024-10..2026-10")
        aug = b("since 1 Aug (TradingView)") >= base("since 1 Aug (TradingView)")
        dd = res[(mode, "4 years 2022-10..2026-10")]["dd"] <= res[("today", "4 years 2022-10..2026-10")]["dd"] + 0.05
        lines.append(f"  -> as a {mode}: both halves better {halves}, since Aug not worse {aug}, DD within 5 points {dd}"
                     f" -> {'PASS' if halves and aug and dd else 'fail'}")
    text = "\n".join(lines)
    print("\n".join(lines[-2:]))
    (nc.ROOT / "data" / "research" / f"newdata_account_{key}.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
