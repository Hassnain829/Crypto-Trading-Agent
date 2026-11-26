"""Setup engine + tracker on synthetic snapshots and candles."""

import json

import pytest

from tradeagent.journal import connect, migrate
from tradeagent.setups.config import SetupParams, Variant, deep_merge, load_variants, register_variants
from tradeagent.setups.engine import SetupEngine
from tradeagent.sim.tracker import Tracker
from tradeagent.tv.snapshots import Snapshot, store_snapshot

M1, M5, H = 60_000, 300_000, 3_600_000
T0 = 1_790_000_100_000 - (1_790_000_100_000 % M5)  # a 5m boundary


def _values(buy=0, sell=0, hist=-1.0, vwap=100.0):
    return {
        "qtrend": {"buy": buy, "sell": sell, "strong_buy": 0, "strong_sell": 0, "trend_line": 100.0},
        "klinger": {"hist": hist, "kvo": 0.0, "signal": 0.0},
        "vwap": {"vwap": vwap, "upper1": None, "lower1": None, "upper2": None, "lower2": None},
        "zerolag": {"basis": 100.0, "upper_band": None, "lower_band": 99.0, "bullish_entry": 0,
                    "bearish_entry": 0, "bullish_trend": 0, "bearish_trend": 0},
        "atp_macd": {"hist": 0.0, "macd": 0.1, "signal": 0.0, "buy": 0, "sell": 0,
                     "bullish_divergence": 0, "bearish_divergence": 0},
    }


# Fixed rules (the original video checklist), so these tests do not change when config/setups.yaml evolves.
VIDEO_RULES = {
    "timeframes": ["5m", "15m"],
    "trigger": {"indicator": "qtrend", "long": "buy", "short": "sell"},
    "confirmation": {"window": 3, "klinger": True, "candle_direction": True},
    "filters": {"vwap": False, "macd_trend": False, "htf": "none", "min_stop_pct": 0.0},
    "stop": {"lookback": 10},
    "exit": {"mode": "fixed", "take_profit_r": 1.5, "partial_r": 1.0, "partial_fraction": 0.5, "trail_lookback": 3},
}


def _variant(name, override=None, role="challenger"):
    return Variant(name, SetupParams.model_validate(deep_merge(VIDEO_RULES, override or {})), role)


@pytest.fixture
def world(settings, repo_root):
    conn = connect(settings.resolve(settings.journal.path))
    migrate(conn)
    variants = [_variant("v0", role="baseline"), _variant("filter_vwap", {"filters": {"vwap": True}})]
    register_variants(conn, variants)
    # 5m candles: lows step down so the 10-candle stop is easy to predict (both stops > 1% away);
    # 1m candles flat at 100.
    rows5 = [("XRP", "5m", T0 + i * M5, 100.0, 101.5, 99.0 + 0.01 * (i % 7), 100.2, 1.0) for i in range(-15, 15)]
    rows1 = [("XRP", "1m", T0 + i * M1, 100.1, 100.3, 99.9, 100.1, 1.0) for i in range(-75, 75)]
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows5 + rows1)
    conn.commit()
    yield conn, variants, settings
    conn.close()


def _snap(conn, i, values, open_=100.0, close=100.2):
    store_snapshot(conn, Snapshot("XRP", "5m", T0 + i * M5, 1, T0 + i * M5 + M5 + 3000,
                                  values=values, ohlcv=[open_, 100.5, 99.0, close, 1.0]))


def test_trigger_confirms_within_window_and_opens_a_trade(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))        # trigger, Klinger red: not yet
    _snap(conn, 1, _values(hist=-1.0))                # still red
    _snap(conn, 2, _values(hist=2.0), close=100.4)    # green + bullish candle: confirmed
    counts = SetupEngine(settings, variants, conn).process()
    assert counts["trades_taken"] == 2  # v0 and filter_vwap (close 100.4 >= VWAP 100)
    trade = conn.execute("SELECT * FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()
    assert trade["side"] == "long" and trade["confirm_time"] == T0 + 2 * M5
    assert trade["entry_time"] == T0 + 3 * M5 and trade["entry_ref"] == pytest.approx(100.1)
    expected_stop = min(99.0 + 0.01 * (i % 7) for i in range(-7, 3))  # last 10 candles up to the confirming one
    assert trade["stop_initial"] == pytest.approx(expected_stop)
    assert trade["target"] == pytest.approx(100.1 + 1.5 * (100.1 - expected_stop))
    assert conn.execute("SELECT status FROM setups WHERE variant_id = ?", (trade["variant_id"],)).fetchone()[0] == "confirmed"


def test_window_expiry_cancellation_and_filters(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1))                    # long trigger, never confirmed...
    _snap(conn, 1, _values(sell=1))                   # ...cancelled by a short trigger
    for i in range(2, 6):
        _snap(conn, i, _values(hist=1.0), close=100.4)   # green: never confirms a short -> expires
    counts = SetupEngine(settings, variants, conn).process()
    statuses = dict(conn.execute("SELECT side, status FROM setups WHERE variant_id LIKE 'v0-%'").fetchall())
    assert statuses == {"long": "cancelled", "short": "expired"}
    assert counts["trades_taken"] == 0

    # A short that confirms below VWAP passes; a long below VWAP is a counterfactual for filter_vwap.
    _snap(conn, 6, _values(buy=1, hist=1.0, vwap=101.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    rows = dict(conn.execute("SELECT variant_id, taken FROM trades WHERE confirm_time = ?", (T0 + 6 * M5,)).fetchall())
    taken = {k.split("-")[0]: v for k, v in rows.items()}
    assert taken == {"v0": 1, "filter_vwap": 0}
    reason = conn.execute("SELECT reason FROM trades WHERE variant_id LIKE 'filter_vwap-%'").fetchone()[0]
    assert reason == "vwap"


def test_processing_twice_creates_nothing_new(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    engine = SetupEngine(settings, variants, conn)
    engine.process()
    before = conn.execute("SELECT count(*) FROM trades").fetchone()[0]
    conn.execute("DELETE FROM engine_state")  # simulate lost progress: replay must not duplicate
    conn.commit()
    engine.process()
    assert conn.execute("SELECT count(*) FROM trades").fetchone()[0] == before == 2


def test_engine_waits_for_the_entry_candle(world):
    conn, variants, settings = world
    _snap(conn, 20, _values(buy=1, hist=2.0), close=100.4)  # entry candle (T0 + 21*5m) not stored yet
    counts = SetupEngine(settings, variants, conn).process()
    assert counts["candles"] == 0 and counts["trades_taken"] == 0


def test_tracker_closes_the_trade_at_the_target(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    trade = conn.execute("SELECT id, target, entry_time FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()
    hit = trade["entry_time"] + 80 * M1
    conn.execute("INSERT OR REPLACE INTO candles VALUES ('XRP', '1m', ?, 100.1, ?, 100.0, 100.2, 1.0)",
                 (hit, trade["target"] + 0.01))
    conn.commit()
    Tracker(settings, conn).update()
    row = conn.execute("SELECT status, exit_reason, exit_time, r_gross, r_net, fees_r FROM trades WHERE id = ?",
                       (trade["id"],)).fetchone()
    assert (row["status"], row["exit_reason"], row["exit_time"]) == ("closed", "target", hit)
    assert row["r_gross"] == pytest.approx(1.5)
    assert row["r_net"] < row["r_gross"] and row["fees_r"] > 0
    state = json.loads(conn.execute("SELECT state_json FROM trades WHERE id = ?", (trade["id"],)).fetchone()[0])
    assert state["closed"] is True


def test_open_trades_of_a_removed_coin_become_invalid_instead_of_staying_open(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    del settings.exchange.symbols["XRP"]  # XRP removed from the market data: no more candles will come
    counts = Tracker(settings, conn).update()
    rows = conn.execute("SELECT status, reason FROM trades WHERE symbol = 'XRP' AND taken = 1").fetchall()
    assert rows and all(r["status"] == "invalid" and "removed" in r["reason"] for r in rows)
    assert counts["invalid_removed_coin"] == len(rows)


def _with(world, repo_root, custom):
    """The world's variants plus custom ones (overrides on the fixed video rules)."""
    conn, variants, settings = world
    extra = [_variant(name, override) for name, override in custom.items()]
    register_variants(conn, variants + extra)
    return conn, variants + extra, settings


def _trade(conn, name, side=None):
    query = "SELECT * FROM trades WHERE variant_id LIKE ?" + (" AND side = ?" if side else "")
    return conn.execute(query, (f"{name}-%", side) if side else (f"{name}-%",)).fetchone()


def test_own_trend_and_session_filters(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={
        "zl_own": {"filters": {"zl_own": True}},
        "day": {"filters": {"session_utc": [7, 21]}},
        "night": {"filters": {"session_utc": [0, 7]}},
    })
    _snap(conn, 0, _values(sell=1, hist=-2.0), open_=100.4, close=100.0)  # short against a bullish Zero Lag
    SetupEngine(settings, variants, conn).process()
    assert _trade(conn, "v0")["taken"] == 1
    assert (_trade(conn, "zl_own")["taken"], _trade(conn, "zl_own")["reason"]) == (0, "zl_own")
    assert _trade(conn, "day")["taken"] == 1  # entry at 14:20 UTC
    assert (_trade(conn, "night")["taken"], _trade(conn, "night")["reason"]) == (0, "session")


def test_against_4h_filter(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={"against": {"filters": {"htf": "against_4h"}}})
    four_hours = 4 * H
    bar_4h = T0 - T0 % four_hours - four_hours  # the last closed 4h candle at the entry
    bear = _values()
    bear["zerolag"].update(lower_band=None, upper_band=101.0)
    store_snapshot(conn, Snapshot("XRP", "4h", bar_4h, 1, bar_4h + four_hours + 3000, values=bear,
                                  ohlcv=[100.0, 101.0, 99.0, 100.5, 1.0]))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # long while the 4h trend is bearish: against it
    _snap(conn, 1, _values(sell=1, hist=-2.0), open_=100.4, close=100.0)  # short: with the 4h trend
    SetupEngine(settings, variants, conn).process()
    assert _trade(conn, "against", side="long")["taken"] == 1
    short = _trade(conn, "against", side="short")
    assert (short["taken"], short["reason"]) == (0, "htf_against_4h")


def test_moved_stops_keep_the_baseline_target(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={
        "wide": {"stop": {"multiplier": 2.0}},
        "hourly": {"stop": {"anchor": "1h"}},
    })
    hour = T0 - T0 % H
    conn.executemany("INSERT INTO candles VALUES ('XRP', '1h', ?, 100.0, 100.6, ?, 100.2, 1.0)",
                     [(hour - k * H, 98.0 if k == 6 else 99.5) for k in range(1, 11)])
    conn.commit()
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    base, wide, hourly = (_trade(conn, name) for name in ("v0", "wide", "hourly"))
    distance = base["entry_ref"] - base["stop_initial"]
    assert wide["stop_initial"] == pytest.approx(base["entry_ref"] - 2 * distance)
    assert hourly["stop_initial"] == pytest.approx(98.0)  # the 1h swing is further than the 5m swing
    assert wide["target"] == pytest.approx(base["target"]) and hourly["target"] == pytest.approx(base["target"])


def test_opposite_signal_closes_the_trade_at_the_next_open(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={"opposite": {"exit": {"opposite_signal": True}}})
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # long, entry at T0 + 5m
    _snap(conn, 3, _values(sell=1, hist=-2.0), open_=100.4, close=100.0)  # opposite arrow on candle 3
    counts = SetupEngine(settings, variants, conn).process()
    assert counts["exits_scheduled"] == 1
    Tracker(settings, conn).update()
    long_trade = _trade(conn, "opposite", side="long")
    assert (long_trade["status"], long_trade["exit_reason"]) == ("closed", "opposite signal")
    assert long_trade["exit_time"] == T0 + 4 * M5  # the 1m open right after candle 3 closed
    assert _trade(conn, "v0", side="long")["status"] == "open"  # the baseline keeps its trade


def test_time_stop_closes_after_n_candles(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={"timed": {"exit": {"max_candles": 3}}})
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    Tracker(settings, conn).update()
    timed = _trade(conn, "timed")
    assert (timed["status"], timed["exit_reason"]) == ("closed", "time stop")
    assert timed["exit_time"] == timed["entry_time"] + 3 * M5
    assert _trade(conn, "v0")["status"] == "open"


def test_atp_macd_trigger(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={
        "macd": {"trigger": {"indicator": "atp_macd", "long": "buy", "short": "sell"}}})
    values = _values(hist=2.0)
    values["atp_macd"]["buy"] = 1  # no Q-Trend arrow: only the MACD variant may trade
    _snap(conn, 0, values, close=100.4)
    SetupEngine(settings, variants, conn).process()
    assert _trade(conn, "macd")["side"] == "long" and _trade(conn, "v0") is None


def test_limit_entry_fills_only_when_the_entry_minute_trades_through(world, repo_root):
    conn, variants, settings = _with(world, repo_root, custom={"limit": {"entry": {"mode": "limit"}}})
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # entry minute T0+5m: low 99.9 < open 100.1
    with conn:  # the next long's entry minute never trades below its open
        conn.execute("UPDATE candles SET low = open WHERE symbol = 'XRP' AND timeframe = '1m' AND open_time = ?",
                     (T0 + 6 * M5,))
    _snap(conn, 5, _values(buy=1, hist=2.0), close=100.4)
    counts = SetupEngine(settings, variants, conn).process()
    filled, missed = conn.execute(
        "SELECT * FROM trades WHERE variant_id LIKE 'limit-%' ORDER BY entry_time").fetchall()
    assert filled["status"] == "open" and json.loads(filled["state_json"])["entry_fill"] == pytest.approx(100.1)
    assert (missed["status"], missed["reason"]) == ("missed", "limit not filled")
    assert counts["trades_missed"] == 1
    assert conn.execute("SELECT count(*) FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0] == 2


def test_the_real_setups_file_loads(repo_root):
    from tradeagent.tv.catalog import load_catalog

    variants = load_variants(repo_root / "config" / "setups.yaml", load_catalog(repo_root / "config" / "indicators.yaml"))
    assert variants[0].role == "baseline" and len({v.name for v in variants}) == len(variants)


def test_engine_waits_for_a_quiet_entry_minute_to_get_its_candle(world):
    conn, variants, settings = world
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     [("XRP", "1m", T0 + i * M1, 100.1, 100.3, 99.9, 100.1, 1.0) for i in (76, 77)])
    _snap(conn, 14, _values(buy=1, hist=2.0), close=100.4)  # entry minute T0+75m: no trades, no candle yet
    counts = SetupEngine(settings, variants, conn).process()
    assert counts["no_entry_candle"] == 0 and counts["trades_taken"] == 0  # waited instead of skipping the signal
    conn.execute("INSERT INTO candles VALUES ('XRP', '1m', ?, 100.1, 100.1, 100.1, 100.1, 0)", (T0 + 75 * M1,))
    counts = SetupEngine(settings, variants, conn).process()  # the flat candle arrived once the minute settled
    assert counts["trades_taken"] == 2


def test_a_new_option_at_its_default_keeps_the_variant_ids():
    from tradeagent.setups.config import hashable_params

    plain = _variant("v0")
    explicit = _variant("v0", {"entry": {"limit_minutes": 1}})
    assert plain.id == explicit.id  # adding an option must not rename stored variants
    assert "limit_minutes" not in hashable_params(plain.params)["entry"]
    assert _variant("v0", {"entry": {"limit_minutes": 3}}).id != plain.id


def test_a_resting_limit_order_fills_in_a_later_minute(world, repo_root):
    conn, variants, settings = world
    resting = _variant("rest3", {"entry": {"mode": "limit", "limit_minutes": 3}}, role="baseline")
    one = _variant("rest1", {"entry": {"mode": "limit", "limit_minutes": 1}})
    register_variants(conn, [resting, one])
    entry = T0 + 5 * M1  # the confirming candle (i=0) closes at T0+5m
    conn.execute("UPDATE candles SET low = 100.1 WHERE timeframe = '1m' AND open_time IN (?, ?)",
                 (entry, entry + M1))  # minutes 1 and 2 do not trade through 100.1
    conn.execute("UPDATE candles SET low = 100.0 WHERE timeframe = '1m' AND open_time = ?", (entry + 2 * M1,))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [resting, one], conn).process()
    rows = {r["variant_id"].split("-")[0]: r for r in conn.execute("SELECT * FROM trades")}
    assert rows["rest1"]["status"] == "missed"
    assert rows["rest3"]["status"] == "open" and rows["rest3"]["entry_time"] == entry + 2 * M1
    assert rows["rest3"]["entry_ref"] == pytest.approx(100.1)  # the price of the first minute's open


def test_an_offset_limit_waits_for_a_pullback_and_keeps_the_planned_target(world):
    conn, variants, settings = world
    pull = _variant("pull", {"entry": {"mode": "limit", "limit_minutes": 30, "offset_r": 0.5}}, role="baseline")
    register_variants(conn, [pull])
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [pull], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    swing = min(99.0 + 0.01 * (i % 7) for i in range(-7, 3))
    reference = 100.1 - swing
    assert t["status"] == "missed"  # the 1m lows (99.9) never reach the price halfway to the stop
    conn.execute("DELETE FROM trades")
    conn.execute("DELETE FROM setups")
    conn.execute("DELETE FROM engine_state")
    conn.execute("UPDATE candles SET low = 99.0 WHERE timeframe = '1m' AND open_time = ?", (T0 + 9 * M1,))
    SetupEngine(settings, [pull], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert t["status"] == "open" and t["entry_time"] == T0 + 9 * M1
    assert t["entry_ref"] == pytest.approx(100.1 - 0.5 * reference)
    assert t["target"] == pytest.approx(100.1 + 1.5 * reference)  # the planned target, not 1.5R from the fill


def test_trend_15m_filters_5m_signals_against_the_15m_trend(world):
    conn, variants, settings = world
    with15 = _variant("with15", {"filters": {"trend_15m": True}}, role="baseline")
    register_variants(conn, [with15])
    bearish15 = {"zerolag": {"upper_band": 101.0, "lower_band": None, "basis": 100.0}}
    store_snapshot(conn, Snapshot("XRP", "15m", T0 - 15 * M1, 1, T0, values=bearish15, ohlcv=[100, 101, 99, 100, 1]))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [with15], conn).process()
    t = conn.execute("SELECT taken, reason FROM trades").fetchone()
    assert (t["taken"], t["reason"]) == (0, "trend_15m")


def test_a_stop_floor_widens_a_tight_swing_instead_of_skipping_it(world):
    conn, variants, settings = world
    floor = _variant("floor", {"filters": {"min_stop_pct": 1.5}, "stop": {"min_pct": 1.5}}, role="baseline")
    skip = _variant("skip", {"filters": {"min_stop_pct": 1.5}})
    register_variants(conn, [floor, skip])
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # the swing stop is ~1.1% below the 100.1 entry
    SetupEngine(settings, [floor, skip], conn).process()
    rows = {r["variant_id"].split("-")[0]: r for r in conn.execute("SELECT * FROM trades")}
    assert (rows["skip"]["taken"], rows["skip"]["reason"]) == (0, "min_stop_pct")
    f = rows["floor"]
    assert f["taken"] == 1 and f["stop_initial"] == pytest.approx(100.1 * (1 - 0.015))
    assert f["target"] == pytest.approx(100.1 + 1.5 * 100.1 * 0.015)


def test_a_15m_trendline_breakout_before_the_confirmation_makes_a_trade_quality_a(world):
    conn, variants, settings = world
    confirm_close = T0 + 3 * M5  # the confirming 5m candle (i = 2) closes here
    # a same-direction 15m Trendline breakout that closed 30 minutes earlier
    store_snapshot(conn, Snapshot("XRP", "15m", confirm_close - 3 * 900_000, 1, confirm_close,
                                  values={"trendline": {"long": 1, "short": 0}}, ohlcv=[100, 101, 99, 100.5, 1.0]))
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["quality"] == "A" and "trendline long breakout" in ctx["quality_reason"]


def test_without_a_recent_breakout_the_trade_is_quality_b(world):
    conn, variants, settings = world
    confirm_close = T0 + 3 * M5
    # an opposite-direction breakout, and a same-direction one that is too old (3 hours)
    store_snapshot(conn, Snapshot("XRP", "15m", confirm_close - 2 * 900_000, 1, confirm_close,
                                  values={"trendline": {"long": 0, "short": 1}}, ohlcv=[100, 101, 99, 100.5, 1.0]))
    store_snapshot(conn, Snapshot("XRP", "15m", confirm_close - 12 * 900_000, 1, confirm_close,
                                  values={"trendline": {"long": 1, "short": 0}}, ohlcv=[100, 101, 99, 100.5, 1.0]))
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["quality"] == "B" and ctx["quality_reason"] is None


def _open_interest(conn, at, now_amount, before_amount):
    """The 15m OI snapshot at or before `at`, and the one 4 hours earlier."""
    snap = at - at % 900_000
    conn.executemany("INSERT INTO open_interest (symbol, time, amount, value) VALUES ('XRP', ?, ?, NULL)",
                     [(snap, now_amount), (snap - 4 * 3_600_000, before_amount)])
    conn.commit()


def test_open_interest_rising_into_the_signal_makes_a_trade_quality_a(world):
    conn, variants, settings = world
    _open_interest(conn, T0 + 3 * M5, 101.5, 100.0)  # +1.5% in 4 hours, no Trendline breakout
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["quality"] == "A" and ctx["quality_reason"] == "open interest +1.5% in the last 4 h"
    assert ctx["oi_change_4h"] == pytest.approx(0.015)


def test_open_interest_rising_less_than_one_percent_stays_quality_b(world):
    conn, variants, settings = world
    _open_interest(conn, T0 + 3 * M5, 100.5, 100.0)
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["quality"] == "B" and ctx["oi_change_4h"] == pytest.approx(0.005)  # recorded for the forward check


def test_open_interest_is_synced_in_15m_snapshots(world):
    from tradeagent.market.candles import OI_STEP_MS, sync_open_interest

    conn, _variants, _settings = world
    now = 1_791_000_000_000 - 1_791_000_000_000 % OI_STEP_MS

    class Venue:
        class exchange:
            has = {"fetchOpenInterestHistory": True}

        calls: list[int] = []

        def fetch_open_interest_history(self, ref, since=None, limit=500):
            self.calls.append(since)
            times = range(since - since % OI_STEP_MS, now + 2 * OI_STEP_MS, OI_STEP_MS)  # one beyond now: not closed
            return [{"timestamp": t, "openInterestAmount": 1000.0 + i, "openInterestValue": None}
                    for i, t in enumerate(times) if t >= since][:limit]

    venue = Venue()
    added = sync_open_interest(conn, venue, "XRP", "XRP/USDT:USDT", now)
    assert added == 5 * 96 + 1  # five days of 15m snapshots, up to now
    assert sync_open_interest(conn, venue, "XRP", "XRP/USDT:USDT", now) == 0  # nothing new
    assert conn.execute("SELECT max(time) FROM open_interest").fetchone()[0] == now
    venue.exchange.has = {}
    assert sync_open_interest(conn, venue, "XRP", "XRP/USDT:USDT", now + OI_STEP_MS) == 0  # venue without OI history


def test_market_flow_is_synced_in_5m_steps(world):
    from tradeagent.market.candles import FLOW_KINDS, FLOW_STEP_MS, sync_market_flow

    conn, _variants, _settings = world
    now = 1_791_000_000_000 - 1_791_000_000_000 % FLOW_STEP_MS

    class Venue:
        calls: list[tuple] = []

        def fetch_market_flow(self, ref, kind, since, until, limit=500):
            self.calls.append((kind, since, until))
            times = range(since - since % FLOW_STEP_MS, until + 2 * FLOW_STEP_MS, FLOW_STEP_MS)  # one beyond: dropped
            return [(t, 1.0 + i / 1000) for i, t in enumerate(times) if t >= since][:limit + 1]

    venue = Venue()
    added = sync_market_flow(conn, venue, "XRP", "XRP/USDT:USDT", now)
    assert added == len(FLOW_KINDS) * (2 * 288 + 1)  # two days of 5m values for each kind, up to now
    assert all(until - since <= 499 * FLOW_STEP_MS for _kind, since, until in venue.calls)  # pages of 500
    assert sync_market_flow(conn, venue, "XRP", "XRP/USDT:USDT", now) == 0  # nothing new
    assert conn.execute("SELECT max(time) FROM market_flow WHERE kind = 'taker'").fetchone()[0] == now

    class OtherVenue:
        pass

    assert sync_market_flow(conn, OtherVenue(), "XRP", "XRP/USDT:USDT", now + FLOW_STEP_MS) == 0  # no such statistics


def test_market_flow_is_recorded_on_the_trade_from_data_known_then(world):
    import math

    conn, variants, settings = world
    at = T0 + 3 * M5  # the trade's order time (confirmed on the candle at i = 2)
    m15 = 900_000
    base = at - at % m15
    closes = [100.0]
    for k in range(96):  # +2, -1, +2, -1 ...: net 48 over a path of 144, an efficiency ratio of 1/3
        closes.append(closes[-1] + (2.0 if k % 2 == 0 else -1.0))
    rows15 = [("XRP", "15m", base - (97 - j) * m15, c, c, c, c, 1.0) for j, c in enumerate(closes)]
    rows15.append(("XRP", "15m", base, 500.0, 500.0, 500.0, 500.0, 1.0))  # still open at the decision: not used
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows15)
    flow = [("XRP", "taker", at - M5 - k * M5, 2.0 if k < 12 else 0.5) for k in range(48)]  # complete periods
    flow.append(("XRP", "taker", at, 100.0))  # the period starting at the decision has not finished: not used
    flow += [("XRP", "top_account", at - M5, 1.5), ("XRP", "top_account", at - 4 * H - M5, 1.2),
             ("XRP", "top_account", at + M5, 9.9),  # a later snapshot: not used
             ("XRP", "top_position", at - 2 * M5, 0.9)]
    conn.executemany("INSERT INTO market_flow (symbol, kind, time, value) VALUES (?, ?, ?, ?)", flow)
    conn.executemany("INSERT INTO funding (symbol, funding_time, rate) VALUES ('XRP', ?, ?)",
                     [(at - 2 * H, 0.0001), (at - 20 * H, 0.0009), (at + H, 0.0005)])
    conn.commit()
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    flow_ctx = ctx["market_flow"]
    assert flow_ctx["er_24h"] == pytest.approx(1 / 3)
    assert flow_ctx["taker_1h"] == pytest.approx(2.0)
    assert flow_ctx["taker_4h"] == pytest.approx(math.sqrt(0.5))  # 12 x 2.0 and 36 x 0.5, geometric mean
    assert flow_ctx["top_account"] == 1.5 and flow_ctx["top_account_4h"] == 1.2
    assert flow_ctx["top_position"] == 0.9 and flow_ctx["top_position_4h"] is None
    assert flow_ctx["global_account"] is None and flow_ctx["global_account_4h"] is None
    assert flow_ctx["funding"] == 0.0001


def test_crt_of_the_closed_4h_and_1h_candles_is_recorded_on_the_trade(world):
    conn, variants, settings = world
    at = T0 + 3 * M5  # the trade's order time (confirmed on the candle at i = 2)
    m15, h4 = 900_000, 4 * H
    end4 = at // h4 * h4  # the newest closed 4h candle ends here; the 1h candles after it belong to the open 4h one
    rows = []

    def candles(start, n, high, low, close, first_high=None, first_low=None):
        for k in range(n):
            rows.append(("XRP", "15m", start + k * m15, close, first_high if k == 0 and first_high else high,
                         first_low if k == 0 and first_low else low, close, 1.0))

    candles(end4 - 3 * h4, 16, 120.0, 80.0, 100.0)
    candles(end4 - 2 * h4, 16, 110.0, 90.0, 100.0)  # c1, range 110 / 90; inside the candle before it: no CRT then
    candles(end4 - h4, 16, 105.0, 95.0, 100.0, first_high=112.0)  # c2: above 110, closed back inside: bearish
    candles(end4, 4, 104.0, 98.0, 100.0)  # 1h c1, range 104 / 98
    candles(end4 + H, 4, 103.0, 99.0, 101.0, first_low=97.0)  # 1h c2: below 98, closed back inside: bullish
    candles(end4 + 2 * H, (at - end4 - 2 * H) // m15, 100.0, 100.0, 100.0)
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["crt"] == {"4h": -1, "4h_range": [110.0, 90.0], "4h_prev": 0, "1h": 1, "1h_range": [104.0, 98.0]}
    assert ctx["quality"] == "B"  # recorded only: no effect on the size tier


def test_crt_is_none_without_all_the_candles(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["crt"] == {"4h": None, "4h_prev": None, "1h": None}


def test_the_15m_rsi_divergence_is_recorded_on_the_trade(world):
    import numpy as np

    from tradeagent.brain import methods

    conn, variants, settings = world
    at = T0 + 3 * M5  # the trade's order time (a long, confirmed on the candle at i = 2)
    m15 = 900_000
    last_open = (at - m15) // m15 * m15  # the newest 15m candle closed by `at`
    rng = np.random.default_rng(15)  # a random walk with a bullish regular divergence confirmed 5 candles before `at`
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, 600)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.002, 600)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.002, 600)))
    t = last_open - 599 * m15 + np.arange(600) * m15
    rows = [("XRP", "15m", int(a), *map(float, x), 1.0) for a, *x in zip(t, o, h, l, c)]
    rows.append(("XRP", "15m", last_open + m15, 60.0, 61.0, 10.0, 11.0, 1.0))  # after `at`: never used
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    rd = ctx["rsi_div"]
    assert rd["regular_with"] and rd["regular_with_ago"] == 5 and not rd["regular_against"]
    assert rd["rsi"] == pytest.approx(round(float(methods.rsi(c)[-1]), 2))
    assert set(rd) == {"rsi", *(f"{k}_{n}{x}" for k in ("regular", "hidden") for n in ("with", "against") for x in ("", "_ago"))}
    assert ctx["quality"] == "B"  # recorded only: no effect on the size tier


def test_the_rsi_divergence_record_is_empty_without_enough_candles(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["rsi_div"] == {"rsi": None}


def _squeeze_snaps(conn, states, momentum):
    """15m-free squeeze history on the trade's 5m chart: `states` for the candles up to the confirming one (i = 2)."""
    confirm = T0 + 2 * M5
    for k, state in enumerate(reversed(states)):
        t = confirm - k * M5
        row = conn.execute("SELECT values_json FROM snapshots WHERE symbol = 'XRP' AND timeframe = '5m' AND bar_time = ?",
                           (t,)).fetchone()
        values = json.loads(row[0]) if row else {}
        values["squeeze"] = {"state": state, "momentum": momentum if k == 0 else -1.0}
        if row:
            conn.execute("UPDATE snapshots SET values_json = ? WHERE symbol = 'XRP' AND timeframe = '5m' AND bar_time = ?",
                         (json.dumps(values), t))
        else:
            store_snapshot(conn, Snapshot("XRP", "5m", t, 1, t + M5, values=values, ohlcv=[100, 101, 99, 100, 1.0]))
    conn.commit()


def test_a_released_squeeze_with_momentum_is_recorded_on_the_trade(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    _squeeze_snaps(conn, [5, 5, 5, 5, 6, 6, 6], momentum=0.8)  # released 3 candles ago, momentum up for a long
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["sqz_fire"] is True and ctx["sqz_momentum"] == 0.8
    assert ctx["quality"] == "B"  # recorded only: no effect on the size tier yet


def test_no_release_or_missing_squeeze_values_are_recorded_as_such(world):
    conn, variants, settings = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()  # no squeeze values on the chart yet
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["sqz_fire"] is None and ctx["sqz_momentum"] is None


# ---- dip entry (entry.dip_5m_minutes; research 2026-10-21) -------------------------------------------------------
def _dip_variant(minutes=60):
    return _variant("dip", {"entry": {"mode": "limit", "dip_5m_minutes": minutes}}, role="baseline")


def test_a_dip_entry_waits_for_the_first_5m_candle_against_the_trade(world):
    conn, variants, settings = world
    dip = _dip_variant()
    register_variants(conn, [dip])
    # the signal candle (i=0) closes at T0+5m; the 5m candles after it are bullish until the one at T0+15m (bearish)
    conn.execute("UPDATE candles SET close = 99.95 WHERE timeframe = '5m' AND open_time = ?", (T0 + 3 * M5,))
    conn.execute("UPDATE candles SET open = 100.05 WHERE timeframe = '1m' AND open_time = ?", (T0 + 4 * M5,))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [dip], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    swing = min(99.0 + 0.01 * (i % 7) for i in range(-7, 3))
    assert t["status"] == "open" and t["entry_time"] == T0 + 4 * M5  # the open after the bearish 5m candle
    assert t["entry_ref"] == pytest.approx(100.05)
    assert t["target"] == pytest.approx(100.1 + 1.5 * (100.1 - swing))  # the planned target, not 1.5R from the fill
    assert t["stop_initial"] == pytest.approx(swing)
    assert json.loads(t["context_json"])["dip_entry"] == {"minutes": 15, "dip_found": True, "missed": None}


def test_without_a_dip_the_entry_comes_at_the_end_of_the_wait(world):
    conn, variants, settings = world
    dip = _dip_variant(15)
    register_variants(conn, [dip])
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # every 5m candle is bullish: no dip
    SetupEngine(settings, [dip], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert t["status"] == "open" and t["entry_time"] == T0 + M5 + 15 * M1
    assert json.loads(t["context_json"])["dip_entry"]["dip_found"] is False


def test_a_setup_that_reaches_its_stop_while_waiting_is_not_entered(world):
    conn, variants, settings = world
    dip = _dip_variant(30)
    register_variants(conn, [dip])
    conn.execute("UPDATE candles SET low = 98.0 WHERE timeframe = '1m' AND open_time = ?", (T0 + M5 + 7 * M1,))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [dip], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert t["status"] == "missed" and "stop reached before the dip entry" in t["reason"]
    assert t["taken"] == 1  # the rules took it; it was just never entered (like an unfilled limit)


def test_the_engine_waits_until_a_dip_entry_is_known(world):
    conn, variants, settings = world
    dip = _dip_variant(60)
    register_variants(conn, [dip])
    _snap(conn, 10, _values(buy=1, hist=2.0), close=100.4)  # decided at T0+55m; the 5m candles end at T0+75m
    counts = SetupEngine(settings, [dip], conn).process()
    assert counts["candles"] == 0 and conn.execute("SELECT count(*) FROM trades").fetchone()[0] == 0
    conn.execute("UPDATE candles SET close = 99.95 WHERE timeframe = '5m' AND open_time = ?", (T0 + 12 * M5,))
    conn.commit()
    SetupEngine(settings, [dip], conn).process()  # the dip at T0+60m is now known: entry at T0+65m
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert t["status"] == "open" and t["entry_time"] == T0 + 13 * M5


def test_a_waiting_dip_variant_does_not_hold_up_the_other_variants(world):
    conn, variants, settings = world
    dip = _dip_variant(60)
    register_variants(conn, variants + [dip])
    _snap(conn, 10, _values(buy=1, hist=2.0), close=100.4)  # the dip variant must wait; v0 enters at once
    SetupEngine(settings, variants + [dip], conn).process()
    names = {r[0].split("-")[0] for r in conn.execute("SELECT variant_id FROM trades")}
    assert "v0" in names and "dip" not in names
    progress = dict(conn.execute("SELECT key, value FROM engine_state").fetchall())
    assert int(progress["engine:XRP:5m"]) == T0 + 10 * M5 and int(progress.get("engine:XRP:5m:dip", 0)) < T0 + 10 * M5


def test_snapshots_are_read_in_batches_without_skipping_any(world, monkeypatch):
    import tradeagent.setups.engine as engine_module

    conn, variants, settings = world
    monkeypatch.setattr(engine_module, "BATCH", 2)
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    for i in range(1, 5):
        _snap(conn, i, _values(hist=-1.0))
    _snap(conn, 5, _values(hist=2.0), close=100.4)  # too late for the first trigger (window 3): it expired
    _snap(conn, 6, _values(buy=1, hist=2.0), close=100.4)  # a new trigger that confirms on its own candle
    counts = SetupEngine(settings, variants, conn).process()
    assert counts["candles"] == 7  # every candle once, across four batches
    assert conn.execute("SELECT max(value) FROM engine_state WHERE key = 'engine:XRP:5m'").fetchone()[0] == str(T0 + 6 * M5)
    assert conn.execute("SELECT count(*) FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0] == 1


def test_a_signal_right_after_a_btc_shock_is_skipped_and_the_move_is_recorded(world):
    conn, variants, settings = world
    shock = _variant("shock", {"filters": {"btc_shock_wait_minutes": 60}}, role="baseline")
    register_variants(conn, [shock])
    decision = T0 + M5  # the confirming candle (i=0) closes here
    conn.executemany("INSERT INTO candles VALUES ('BTC', '5m', ?, ?, ?, ?, ?, 1.0)", [
        (decision - 40 * M1, 100.0, 103.0, 99.5, 102.5),  # +2.5% in one 5m candle, 40 minutes before
        (decision - 10 * M1, 102.5, 102.8, 102.3, 102.6)])
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [shock], conn).process()
    t = conn.execute("SELECT taken, reason, context_json FROM trades").fetchone()
    assert (t["taken"], t["reason"]) == (0, "btc_shock")
    assert json.loads(t["context_json"])["btc_move_5m"] == pytest.approx(0.025)


def test_a_signal_in_a_fear_and_greed_extreme_is_skipped(world):
    conn, variants, settings = world
    fg = _variant("fg", {"filters": {"fear_greed_extremes": [20, 80]}}, role="baseline")
    register_variants(conn, [fg])
    day = (T0 // 86_400_000) * 86_400_000
    conn.execute("INSERT INTO fear_greed (time, value, classification) VALUES (?, 85, 'Extreme Greed')", (day,))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [fg], conn).process()
    t = conn.execute("SELECT taken, reason, context_json FROM trades").fetchone()
    assert (t["taken"], t["reason"]) == (0, "fear_greed") and json.loads(t["context_json"])["fear_greed"] == 85
    conn.execute("DELETE FROM trades")
    conn.execute("DELETE FROM setups")
    conn.execute("DELETE FROM engine_state")
    conn.execute("UPDATE fear_greed SET value = 50")
    SetupEngine(settings, [fg], conn).process()
    assert conn.execute("SELECT taken FROM trades").fetchone()[0] == 1


def test_news_filter_options_are_checked_and_keep_old_variant_ids():
    from pydantic import ValidationError

    from tradeagent.market.fear_greed import parse

    assert _variant("v0", {"filters": {"btc_shock_wait_minutes": 0, "fear_greed_extremes": None}}).id == _variant("v0").id
    with pytest.raises(ValidationError):
        _variant("v0", {"filters": {"fear_greed_extremes": [80, 20]}})
    rows = parse('{"data": [{"value": "25", "value_classification": "Extreme Fear", "timestamp": "1760918400"}]}')
    assert rows == [(1_760_918_400_000, 25, "Extreme Fear")]


def test_dip_entry_options_are_checked_and_keep_old_variant_ids():
    from pydantic import ValidationError

    assert _variant("v0", {"entry": {"dip_5m_minutes": 0}}).id == _variant("v0").id
    assert _variant("v0", {"entry": {"dip_5m_minutes": 60}}).id != _variant("v0").id
    with pytest.raises(ValidationError):
        _variant("v0", {"entry": {"dip_5m_minutes": 7}})
    with pytest.raises(ValidationError):
        _variant("v0", {"entry": {"mode": "limit", "dip_5m_minutes": 60, "offset_r": 0.3}})


def _btc(conn, at, close_now, close_before, hours=12):
    """BTC 5m candles that close at `at` and `hours` earlier."""
    conn.executemany("INSERT INTO candles VALUES ('BTC', '5m', ?, ?, ?, ?, ?, 1.0)", [
        (at - M5, close_now, close_now, close_now, close_now),
        (at - hours * H - M5, close_before, close_before, close_before, close_before)])
    conn.commit()


def test_a_signal_against_a_btc_move_is_skipped(world):
    conn, variants, settings = world
    skip = _variant("skip", {"filters": {"btc_against_pct": 2.0}}, role="baseline")
    register_variants(conn, [skip])
    _btc(conn, T0 + M5, 100.0, 103.0)  # BTC -2.9% over the 12 hours before the long signal's decision
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    SetupEngine(settings, [skip], conn).process()
    t = conn.execute("SELECT taken, reason, context_json FROM trades").fetchone()
    assert (t["taken"], t["reason"]) == (0, "btc_against")
    assert json.loads(t["context_json"])["btc_change"] == pytest.approx(100 / 103 - 1)


def test_btc_moving_the_trades_way_is_taken_and_makes_it_quality_a_when_turned_on(world):
    conn, variants, settings = world
    skip = _variant("skip", {"filters": {"btc_against_pct": 2.0}}, role="baseline")
    register_variants(conn, [skip])
    _btc(conn, T0 + M5, 102.5, 100.0)  # BTC +2.5%: the long goes with it
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    settings.quality.btc_move = None
    SetupEngine(settings, [skip], conn).process()
    t = conn.execute("SELECT taken, context_json FROM trades").fetchone()
    ctx = json.loads(t["context_json"])
    assert t["taken"] == 1 and ctx["quality"] == "B" and ctx["btc_change"] == pytest.approx(0.025)
    for table in ("trades", "setups", "engine_state"):
        conn.execute(f"DELETE FROM {table}")
    settings.quality.btc_move = 0.02
    SetupEngine(settings, [skip], conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades").fetchone()[0])
    assert ctx["quality"] == "A" and ctx["quality_reason"] == "BTC +2.5% in the last 12 h"


def test_a_4h_chart_breakout_the_trades_way_makes_a_trade_quality_a(world, monkeypatch):
    import numpy as np

    from tradeagent.setups import chart_patterns
    from tradeagent.setups.engine import H4_MS

    conn, variants, settings = world
    decision = T0 + 3 * M5  # the confirming candle (i = 2) closes here
    last = decision // H4_MS * H4_MS  # the newest closed 4h candle ends here
    conn.executemany("INSERT INTO candles VALUES ('XRP', '15m', ?, 100.0, 100.5, 99.5, 100.0, 1.0)",
                     [(t,) for t in range(last - 40 * 86_400_000, last, 900_000)])
    conn.commit()
    seen = []

    def breakout_up_on_the_newest_candle(o, h, l, c, include_last=False):
        seen.append((len(c), include_last))
        bull = np.zeros(len(c), bool)
        bull[-1] = True
        return bull, np.zeros(len(c), bool)

    monkeypatch.setattr(chart_patterns, "breakout_masks", breakout_up_on_the_newest_candle)
    settings.quality.chart_4h = True
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["chart_4h"] == 1 and ctx["quality"] == "A" and "4h chart-pattern breakout" in ctx["quality_reason"]
    assert seen == [(240, True)]  # 40 days of closed 4h candles, worked out once for both variants


def test_the_btc_against_option_keeps_old_variant_ids():
    assert _variant("v0", {"filters": {"btc_against_pct": 0.0, "btc_against_hours": 12}}).id == _variant("v0").id
    assert _variant("v0", {"filters": {"btc_against_pct": 2.0}}).id != _variant("v0").id
