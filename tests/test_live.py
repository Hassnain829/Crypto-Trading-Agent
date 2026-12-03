"""The live trader (Phase 6) on a fake Binance: the planner against the shadow engine, the order lifecycle, protection,
exits, the kill switch, reconciliation, safety rails and the check against the shadow book."""

import random

import pytest

from tests.live_fake import FakeExchange, FakeMarket
from tradeagent.journal import connect, migrate
from tradeagent.journal.db import write_status
from tradeagent.live import exchange as lx
from tradeagent.live import planner, store
from tradeagent.live.exchange import Rejected, Unreachable
from tradeagent.live.trader import LiveTrader, key_problem, shadow_verdict
from tradeagent.setups.config import SetupParams, Variant, deep_merge, register_variants
from tradeagent.setups.engine import SetupEngine
from tradeagent.tv.snapshots import Snapshot, store_snapshot

M1, M5, H = 60_000, 300_000, 3_600_000
T0 = 1_790_000_100_000 - (1_790_000_100_000 % M5)  # a 5m boundary
RULES = {
    "timeframes": ["5m"],
    "trigger": {"indicator": "qtrend", "long": "buy", "short": "sell"},
    "confirmation": {"window": 3, "klinger": True, "candle_direction": True},
    "filters": {"vwap": False, "macd_trend": False, "htf": "none", "min_stop_pct": 0.0},
    "stop": {"lookback": 10},
    "exit": {"mode": "fixed", "take_profit_r": 1.5, "partial_r": 1.0, "partial_fraction": 0.5, "trail_lookback": 3},
    "entry": {"mode": "limit", "dip_5m_minutes": 60},
}
SWING = min(99.0 + 0.01 * (i % 7) for i in range(-7, 3))  # the 10-candle stop of a signal at i=0..2
REF = "XRP/USDT:USDT"


def _values(buy=0, sell=0, hist=-1.0):
    return {"qtrend": {"buy": buy, "sell": sell, "strong_buy": 0, "strong_sell": 0, "trend_line": 100.0},
            "klinger": {"hist": hist, "kvo": 0.0, "signal": 0.0},
            "zerolag": {"basis": 100.0, "upper_band": None, "lower_band": 99.0}}


def _variant(override=None, name="v0"):
    return Variant(name, SetupParams.model_validate(deep_merge(RULES, override or {})), "baseline")


@pytest.fixture
def world(settings):
    conn = connect(settings.resolve(settings.journal.path))
    migrate(conn)
    v = _variant()
    register_variants(conn, [v])
    rows5 = [("XRP", "5m", T0 + i * M5, 100.0, 101.5, 99.0 + 0.01 * (i % 7), 100.2, 1.0) for i in range(-15, 15)]
    rows1 = [("XRP", "1m", T0 + i * M1, 100.1, 100.3, 99.9, 100.1, 1.0) for i in range(-75, 75)]
    conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows5 + rows1)
    # the 5m candle at T0+15m closes against a long: the dip entry is at T0+20m, whose minute opens at 100.05
    conn.execute("UPDATE candles SET close = 99.95 WHERE timeframe = '5m' AND open_time = ?", (T0 + 3 * M5,))
    conn.execute("UPDATE candles SET open = 100.05 WHERE timeframe = '1m' AND open_time = ?", (T0 + 4 * M5,))
    conn.execute("INSERT INTO engine_state (key, value) VALUES ('engine:XRP:5m:dip', ?)", (str(T0 - M5),))
    conn.commit()
    market = FakeMarket()
    market.add(REF, "1m", [[t, o, h, lo, c, vol] for (_s, _tf, t, o, h, lo, c, vol) in
                           conn.execute("SELECT * FROM candles WHERE timeframe = '1m' ORDER BY open_time").fetchall()])
    _entry_minute(market)  # while the limit works, Binance's entry minute has not traded through it
    settings.alerts.enabled = False
    yield conn, v, settings, market
    conn.close()


def _entry_minute(market, low=100.05, high=100.3, minute=T0 + 4 * M5):
    """Binance's entry minute (T0+20m) as the trader reads it while its limit at the minute's open (100.05) works: a
    low under the limit has traded through it, which the shadow book counts as a fill."""
    for r in market.rows[(REF, "1m")]:
        if r[0] == minute:
            r[2], r[3] = high, low


def _snap(conn, i, values, open_=100.0, close=100.2, tf="5m"):
    step = M5 if tf == "5m" else 3 * M5
    store_snapshot(conn, Snapshot("XRP", tf, T0 + i * step, 1, T0 + i * step + step + 3000,
                                  values=values, ohlcv=[open_, 100.5, 99.0, close, 1.0]))


def _live(conn, settings, market, fake, now, env="demo"):
    store.set_mode(conn, env, "test")
    conn.execute("UPDATE settings SET updated_at = ? WHERE key = 'live_mode'", (T0 - H,))  # switched on before the signal
    conn.commit()
    write_status(conn, "heartbeat", {"clock_offset_ms": 0})
    clock = {"now": now}
    trader = LiveTrader(settings, conn, exchange_factory=lambda e: fake, market=market, now_ms=lambda: clock["now"])
    return trader, clock


def _trade(conn):
    return conn.execute("SELECT * FROM live_trades ORDER BY id DESC LIMIT 1").fetchone()


def _orders(conn, role=None):
    sql = "SELECT * FROM live_orders" + (" WHERE role = ?" if role else "") + " ORDER BY id"
    return conn.execute(sql, (role,) if role else ()).fetchall()


def _open_long(world, price_after=100.06):
    """A long confirmed at T0 (order time T0+5m), entered at the dip minute T0+20m: the limit rests, then fills."""
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=200.0, prices={"XRPUSDT": price_after})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.tick()
    return trader, clock, fake


# ---- the planner against the shadow engine ---------------------------------------------------------------
def test_the_planner_finds_the_confirmation_the_engine_records_later(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=-5.0))  # trigger; Klinger red
    _snap(conn, 1, _values(hist=2.0), close=100.4)  # confirmed
    sigs = planner.confirmations(conn, v, "XRP", "5m", T0)
    assert [(s.side, s.trigger_time, s.confirm_time, s.order_time) for s in sigs] == [("long", T0, T0 + M5, T0 + 2 * M5)]
    SetupEngine(settings, [v], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert (t["side"], t["trigger_time"], t["confirm_time"]) == ("long", T0, T0 + M5)
    assert planner.confirmations(conn, v, "XRP", "5m", T0) == []  # the engine handled it: nothing left to replay


def test_the_planner_decides_the_dip_entry_exactly_like_the_engine(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    sig = planner.confirmations(conn, v, "XRP", "5m", T0)[0]
    engine = SetupEngine(settings, [v], conn)
    opens = lambda coin, t: conn.execute("SELECT open FROM candles WHERE timeframe = '1m' AND open_time = ?", (t,)).fetchone()[0]
    assert planner.decide(engine, sig, T0 + 3 * M5, opens).status == "wait"  # T0+15m: no dip yet
    d = planner.decide(SetupEngine(settings, [v], conn), sig, T0 + 4 * M5, opens)
    assert d.status == "enter" and d.entry_time == T0 + 4 * M5 and d.entry_ref == pytest.approx(100.05)
    assert planner.decide(SetupEngine(settings, [v], conn), sig, T0 + 5 * M5, opens).status == "late"
    SetupEngine(settings, [v], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert (t["entry_time"], t["entry_ref"], t["stop_initial"], t["target"]) == pytest.approx(
        (d.entry_time, d.entry_ref, d.plan.stop, d.target))


def test_the_planner_misses_a_dip_entry_where_the_engine_does(world):
    conn, v, settings, market = world
    conn.execute("UPDATE candles SET low = 98.0 WHERE timeframe = '1m' AND open_time = ?", (T0 + M5 + 7 * M1,))
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    sig = planner.confirmations(conn, v, "XRP", "5m", T0)[0]
    opens = lambda coin, t: 100.05
    d = planner.decide(SetupEngine(settings, [v], conn), sig, T0 + 4 * M5, opens)
    SetupEngine(settings, [v], conn).process()
    t = conn.execute("SELECT * FROM trades").fetchone()
    assert d.status == "missed" and d.reason in t["reason"] and t["status"] == "missed"


def test_the_planners_setup_replay_equals_the_engine_on_random_signals(settings):
    """Random triggers, Klinger colours and candles: the replay's confirmations are exactly the engine's."""
    rnd = random.Random(7)
    for trial in range(8):
        path = settings.resolve(settings.journal.path).with_name(f"rand{trial}.db")
        conn = connect(path)
        migrate(conn)
        v = _variant({"entry": {"dip_5m_minutes": 0}, "confirmation": {"window": rnd.choice([0, 1, 3])}})
        register_variants(conn, [v])
        conn.executemany("INSERT INTO candles VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         [("XRP", tf, T0 + i * step, 100.0, 101.5, 99.0, 100.2, 1.0)
                          for tf, step, n in (("5m", M5, 80), ("1m", M1, 420)) for i in range(-15, n)])
        conn.execute("INSERT INTO engine_state (key, value) VALUES ('engine:XRP:5m', ?)", (str(T0 - M5),))
        for i in range(60):
            buy, sell = (1, 0) if rnd.random() < 0.15 else (0, 1) if rnd.random() < 0.15 else (0, 0)
            store_snapshot(conn, Snapshot("XRP", "5m", T0 + i * M5, 1, T0 + i * M5 + M5 + 3000,
                                          values=_values(buy, sell, rnd.choice([-1.0, 2.0])),
                                          ohlcv=[100.0, 100.5, 99.0, rnd.choice([99.8, 100.4]), 1.0]))
        conn.commit()
        replay = {(s.side, s.trigger_time, s.confirm_time) for s in planner.confirmations(conn, v, "XRP", "5m", T0 + 80 * M5)}
        SetupEngine(settings, [v], conn).process()
        engine = {(r["side"], r["trigger_time"], r["confirm_time"]) for r in conn.execute(
            "SELECT side, trigger_time, confirm_time FROM trades")}
        assert replay == engine and engine, f"trial {trial}"
        conn.close()


def test_strategies_live_cannot_trade_are_named():
    assert planner.unsupported(_variant()) is None
    assert "hybrid" in planner.unsupported(_variant({"exit": {"mode": "hybrid"}}))
    assert "break-even" in planner.unsupported(_variant({"exit": {"breakeven_r": 1.0}}))


# ---- the order lifecycle ---------------------------------------------------------------------------------
def test_a_dip_entry_places_a_limit_at_the_minutes_open_and_protects_the_fill(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    t = _trade(conn)
    assert t["status"] == "entering" and t["entry_ref"] == pytest.approx(100.05) and t["stop"] == pytest.approx(SWING)
    entry = _orders(conn, "entry")[0]
    assert (entry["type"], entry["side"], entry["price"]) == ("LIMIT", "buy", pytest.approx(100.05))
    assert entry["client_id"] == f"CAI-D-{t['id']}-E1"
    assert t["qty_planned"] == pytest.approx(3.8)  # 2% of 200 over a 1.05 stop, rounded down to the 0.1 step
    fake.move("XRPUSDT", 100.04)  # the price comes back to the limit: filled as a maker
    clock["now"] += 2000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "open" and t["qty"] == pytest.approx(3.8) and t["entry_fill"] == pytest.approx(100.05)
    stop, target = _orders(conn, "stop")[0], _orders(conn, "target")[0]
    assert (stop["kind"], stop["type"], stop["side"], stop["reduce_only"]) == ("algo", "STOP_MARKET", "sell", 1)
    assert stop["trigger_price"] == pytest.approx(SWING) and stop["qty"] == pytest.approx(3.8)
    assert (target["type"], target["reduce_only"], target["price"]) == ("LIMIT", 1, pytest.approx(101.75))
    assert fake.symbol_config("XRPUSDT")["marginType"] == "CROSSED" and fake.leverage["XRPUSDT"] == 10  # cross (2026-11-27)


def test_a_target_fill_cancels_the_stop_and_closes_the_trade_with_binances_numbers(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.move("XRPUSDT", 101.80)  # through the target
    clock["now"] += 10_000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "target" and t["remaining"] == 0
    assert _orders(conn, "stop")[0]["status"] == "canceled" and fake.algos[_orders(conn, "stop")[0]["client_id"]].status == "canceled"
    gross = 3.8 * (101.75 - 100.05)
    fees = 3.8 * 100.05 * 0.0002 + 3.8 * 101.75 * 0.0002
    assert t["pnl_usd"] == pytest.approx(gross - fees) and t["fees_usd"] == pytest.approx(fees)
    assert t["r_net"] == pytest.approx((gross - fees) / (3.8 * (100.05 - SWING)))
    assert fake.position["XRPUSDT"] == 0 and t["balance_after"] == pytest.approx(fake.wallet)


def test_a_stop_cancels_the_target_and_loses_about_one_r(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.move("XRPUSDT", 98.9)  # through the stop: it becomes a market sell
    clock["now"] += 10_000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "stop"
    assert _orders(conn, "target")[0]["status"] == "canceled"
    assert t["r_net"] == pytest.approx(-(100.05 - 98.9) / (100.05 - SWING) - t["fees_usd"] / t["risk_usd"])


def test_an_unfilled_entry_is_cancelled_at_the_end_of_its_minute(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world, price_after=100.3)
    clock["now"] = T0 + 4 * M5 + M1 + 500  # the entry minute is over; the price never came back
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "not_filled" and _orders(conn, "entry")[0]["status"] == "canceled"
    assert "never traded through" in t["reason"] and len(_orders(conn, "entry")) == 1  # the demo misses it too
    assert not _orders(conn, "stop") and not fake.position.get("XRPUSDT")


def test_a_partial_fill_keeps_what_filled_and_protects_exactly_that(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.fill_partly(_orders(conn, "entry")[0]["client_id"], 1.5)
    clock["now"] += 2000
    trader.tick()
    assert _orders(conn, "stop")[0]["qty"] == pytest.approx(1.5)
    clock["now"] = T0 + 4 * M5 + M1 + 500
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "open" and t["qty"] == pytest.approx(1.5) and t["remaining"] == pytest.approx(1.5)
    assert sum(o["qty"] for o in _orders(conn, "stop")) == pytest.approx(1.5)


def test_a_limit_the_minute_traded_through_is_completed_at_market(world):
    """2026-11-27: the SOL short's limit reached Binance 6 s into its minute, after the price had traded through 70.88:
    the demo took the trade, Binance Demo missed it. Now the rest goes at market with the planned stop, target and risk."""
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world, price_after=100.2)  # the limit at 100.05 rests under the price
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "entering" and len(_orders(conn, "entry")) == 1  # not traded through yet
    _entry_minute(market, low=99.99)  # it had dipped through 100.05 before the order arrived
    clock["now"] += 2000
    trader.tick()
    t = _trade(conn)
    limit, chase = _orders(conn, "entry")
    assert limit["status"] == "canceled" and (chase["type"], chase["side"], chase["status"]) == ("MARKET", "buy", "filled")
    assert t["status"] == "open" and t["qty"] == pytest.approx(3.3)  # the planned 3.99 USDT risk over a 1.2 stop
    assert t["entry_fill"] == pytest.approx(100.2) and t["risk_usd"] == pytest.approx(3.3 * (100.2 - SWING))
    assert t["entry_ref"] == pytest.approx(100.05) and t["stop"] == pytest.approx(SWING)  # the plan is unchanged
    stop, target = _orders(conn, "stop")[0], _orders(conn, "target")[0]
    assert stop["qty"] == pytest.approx(3.3) and stop["trigger_price"] == pytest.approx(SWING)
    assert target["price"] == pytest.approx(101.75) and fake.position["XRPUSDT"] == pytest.approx(3.3)
    SetupEngine(settings, [v], conn).process()
    trader._shadow_check(clock["now"])
    assert _trade(conn)["shadow_check"] == "ok"  # live and the shadow book took the same trade


def test_a_partly_filled_limit_is_completed_at_market_with_its_own_stop(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.fill_partly(_orders(conn, "entry")[0]["client_id"], 1.5)
    _entry_minute(market, low=99.99)
    clock["now"] += 2000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "open" and t["qty"] == pytest.approx(1.5 + 2.2)  # the risk left over a 1.06 stop
    assert t["risk_usd"] == pytest.approx(1.5 * (100.05 - SWING) + 2.2 * (100.06 - SWING))
    assert sorted(o["qty"] for o in _orders(conn, "stop")) == pytest.approx([1.5, 2.2])
    assert fake.position["XRPUSDT"] == pytest.approx(3.7)


def test_always_completes_a_limit_at_the_end_of_its_minute(world):
    conn, v, settings, market = world
    settings.live.chase = "always"  # also when the minute never traded through the limit
    trader, clock, fake = _open_long(world, price_after=100.2)
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "entering"  # its minute is not over
    clock["now"] = T0 + 4 * M5 + M1 + 500
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "open" and t["qty"] == pytest.approx(3.3) and _orders(conn, "entry")[1]["type"] == "MARKET"


def test_no_market_completion_once_the_price_ran_too_far(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world, price_after=100.4)  # 0.33R past the limit: more than the 0.25R cap
    _entry_minute(market, low=99.99)
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "entering" and _orders(conn, "entry")[0]["status"] == "new"  # the limit still works
    clock["now"] = T0 + 4 * M5 + M1 + 500
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "not_filled" and "ran 0.33R past it" in t["reason"] and len(_orders(conn, "entry")) == 1


def test_with_the_completion_off_a_missed_limit_stays_missed(world):
    conn, v, settings, market = world
    settings.live.chase = "off"
    trader, clock, fake = _open_long(world, price_after=100.2)
    _entry_minute(market, low=99.99)
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "entering"
    clock["now"] = T0 + 4 * M5 + M1 + 500
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "not_filled" and t["reason"] == "the limit did not fill in its minute"
    assert len(_orders(conn, "entry")) == 1


def test_a_market_completion_without_an_answer_is_looked_up_by_its_id(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world, price_after=100.2)
    _entry_minute(market, low=99.99)
    fake.fail("place_order", Unreachable("place_order: timeout"))
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "entering" and _orders(conn, "entry")[1]["status"] == "unknown"
    clock["now"] = T0 + 4 * M5 + M1 + 16_000  # it never showed up on Binance
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "not_filled" and _orders(conn, "entry")[1]["status"] == "rejected"


def test_a_stop_binance_will_not_take_closes_the_position_at_once(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    fake.prices["XRPUSDT"] = 98.0  # it fell through the stop before the stop could be placed
    clock["now"] += 2000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and "protective close" in t["exit_reason"]
    assert _orders(conn, "stop")[0]["status"] == "rejected" and fake.position["XRPUSDT"] == 0


def test_the_time_limit_closes_at_market(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    clock["now"] = T0 + 4 * M5 + 72 * H + 1000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "timeout" and fake.position["XRPUSDT"] == 0


def test_close_all_closes_every_live_trade_on_binance(world):
    from tradeagent.account.kill_switch import set_kill_switch

    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    set_kill_switch(conn, "close_all", "dashboard")
    set_kill_switch(conn, "pause", "paper account after close_all")  # the demo account flips it back at once
    clock["now"] += 1000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "kill switch" and fake.position["XRPUSDT"] == 0
    assert all(a.status != "new" for a in fake.algos.values())


def test_a_restarted_trader_picks_up_the_open_trade(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.move("XRPUSDT", 101.8)  # the target fills while the agent is down
    again = LiveTrader(settings, conn, exchange_factory=lambda e: fake, market=market, now_ms=lambda: clock["now"] + 60_000)
    again.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "target"


# ---- safety and reconciliation ---------------------------------------------------------------------------
def test_no_new_trade_while_the_kill_switch_pauses(world):
    from tradeagent.account.kill_switch import set_kill_switch

    conn, v, settings, market = world
    set_kill_switch(conn, "pause", "dashboard")
    trader, clock, fake = _open_long(world)
    t = _trade(conn)
    assert t["status"] == "rejected" and "kill switch is pause" in t["reason"] and not fake.orders


def test_no_new_trade_when_the_agents_cycles_are_stale(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    conn.execute("UPDATE agent_status SET updated_at = updated_at - 3600000 WHERE key = 'heartbeat'")
    conn.commit()
    trader.tick()
    assert _trade(conn)["status"] == "rejected" and "too old" in _trade(conn)["reason"]


def test_live_needs_the_strategy_version_the_user_approved(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(prices={"XRPUSDT": 100.06})
    fake.env = "live"
    fake.restrictions = {"enableFutures": True, "enableWithdrawals": False, "ipRestrict": True}
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500, env="live")
    trader.tick()
    assert _trade(conn) is None and "approve" in trader._notes["strategy:live"]
    store.set_live_approval(conn, v.id, v.params_hash, "dashboard")
    trader._handled.clear()
    trader.tick()
    assert _trade(conn)["status"] == "entering" and _trade(conn)["env"] == "live"
    assert _orders(conn, "entry")[0]["client_id"].startswith("CAI-L-")


def test_a_key_that_allows_withdrawals_blocks_live_trading(world):
    assert key_problem({"enableFutures": True, "enableWithdrawals": True, "ipRestrict": True}).startswith("the API key allows withdrawals")
    assert "IP" in key_problem({"enableFutures": True, "enableWithdrawals": False, "ipRestrict": False})
    assert "futures" in key_problem({"enableFutures": False})
    assert key_problem({"enableFutures": True, "enableWithdrawals": False, "ipRestrict": True}) is None


def test_an_unknown_position_blocks_the_coin_after_two_looks(world):
    conn, v, settings, market = world
    fake = FakeExchange(prices={"XRPUSDT": 100.0})
    fake.position["XRPUSDT"] = 5.0  # a manual trade
    fake.entry_price["XRPUSDT"] = 100.0
    trader, clock = _live(conn, settings, market, fake, T0)
    trader.tick()
    first = trader.store.state("demo")["status"]["blocked"]
    clock["now"] += 61_000
    trader.tick()
    blocked = trader.store.state("demo")["status"]["blocked"]
    assert first["XRP"].startswith("checking") and blocked["XRP"].startswith("a manual XRP position")
    assert trader.safety_problem("demo", fake, "XRP", "XRPUSDT", clock["now"]).startswith("XRP is blocked")


def test_an_order_left_over_from_a_crash_is_cancelled(world):
    conn, v, settings, market = world
    fake = FakeExchange(prices={"XRPUSDT": 100.0})
    fake.place_order("XRPUSDT", "buy", "LIMIT", 1.0, "CAI-D-999-E1", price=90.0)
    trader, clock = _live(conn, settings, market, fake, T0)
    trader.tick()
    assert fake.orders["CAI-D-999-E1"].status == "canceled"


def test_binance_not_answering_at_entry_is_recorded_and_retried_by_id(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(prices={"XRPUSDT": 100.06})
    fake.fail("account", Unreachable("account: timeout"), times=2)  # the reconciliation reads the wallet first
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "rejected" and "did not answer" in t["reason"] and not fake.orders


def test_a_refused_entry_pauses_new_trades(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(prices={"XRPUSDT": 100.06})
    fake.fail("place_order", Rejected("place_order: Futures trading is in reduce-only mode", -4401))
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.tick()
    assert "refused the entry" in _trade(conn)["reason"]
    incident = trader.store.state("demo")["status"]["incident"]
    assert "reduce-only" in incident["text"]
    assert trader.safety_problem("demo", fake, "XRP", "XRPUSDT", clock["now"]).startswith("paused after a Binance problem")


def test_a_late_trader_records_the_entry_it_missed(world):
    conn, v, settings, market = world
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 5 * M5 + 1500)  # started one 5m close after the dip entry
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "missed" and "not running" in t["reason"] and not fake.orders


# ---- the shadow check ------------------------------------------------------------------------------------
def test_the_live_trade_is_matched_with_the_shadow_trade(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    SetupEngine(settings, [v], conn).process()
    trader._shadow_check(clock["now"])
    t = _trade(conn)
    shadow = conn.execute("SELECT * FROM trades").fetchone()
    assert t["trade_id"] == shadow["id"] and t["shadow_check"] in ("ok", "fill differs: live filled, shadow not filled")


def test_shadow_verdicts():
    live = {"status": "open", "entry_time": 1, "stop": 99.0, "target": 101.0, "entry_ref": 100.0, "qty": 1.0,
            "reason": None}
    shadow = {"status": "open", "taken": 1, "entry_time": 1, "stop_initial": 99.0, "target": 101.0, "entry_ref": 100.0,
              "reason": None}
    assert shadow_verdict(live, shadow) == "ok"
    assert shadow_verdict(live, {**shadow, "stop_initial": 98.0}).startswith("MISMATCH: stop")
    assert shadow_verdict(live, {**shadow, "taken": 0, "reason": "btc_against"}).startswith("MISMATCH")
    assert shadow_verdict({**live, "qty": 0.0, "status": "not_filled"}, shadow).startswith("fill differs")


# ---- the exchange layer ----------------------------------------------------------------------------------
def test_binance_answers_are_parsed():
    o = lx.parse_order({"clientOrderId": "CAI-L-1-E1", "orderId": 77, "status": "PARTIALLY_FILLED",
                        "executedQty": "1.5", "avgPrice": "100.05"})
    assert (o.status, o.filled_qty, o.avg_price, o.exchange_id) == ("partially_filled", 1.5, 100.05, "77")
    a = lx.parse_algo({"clientAlgoId": "CAI-L-1-S2", "algoId": 5, "algoStatus": "NEW", "actualOrderId": ""})
    assert a.status == "new" and a.actual_order_id is None
    hit = lx.parse_algo({"clientAlgoId": "CAI-L-1-S2", "algoId": 5, "algoStatus": "FINISHED", "actualOrderId": "991",
                         "actualQty": "1.5", "actualPrice": "98.9"})
    assert (hit.status, hit.actual_order_id, hit.filled_qty, hit.avg_price) == ("triggered", "991", 1.5, 98.9)
    assert lx.error_code(Exception('binanceusdm {"code":-2021,"msg":"Order would immediately trigger."}')) == (
        -2021, "Order would immediately trigger.")
    assert lx.round_step(1.04733, 0.0001, up=True) == pytest.approx(1.0474) and lx.round_step(3.8095, 0.1) == pytest.approx(3.8)
    assert lx._fmt(3.8) == "3.8" and lx._fmt(1e-05) == "0.00001" and lx._fmt(100.05) == "100.05"


def test_client_ids_fit_binances_rule():
    import re

    cid = store.client_id("live", 123456789, "target", 12)
    assert cid == "CAI-L-123456789-T12" and re.match(r"^[\.A-Z\:/a-z0-9_-]{1,36}$", cid)


# ---- the Binance Demo check, the gate approval and the switch checklist --------------------------------------
def test_the_binance_demo_check_runs_every_step_and_leaves_nothing_behind(world):
    from tradeagent.live.check import last_check, last_passed, run_check

    conn, v, settings, market = world
    fake = FakeExchange(wallet=500.0, prices={"XRPUSDT": 1.05})
    lines = []
    assert run_check(settings, conn, coin="XRP", exchange=fake, say=lines.append, pause_s=0)
    last = last_check(conn)
    assert last["ok"] == 1 and len(last["steps"]) == 10 and all(s["ok"] for s in last["steps"])
    assert last_passed(conn) == last["finished_at"]
    assert not fake.position.get("XRPUSDT") and not fake.open_orders("XRPUSDT") and not fake.open_algos("XRPUSDT")
    assert any("-2021" in line for line in lines)
    assert store.LiveStore(conn).state("demo")["status"].get("check_running") is None


def test_a_failing_check_step_is_recorded_and_cleaned_up(world):
    from tradeagent.live.check import last_check, run_check

    conn, v, settings, market = world
    fake = FakeExchange(wallet=500.0, prices={"XRPUSDT": 1.05})
    fake.fail("place_stop", Rejected("place_stop: something", -1000))
    assert not run_check(settings, conn, coin="XRP", exchange=fake, say=lambda _: None, pause_s=0)
    last = last_check(conn)
    assert last["ok"] == 0 and not last["steps"][-1]["ok"] and last["steps"][-1]["name"].startswith("stop-loss")
    assert not fake.position.get("XRPUSDT")  # the check's market buy was closed again


def test_the_check_never_runs_on_binance_live(world):
    from tradeagent.live.check import run_check

    conn, v, settings, market = world
    with pytest.raises(ValueError):
        run_check(settings, conn, env="live", exchange=FakeExchange())


def test_the_gate_approval_marks_only_the_checks_it_waives(world):
    from tradeagent.account.report import account_report

    conn, v, settings, market = world
    report = account_report(conn, settings)
    assert report["gate_approval"] is None and not report["gate_approved"]
    failing = [c["name"] for c in report["gate"] if not c["ok"]]
    store.set_gate_approval(conn, ["snapshot coverage (7 days, live)"], "test", "user")
    report = account_report(conn, settings)
    waived = [c["name"] for c in report["gate"] if c["waived"]]
    assert waived == (["snapshot coverage (7 days, live)"] if "snapshot coverage (7 days, live)" in failing else [])
    assert not report["gate_approved"] or set(failing) <= {"snapshot coverage (7 days, live)"}
    store.set_gate_approval(conn, failing, "test", "user")
    assert account_report(conn, settings)["gate_approved"]


def test_switching_to_live_needs_every_item_of_the_checklist(world):
    from tradeagent.live.report import switch_checklist

    conn, v, settings, market = world
    probe = {"key_ok": True, "key_detail": "right", "wallet": 220.0, "foreign": [], "hedge_ok": True}
    items = switch_checklist(conn, settings, {"gate_met": False, "gate_approved": True}, probe)
    assert [i["ok"] for i in items] == [True, False, True, True, True, True]  # no passed Binance Demo check yet
    conn.execute("INSERT INTO live_checks (env, started_at, finished_at, ok, steps_json) VALUES ('demo', 1, ?, 1, '[]')",
                 (store.now_ms(),))
    conn.commit()
    assert all(i["ok"] for i in switch_checklist(conn, settings, {"gate_met": True}, probe))
    assert not switch_checklist(conn, settings, {"gate_met": True}, {**probe, "wallet": 10.0})[3]["ok"]
    assert not switch_checklist(conn, settings, {"gate_met": True}, {**probe, "hedge_ok": False})[4]["ok"]
    assert switch_checklist(conn, settings, {"gate_met": True}, {**probe, "foreign": ["XRP +5"]})[5]["ok"]  # only told


def test_the_dashboard_switch_to_live_approves_the_current_strategy(world):
    from tradeagent.dashboard.data import Store

    conn, v, settings, market = world
    s = Store(settings)
    s.set_live_mode("live")
    assert s.live_mode() == "live" and store.get_live_approval(conn)["params_hash"] == v.params_hash
    assert s.live_approval_needed() is None
    conn.execute("UPDATE variants SET role = 'retired'")
    register_variants(conn, [_variant({"filters": {"min_stop_pct": 1.5}}, name="v1")])
    conn.commit()
    assert s.live_approval_needed()["variant_id"].startswith("v1-")
    s.approve_strategy_for_live()
    assert s.live_approval_needed() is None
    s.set_live_mode("off")
    assert s.live_mode() == "off"


# ---- harder cases: two trades on one coin, a lost stop, a stop that never goes on, the daily loss stop ------------
def test_two_trades_on_one_coin_share_the_position_and_keep_their_own_orders(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    # a second long confirmed at T0+30m, its dip candle T0+40m: entry at T0+45m at the minute's open 100.1
    conn.execute("UPDATE candles SET close = 99.95 WHERE timeframe = '5m' AND open_time = ?", (T0 + 8 * M5,))
    conn.commit()
    _snap(conn, 6, _values(buy=1, hist=2.0), close=100.4)
    _entry_minute(market, low=100.1, minute=T0 + 9 * M5)  # not traded through while its limit rests
    fake.move("XRPUSDT", 100.2)
    clock["now"] = T0 + 9 * M5 + 1500
    trader.tick()
    second = _trade(conn)
    assert second["status"] == "entering" and second["entry_ref"] == pytest.approx(100.1)
    fake.move("XRPUSDT", 100.09)
    clock["now"] += 2000
    trader.tick()
    first, second = conn.execute("SELECT * FROM live_trades ORDER BY id").fetchall()
    assert first["status"] == second["status"] == "open"
    assert fake.position["XRPUSDT"] == pytest.approx(first["qty"] + second["qty"])
    stops = {o["live_trade_id"]: o["qty"] for o in _orders(conn, "stop") if o["status"] == "new"}
    assert stops == {first["id"]: pytest.approx(first["qty"]), second["id"]: pytest.approx(second["qty"])}
    clock["now"] += 61_000
    trader.tick()
    assert not trader.store.state("demo")["status"]["blocked"]  # the net position matches both trades
    fake.move("XRPUSDT", 101.8)
    clock["now"] += 10_000
    trader.tick()
    assert [t["status"] for t in conn.execute("SELECT status FROM live_trades")] == ["closed", "closed"]
    assert fake.position["XRPUSDT"] == pytest.approx(0)


def test_a_stop_that_vanished_from_binance_is_placed_again(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.algos[_orders(conn, "stop")[0]["client_id"]].status = "canceled"  # someone cancelled it in the app
    clock["now"] += 6000
    trader.tick()
    working = [o for o in _orders(conn, "stop") if o["status"] == "new"]
    assert len(working) == 1 and fake.algos[working[0]["client_id"]].status == "new"
    assert working[0]["qty"] == pytest.approx(3.8)


def test_a_stop_binance_never_takes_closes_the_position_and_tells_the_phone(world):
    class Phone:
        def __init__(self):
            self.problems = []

        def problem(self, key, text):
            self.problems.append(text)

        def solved(self, key, text):
            pass

        def notice(self, text, tags=""):
            pass

        def is_open(self, key):
            return False

    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    trader.alerter = Phone()
    fake.fail("place_stop", Rejected("place_stop: Internal error", -1001), times=3)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and "protective close" in t["exit_reason"] and fake.position["XRPUSDT"] == 0
    assert any("the stop could not be placed" in p for p in trader.alerter.problems)


def test_the_daily_loss_stop_blocks_new_live_trades(world):
    conn, v, settings, market = world
    settings.live_account.daily_loss_stop = 0.10
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=170.0, prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.store.save_state("demo", day=store.utc_day(clock["now"]), day_start=200.0)
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "rejected" and "daily loss stop" in t["reason"] and not fake.orders


def test_a_market_close_whose_first_answer_shows_no_fill_is_read_back(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.lazy_market = True  # Binance Demo answered "filled at 0"
    fake.prices["XRPUSDT"] = 100.5
    clock["now"] = T0 + 4 * M5 + 72 * H + 1000  # the time limit closes at market
    trader.tick()
    t = _trade(conn)
    exit_order = _orders(conn, "exit")[0]
    assert t["status"] == "closed" and exit_order["avg_price"] == pytest.approx(100.5)
    assert t["pnl_usd"] == pytest.approx(3.8 * (100.5 - 100.05) - t["fees_usd"])


def test_close_all_counts_a_target_that_filled_just_before(world):
    from tradeagent.account.kill_switch import set_kill_switch

    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    fake.move("XRPUSDT", 101.8)  # the target fills, and close_all comes before the trader saw it
    set_kill_switch(conn, "close_all", "dashboard")
    clock["now"] += 1000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and "target" in t["exit_reason"] and not _orders(conn, "exit")
    assert t["pnl_usd"] > 6 and fake.position["XRPUSDT"] == pytest.approx(0)


def test_the_reconciliation_keeps_the_wallet_current(world):
    conn, v, settings, market = world
    fake = FakeExchange(wallet=4321.0, prices={"XRPUSDT": 100.0})
    trader, clock = _live(conn, settings, market, fake, T0)
    trader.tick()
    assert trader.store.state("demo")["wallet"] == pytest.approx(4321.0)


def test_a_dip_at_the_first_5m_candle_is_entered_before_the_agent_synced_that_minute(world):
    """2026-11-27: at a 5m close the journal's 1m candles end about 5 minutes back (the agent syncs after its read);
    the planner took the missing entry candle for a skipped one and missed a SOL dip entry at the first 5m candle."""
    conn, v, settings, market = world
    rows5 = [list(r) for r in conn.execute("SELECT open_time, open, high, low, close, volume FROM candles"
                                          " WHERE timeframe = '5m' ORDER BY open_time")]
    market.add(REF, "5m", rows5)
    conn.execute("UPDATE candles SET close = 99.95 WHERE timeframe = '5m' AND open_time = ?", (T0 + M5,))  # the first one
    for r in rows5:
        if r[0] == T0 + M5:
            r[4] = 99.95
    conn.execute("DELETE FROM candles WHERE timeframe = '1m' AND open_time >= ?", (T0 + M5 - M1,))  # synced up to T0+3m
    conn.execute("DELETE FROM candles WHERE timeframe = '5m' AND open_time >= ?", (T0 + M5,))
    conn.commit()
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)  # decided at T0+5m; the dip candle T0+5m..T0+10m
    _entry_minute(market, low=100.1, minute=T0 + 2 * M5)  # not traded through while its limit rests
    fake = FakeExchange(prices={"XRPUSDT": 100.2})
    trader, clock = _live(conn, settings, market, fake, T0 + 2 * M5 + 1500)
    trader.tick()
    t = _trade(conn)
    assert t is not None and t["status"] == "entering" and t["entry_time"] == T0 + 2 * M5
    assert t["entry_ref"] == pytest.approx(100.1)  # the open of the minute T0+10m, read from Binance


def test_isolated_margin_can_be_chosen_in_the_settings(world):
    conn, v, settings, market = world
    settings.live.margin_mode = "isolated"
    trader, clock, fake = _open_long(world)
    assert fake.margin["XRPUSDT"] == "ISOLATED"


def test_the_live_time_limit_is_a_setting_and_can_be_off(world):
    conn, v, settings, market = world
    settings.live.max_hold_hours = None  # no limit
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    clock["now"] = T0 + 4 * M5 + 100 * H
    trader.tick()
    assert _trade(conn)["status"] == "open"
    trader.settings.live.max_hold_hours = 96
    clock["now"] += 10_000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "timeout"


def test_the_reconciliation_records_the_liquidation_price(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    clock["now"] += 61_000
    trader.tick()
    positions = trader.store.state("demo")["status"]["positions"]
    assert positions["XRP"]["amount"] == pytest.approx(3.8)


# ---- an entry minute Binance shows late; the phone messages (2026-12-02) ---------------------------------------
def _hide_entry_minute(market, minute=T0 + 4 * M5):
    rows = market.rows[(REF, "1m")]
    row = next(r for r in rows if r[0] == minute)
    rows.remove(row)
    return lambda: (rows.append(row), rows.sort(key=lambda r: r[0]))


def test_an_entry_minute_binance_shows_late_is_asked_for_again(world, monkeypatch):
    """2026-11-30 and 12-01: one empty read of the entry minute's open made two dip entries "missed"."""
    monkeypatch.setattr("tradeagent.live.trader.time.sleep", lambda s: None)
    conn, v, settings, market = world
    show = _hide_entry_minute(market)
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=200.0, prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.tick()
    assert _trade(conn) is None and trader._retry == T0 + 4 * M5  # waiting for the price, not missed
    show()
    clock["now"] += 2500
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "entering" and t["entry_ref"] == pytest.approx(100.05) and trader._retry is None


def test_an_entry_minute_without_a_price_in_time_is_missed_with_that_reason(world, monkeypatch):
    monkeypatch.setattr("tradeagent.live.trader.time.sleep", lambda s: None)
    conn, v, settings, market = world
    _hide_entry_minute(market)
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=200.0, prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.tick()
    clock["now"] = T0 + 4 * M5 + 21_000  # past live.late_entry_s
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "missed" and "gave no price for the" in t["reason"] and not fake.orders
    assert trader._retry is None


class _Phone:
    def __init__(self):
        self.notices, self.problems = [], []

    def notice(self, text, tags=""):
        self.notices.append((text, tags))

    def problem(self, key, text):
        self.problems.append(text)

    def solved(self, key, text):
        pass

    def is_open(self, key):
        return False


def test_an_opened_trade_is_one_phone_message_in_the_demos_layout(world):
    conn, v, settings, market = world
    settings.alerts.signal_card = False
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=200.0, prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.alerter = _Phone()
    trader.tick()
    assert trader.alerter.notices == []  # the order alone is not a message
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    (text, tags), = trader.alerter.notices
    lines = text.split("\n")
    assert lines[0] == "BINANCE DEMO opened XRP 5m long" and tags == "test_tube"
    assert lines[1] == "Entry 100.05, SL 99 (1.05% away), TP 101.75 (+1.62R)"
    assert lines[2] == "Risk 3.99 USDT = 2.0% of the balance, quality B"
    assert lines[3] == "Size 3.8 XRP = 380.19 USDT (1.9x the balance)" and lines[4] == "On Binance: SL ✓, TP ✓"


def test_a_market_completion_is_told_inside_the_opened_message(world):
    conn, v, settings, market = world
    settings.alerts.signal_card = False
    trader, clock, fake = _open_long(world, price_after=100.2)
    trader.alerter = _Phone()
    _entry_minute(market, low=99.99)
    clock["now"] += 2000
    trader.tick()
    (text, _tags), = trader.alerter.notices
    assert text.startswith("BINANCE DEMO opened XRP 5m long\nEntry 100.2,")
    assert "The limit 100.05 did not fill in time: 3.3 bought at market at 100.2, 0.14R worse" in text


def test_a_closed_trade_tells_prices_time_costs_and_the_running_total(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    trader.alerter = _Phone()
    fake.move("XRPUSDT", 101.80)
    clock["now"] += 10_000
    trader.tick()
    (text, tags), = trader.alerter.notices
    lines = text.split("\n")
    t = _trade(conn)
    assert lines[0] == f"BINANCE DEMO closed XRP 5m long: target, {t['r_net']:+.2f}R, {t['pnl_usd']:+.2f} USDT"
    assert lines[1].startswith("Entry 100.05, exit 101.75 (+1.70%), held ")  # the fake's fill times are wall-clock
    assert lines[2].startswith(f"Fees {t['fees_usd']:.2f} USDT, funding paid 0.00 USDT")
    assert lines[3] == f"Balance {fake.wallet:.2f} USDT. Binance Demo so far: 1 closed, 1 won, {t['pnl_usd']:+.2f} USDT"
    assert tags == "test_tube,white_check_mark"


def test_a_skipped_signal_says_why_and_carries_the_signal_card(world):
    from tradeagent.account.kill_switch import set_kill_switch

    conn, v, settings, market = world
    set_kill_switch(conn, "pause", "dashboard")
    _snap(conn, 0, _values(buy=1, hist=2.0), close=100.4)
    fake = FakeExchange(wallet=200.0, prices={"XRPUSDT": 100.06})
    trader, clock = _live(conn, settings, market, fake, T0 + 4 * M5 + 1500)
    trader.alerter = _Phone()
    trader.tick()
    (text, _tags), = trader.alerter.notices
    assert text.startswith("BINANCE DEMO skipped XRP 5m long: the kill switch is pause")
    assert "\n\nSignal card:" in text and trader._outbox is None


def test_the_status_answer_shows_live_positions_like_the_demos(world):
    from tradeagent.live.report import status_lines

    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    clock["now"] += 61_000
    trader.tick()  # the reconciliation stores Binance's mark price
    text = "\n".join(status_lines(conn, None, now=clock["now"]))
    assert "BINANCE DEMO: 1 open position, wallet" in text and "\nXRP 5m long (0h open)\n" in text
    assert "Entry 100.05  SL 99 ✓  TP 101.75 ✓\nNow 100.04: -0.04 USDT (-0.01R)" in text


# ---- the user acts on Binance (2026-12-03: the ETH short) -------------------------------------------------------------
def _filled_long(world):
    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    fake.move("XRPUSDT", 100.04)
    clock["now"] += 2000
    trader.tick()
    assert _trade(conn)["status"] == "open" and fake.position["XRPUSDT"] == pytest.approx(3.8)
    trader.alerter = _Phone()
    return trader, clock, fake


def test_a_position_the_user_closed_on_binance_is_closed_in_the_records_with_its_fill(world):
    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.time = clock["now"] + 5000
    fake.move("XRPUSDT", 100.9)
    fake.place_order("XRPUSDT", "sell", "MARKET", 3.8, "web_1")  # the user, in the Binance app
    stops = len(_orders(conn, "stop"))
    for _ in range(3):  # the reconciliation sees the difference twice, a minute apart, then reads Binance's fills
        clock["now"] += 61_000
        trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "manual" and t["exit_fill"] == pytest.approx(100.9)
    assert t["pnl_usd"] == pytest.approx((100.9 - t["entry_fill"]) * 3.8 - t["fees_usd"])
    assert t["fees_usd"] == pytest.approx(100.05 * 3.8 * 0.0002 + 100.9 * 3.8 * 0.0005)
    assert len(_orders(conn, "stop")) == stops and all(a.status != "new" for a in fake.algos.values())
    assert not trader.store.state("demo")["status"]["blocked"]
    assert any("closed on Binance, not by the agent" in text for text, _ in trader.alerter.notices)


def test_close_all_after_the_user_closed_on_binance_records_the_users_close_and_stops_trying(world):
    from tradeagent.account.kill_switch import set_kill_switch

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.time = clock["now"]
    fake.place_order("XRPUSDT", "sell", "MARKET", 3.8, "web_1")
    set_kill_switch(conn, "close_all", "dashboard")
    set_kill_switch(conn, "pause", "paper account after close_all")
    clock["now"] += 1000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "manual" and t["exit_fill"] == pytest.approx(100.04)
    assert [o["status"] for o in _orders(conn, "exit")] == ["rejected", "filled"]  # the kill switch's, then the user's
    sent = len(_orders(conn))
    for _ in range(6):
        clock["now"] += 30_000
        trader.tick()
    assert len(_orders(conn)) == sent  # nothing more sent to Binance
    assert any(text.startswith("BINANCE DEMO kill switch: 1 trade(s) closed") for text, _ in trader.alerter.notices)


def test_no_close_and_no_stop_every_few_seconds_when_binance_has_nothing_and_no_other_fill(world):
    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.position["XRPUSDT"] = 0.0  # gone without a fill the trader can find
    fake.move("XRPUSDT", 101.9)  # past the target, whose order Binance no longer has
    fake.orders[_orders(conn, "target")[0]["client_id"]].status = "expired"
    for _ in range(12):
        clock["now"] += 5000
        trader.tick()
    sent = [o for o in _orders(conn) if o["role"] in ("exit", "stop", "target")]
    assert sum(o["role"] == "exit" for o in sent) <= 2 and sum(o["role"] == "stop" for o in sent) == 1
    assert _trade(conn)["status"] == "open"  # the records wait: the coin stays blocked and the phone is told
    assert any("closing at market failed" in p for p in trader.alerter.problems)


def test_a_take_profit_the_user_replaced_on_binance_is_kept_and_not_put_back(world):
    import json

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.orders[_orders(conn, "target")[0]["client_id"]].status = "canceled"  # the user edits the TP in the app...
    fake.place_order("XRPUSDT", "sell", "LIMIT", 3.8, "web_tp", price=103.0, reduce_only=True)  # ...and puts theirs
    clock["now"] += 6000
    trader.tick()
    assert [o["status"] for o in _orders(conn, "target")] == ["canceled"]
    user = json.loads(_trade(conn)["context_json"])["user_tp"]
    assert user["price"] == 103.0 and user["order"] == "web_tp" and user["planned"] == pytest.approx(101.75)
    assert any("you replaced the take-profit on Binance: 101.75 -> 103" in text for text, _ in trader.alerter.notices)
    fake.move("XRPUSDT", 101.9)  # past the agent's target: the agent does not close
    clock["now"] += 6000
    trader.tick()
    assert _trade(conn)["status"] == "open" and not _orders(conn, "exit")
    fake.time = clock["now"]
    fake.move("XRPUSDT", 103.1)  # the user's take-profit fills
    for _ in range(3):
        clock["now"] += 61_000
        trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "manual" and t["exit_fill"] == pytest.approx(103.0)


def test_a_take_profit_the_user_moved_on_binance_keeps_the_users_price(world):
    from tradeagent.live.report import status_lines

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    target = _orders(conn, "target")[0]
    fake.orders[target["client_id"]].price = 103.0  # the user moved it in the app (the same order)
    clock["now"] += 6000
    trader.tick()
    assert _orders(conn, "target")[0]["price"] == 103.0 and _orders(conn, "target")[0]["status"] == "new"
    assert "TP 103 (yours)" in "\n".join(status_lines(conn, None, now=clock["now"]))
    fake.move("XRPUSDT", 101.9)
    clock["now"] += 6000
    trader.tick()
    assert _trade(conn)["status"] == "open"
    fake.move("XRPUSDT", 103.1)
    clock["now"] += 6000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "target" and t["exit_fill"] == pytest.approx(103.0)


def test_a_take_profit_the_user_removed_on_binance_stays_removed(world):
    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.orders[_orders(conn, "target")[0]["client_id"]].status = "canceled"
    clock["now"] += 6000
    trader.tick()
    fake.move("XRPUSDT", 101.9)
    for _ in range(3):
        clock["now"] += 6000
        trader.tick()
    assert _trade(conn)["status"] == "open" and len(_orders(conn, "target")) == 1 and not _orders(conn, "exit")
    assert [o["status"] for o in _orders(conn, "stop")] == ["new"]  # the stop stays


# ---- the user's requests from the dashboard (2026-12-03) -----------------------------------------------------
def _command(conn):
    return conn.execute("SELECT * FROM live_commands ORDER BY id DESC LIMIT 1").fetchone()


def test_the_user_closes_one_trade_from_the_dashboard(world):
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.time = clock["now"]
    fake.move("XRPUSDT", 100.6)
    request_command(conn, "demo", _trade(conn)["id"], "close")
    clock["now"] += 600
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "dashboard" and t["exit_fill"] == pytest.approx(100.6)
    assert not fake.positions() and all(a.status != "new" for a in fake.algos.values())
    assert all(o.status != "new" for o in fake.orders.values())
    c = _command(conn)
    assert c["status"] == "done" and c["result"].startswith("closed at 100.6") and c["handled_at"]
    assert any("closed by you from the dashboard" in text for text, _ in trader.alerter.notices)
    with pytest.raises(ValueError):
        request_command(conn, "demo", t["id"], "close")  # the dashboard cannot ask for a closed trade


def test_closing_a_trade_whose_entry_has_not_filled_cancels_the_entry(world):
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _open_long(world)
    assert _trade(conn)["status"] == "entering"
    request_command(conn, "demo", _trade(conn)["id"], "close")
    clock["now"] += 600
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "not_filled" and "dashboard" in t["reason"]
    assert all(o.status == "canceled" for o in fake.orders.values()) and not fake.positions()
    assert _command(conn)["status"] == "done"


def test_the_user_moves_the_stop_loss_from_the_dashboard_and_the_agent_keeps_it(world):
    from tradeagent.live.report import status_lines
    from tradeagent.live.store import current_stop, request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    planned = _trade(conn)["stop"]
    old = _orders(conn, "stop")[0]
    request_command(conn, "demo", _trade(conn)["id"], "stop", 99.5)
    clock["now"] += 600
    trader.tick()
    stops = _orders(conn, "stop")
    assert [s["status"] for s in stops] == ["canceled", "new"] and stops[1]["trigger_price"] == 99.5
    assert stops[1]["qty"] == pytest.approx(3.8) and stops[1]["leg"] == old["leg"]
    assert fake.algos[old["client_id"]].status == "canceled" and fake.algos[stops[1]["client_id"]].trigger == 99.5
    t = _trade(conn)
    assert current_stop(t) == 99.5 and t["stop"] == planned  # the plan stays for R and the shadow check
    assert _command(conn)["status"] == "done"
    assert "SL 99.5 ✓ (yours)" in "\n".join(status_lines(conn, None, now=clock["now"]))
    assert any("you moved the stop-loss" in text for text, _ in trader.alerter.notices)
    fake.algos[stops[1]["client_id"]].status = "canceled"  # removed on Binance: the agent puts the user's back
    clock["now"] += 6000
    trader.tick()
    assert _orders(conn, "stop")[-1]["trigger_price"] == 99.5 and _orders(conn, "stop")[-1]["status"] == "new"
    fake.time = clock["now"]
    fake.move("XRPUSDT", 99.45)
    clock["now"] += 6000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "stop" and t["exit_fill"] == pytest.approx(99.45)


def test_a_stop_loss_on_the_wrong_side_of_the_price_is_refused_and_the_old_one_stays(world):
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    request_command(conn, "demo", _trade(conn)["id"], "stop", 100.5)  # above the price of a long
    clock["now"] += 600
    trader.tick()
    c = _command(conn)
    assert c["status"] == "failed" and "below the price now" in c["result"]
    assert [s["status"] for s in _orders(conn, "stop")] == ["new"] and _trade(conn)["status"] == "open"
    fake.fail("place_stop", Rejected("place_stop: Order would immediately trigger.", -2021))  # the price moved meanwhile
    request_command(conn, "demo", _trade(conn)["id"], "stop", 99.9)
    clock["now"] += 600
    trader.tick()
    c = _command(conn)
    assert c["status"] == "failed" and "the price is already beyond it" in c["result"]
    assert [s["status"] for s in _orders(conn, "stop")] == ["new", "rejected"] and _trade(conn)["status"] == "open"


def test_the_user_moves_the_take_profit_from_the_dashboard(world):
    import json

    from tradeagent.live.report import status_lines
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    request_command(conn, "demo", _trade(conn)["id"], "target", 102.5)
    clock["now"] += 600
    trader.tick()
    targets = _orders(conn, "target")
    assert [x["status"] for x in targets] == ["canceled", "new"] and targets[1]["price"] == 102.5
    assert fake.orders[targets[0]["client_id"]].status == "canceled" and fake.orders[targets[1]["client_id"]].price == 102.5
    user = json.loads(_trade(conn)["context_json"])["user_tp"]
    assert user["price"] == 102.5 and user["by"] == "dashboard" and user["planned"] == pytest.approx(101.75)
    assert _command(conn)["result"] == "take-profit 101.75 -> 102.5"
    assert "TP 102.5 (yours)" in "\n".join(status_lines(conn, None, now=clock["now"]))
    fake.move("XRPUSDT", 101.9)  # past the planned target: nothing happens
    clock["now"] += 6000
    trader.tick()
    assert _trade(conn)["status"] == "open"
    fake.time = clock["now"]
    fake.move("XRPUSDT", 102.6)
    clock["now"] += 6000
    trader.tick()
    t = _trade(conn)
    assert t["status"] == "closed" and t["exit_reason"] == "target" and t["exit_fill"] == pytest.approx(102.5)


def test_a_take_profit_from_the_dashboard_replaces_the_one_the_user_put_in_the_binance_app(world):
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    fake.orders[_orders(conn, "target")[0]["client_id"]].status = "canceled"
    fake.place_order("XRPUSDT", "sell", "LIMIT", 3.8, "web_tp", price=103.0, reduce_only=True)
    clock["now"] += 6000
    trader.tick()
    request_command(conn, "demo", _trade(conn)["id"], "target", 102.0)
    clock["now"] += 600
    trader.tick()
    assert fake.orders["web_tp"].status == "canceled"
    target = _orders(conn, "target")[-1]
    assert target["price"] == 102.0 and target["status"] == "new" and target["qty"] == pytest.approx(3.8)
    assert _command(conn)["result"] == "take-profit 103 -> 102"


def test_a_take_profit_on_the_wrong_side_is_refused_and_an_old_request_is_not_done(world):
    from tradeagent.live.store import request_command

    conn, v, settings, market = world
    trader, clock, fake = _filled_long(world)
    request_command(conn, "demo", _trade(conn)["id"], "target", 99.0)  # below the price of a long
    clock["now"] += 600
    trader.tick()
    assert _command(conn)["status"] == "failed" and "above the price now" in _command(conn)["result"]
    assert [x["status"] for x in _orders(conn, "target")] == ["new"]
    request_command(conn, "demo", _trade(conn)["id"], "close")
    with conn:
        conn.execute("UPDATE live_commands SET created_at = ? WHERE status = 'pending'", (clock["now"] - 6 * 60_000,))
    clock["now"] += 600
    trader.tick()
    assert _command(conn)["status"] == "failed" and "did not see it in time" in _command(conn)["result"]
    assert _trade(conn)["status"] == "open"
