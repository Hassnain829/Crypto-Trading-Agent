r"""The user's question of 2026-11-08: what if the agent scalps, opening a trade the moment a signal comes?

Versions fixed before the results (all on the 15m Q-Trend flip with Klinger and candle confirmation, the 10-candle swing
stop and the tracker's fills and costs, unless said otherwise):
  V0  v4 today: 5m dip entry, minimum stop 1.5%, skip against a 2%+ BTC 12 h move
  S1  enter at once (the open right after the confirming candle), minimum stop, BTC skip
  S2  enter at once, every signal (no minimum stop), BTC skip
  S3  enter at once, every signal, no BTC skip either
  S4  S2 with a scalp target of 1R from the fill instead of 1.5R of the swing
  S5  5m signals, enter at once, minimum stop (the 5m half of the old v3.1)
Tier A (3%) = a, c or d as in the 4-year research; the account is the agent's own AccountEngine at the user's rules ($150).

A. 4 years (2022-10 to 2026-10, XRP/SOL/ETH, the agent's engine on the Python indicator copies; data_audit.py checked the
   candles, the results and the trades against TradingView): V0 journal-news v0-e78944; S1-S4 validate.db now15-6cb2b3
   (taken trades plus the signals skipped for the minimum stop, which the engine follows as counterfactuals); S5 the
   4-year journal's v0-773ea9 5m trades.
B. Since 2026-08-01 on the agent's TradingView data: one fresh replay with the agent's engine of V0, S1, S2 and S3; S5 from
   the v3.1 replay of old_vs_v4_replay.py.

    .venv\Scripts\python -u research\tools\scalp_test.py
"""
from __future__ import annotations

import calendar
import importlib.util
import json
import sqlite3
import statistics as st
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
SPLIT = 1727740800000
AUG = calendar.timegm((2026, 8, 1, 0, 0, 0)) * 1000
SWITCH = calendar.timegm((2026, 10, 24, 1, 30, 0)) * 1000
M1, H = 60_000, 3_600_000
HOLD = 72 * H
MAKER, TAKER, SLIP = 0.0002, 0.0005, 0.0002
STEP = {"5m": 300_000, "15m": 900_000}


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ot = _load("opposite_test")
fc = _load("factor_compare")


def ro(p: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def flags(rows: list[dict]) -> None:
    """Tier A reasons and the BTC skip flag for any rows (taken or counterfactual), as factor_compare.trades does."""
    df = pd.DataFrame({"id": [r["id"] for r in rows], "symbol": [r["symbol"] for r in rows],
                       "decision": [int(r["confirm_time"] or r["trigger_time"]) + STEP[r["timeframe"]] for r in rows],
                       "d": [1 if r["side"] == "long" else -1 for r in rows]})
    m = fc.bt.btc_move_12h(df["decision"].to_numpy())
    c = fc.e2.flag_chart4h(df)
    d = df["d"].to_numpy()
    for k, r in enumerate(rows):
        a = json.loads(r["context_json"] or "{}").get("quality") == "A"
        r["_against"] = bool(abs(m[k]) >= 0.02 and np.sign(m[k]) == -d[k])
        r["_tier"] = "A" if (a or c[k] or (abs(m[k]) >= 0.02 and np.sign(m[k]) == d[k])) else "B"


def as_taken(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        r = dict(r)
        ctx = json.loads(r["context_json"] or "{}")
        ctx["quality"] = r["_tier"]
        r["context_json"] = json.dumps(ctx)
        r["taken"] = 1
        out.append(r)
    return out


def rewalk_target(conn: sqlite3.Connection, r: dict, target_r: float) -> dict | None:
    """The trade with its target moved to target_r x its planned risk from the fill; the tracker's rules otherwise."""
    st_ = json.loads(r["state_json"])
    s = 1 if r["side"] == "long" else -1
    ref, stop, fill = r["entry_ref"], r["stop_initial"], st_.get("entry_fill", r["entry_ref"])
    risk = abs(ref - stop)
    target = ref + s * target_r * risk
    rows = conn.execute("SELECT open_time, open, high, low FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time >= ?"
                        " AND open_time <= ? ORDER BY open_time", (r["symbol"], r["entry_time"], r["entry_time"] + HOLD + M1)).fetchall()
    for t, o, h, l in rows:
        if t - r["entry_time"] >= HOLD:
            exit_ref, exit_fill, fee, reason = o, o * (1 - s * SLIP), TAKER, "timeout"
            break
        if (l <= stop) if s > 0 else (h >= stop):
            lvl = o if ((o <= stop) if s > 0 else (o >= stop)) else stop
            exit_ref, exit_fill, fee, reason = lvl, lvl * (1 - s * SLIP), TAKER, "stop"
            break
        if t == r["entry_time"]:
            continue
        if (h >= target) if s > 0 else (l <= target):
            exit_ref, exit_fill, fee, reason = target, target, MAKER, "target"
            break
    else:
        return None
    rr = (s * (exit_fill - fill) - fill * MAKER - exit_fill * fee) / risk
    st_.update({"legs": [{"time": t, "ref": exit_ref, "fill": exit_fill, "fraction": 1.0, "fee_rate": fee, "reason": reason}],
                "remaining": 0.0, "closed": True, "exit_reason": reason, "target": target, "funding_per_unit": 0.0})
    out = dict(r)
    out.update({"state_json": json.dumps(st_), "exit_time": t, "exit_reason": reason, "r_net": rr, "target": target, "funding_r": 0.0})
    return out


def shadow(label: str, rows: list[dict]) -> str:
    rs = [r["r_net"] for r in rows]
    if not rs:
        return f"   {label:44} no trades"
    h1 = [r["r_net"] for r in rows if r["entry_time"] < SPLIT]
    h2 = [r["r_net"] for r in rows if r["entry_time"] >= SPLIT]
    wins, losses = [x for x in rs if x > 0], [-x for x in rs if x < 0]
    days = (max(r["entry_time"] for r in rows) - min(r["entry_time"] for r in rows)) / 86_400_000
    return (f"   {label:44} {len(rs):5d} trades ({len(rs) / days:.1f} a day), won {len(wins) / len(rs):.0%}, {st.mean(rs):+.3f}R,"
            f" PF {sum(wins) / sum(losses):.2f}, total {sum(rs):+.0f}R | halves {st.mean(h1) if h1 else 0:+.3f} / {st.mean(h2) if h2 else 0:+.3f}")


def main() -> None:
    import psutil

    from tradeagent.config import load_settings

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    t0 = time.monotonic()
    settings = load_settings(ROOT)
    live = ro(ot.LIVE)
    market_info = [dict(r) for r in live.execute("SELECT * FROM market_info")]
    out: list[str] = []

    def say(line: str = "") -> None:
        print(line, flush=True)
        out.append(line)

    # ---- A. 4 years -------------------------------------------------------------------------------------------------
    news, val, long4 = ro(ROOT / "data/replay/journal-news.db"), ro(ROOT / "data/research/long4/validate.db"), ro(ot.LONG4)
    v0 = [dict(r) for r in news.execute("SELECT * FROM trades WHERE variant_id = 'v0-e78944' AND taken = 1 AND status = 'closed'")]
    now = [dict(r) for r in val.execute("SELECT * FROM trades WHERE variant_id = 'now15-6cb2b3' AND status = 'closed'"
                                        " AND (taken = 1 OR reason = 'min_stop_pct')")]
    m5 = [dict(r) for r in long4.execute("SELECT * FROM trades WHERE variant_id = 'v0-773ea9' AND timeframe = '5m' AND taken = 1"
                                         " AND status = 'closed' AND entry_time >= 1664582400000")]
    for rows in (v0, now, m5):
        flags(rows)
    sets = {
        "V0 v4 today (dip, min stop, BTC skip)": [r for r in v0 if not r["_against"]],
        "S1 enter at once, min stop, BTC skip": [r for r in now if r["taken"] and not r["_against"]],
        "S2 enter at once, every signal, BTC skip": [r for r in now if not r["_against"]],
        "S3 enter at once, every signal, no BTC skip": list(now),
    }
    s4 = [x for x in (rewalk_target(long4, r, 1.0) for r in sets["S2 enter at once, every signal, BTC skip"]) if x is not None]
    for x in s4:
        x["_tier"] = x["_tier"]
    sets["S4 = S2 with a 1R scalp target"] = s4
    sets["S5 5m signals, enter at once, min stop"] = m5
    say(f"scalp_test ({time.monotonic() - t0:.0f} s to load)")
    say("\n== A. 4 years, XRP/SOL/ETH, every trade (shadow)")
    for label, rows in sets.items():
        say(shadow(label, rows))
    variants = {"V0": dict(news.execute("SELECT * FROM variants WHERE id = 'v0-e78944'").fetchone()),
                "S": dict(val.execute("SELECT * FROM variants WHERE id = 'now15-6cb2b3'").fetchone()),
                "S5": dict(long4.execute("SELECT * FROM variants WHERE id = 'v0-773ea9'").fetchone())}
    say("\n   the demo account ($150, the user's rules, the agent's account engine):  4 years | 2022-24 | 2024-26")
    for label, rows in sets.items():
        key = "V0" if label.startswith("V0") else "S5" if label.startswith("S5") else "S"
        rows = as_taken(rows)
        for r in rows:
            r["variant_id"] = variants[key]["id"]
        sample = ot.Sample(label, rows, variants[key], market_info, long4, {}, {})
        cells = []
        for a, b in ((None, None), (None, SPLIT), (SPLIT, None)):
            res = ot.account(sample, settings, "skip", since=a, until=b)
            cells.append(f"${res['balance']:9,.0f} DD {res['dd']:4.0%} ({res['closed']})")
        say(f"   {label:44} " + " | ".join(cells))

    # ---- B. since 1 Aug on TradingView data ---------------------------------------------------------------------------
    say("\n== B. Since 1 Aug on the agent's TradingView data (a fresh replay with the agent's engine)")
    from tradeagent.account.preview import live_preview
    from tradeagent.journal import connect, migrate
    from tradeagent.market.candles import tf_ms
    from tradeagent.setups.config import SetupParams, Variant, deep_merge, load_variants, register_variants
    from tradeagent.setups.engine import SetupEngine
    from tradeagent.sim.tracker import Tracker
    from tradeagent.tv.catalog import load_catalog

    base = load_variants(settings.resolve(settings.shadow.setups), load_catalog(settings.resolve(settings.tradingview.catalog)))[0]
    bp = base.params.model_dump()
    tv_vars = [base,
               Variant("s1", SetupParams.model_validate(deep_merge(bp, {"entry": {"dip_5m_minutes": 0}})), "challenger"),
               Variant("s2", SetupParams.model_validate(deep_merge(bp, {"entry": {"dip_5m_minutes": 0}, "filters": {"min_stop_pct": 0.0}})), "challenger"),
               Variant("s3", SetupParams.model_validate(deep_merge(bp, {"entry": {"dip_5m_minutes": 0}, "filters": {"min_stop_pct": 0.0, "btc_against_pct": 0.0}})), "challenger")]
    coins = settings.paper_account.symbols
    path = ROOT / "data" / "replay" / "journal-scalp-2026-08-01.db"
    for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        p.unlink(missing_ok=True)
    db = connect(path)
    migrate(db)
    db.execute("ATTACH DATABASE ? AS live", (str(ot.LIVE),))  # only read
    db.execute("ATTACH DATABASE ? AS research", (str(ot.LONG4),))
    names = ",".join(f"'{c}'" for c in coins)
    DAY, CUT = 86_400_000, 1792454400000
    with db:
        db.execute(f"INSERT INTO snapshots SELECT * FROM live.snapshots WHERE symbol IN ({names}) AND bar_time >= ?", (AUG - 3 * DAY,))
        db.execute(f"INSERT INTO candles SELECT * FROM live.candles WHERE symbol IN ({names}) AND open_time >= ?", (AUG - 45 * DAY,))
        db.execute("INSERT OR IGNORE INTO candles SELECT * FROM research.candles WHERE symbol = 'BTC' AND timeframe = '5m'"
                   " AND open_time >= ? AND open_time < ?", (AUG - 2 * DAY, CUT))
        db.execute("INSERT OR IGNORE INTO candles SELECT * FROM live.candles WHERE symbol = 'BTC' AND timeframe = '5m' AND open_time >= ?", (CUT,))
        db.execute(f"INSERT INTO funding SELECT * FROM live.funding WHERE symbol IN ({names})")
        db.execute("INSERT INTO market_info SELECT * FROM live.market_info")
        db.execute("INSERT INTO fear_greed SELECT * FROM live.fear_greed")
        db.execute(f"INSERT OR IGNORE INTO open_interest SELECT * FROM research.open_interest WHERE symbol IN ({names})"
                   " AND time >= ? AND time < ?", (AUG - 2 * DAY, CUT))
        db.execute(f"INSERT OR IGNORE INTO open_interest SELECT * FROM live.open_interest WHERE symbol IN ({names}) AND time >= ?", (CUT,))
    db.execute("DETACH DATABASE live")
    db.execute("DETACH DATABASE research")
    s = settings.model_copy(deep=True)
    s.exchange.symbols = {c: settings.exchange.symbols[c] for c in coins}
    register_variants(db, tv_vars)
    with db:
        for c in coins:
            for suffix in ("", ":dip"):
                db.execute("INSERT OR REPLACE INTO engine_state (key, value) VALUES (?, ?)",
                           (f"engine:{c}:15m{suffix}", str(AUG - AUG % tf_ms("15m") - tf_ms("15m"))))
    SetupEngine(s, tv_vars, db).process()
    Tracker(s, db).update()
    labels = {base.id: "V0 v4 today", tv_vars[1].id: "S1 enter at once", tv_vars[2].id: "S2 every signal, at once",
              tv_vars[3].id: "S3 every signal, no BTC skip"}
    for vid, label in labels.items():
        for wlabel, since in (("since 1 Aug", AUG), ("since 10-24", SWITCH)):
            rs = [r[0] for r in db.execute("SELECT r_net FROM trades WHERE variant_id = ? AND taken = 1 AND status = 'closed'"
                                           " AND entry_time >= ?", (vid, since))]
            p = live_preview(db, s, rules=settings.paper_account, since=since, variant_id=vid)
            w = [x for x in rs if x > 0]
            say(f"   {label:30} {wlabel:12} {len(rs):4d} trades, won {len(w) / len(rs) if rs else 0:.0%}, {st.mean(rs) if rs else 0:+.3f}R,"
                f" total {sum(rs):+.1f}R | demo ${p['balance']:7.2f} ({p['return_pct']:+.1f}%), DD {p['max_drawdown']:.1%}")
    v31 = ro(ROOT / "data/replay/journal-v31-2026-08-01.db")
    for wlabel, since in (("since 1 Aug", AUG), ("since 10-24", SWITCH)):
        rs = [r[0] for r in v31.execute("SELECT r_net FROM trades WHERE taken = 1 AND status = 'closed' AND timeframe = '5m'"
                                        " AND entry_time >= ?", (since,))]
        w = [x for x in rs if x > 0]
        say(f"   {'S5 5m signals (v3.1 replay)':30} {wlabel:12} {len(rs):4d} trades, won {len(w) / len(rs) if rs else 0:.0%},"
            f" {st.mean(rs) if rs else 0:+.3f}R, total {sum(rs):+.1f}R")
    db.close()
    say(f"\n{time.monotonic() - t0:.0f} s")
    (ROOT / "data" / "research" / "scalp_test.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
