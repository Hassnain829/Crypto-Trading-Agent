"""The market-flow recorder (flow/): parsing, per-minute sums, the order book summary, and what a trade records."""

from __future__ import annotations

import json
import math

import pytest

from test_engine import M5, T0, _snap, _values, world  # noqa: F401  (the engine tests' fixture and helpers)
from tradeagent.flow import store
from tradeagent.flow.context import flow_context
from tradeagent.flow.recorder import MinuteFlow, book_summary, parse_agg_trade, parse_liquidation

COINS = {"XRPUSDT": "XRP", "BTCUSDT": "BTC"}
MIN = 60_000
H = 3_600_000


def test_a_liquidation_sell_order_is_a_long_liquidated():
    data = {"e": "forceOrder", "E": 2, "o": {"s": "XRPUSDT", "S": "SELL", "q": "100", "p": "0.9", "ap": "0.95",
                                             "z": "80", "T": 1_000}}
    assert parse_liquidation(data, COINS) == (1_000, "XRP", "long", 0.95, 80.0, pytest.approx(76.0))
    data["o"]["S"] = "BUY"
    assert parse_liquidation(data, COINS)[2] == "short"
    data["o"]["s"] = "DOGEUSDT"
    assert parse_liquidation(data, COINS) is None  # not a recorded market


def test_trades_are_summed_per_minute_by_the_takers_side_with_large_tiers():
    flow = MinuteFlow()
    t0 = 10 * MIN
    for msg in ({"s": "XRPUSDT", "T": t0 + 1, "p": "1.0", "q": "60000", "m": False},  # a $60k taker buy
                {"s": "XRPUSDT", "T": t0 + 2, "p": "1.0", "q": "300000", "m": True},  # a $300k taker sell
                {"s": "XRPUSDT", "T": t0 + 3, "p": "1.0", "q": "10", "m": False},
                {"s": "XRPUSDT", "T": t0 + MIN, "p": "1.0", "q": "5", "m": False}):  # the next minute
        flow.add(*parse_agg_trade(msg, COINS))
    assert flow.finished(t0 + 30_000) == []  # the minute is not over yet
    rows = flow.finished(t0 + MIN + 1)
    assert len(rows) == 1
    coin, minute, buy, sell, n, b50, s50, n50, b250, s250, n250, b1m, s1m, n1m, biggest = rows[0]
    assert (coin, minute, n) == ("XRP", t0, 3)
    assert buy == pytest.approx(60_010) and sell == pytest.approx(300_000)
    assert (b50, s50, n50) == (60_000, 300_000, 2)
    assert (b250, s250, n250) == (0, 300_000, 1)
    assert (b1m, s1m, n1m) == (0, 0, 0) and biggest == 300_000
    assert len(flow.finished(t0 + MIN + 1, everything=True)) == 1  # the open minute, at shutdown


def test_the_book_summary_sums_the_bands_and_finds_the_walls():
    bids = [["99.9", "1"], ["99.5", "10"], ["99.0", "1"], ["98.0", "1"]]
    asks = [["100.1", "1"], ["100.4", "2"], ["101.5", "1"]]
    s = book_summary(bids, asks)
    assert s["mid"] == pytest.approx(100.0)
    assert s["bid025"] == pytest.approx(99.9) and s["ask025"] == pytest.approx(100.1)
    assert s["bid05"] == pytest.approx(99.9 + 995) and s["ask05"] == pytest.approx(100.1 + 200.8)
    assert s["bid1"] == pytest.approx(99.9 + 995 + 99) and s["ask2"] == pytest.approx(100.1 + 200.8 + 101.5)
    assert s["reach_pct"] == pytest.approx(1.5)  # the asks end at 101.5: the smaller reach
    assert s["wall_bid_usd"] == pytest.approx(995) and s["wall_bid_pct"] == pytest.approx(0.5)
    assert s["wall_ask_usd"] == pytest.approx(200.8) and s["wall_ask_pct"] == pytest.approx(0.4)
    assert book_summary([], asks) is None


def test_the_trade_context_uses_only_what_was_known_at_the_decision(tmp_path):
    conn = store.connect(tmp_path / "streams.db")
    at = 1_000 * H + 30_000  # the decision, inside a minute
    end = at // MIN * MIN
    flow = [("XRP", end - k * MIN, 300.0, 100.0, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1.0) for k in range(1, 13)]
    flow += [("XRP", end - k * MIN, 100.0, 300.0, 5, 0, 0, 0, 0 if k < 200 else 400_000.0, 0, 0, 0, 0, 0, 1.0)
             for k in range(13, 241)]
    flow.append(("XRP", end, 9e9, 0.0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1.0))  # the minute still open at the decision
    conn.executemany("INSERT INTO trade_flow VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", flow)
    conn.executemany("INSERT INTO liquidations VALUES (?,?,?,?,?,?)", [
        (at - 10 * MIN, "XRP", "long", 1.0, 5.0, 5_000.0),
        (at - 3 * H, "XRP", "short", 1.0, 2.0, 2_000.0),
        (at + MIN, "XRP", "long", 1.0, 9.0, 9_000.0)])  # after the decision: not used
    conn.executemany("INSERT INTO cz_liq VALUES (?,?,?,?)", [("XRP", at - 2 * MIN, 7_000.0, 1_000.0),
                                                              ("XRP", at - 5 * H, 100.0, 50.0)])
    conn.execute("INSERT INTO book VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 ("XRP", at - 40_000, 1.0, 1.0, 1.0, 2_000.0, 1_000.0, 4_000.0, 2_000.0, 8_000.0, 8_000.0, 1.2,
                  0.3, 500.0, 0.6, 700.0))
    store.set_state(conn, "heartbeat", {"at": at, "pid": 1})
    store.set_state(conn, "cz_synced_to:XRP", at + MIN)
    store.set_state(conn, "cz_first:XRP", at - 20 * H)
    conn.commit()
    ctx = flow_context(conn, "XRP", at)
    assert ctx["taker_15m"] == pytest.approx((12 * 300 + 3 * 100 - 12 * 100 - 3 * 300) / (15 * 400), abs=1e-4)
    assert ctx["taker_1h"] == pytest.approx((12 * 300 + 48 * 100 - 12 * 100 - 48 * 300) / (60 * 400), abs=1e-4)
    assert ctx["whale_4h"] == [400_000 * 41, 0]  # minutes k = 200..240 and ctx["whale_1h"] == [0, 0]
    assert ctx["liq_1h"] == [5_000, 0] and ctx["liq_4h"] == [5_000, 2_000]
    assert ctx["cz_1h"] == [7_000, 1_000] and ctx["cz_12h"] == [7_100, 1_050]
    assert ctx["book"]["imb_05"] == pytest.approx(math.log(2), abs=1e-4)
    assert ctx["book"]["imb_1"] == pytest.approx(math.log(2), abs=1e-4)
    assert ctx["book"]["wall_bid"] == [0.3, 500] and ctx["book"]["age_s"] == 40
    # the recorder started recently: no 12h window of its own stream, and Coinalyze not read up to the decision
    conn.execute("DELETE FROM trade_flow WHERE minute < ?", (at - 2 * H,))
    store.set_state(conn, "cz_synced_to:XRP", at - 30 * MIN)
    conn.commit()
    ctx = flow_context(conn, "XRP", at)
    assert ctx["taker_4h"] is None and ctx["liq_4h"] is None and ctx["liq_1h"] == [5_000, 0]
    assert ctx["cz_1h"] is None
    conn.close()


def test_recorder_alive_reads_the_heartbeat(tmp_path):
    path = tmp_path / "streams.db"
    assert not store.recorder_alive(path)
    conn = store.connect(path)
    store.set_state(conn, "heartbeat", {"at": 1_000_000, "pid": 7})
    conn.commit()
    conn.close()
    assert store.recorder_alive(path, now_ms=1_000_000 + 60_000)
    assert not store.recorder_alive(path, now_ms=1_000_000 + store.ALIVE_MS + 1)


def test_the_engine_records_the_flow_on_every_trade(world):
    from tradeagent.setups.engine import SetupEngine

    conn, variants, settings = world
    path = settings.resolve(settings.flow.db)
    fc = store.connect(path)
    at = T0 + 3 * M5  # the order time of the trade below
    fc.executemany("INSERT INTO trade_flow VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   [("XRP", at // MIN * MIN - k * MIN, 200.0, 100.0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1.0)
                    for k in range(1, 16)])
    store.set_state(fc, "heartbeat", {"at": at, "pid": 1})
    fc.commit()
    fc.close()
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    ctx = json.loads(conn.execute("SELECT context_json FROM trades WHERE variant_id LIKE 'v0-%'").fetchone()[0])
    assert ctx["flow"]["taker_15m"] == pytest.approx(1 / 3, abs=1e-4)
    assert ctx["flow"]["book"] is None
    settings.flow.enabled = False
    assert SetupEngine(settings, variants, conn)._flow("XRP", at) is None
