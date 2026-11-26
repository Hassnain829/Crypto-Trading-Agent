r"""The user's question of 2026-11-08: the strategy before v4 opened more trades and made money; would it have done
better than v4 since 1 Aug, since the switch (10-24) and in the days since the last closed position (11-05 15:01)?

One replay per strategy on the agent's own TradingView data, with the agent's engine and tracker (the live journal is
only read), then the demo account for each with the agent's own account engine (live_preview):
- v4 (config/setups.yaml baseline, v0-d1d9b2) with today's quality reasons
- v3.1 (the live journal's v0-773ea9 rules: 5m and 15m signals, limit entry at once, no dip, no BTC skip) with the
  quality reasons of its time (Trendline and open interest only)

Accounts: today's rules (max 5, first position always, max 2 a coin, opposite skipped) and v3.1's rules of its time
(no position caps, opposite allowed, every signal), both A 3% / B 2%, 12% open-risk budget, $150.

Checks: the replay against the live shadow trades where both exist (v4 from 10-24, v3.1 until 10-24).

    .venv\Scripts\python -u research\tools\old_vs_v4_replay.py [YYYY-MM-DD]   (default 2026-08-01)
"""
from __future__ import annotations

import calendar
import json
import sqlite3
import statistics as st
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
START_DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-08-01"
START = calendar.timegm(time.strptime(START_DAY, "%Y-%m-%d")) * 1000
CUT = calendar.timegm((2026, 10, 20, 0, 0, 0)) * 1000  # BTC 5m: the research journal before, the live journal after
SWITCH = calendar.timegm((2026, 10, 24, 1, 30, 0)) * 1000  # the demo trades v4 since then
LAST_CLOSE = calendar.timegm((2026, 11, 5, 15, 1, 0)) * 1000  # the demo's last closed position
DAY = 86_400_000


def stats(rs: list[float]) -> str:
    if not rs:
        return "0 trades"
    wins, losses = [r for r in rs if r > 0], [-r for r in rs if r < 0]
    pf = f"{sum(wins) / sum(losses):.2f}" if losses else "inf"
    return f"{len(rs)} trades, won {len(wins) / len(rs):.0%}, {st.mean(rs):+.3f}R, total {sum(rs):+.1f}R, PF {pf}"


def build(settings, variant, path: Path):
    """A replay journal with the live journal's data since START (minus warm-up), then the engine and the tracker."""
    from tradeagent.journal import connect, migrate
    from tradeagent.market.candles import tf_ms
    from tradeagent.setups.config import register_variants
    from tradeagent.setups.engine import SetupEngine
    from tradeagent.sim.tracker import Tracker

    coins = settings.paper_account.symbols or list(settings.exchange.symbols)
    live = settings.resolve(settings.journal.path)
    for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        p.unlink(missing_ok=True)
    db = connect(path)
    migrate(db)
    db.execute("ATTACH DATABASE ? AS live", (str(live),))  # only read
    db.execute("ATTACH DATABASE ? AS research", (str(ROOT / "data" / "research" / "long4" / "journal.db"),))
    names = ",".join(f"'{c}'" for c in coins)
    with db:
        db.execute(f"INSERT INTO snapshots SELECT * FROM live.snapshots WHERE symbol IN ({names}) AND bar_time >= ?", (START - 3 * DAY,))
        db.execute(f"INSERT INTO candles SELECT * FROM live.candles WHERE symbol IN ({names}) AND open_time >= ?", (START - 45 * DAY,))
        db.execute("INSERT OR IGNORE INTO candles SELECT * FROM research.candles WHERE symbol = 'BTC' AND timeframe = '5m'"
                   " AND open_time >= ? AND open_time < ?", (START - 2 * DAY, CUT))
        db.execute("INSERT OR IGNORE INTO candles SELECT * FROM live.candles WHERE symbol = 'BTC' AND timeframe = '5m'"
                   " AND open_time >= ?", (CUT,))
        db.execute(f"INSERT INTO funding SELECT * FROM live.funding WHERE symbol IN ({names})")
        db.execute("INSERT INTO market_info SELECT * FROM live.market_info")
        db.execute("INSERT INTO fear_greed SELECT * FROM live.fear_greed")
        db.execute(f"INSERT OR IGNORE INTO open_interest SELECT * FROM research.open_interest WHERE symbol IN ({names})"
                   " AND time >= ? AND time < ?", (START - 2 * DAY, CUT))
        db.execute(f"INSERT OR IGNORE INTO open_interest SELECT * FROM live.open_interest WHERE symbol IN ({names}) AND time >= ?", (CUT,))
    db.execute("DETACH DATABASE live")
    db.execute("DETACH DATABASE research")
    s = settings.model_copy(deep=True)
    s.exchange.symbols = {c: settings.exchange.symbols[c] for c in coins}
    register_variants(db, [variant])
    with db:
        for c in coins:
            for tf in variant.params.timeframes:
                for suffix in ("", ":dip"):
                    db.execute("INSERT OR REPLACE INTO engine_state (key, value) VALUES (?, ?)",
                               (f"engine:{c}:{tf}{suffix}", str(START - START % tf_ms(tf) - tf_ms(tf))))
    t0 = time.monotonic()
    SetupEngine(s, [variant], db).process()
    Tracker(s, db).update()
    print(f"   {variant.id}: engine and tracker {time.monotonic() - t0:.0f} s -> {path.name}", flush=True)
    return db


def check(db: sqlite3.Connection, vid: str, live_vid: str, a: int, b: int) -> str:
    """Replay vs the live shadow: the same signals (symbol, timeframe, side, confirm time), the same taken/skipped and
    the same result."""
    live = sqlite3.connect(f"file:{(ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    q = ("SELECT symbol, timeframe, side, confirm_time, taken, status, round(coalesce(r_net, 0), 4) FROM trades"
         " WHERE variant_id = ? AND confirm_time >= ? AND confirm_time < ?")
    mine = {r[:4]: r[4:] for r in db.execute(q, (vid, a, b))}
    theirs = {r[:4]: r[4:] for r in live.execute(q, (live_vid, a, b))}
    both = mine.keys() & theirs.keys()
    same_taken = sum(mine[k][0] == theirs[k][0] for k in both)
    closed = [k for k in both if mine[k][1] == theirs[k][1] == "closed" and mine[k][0] == theirs[k][0] == 1]
    same_r = sum(abs(mine[k][2] - theirs[k][2]) < 0.01 for k in closed)
    live.close()
    return (f"live {len(theirs)} signals, replay {len(mine)}, same signal {len(both)}; same taken/skipped"
            f" {same_taken}/{len(both)}; same result {same_r}/{len(closed)} closed")


def main() -> None:
    import psutil

    from tradeagent.account.preview import live_preview
    from tradeagent.config import load_settings
    from tradeagent.setups.config import SetupParams, Variant, load_variants
    from tradeagent.tv.catalog import load_catalog

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)  # the live agent comes first
    settings = load_settings(ROOT)
    v4 = load_variants(settings.resolve(settings.shadow.setups), load_catalog(settings.resolve(settings.tradingview.catalog)))[0]
    live = sqlite3.connect(f"file:{(ROOT / 'data' / 'journal.db').as_posix()}?mode=ro", uri=True)
    old_params = json.loads(live.execute("SELECT params_json FROM variants WHERE id = 'v0-773ea9'").fetchone()[0])
    live.close()
    v31 = Variant("v31", SetupParams.model_validate(old_params), "baseline")
    assert v31.params_hash.startswith("773ea9"), v31.params_hash
    old_settings = settings.model_copy(deep=True)
    old_settings.quality.chart_4h = False  # the quality reasons of v3.1's time
    old_settings.quality.btc_move = None

    replay = ROOT / "data" / "replay"
    print(f"Replays from {START_DAY} on the agent's TradingView data:", flush=True)
    runs = [("v4 (now)", v4, settings, build(settings, v4, replay / f"journal-v4now-{START_DAY}.db"), "v0-d1d9b2", (SWITCH, 10**15)),
            ("v3.1 (before v4)", v31, old_settings, build(old_settings, v31, replay / f"journal-v31-{START_DAY}.db"),
             "v0-773ea9", (START, SWITCH - 50 * 60_000))]
    end = runs[0][3].execute("SELECT max(open_time) FROM candles WHERE timeframe = '1m'").fetchone()[0]
    rules_now = settings.paper_account
    rules_old = settings.paper_account.model_copy(update={"max_positions": None, "max_positions_per_coin": None,
                                                          "allow_opposite": True, "first_position_always": False})
    out = [f"old_vs_v4_replay from {START_DAY} to {time.strftime('%Y-%m-%d %H:%M', time.gmtime(end / 1000))} UTC", ""]
    windows = [("since " + START_DAY, START), ("since the switch 10-24 01:30", SWITCH), ("since 11-05 15:01", LAST_CLOSE)]
    for label, variant, s, db, live_vid, (a, b) in runs:
        out.append(f"== {label}: {variant.id}")
        out.append(f"   check vs the live shadow {live_vid} ({time.strftime('%m-%d', time.gmtime(a / 1000))} to"
                   f" {time.strftime('%m-%d', time.gmtime(min(b, end) / 1000))}): {check(db, variant.id, live_vid, a, b)}")
        for wlabel, since in windows:
            rows = db.execute("SELECT entry_time, r_net FROM trades WHERE variant_id = ? AND taken = 1 AND status = 'closed'"
                              " AND entry_time >= ? ORDER BY entry_time", (variant.id, since)).fetchall()
            n_open = db.execute("SELECT count(*) FROM trades WHERE variant_id = ? AND taken = 1 AND status = 'open'"
                                " AND entry_time >= ?", (variant.id, since)).fetchone()[0]
            days = (end - since) / DAY
            out.append(f"   {wlabel:30} shadow: {stats([r for _, r in rows])}; {len(rows) / days:.2f} a day; {n_open} open")
            for rlabel, rules in (("today's account rules", rules_now), ("v3.1's account rules", rules_old)):
                p = live_preview(db, s, rules=rules, since=since, variant_id=variant.id)
                out.append(f"      {rlabel:22} ${p['balance']:8.2f} from $150 ({p['return_pct']:+6.1f}%), {p['taken']} closed,"
                           f" won {p['win_rate'] or 0:.0%}, {p['expectancy_r'] or 0:+.3f}R, DD {p['max_drawdown']:.1%};"
                           f" skipped {sum(p['skipped'].values())}")
        out.append("")
        db.close()
    text = "\n".join(out)
    print(text)
    (ROOT / "data" / "research" / f"old_vs_v4_replay_{START_DAY}.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
