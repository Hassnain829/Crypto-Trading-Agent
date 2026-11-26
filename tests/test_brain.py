"""The pattern brain: its copies of the research code give the same results, its paper trades follow v4's fill and exit
rules, and a step on a small journal records events, notes and scores."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

from tradeagent.brain import formations, library, methods, patterns, runner, scores, smc, store, trades
from tradeagent.brain.frames import M1, M15, Frame, Tape, aggregate, frames_from_15m

TOOLS = Path(__file__).resolve().parents[1] / "research" / "tools"


def research(name: str):
    path = TOOLS / f"{name}.py"
    if not path.exists():
        pytest.skip("research tools are not here")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def walk_candles(n: int, seed: int = 1, start: int = 1_700_000_100_000 // M15 * M15, step: int = M15):
    """A random-walk market: open times and o, h, l, c, v."""
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.002, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.002, n)))
    v = rng.uniform(100, 1000, n)
    t = start + np.arange(n, dtype=np.int64) * step
    return t, o, h, l, c, v


def test_smc_copy_equals_the_research_port():
    port = research("smc_port")
    t, o, h, l, c, _ = walk_candles(3000)
    a, b = smc.compute(t, o, h, l, c), port.compute(t, o, h, l, c)
    for key in b:
        if key == "alerts":
            assert all(np.array_equal(a["alerts"][k], b["alerts"][k]) for k in b["alerts"])
        else:
            assert np.array_equal(a[key], b[key], equal_nan=True), key


def test_formations_equal_the_research_masks():
    pt, pm = research("patterns_test"), research("patterns_more")
    _, o, h, l, c, _ = walk_candles(2000, seed=2)
    mine = formations.formations(o, h, l, c)
    theirs = pt.candle_patterns(o, h, l, c) | pm.extra_patterns(o, h, l, c)
    assert mine.keys() == theirs.keys()
    for name in theirs:
        assert mine[name][:2] == theirs[name][:2], name
        assert np.array_equal(mine[name][2], theirs[name][2]), name


def test_patterns_and_methods_equal_the_research_events():
    sp, ml = research("smc_patterns"), research("methods_lib")
    t, o, h, l, c, v = walk_candles(2500, seed=3)
    for s in (1, -1):
        for k in patterns.FRAMES:
            assert patterns.chart_events(o, h, l, c, s, k) == sp.chart_events(sp.st.Bars(t, o, h, l, c), s, k)
            bars = sp.st.Bars(t, o, h, l, c)
            assert patterns.sfp_events(h, l, c, s, k) == sp.sfp_events(bars, s, k)
            assert patterns.qm_events(h, l, c, s, k) == sp.qm_events(bars, s, k)
            # `since` only drops older events
            late = patterns.chart_events(o, h, l, c, s, k, since=2000)
            full = patterns.chart_events(o, h, l, c, s, k)
            for name in full:
                assert late[name] == [x for x in full[name] if x[0] >= 2000]
        r = methods.rsi(c)
        assert methods.divergence(h, l, c, r, s, 5, False) == ml.divergence(h, l, c, ml.rsi(c), s, 5, False)
        zz = methods.zigzag(h, l, 5)
        assert methods.elliott(zz, c, s, 3) == ml.elliott(ml.zigzag(h, l, 5), c, s, 3)
        for name in methods.HARMONICS:
            assert methods.harmonic(zz, h, l, s, 5, name) == ml.harmonic(ml.zigzag(h, l, 5), h, l, s, 5, name)
    poc, val, vah = methods.volume_profile(h, l, v)
    p2, v2, h2 = ml.volume_profile(h, l, v)
    assert np.array_equal(poc, p2, equal_nan=True) and np.array_equal(vah, h2, equal_nan=True)
    late = methods.volume_profile(h, l, v, since=2400)[0]
    assert np.array_equal(late[2400:], poc[2400:], equal_nan=True) and np.isnan(late[:2400]).all()


def test_moon_times_match_known_dates():
    new, full = methods.moon_times(1704067200000, 1706745600000)  # January 2024
    assert abs(new[0] - 1704974220000) < 5 * 60_000  # 2024-01-11 11:57 UTC
    assert abs(full[0] - 1706205240000) < 5 * 60_000  # 2024-01-25 17:54 UTC


def test_aggregate_keeps_only_complete_candles():
    t, o, h, l, c, v = walk_candles(40, start=1_700_000_000_000 // 3_600_000 * 3_600_000)
    f15 = Frame("15m", t, o, h, l, c, v)
    h1 = aggregate(f15, "1h")
    assert len(h1) == 10
    assert h1.h[0] == h[:4].max() and h1.l[0] == l[:4].min() and h1.c[0] == c[3] and h1.v[0] == pytest.approx(v[:4].sum())
    gap = Frame("15m", np.delete(t, 5), *(np.delete(x, 5) for x in (o, h, l, c, v)))
    assert len(aggregate(gap, "1h")) == 9  # the hour with a missing 15m candle is left out


def tape_of(rows: list[tuple[int, float, float, float]]) -> Tape:
    x = np.array(rows, dtype=float)
    return Tape(x[:, 0].astype(np.int64), x[:, 1], x[:, 2], x[:, 3])


def test_walk_stop_target_and_time():
    costs = trades.Costs()
    t0 = 1_700_000_000_000
    # long at 100, stop 99 (risk 1), target 101.5: the target is hit in minute 3
    tape = tape_of([(t0 + i * M1, 100, 100.2 if i < 3 else 101.6, 99.5) for i in range(10)])
    exit_time, r, why = trades.walk(tape, 1, t0, 100.0, 99.0, 60 * M1, costs)
    assert why == "target" and exit_time == t0 + 3 * M1 and r == pytest.approx((1.5 - 100 * 0.0002 - 101.5 * 0.0002) / 1)
    # the stop first when both happen in one minute
    tape = tape_of([(t0, 100, 100.1, 99.9), (t0 + M1, 100, 101.6, 98.9)])
    assert trades.walk(tape, 1, t0, 100.0, 99.0, 60 * M1, costs)[2] == "stop"
    # still open: neither hit and the time limit not reached
    tape = tape_of([(t0 + i * M1, 100, 100.1, 99.9) for i in range(5)])
    assert trades.walk(tape, 1, t0, 100.0, 99.0, 60 * M1, costs) is None
    # the time limit: a market exit at the open after it
    tape = tape_of([(t0 + i * M1, 100 + i * 0.01, 100.2, 99.8) for i in range(70)])
    exit_time, r, why = trades.walk(tape, 1, t0, 100.0, 99.0, 60 * M1, costs)
    assert why == "time" and exit_time == t0 + 60 * M1


def test_fills():
    t0 = 1_700_000_000_000
    tape = tape_of([(t0, 100, 100.5, 99.9), (t0 + M1, 100, 100.4, 99.0)])
    assert trades.fill_market(tape, 1, t0, 99.0) == ("filled", 100.0)
    assert trades.fill_market(tape_of([(t0, 100, 100.5, 100.0)]), 1, t0, 99.0) == ("missed", None)  # not traded below
    assert trades.fill_market(tape, 1, t0 + 5 * M1, 99.0) is None  # that minute is not there yet
    # a limit: filled in the second minute; cancelled when the price passed the cancel level first
    assert trades.fill_limit(tape, 1, t0, t0 + 10 * M1, 99.5, 98.0, None) == ("filled", t0 + M1)
    assert trades.fill_limit(tape, 1, t0, t0 + 10 * M1, 99.5, 98.0, 100.45) == ("missed", None)
    assert trades.fill_limit(tape, 1, t0, t0 + 10 * M1, 95.0, 94.0, None) is None  # may still fill


def market_frames(n15: int = 6000, seed: int = 4) -> dict:
    t, o, h, l, c, v = walk_candles(n15, seed=seed, start=1_700_000_000_000 // 86_400_000 * 86_400_000)
    return frames_from_15m(Frame("15m", t, o, h, l, c, v))


def test_places_and_rows():
    fr = market_frames()
    rows = runner.make_rows("XRP", fr, "15m", len(fr["15m"]) - 500, "forward")
    assert rows and all(r["status"] == "pending" and r["order_time"] == r["candle"] + M15 for r in rows)
    names = {r["trigger"] for r in rows}
    assert {"K1 engulfing", "O3 stochastic leaves 20/80"} <= names
    for r in rows:
        assert r["places"] & 1 and (r["places"] >> 8) & 1  # L0 is always set, for both pairs of 15m
        if r["kind"] == "l":
            assert r["until"] > r["order_time"] and r["price"] == r["price"]
    one = library.places(fr["4h"], fr["15m"], 1)
    assert one.shape == (len(fr["15m"]), len(library.LOCS)) and one[:, 0].all()
    assert (one[:, 7] == (one[:, 1] | one[:, 2] | one[:, 4] | one[:, 6])).all()


def test_resolve_follows_a_market_trade_to_its_exit():
    t0 = 1_700_000_100_000 // M15 * M15
    tape = tape_of([(t0 + i * M1, 100, 100.3 if i < 30 else 103.5, 99.6) for i in range(200)])
    ev = {"symbol": "XRP", "tf": "15m", "trigger": "K1 engulfing", "side": 1, "candle": t0 - M15, "kind": "m",
          "order_time": t0, "until": None, "price": None, "stop": 98.0, "cancel": None, "status": "pending"}
    upd = runner.resolve(ev, tape, trades.Costs(), chance=False)
    assert upd["status"] == "closed" and upd["exit_reason"] == "target" and upd["risk_pct"] == pytest.approx(2.0)
    tight = runner.resolve({**ev, "stop": 99.8}, tape, trades.Costs(), chance=False)
    assert tight["status"] == "skipped"  # a 0.2% stop is under rule (a)'s 0.3%


def test_scores_one_position_at_a_time_and_categories(tmp_path):
    conn = store.connect(tmp_path / "brain.db")
    rows = []
    t = 1_672_531_200_000  # 2023-01-01
    for k in range(200):
        start = t + k * 6 * 86_400_000 + (0 if k < 100 else 600 * 86_400_000)  # 100 in H1, 100 in H2
        for dup in (0, 1):  # a second trade inside the first one is not counted
            rows.append({"symbol": "XRP", "tf": "15m", "trigger": "K1 engulfing", "side": 1, "candle": start - M15 + dup * M15,
                         "places": 1 | (1 << 8), "kind": "m", "order_time": start + dup * M15, "stop": 1.0,
                         "status": "closed", "entry_time": start + dup * M15, "risk_pct": 2.0,
                         "exit_time": start + 86_400_000, "exit_reason": "target" if k % 2 else "stop",
                         "r": 1.5 if k % 2 else -1.0, "mirror_r": -0.2, "shift_r": 0.0, "source": "history"})
    with conn:
        store.insert_events(conn, rows)
    n = scores.compute(conn, now_ms=t + 900 * 86_400_000)
    assert n == 4  # two pairs x two rules, L0 only
    row = conn.execute("SELECT n_all, r_all, n_h1, n_h2, category, mirror_h1, shift_h2 FROM scores WHERE setup = ?",
                       ("4h>15m|K1 engulfing|L0|a|long",)).fetchone()
    assert row[0] == 200 and row[1] == pytest.approx(0.25) and row[2] == 100 and row[3] == 100
    assert row[4] == "robust" and row[5] == pytest.approx(-0.2) and row[6] == pytest.approx(0.0)


def write_journal(path: Path, t, o, h, l, c, v, symbol: str = "XRP") -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE candles (symbol TEXT, timeframe TEXT, open_time INTEGER, open REAL, high REAL, low REAL,"
                 " close REAL, volume REAL, PRIMARY KEY (symbol, timeframe, open_time))")
    conn.executemany("INSERT INTO candles VALUES (?, '15m', ?, ?, ?, ?, ?, ?)",
                     [(symbol, int(a), *map(float, x)) for a, *x in zip(t, o, h, l, c, v)])
    rows = []
    for a, oo, hh, ll, cc in zip(t, o, h, l, c):  # 15 flat-ish 1m candles inside each 15m candle
        for m in range(15):
            p = oo + (cc - oo) * m / 14
            rows.append((symbol, int(a) + m * M1, p, max(p, min(hh, p * 1.001)), min(p, max(ll, p * 0.999)), p))
    conn.executemany("INSERT INTO candles VALUES (?, '1m', ?, ?, ?, ?, ?, 0)", rows)
    conn.commit()
    conn.close()


def test_step_records_events_notes_and_scores(settings, tmp_path):
    now = 1_700_000_000_000 // 86_400_000 * 86_400_000 + 190 * 86_400_000
    t, o, h, l, c, v = walk_candles(190 * 96, seed=5, start=now - 190 * 86_400_000)
    write_journal(Path(settings.journal.path), t, o, h, l, c, v)
    settings.brain.db = str(tmp_path / "brain.db")
    settings.brain.coins = ["XRP"]
    first = runner.step(settings, now_ms=int(t[-1]) + M15 + 5_000)
    assert first["events"] == 0 and first["notes"] == 4  # the first step starts recording from now on
    conn = store.connect(tmp_path / "brain.db")
    lines = json.loads(conn.execute("SELECT lines FROM notes WHERE symbol = 'XRP' AND tf = '4h'").fetchone()[0])
    assert lines and lines[0].startswith("Structure:")
    conn.execute("UPDATE state SET value = ? WHERE key = 'last:XRP:15m'", (json.dumps(int(t[-400])),))
    conn.commit()
    same = runner.step(settings, now_ms=int(t[-1]) + M15 + 8_000)
    assert same["events"] == 0 and same["notes"] == 0  # no new 15m candle: the coin is not read again
    conn.execute("DELETE FROM state WHERE key = 'seen15:XRP'")
    conn.commit()
    second = runner.step(settings, now_ms=int(t[-1]) + M15 + 10_000)
    assert second["events"] > 0
    statuses = {r[0] for r in conn.execute("SELECT DISTINCT status FROM events")}
    assert statuses & {"closed", "missed", "skipped", "open", "pending"}
    assert conn.execute("SELECT count(*) FROM events WHERE source = 'forward'").fetchone()[0] == second["events"]
    conn.close()
