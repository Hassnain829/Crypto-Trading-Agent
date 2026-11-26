"""The signal card (setups/card.py): the groups, the two flags on forward trial, the since-Aug statistics from the
journal, the card a baseline trade records, its phone text and its dashboard rows."""

from __future__ import annotations

import json

import pytest

from test_engine import T0, _snap, _values, world  # noqa: F401  (the engine tests' fixture and helpers)
from tradeagent import alerts
from tradeagent.flow import store
from tradeagent.flow.recorder import parse_yahoo_closes
from tradeagent.journal import connect, migrate
from tradeagent.setups import card

H12 = card.H12
DAY = 86_400_000
NOV14 = 1794614400000  # 2026-11-14 00:00 UTC (a Saturday)


def test_groups_bands_and_labels():
    assert [card.stop_band(x) for x in (1.49, 1.5, 2.0, 4.99, 5.0)] == ["lt1.5", "1.5-2", "2-3", "3-5", "5+"]
    assert [card.btc_band(x) for x in (0.02, 0.0, -0.0001, -0.02)] == ["with2", "with0", "against0", "against2"]
    assert card.keys_of("XRP", "long", "A", 2.5, 0.021, True, None) == [
        "all", "coin_side:XRP long", "tier:A", "stop:2-3", "btc:with2", "spx:against"]
    assert card.keys_of("SOL", "short", None, None, None, None, False) == ["all", "coin_side:SOL short", "liq:normal"]
    assert card.filtered_key("min_stop_pct, btc_against") == "filtered:btc_against+min_stop_pct"
    assert card.label("filtered:btc_against+min_stop_pct") == "Filtered by BTC 2%+ against and the 1.5% minimum stop"
    assert card.label("coin_side:XRP long") == "XRP long" and card.label("tier:B") == "Tier B"
    assert card.fmt([200, 86, 8.0]) == "43% +0.04R (200)" and card.fmt(None) == "-"


def test_the_sp500_flag_uses_the_last_close_before_the_trades_day():
    flags = card.Flags(spx=[("2026-11-12", 100.0), ("2026-11-13", 101.0)])
    saturday = NOV14 + 30 * 60_000
    assert flags.spx(saturday, 1) == {"day": "2026-11-13", "move": 0.01, "against": False}  # a long with the rise
    assert flags.spx(saturday, -1)["against"] is True
    assert flags.spx(NOV14 - DAY + 10 * 3_600_000, 1) is None  # on 11-13 only 11-12 is known: no move before it
    assert flags.spx(NOV14 + 6 * DAY, 1) is None  # a week without closes: the recorder fell behind


def _bars(n, last_two=None):
    v = [1.0] * n
    if last_two is not None:
        v[-2] = v[-1] = last_two
    return [(T0 + k * H12, x) for k, x in enumerate(v)]


def test_the_liquidation_flag_compares_the_last_24_hours_with_90_days():
    at = T0 + 192 * H12 + 60_000  # bars 0..191 are over
    assert card.Flags(liq={"XRP": _bars(192, 10.0)}).liq_busy("XRP", at) == {
        "usd_24h": 20, "top_third_from": 2, "busy": True}
    assert card.Flags(liq={"XRP": _bars(192, 0.0)}).liq_busy("XRP", at)["busy"] is False
    assert card.Flags(liq={"XRP": _bars(150)}).liq_busy("XRP", T0 + 150 * H12) is None  # less than 90 days
    assert card.Flags(liq={"XRP": _bars(192)}).liq_busy("XRP", at + 5 * H12) is None  # the newest bars are missing
    # bar 191 was read an hour before it ended: it does not count, so the newest complete bar is missing
    read_early = card.Flags(liq={"XRP": _bars(192, 10.0)}, liq_final_to={"XRP": T0 + 192 * H12 - 3_600_000})
    assert read_early.liq_busy("XRP", at) is None
    assert card.Flags().liq_busy("XRP", at) is None


def test_the_flags_are_read_from_the_recorders_database(tmp_path):
    path = tmp_path / "streams.db"
    assert card.Flags.from_streams(path).days == []
    conn = store.connect(path)
    conn.executemany("INSERT INTO macro VALUES (?,?,?)", [("SP500", "2026-11-12", 100.0), ("SP500", "2026-11-13", 99.0)])
    conn.executemany("INSERT INTO cz_liq12 VALUES (?,?,?,?)", [("XRP", t, x / 2, x / 2) for t, x in _bars(192, 10.0)])
    store.set_state(conn, "cz12_read_at:XRP", T0 + 300 * H12)
    conn.commit()
    conn.close()
    flags = card.Flags.from_streams(path)
    assert flags.spx(NOV14, 1)["against"] is True
    assert flags.liq_busy("XRP", T0 + 192 * H12 + 60_000)["busy"] is True


def test_yahoo_closes_are_dated_by_the_markets_day():
    data = {"chart": {"result": [{"timestamp": [1794580200, 1794666600],  # 11-13 and 11-14 14:30 UTC
                                  "indicators": {"quote": [{"close": [6000.5, None]}]}}]}}
    assert parse_yahoo_closes(data, "SP500") == [("SP500", "2026-11-13", 6000.5)]


@pytest.fixture
def journal(settings):
    conn = connect(settings.resolve(settings.journal.path))
    migrate(conn)
    for vid, h in (("v0-aaaaaa", "h"), ("replay-v0-aaaaaa", "h"), ("other-bbbbbb", "z")):
        conn.execute("INSERT INTO variants (id, params_json, params_hash, role, parent, created_at) VALUES (?, '{}', ?,"
                     " ?, NULL, 0)", (vid, h, "baseline" if vid == "v0-aaaaaa" else "challenger"))
    yield conn
    conn.close()


def _trade(conn, vid, confirm, r, taken=1, reason=None, side="long", ctx=None, symbol="XRP", entry=100.0, stop=97.5):
    conn.execute(
        "INSERT INTO trades (book, variant_id, symbol, timeframe, side, signal_version, trigger_time, confirm_time,"
        " entry_time, taken, reason, exit_mode, entry_ref, stop_initial, target, status, exit_time, exit_reason, r_net,"
        " context_json, state_json, created_at, updated_at) VALUES ('exploration', ?, ?, '15m', ?, 1, ?, ?, ?, ?, ?,"
        " 'fixed', ?, ?, 0, 'closed', ?, 'target', ?, ?, '{}', 0, 0)",
        (vid, symbol, side, confirm, confirm, confirm + 900_000, taken, reason, entry, stop, confirm + DAY, r,
         json.dumps(ctx or {"quality": "A", "btc_change": 0.03})))
    conn.commit()
    return conn.execute("SELECT max(id) FROM trades").fetchone()[0]


def test_since_aug_counts_each_signal_of_the_baseline_rules_once(journal):
    aug = card.AUG
    _trade(journal, "replay-v0-aaaaaa", aug + DAY, 1.5)                    # the replay before the switch
    _trade(journal, "replay-v0-aaaaaa", aug + 2 * DAY, -1.0)               # the same signal as the live one below...
    _trade(journal, "v0-aaaaaa", aug + 2 * DAY, 1.4)                       # ...counted once, the live trade
    _trade(journal, "v0-aaaaaa", aug + 3 * DAY, -1.0, taken=0, reason="min_stop_pct")
    _trade(journal, "other-bbbbbb", aug + 4 * DAY, 2.0)                    # other rules
    _trade(journal, "v0-aaaaaa", aug - DAY, 2.0)                           # before 1 Aug
    s = card.since_aug(journal, "v0-aaaaaa", card.Flags())
    g = s["groups"]
    assert s["signals"] == 3 and g["confirmed"][:2] == [3, 2]
    assert g["all"] == [2, 2, pytest.approx(2.9)] and g["tier:A"][0] == 2 and g["stop:2-3"][0] == 2
    assert g["btc:with2"][0] == 2 and g["coin_side:XRP long"][0] == 2
    assert g["filtered"] == g["filtered:min_stop_pct"] == [1, 0, -1.0]
    assert card.since_aug(journal, "missing", card.Flags())["groups"] == {}


def test_a_card_lists_the_groups_and_reads_as_phone_text(journal):
    _trade(journal, "v0-aaaaaa", card.AUG + DAY, 1.5)
    history = {"built": "2026-11-18", "params_hash": "h",
               "groups": {"all": {"all": [3000, 1290, 120.0]}, "coin_side:XRP long": {"all": [400, 150, -40.0]}}}
    aug = card.since_aug(journal, "v0-aaaaaa", card.Flags())
    flags = card.Flags(spx=[("2026-11-12", 100.0), ("2026-11-13", 101.0)])
    c = card.make_card(history, aug, flags, "XRP", "long", "B", 1.7, -0.005, True, None, NOV14, True)
    assert [r["key"] for r in c["rows"]] == ["all", "coin_side:XRP long", "tier:B", "stop:1.5-2", "btc:against0",
                                             "spx:with"]
    assert c["rows"][0] == {"key": "all", "y4": [3000, 1290, 120.0], "aug": [1, 1, 1.5]}
    text = card.card_text(c)
    assert "All v4 trades: 43% +0.04R (3,000) | 100% +1.50R (1)" in text
    assert "XRP long: 38% -0.10R (400) | 100% +1.50R (1)" in text and "Tier B: - | -" in text
    assert "S&P 500 on 2026-11-13: +1.00%" in text and text.endswith(card.NOTE)
    skipped = card.make_card(history, aug, card.Flags(), "XRP", "long", "B", 1.2, None, False, "min_stop_pct", NOV14)
    assert [r["key"] for r in skipped["rows"]][:2] == ["all", "filtered:min_stop_pct"]
    assert "rules have changed" in card.card_text({**c, "history": {"rules_match": False}})


def test_the_demo_trade_message_carries_the_card(journal):
    c = card.make_card(None, {"groups": {"all": [10, 6, 3.0]}}, card.Flags(), "XRP", "long", "A", 2.0, None, True,
                       None, NOV14)
    tid = _trade(journal, "v0-aaaaaa", card.AUG + DAY, 1.5, ctx={"card": c})
    t0 = 1_791_000_000_000
    journal.execute("INSERT INTO account_trades (account, trade_id, variant_id, symbol, timeframe, side, status,"
                    " entry_time, created_at, updated_at, entry_fill, stop, risk_usd, balance_before) VALUES"
                    " ('paper', ?, 'v0-aaaaaa', 'XRP', '15m', 'long', 'open', ?, ?, ?, 100.0, 98.0, 3.0, 150.0)",
                    (tid, t0 + 1, t0 + 1, t0 + 1))
    journal.commit()
    messages, _ = alerts.trade_messages(journal, t0)
    assert messages[0].startswith("Demo opened XRP 15m long") and "\n\nSignal card:" in messages[0]
    assert "All v4 trades: - | 60% +0.30R (10)" in messages[0]
    assert "Signal card" not in alerts.trade_messages(journal, t0, cards=False)[0][0]


def test_the_engine_records_a_card_for_the_baseline_only(world, tmp_path, monkeypatch):
    from tradeagent.setups.engine import SetupEngine

    conn, variants, settings = world
    history = tmp_path / "history.json"
    history.write_text(json.dumps({"built": "2026-11-18", "params_hash": "x",
                                   "groups": {"all": {"all": [3000, 1290, 120.0]}}}), encoding="utf-8")
    monkeypatch.setattr(card, "HISTORY_FILE", str(history))
    monkeypatch.setattr(card, "RECENT_MS", 10 ** 13)  # the test's candles are older than a day
    _snap(conn, 0, _values(buy=1, hist=-5.0))
    _snap(conn, 1, _values(hist=-1.0))
    _snap(conn, 2, _values(hist=2.0), close=100.4)
    SetupEngine(settings, variants, conn).process()
    rows = {vid.split("-")[0]: json.loads(ctx) for vid, ctx in conn.execute("SELECT variant_id, context_json FROM trades")}
    c = rows["v0"]["card"]
    assert c["taken"] and c["rows"][0] == {"key": "all", "y4": [3000, 1290, 120.0], "aug": None}
    assert c["history"] == {"built": "2026-11-18", "rules_match": False}
    assert rows["filter_vwap"]["card"] is None
    monkeypatch.setattr(card, "RECENT_MS", 1)  # a replay of old candles gets no card
    assert SetupEngine(settings, variants, conn)._card(variants[0], "XRP", "long", "B", 100.0, 98.0, None, [], T0) is None


def test_the_dashboard_rows_of_a_card_and_of_the_record(journal, settings):
    from tradeagent.dashboard.data import Store
    from tradeagent.dashboard.signal_card import card_rows, record_rows

    c = {"rows": [{"key": "all", "y4": [3000, 1290, 120.0], "aug": None}]}
    assert card_rows(c) == [{"id": 0, "group": "All v4 trades", "y4_won": 43.0, "y4_r": 0.04, "y4_n": 3000,
                             "aug_won": None, "aug_r": None, "aug_n": 0}]
    record = {"history": {"groups": {"all": {"all": [3000, 1290, 120.0]},
                                     "stop:5+": {"all": [10, 5, 1.0], "h1": [4, 2, 0.4], "h2": [6, 3, 0.6]},
                                     "stop:1.5-2": {"all": [20, 8, -2.0]}},
                          "funnel": {"arrows": {"all": [7410, 3120, -185.0]}}},
              "aug": {"groups": {"tier:A": [5, 3, 2.0]}, "signals": 5}}
    funnel, groups = record_rows(record)
    assert [f["group"].split(" ")[0] for f in funnel] == ["Q-Trend", "Confirmed", "Taken", "Filtered"]
    assert funnel[0]["y4_n"] == 7410 and funnel[2]["y4_won"] == 43.0
    assert [g["group"] for g in groups] == ["Tier A", "Stop 1.5-2% from the entry", "Stop 5% or more"]
    assert groups[2]["h1"] == "+0.100R (4)" and groups[0]["aug_n"] == 5
    _trade(journal, "v0-aaaaaa", card.AUG + DAY, 1.5)
    rec = Store(settings).signal_record()
    assert rec["aug"]["groups"]["all"] == [1, 1, 1.5]
