"""The market-flow recorder: one long-running process (`tradeagent flow run`) that the agent starts after its cycles and
restarts when it is gone (agent.py `_flow_recorder`). It writes only data/streams.db (store.py) and needs no API keys
from Binance (public market data); Coinalyze needs COINALYZE_API_KEY in .env.

- Binance futures WebSocket (the /market path: the old /stream URL still connects but sends nothing since 2026):
  every liquidation order of the coins and BTC, and every aggregated trade, summed per minute by the taker's side, with
  the large trades ($50k / $250k / $1M or more) summed apart.
- Binance REST order book (1000 levels a side) of the coins about once a minute: the USD resting near the mid and the
  largest level within 1% on each side.
- Coinalyze: the 1-minute liquidation history of the Binance perps every hour, kept for good, and its 12-hour bars
  (the signal card's liquidation flag, setups/card.py).
- Yahoo's public chart API: the S&P 500's daily closes every hour (the signal card's S&P flag).

It stops by itself when the agent's heartbeat is older than flow.stop_after_min, so it never outlives the agent for
long, and it does not start while another recorder's heartbeat is fresh."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import math
import os
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from tradeagent.config import Settings
from tradeagent.flow import store

log = logging.getLogger("tradeagent.flow")

WS_URL = "wss://fstream.binance.com/market/stream?streams="
DEPTH_URL = "https://fapi.binance.com/fapi/v1/depth"
COINALYZE_URL = "https://api.coinalyze.net/v1/liquidation-history"
YAHOO_SPX_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"
TIERS = (50_000, 250_000, 1_000_000)  # large-trade tiers, USD (the trade_flow columns 50 / 250 / 1m)
BANDS = (0.0025, 0.005, 0.01, 0.02)  # the book's bands around the mid (the book columns 025 / 05 / 1 / 2)
FLUSH_S = 10
MINUTE_MS = 60_000
DAY_MS = 86_400_000


def now_ms() -> int:
    return int(time.time() * 1000)


def parse_liquidation(data: dict[str, Any], coins: dict[str, str]) -> tuple | None:
    """A forceOrder event -> (time, coin, side, price, qty, usd), or None for other markets. The liquidation order sells
    when a long position is liquidated."""
    o = data.get("o") or {}
    coin = coins.get(o.get("s", ""))
    if coin is None:
        return None
    qty = float(o.get("z") or o.get("q") or 0)
    price = float(o.get("ap") or o.get("p") or 0)
    if qty <= 0 or price <= 0:
        return None
    side = "long" if o.get("S") == "SELL" else "short"
    return int(o.get("T") or data.get("E") or 0), coin, side, price, qty, price * qty


@dataclass
class _Minute:
    buy: float = 0.0
    sell: float = 0.0
    trades: int = 0
    tiers: list[float] = field(default_factory=lambda: [0.0] * (3 * len(TIERS)))  # buy, sell, count per tier
    max_usd: float = 0.0


class MinuteFlow:
    """Aggregated trades summed per coin and minute, written once the minute is over."""

    def __init__(self) -> None:
        self.minutes: dict[tuple[str, int], _Minute] = {}

    def add(self, coin: str, time_ms: int, price: float, qty: float, taker_buys: bool) -> None:
        usd = price * qty
        m = self.minutes.setdefault((coin, time_ms // MINUTE_MS * MINUTE_MS), _Minute())
        if taker_buys:
            m.buy += usd
        else:
            m.sell += usd
        m.trades += 1
        m.max_usd = max(m.max_usd, usd)
        for k, tier in enumerate(TIERS):
            if usd >= tier:
                m.tiers[3 * k + (0 if taker_buys else 1)] += usd
                m.tiers[3 * k + 2] += 1

    def finished(self, now: int, everything: bool = False) -> list[tuple]:
        """Rows of the minutes that are over (all of them when `everything`), removed from memory."""
        current = now // MINUTE_MS * MINUTE_MS
        done = [key for key in self.minutes if everything or key[1] < current]
        rows = []
        for key in sorted(done, key=lambda k: (k[1], k[0])):
            m = self.minutes.pop(key)
            t = m.tiers
            rows.append((key[0], key[1], m.buy, m.sell, m.trades, t[0], t[1], int(t[2]), t[3], t[4], int(t[5]),
                         t[6], t[7], int(t[8]), m.max_usd))
        return rows


def parse_yahoo_closes(data: dict[str, Any], series: str) -> list[tuple[str, str, float]]:
    """Yahoo's chart answer -> [(series, day, close)], dated by the bar's UTC day (US sessions open at 13:30/14:30 UTC,
    so it is the market's own day)."""
    res = data["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    return [(series, dt.datetime.fromtimestamp(t, dt.UTC).date().isoformat(), float(v))
            for t, v in zip(res["timestamp"], closes) if v is not None]


def parse_agg_trade(data: dict[str, Any], coins: dict[str, str]) -> tuple[str, int, float, float, bool] | None:
    """An aggTrade event -> (coin, time, price, qty, taker buys). `m` is true when the buyer was the maker, so the
    taker sold."""
    coin = coins.get(data.get("s", ""))
    if coin is None:
        return None
    return coin, int(data["T"]), float(data["p"]), float(data["q"]), not data.get("m", False)


def book_summary(bids: list[list[str]], asks: list[list[str]]) -> dict[str, float | None] | None:
    """The REST depth (price, qty strings, best first) -> USD near the mid, the reach and the largest level within 1%."""
    if not bids or not asks:
        return None
    b = [(float(p), float(q)) for p, q in bids]
    a = [(float(p), float(q)) for p, q in asks]
    mid = (b[0][0] + a[0][0]) / 2
    out: dict[str, float | None] = {"mid": mid}
    for x, name in zip(BANDS, ("025", "05", "1", "2")):
        out[f"bid{name}"] = sum(p * q for p, q in b if p >= mid * (1 - x))
        out[f"ask{name}"] = sum(p * q for p, q in a if p <= mid * (1 + x))
    out["reach_pct"] = min(1 - b[-1][0] / mid, a[-1][0] / mid - 1) * 100
    near_b = [(p * q, p) for p, q in b if p >= mid * 0.99]
    near_a = [(p * q, p) for p, q in a if p <= mid * 1.01]
    wb, wa = max(near_b), max(near_a)
    out["wall_bid_usd"], out["wall_bid_pct"] = wb[0], (mid - wb[1]) / mid * 100
    out["wall_ask_usd"], out["wall_ask_pct"] = wa[0], (wa[1] - mid) / mid * 100
    return out


class Recorder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        cfg = settings.flow
        coins = list(cfg.coins or settings.paper_account.symbols or settings.exchange.symbols)
        self.book_coins = coins
        self.coins = {f"{c}USDT": c for c in [*coins, "BTC"] if c}  # Binance futures names -> coins
        self.db_path = settings.resolve(cfg.db)
        self.journal_path = settings.resolve(settings.journal.path)
        key = settings.secrets.coinalyze_api_key
        self.cz_key = key.get_secret_value() if key else None
        self.stop = asyncio.Event()
        self.flow = MinuteFlow()
        self.liqs: list[tuple] = []
        self.counts: Counter[str] = Counter()
        self.last_msg = 0
        self._warned: dict[str, float] = {}
        self.conn: sqlite3.Connection | None = None

    def _warn(self, what: str, exc: Exception) -> None:
        """A warning at most every 10 minutes per kind, so a long outage does not fill the log."""
        if time.monotonic() - self._warned.get(what, -1e9) > 600:
            self._warned[what] = time.monotonic()
            log.warning("%s: %s", what, " ".join(str(exc).split())[:200] or type(exc).__name__)

    async def run(self) -> None:
        self.conn = store.connect(self.db_path)
        beat = store.get_state(self.conn, "heartbeat")
        if beat and beat.get("pid") != os.getpid() and now_ms() - int(beat.get("at", 0)) < store.ALIVE_MS:
            log.info("another recorder (pid %s) is running: not starting a second one", beat.get("pid"))
            return
        self._beat()
        log.info("market-flow recorder started: %s, book %s, coinalyze %s", ", ".join(self.coins.values()),
                 ", ".join(self.book_coins), "on" if self.cz_key else "off (no COINALYZE_API_KEY)")
        tasks = [asyncio.create_task(job()) for job in (self._stream, self._book, self._coinalyze, self._macro,
                                                         self._flush, self._watch_agent, self._summary)]
        await self.stop.wait()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._write(everything=True)
        self.conn.close()
        log.info("market-flow recorder stopped")

    # -- the WebSocket ---------------------------------------------------------------------------------------------
    async def _stream(self) -> None:
        import websockets

        streams = ["!forceOrder@arr", *(f"{s.lower()}@aggTrade" for s in self.coins)]
        url = WS_URL + "/".join(streams)
        backoff = 1.0
        while not self.stop.is_set():
            try:
                async with websockets.connect(url, open_timeout=20, ping_interval=60, ping_timeout=60,
                                              max_size=2 ** 20) as ws:
                    self.counts["connects"] += 1
                    backoff = 1.0
                    while not self.stop.is_set():
                        raw = await asyncio.wait_for(ws.recv(), timeout=120)  # no message for 2 minutes: reconnect
                        self._handle(json.loads(raw).get("data") or {})
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._warn("market stream", exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)

    def _handle(self, data: dict[str, Any]) -> None:
        self.last_msg = now_ms()
        kind = data.get("e")
        if kind == "aggTrade":
            trade = parse_agg_trade(data, self.coins)
            if trade:
                self.flow.add(*trade)
                self.counts["trades"] += 1
        elif kind == "forceOrder":
            row = parse_liquidation(data, self.coins)
            if row:
                self.liqs.append(row)
                self.counts["liquidations"] += 1

    # -- writing ---------------------------------------------------------------------------------------------------
    async def _flush(self) -> None:
        while not self.stop.is_set():
            await asyncio.sleep(FLUSH_S)
            try:
                self._write()
            except Exception as exc:
                self._warn("writing the flow database", exc)

    def _write(self, everything: bool = False) -> None:
        assert self.conn is not None
        rows = self.flow.finished(now_ms(), everything)
        liqs, self.liqs = self.liqs, []
        with self.conn:
            if rows:
                self.conn.executemany("INSERT OR REPLACE INTO trade_flow VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            if liqs:
                self.conn.executemany("INSERT INTO liquidations VALUES (?,?,?,?,?,?)", liqs)
            self._beat()
        self.counts["minutes"] += len(rows)

    def _beat(self) -> None:
        assert self.conn is not None
        store.set_state(self.conn, "heartbeat", {"at": now_ms(), "pid": os.getpid(), "last_message": self.last_msg})
        self.conn.commit()

    # -- the order book --------------------------------------------------------------------------------------------
    async def _book(self) -> None:
        import httpx

        every = max(15, self.settings.flow.book_every_s)
        async with httpx.AsyncClient(timeout=15) as client:
            while not self.stop.is_set():
                await asyncio.sleep(every - (time.time() % every) + 3)  # a few seconds after the minute
                for coin in self.book_coins:
                    try:
                        r = await client.get(DEPTH_URL, params={"symbol": f"{coin}USDT", "limit": 1000})
                        r.raise_for_status()
                        d = r.json()
                        s = book_summary(d.get("bids") or [], d.get("asks") or [])
                        if s is None:
                            continue
                        assert self.conn is not None
                        with self.conn:
                            self.conn.execute(
                                "INSERT OR REPLACE INTO book VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (coin, int(d.get("T") or d.get("E") or now_ms()), s["mid"], s["bid025"], s["ask025"],
                                 s["bid05"], s["ask05"], s["bid1"], s["ask1"], s["bid2"], s["ask2"], s["reach_pct"],
                                 s["wall_bid_pct"], s["wall_bid_usd"], s["wall_ask_pct"], s["wall_ask_usd"]))
                        self.counts["books"] += 1
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        self._warn(f"order book of {coin}", exc)

    # -- Coinalyze ---------------------------------------------------------------------------------------------------
    async def _coinalyze(self) -> None:
        import httpx

        if not self.cz_key:
            return
        every = max(5, self.settings.flow.coinalyze_every_min) * 60
        async with httpx.AsyncClient(timeout=30) as client:
            while not self.stop.is_set():
                for coin in self.coins.values():
                    for job in (self._coinalyze_coin, self._coinalyze_12h):
                        try:
                            await job(client, coin)
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            self._warn(f"coinalyze {coin}", exc)
                        await asyncio.sleep(2)  # the free key allows 40 calls a minute
                # 3 minutes after the period: the 12 h bars that end at 00:00 and 12:00 UTC are read soon after
                await asyncio.sleep(every - (time.time() % every) + 180)

    async def _coinalyze_coin(self, client: Any, coin: str) -> None:
        assert self.conn is not None
        last = self.conn.execute("SELECT max(time) FROM cz_liq WHERE symbol = ?", (coin,)).fetchone()[0]
        synced = store.get_state(self.conn, f"cz_synced_to:{coin}")
        start = (synced or last or now_ms() - 30 * 86_400_000) - 3 * 3_600_000  # re-read the last 3 hours
        end = now_ms()
        r = await client.get(COINALYZE_URL, headers={"api_key": self.cz_key},
                             params={"symbols": f"{coin}USDT_PERP.A", "interval": "1min", "from": start // 1000,
                                     "to": end // 1000, "convert_to_usd": "true"})
        if r.status_code == 429:
            await asyncio.sleep(float(r.headers.get("Retry-After") or 60))
            return
        r.raise_for_status()
        data = r.json()
        hist = data[0]["history"] if data else []
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO cz_liq VALUES (?,?,?,?)",
                                  [(coin, int(h["t"]) * 1000, float(h["l"]), float(h["s"])) for h in hist])
            if hist and store.get_state(self.conn, f"cz_first:{coin}") is None:
                # the first read gets what Coinalyze still keeps: complete from its oldest minute on
                store.set_state(self.conn, f"cz_first:{coin}", int(hist[0]["t"]) * 1000)
            # Coinalyze's newest minute may still grow; everything up to the start of the previous minute is final
            store.set_state(self.conn, f"cz_synced_to:{coin}", (end // MINUTE_MS - 1) * MINUTE_MS)
        self.counts["coinalyze_rows"] += len(hist)

    async def _coinalyze_12h(self, client: Any, coin: str) -> None:
        """The 12-hour bars for the signal card's liquidation flag (setups/card.py needs 90 days): 400 days on the first
        read, then from two days before the newest bar. `cz12_read_at` tells which bars were over when they were read."""
        assert self.conn is not None
        last = self.conn.execute("SELECT max(time) FROM cz_liq12 WHERE symbol = ?", (coin,)).fetchone()[0]
        start = last - 2 * DAY_MS if last else now_ms() - 400 * DAY_MS
        asked = now_ms()
        r = await client.get(COINALYZE_URL, headers={"api_key": self.cz_key},
                             params={"symbols": f"{coin}USDT_PERP.A", "interval": "12hour", "from": start // 1000,
                                     "to": asked // 1000, "convert_to_usd": "true"})
        if r.status_code == 429:
            await asyncio.sleep(float(r.headers.get("Retry-After") or 60))
            return
        r.raise_for_status()
        data = r.json()
        hist = data[0]["history"] if data else []
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO cz_liq12 VALUES (?,?,?,?)",
                                  [(coin, int(h["t"]) * 1000, float(h["l"]), float(h["s"])) for h in hist])
            store.set_state(self.conn, f"cz12_read_at:{coin}", asked)
        self.counts["coinalyze_12h_rows"] += len(hist)

    # -- outside markets -------------------------------------------------------------------------------------------
    async def _macro(self) -> None:
        """The S&P 500's daily closes (Yahoo's public chart API) for the signal card's S&P flag, every hour, dated by the
        market's own day: a year on the first read, then the last month (today's close changes until the session ends)."""
        import httpx

        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0 (crypt-ai-agent)"}) as client:
            while not self.stop.is_set():
                try:
                    assert self.conn is not None
                    have = self.conn.execute("SELECT count(*) FROM macro WHERE series = 'SP500'").fetchone()[0]
                    r = await client.get(YAHOO_SPX_URL, params={"interval": "1d", "range": "1mo" if have > 200 else "1y"})
                    r.raise_for_status()
                    rows = parse_yahoo_closes(r.json(), "SP500")
                    with self.conn:
                        self.conn.executemany("INSERT OR REPLACE INTO macro VALUES (?,?,?)", rows)
                    self.counts["macro_rows"] += len(rows)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._warn("S&P 500 closes (Yahoo)", exc)
                await asyncio.sleep(3600 - (time.time() % 3600) + 240)  # 4 minutes past every hour

    # -- housekeeping ------------------------------------------------------------------------------------------------
    async def _watch_agent(self) -> None:
        """Stop when the agent's heartbeat is older than flow.stop_after_min (the agent stopped)."""
        limit = self.settings.flow.stop_after_min * 60_000
        while not self.stop.is_set():
            await asyncio.sleep(60)
            try:
                conn = sqlite3.connect(f"file:{self.journal_path.as_posix()}?mode=ro", uri=True, timeout=10)
                try:
                    row = conn.execute("SELECT updated_at FROM agent_status WHERE key = 'heartbeat'").fetchone()
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                self._warn("reading the agent's heartbeat", exc)
                continue
            if row is None or now_ms() - int(row[0]) > limit:
                log.info("the agent's heartbeat is older than %s minutes: stopping", self.settings.flow.stop_after_min)
                self.stop.set()

    async def _summary(self) -> None:
        while not self.stop.is_set():
            await asyncio.sleep(3600)
            log.info("last hour: %s", dict(self.counts))
            self.counts.clear()


def run(settings: Settings) -> None:
    asyncio.run(Recorder(settings).run())


def imbalance(buy: float | None, sell: float | None) -> float | None:
    """(buy - sell) / (buy + sell), None without volume."""
    if buy is None or sell is None or buy + sell <= 0:
        return None
    return (buy - sell) / (buy + sell)


def log_ratio(a: float | None, b: float | None) -> float | None:
    return math.log(a / b) if a and b and a > 0 and b > 0 else None
