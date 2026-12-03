"""A fake Binance USDT-M account for the live trader's tests (the same methods as live/exchange.py BinanceFutures).

Prices move only when a test says so (move()); a limit order fills when the price reaches it, a stop triggers when the
price reaches its trigger and becomes a market order, market orders fill at the price. Errors can be injected per
method (fail())."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from tradeagent.live.exchange import Account, Fill, OrderState, Position, Rejected, SymbolRules, Unreachable

RULES = {
    "XRPUSDT": SymbolRules("XRPUSDT", 0.0001, 0.1, 0.1, 5.0),
    "SOLUSDT": SymbolRules("SOLUSDT", 0.01, 0.01, 0.01, 5.0),
    "LINKUSDT": SymbolRules("LINKUSDT", 0.001, 0.01, 0.01, 5.0),
    "ETHUSDT": SymbolRules("ETHUSDT", 0.01, 0.001, 0.001, 20.0),
}


@dataclass
class _Order:
    client_id: str
    order_id: str
    symbol: str
    side: str  # buy | sell
    type: str  # LIMIT | MARKET
    qty: float
    price: float | None
    reduce_only: bool
    status: str = "new"
    filled: float = 0.0
    avg: float | None = None
    fills: list[Fill] = field(default_factory=list)


@dataclass
class _Algo:
    client_id: str
    algo_id: str
    symbol: str
    side: str
    qty: float
    trigger: float
    status: str = "new"  # new | canceled | triggered
    actual: str | None = None


class FakeExchange:
    env = "demo"

    def __init__(self, wallet: float = 200.0, prices: dict[str, float] | None = None, maker: float = 0.0002,
                 taker: float = 0.0005) -> None:
        self.wallet = wallet
        self.prices = dict(prices or {"XRPUSDT": 100.0})
        self.maker, self.taker = maker, taker
        self.orders: dict[str, _Order] = {}
        self.algos: dict[str, _Algo] = {}
        self.position: dict[str, float] = {}
        self.entry_price: dict[str, float] = {}
        self.calls: list[tuple[str, Any]] = []
        self.failures: dict[str, list[Exception]] = {}
        self.hedged = False
        self.margin: dict[str, str] = {}
        self.leverage: dict[str, int] = {}
        self.funding_rows: list[tuple[int, float]] = []
        self.restrictions: dict[str, Any] | None = None
        self.allow_reduce_only_without_position = False
        self.lazy_market = False  # like Binance Demo: a market order's first answer shows no fill and no price yet
        self._ids = itertools.count(1000)
        self.time = 0

    # ---- test controls -------------------------------------------------------------------------
    def fail(self, method: str, exc: Exception, times: int = 1) -> None:
        self.failures.setdefault(method, []).extend([exc] * times)

    def _maybe_fail(self, method: str) -> None:
        self.calls.append((method, None))
        queue = self.failures.get(method)
        if queue:
            raise queue.pop(0)

    def move(self, symbol: str, price: float) -> None:
        """The price trades to `price`: resting limits at or through it fill, stops at or through it trigger."""
        old = self.prices.get(symbol, price)
        self.prices[symbol] = price
        lo, hi = min(old, price), max(old, price)
        for a in list(self.algos.values()):
            if a.symbol == symbol and a.status == "new":
                hit = price <= a.trigger if a.side == "sell" else price >= a.trigger
                if hit or lo <= a.trigger <= hi:
                    self._trigger(a)
        for o in list(self.orders.values()):
            if o.symbol == symbol and o.type == "LIMIT" and o.status in ("new", "partially_filled"):
                reach = (price <= o.price) if o.side == "buy" else (price >= o.price)
                if reach or lo <= o.price <= hi:
                    self._fill(o, o.qty - o.filled, o.price, maker=True)

    def fill_partly(self, client_id: str, qty: float) -> None:
        o = self.orders[client_id]
        self._fill(o, qty, o.price, maker=True)

    # ---- the interface -------------------------------------------------------------------------
    def load(self) -> None:
        self._maybe_fail("load")

    def symbol_id(self, ccxt_symbol: str) -> str:
        return ccxt_symbol.split("/")[0] + "USDT" if "/" in ccxt_symbol else ccxt_symbol

    def rules(self, symbol: str) -> SymbolRules:
        return RULES[symbol]

    def time_ms(self) -> int:
        return self.time

    def account(self) -> Account:
        self._maybe_fail("account")
        unrealized = sum((self.prices[s] - self.entry_price[s]) * q for s, q in self.position.items() if q)
        return Account(self.wallet, self.wallet + unrealized, self.wallet, unrealized)

    def api_restrictions(self) -> dict[str, Any] | None:
        return self.restrictions

    def hedge_mode(self) -> bool:
        return self.hedged

    def set_one_way(self) -> None:
        self.calls.append(("set_one_way", None))
        self.hedged = False

    def symbol_config(self, symbol: str) -> dict[str, Any]:
        return {"symbol": symbol, "marginType": self.margin.get(symbol, "CROSSED"), "leverage": self.leverage.get(symbol, 20)}

    def set_isolated(self, symbol: str) -> None:
        self.set_margin(symbol, cross=False)

    def set_margin(self, symbol: str, *, cross: bool) -> None:
        self.calls.append(("set_margin", (symbol, cross)))
        self.margin[symbol] = "CROSSED" if cross else "ISOLATED"

    def set_leverage(self, symbol: str, leverage: int) -> None:
        self.calls.append(("set_leverage", (symbol, leverage)))
        self.leverage[symbol] = leverage

    def price(self, symbol: str) -> float | None:
        return self.prices.get(symbol)

    def place_order(self, symbol: str, side: str, order_type: str, qty: float, client_id: str, *,
                    price: float | None = None, reduce_only: bool = False, tif: str = "GTC") -> OrderState:
        self._maybe_fail("place_order")
        if client_id in self.orders:
            raise Rejected("place_order: Duplicate clientOrderId", -4116)
        side = side.lower()
        if reduce_only:
            pos = self.position.get(symbol, 0.0)
            if not pos or (pos > 0) == (side == "buy"):
                if not self.allow_reduce_only_without_position:
                    raise Rejected("place_order: ReduceOnly Order is rejected.", -2022)
        o = _Order(client_id, str(next(self._ids)), symbol, side, order_type, qty, price, reduce_only)
        self.orders[client_id] = o
        now = self.prices[symbol]
        if order_type == "MARKET":
            self._fill(o, qty, now, maker=False)
            if self.lazy_market:
                return OrderState(o.client_id, o.order_id, "new", 0.0, None)
        elif (side == "buy" and now <= price) or (side == "sell" and now >= price):
            self._fill(o, qty, now, maker=False)  # a marketable limit fills at once as a taker
        return self._state(o)

    def place_stop(self, symbol: str, side: str, qty: float, trigger: float, client_id: str) -> OrderState:
        self._maybe_fail("place_stop")
        side = side.lower()
        now = self.prices[symbol]
        if (side == "sell" and now <= trigger) or (side == "buy" and now >= trigger):
            raise Rejected("place_stop: Order would immediately trigger.", -2021)
        a = _Algo(client_id, str(next(self._ids)), symbol, side, qty, trigger)
        self.algos[client_id] = a
        return self._algo_state(a)

    def get_order(self, symbol: str, client_id: str) -> OrderState | None:
        self._maybe_fail("get_order")
        o = self.orders.get(client_id)
        return self._state(o) if o else None

    def get_algo(self, client_id: str) -> OrderState | None:
        self._maybe_fail("get_algo")
        a = self.algos.get(client_id)
        return self._algo_state(a) if a else None

    def cancel_order(self, symbol: str, client_id: str) -> OrderState | None:
        self._maybe_fail("cancel_order")
        o = self.orders.get(client_id)
        if o is None or o.status not in ("new", "partially_filled"):
            return None
        o.status = "canceled"
        return self._state(o)

    def cancel_algo(self, client_id: str) -> bool:
        self._maybe_fail("cancel_algo")
        a = self.algos.get(client_id)
        if a is None or a.status != "new":
            return False
        a.status = "canceled"
        return True

    def open_orders(self, symbol: str) -> list[OrderState]:
        self._maybe_fail("open_orders")
        return [self._state(o) for o in self.orders.values() if o.symbol == symbol and o.status in ("new", "partially_filled")]

    def open_algos(self, symbol: str | None = None) -> list[OrderState]:
        self._maybe_fail("open_algos")
        return [self._algo_state(a) for a in self.algos.values() if a.status == "new" and (symbol is None or a.symbol == symbol)]

    def positions(self) -> list[Position]:
        self._maybe_fail("positions")
        return [Position(s, q, self.entry_price.get(s, 0.0), (self.prices[s] - self.entry_price.get(s, 0.0)) * q,
                         mark=self.prices[s]) for s, q in self.position.items() if abs(q) > 1e-12]

    def fills(self, symbol: str, order_id: str) -> list[Fill]:
        for o in self.orders.values():
            if o.order_id == order_id:
                return list(o.fills)
        return []

    def trades_since(self, symbol: str, start_ms: int, end_ms: int) -> list[Fill]:
        self._maybe_fail("trades_since")
        return sorted((f for o in self.orders.values() if o.symbol == symbol for f in o.fills
                       if start_ms <= f.time <= end_ms), key=lambda f: f.time)

    def funding(self, symbol: str, start_ms: int, end_ms: int) -> list[tuple[int, float]]:
        return [(t, v) for t, v in self.funding_rows if start_ms <= t <= end_ms]

    # ---- the matching ----------------------------------------------------------------------------
    def _fill(self, o: _Order, qty: float, price: float, *, maker: bool) -> None:
        pos = self.position.get(o.symbol, 0.0)
        if o.reduce_only:
            qty = min(qty, abs(pos)) if pos and (pos > 0) == (o.side == "sell") else 0.0
            if qty <= 0:
                o.status = "expired"
                return
        signed = qty if o.side == "buy" else -qty
        if pos == 0 or (pos > 0) == (signed > 0):  # open or add
            total = abs(pos) + qty
            self.entry_price[o.symbol] = (self.entry_price.get(o.symbol, 0.0) * abs(pos) + price * qty) / total
        else:  # reduce: realize PnL into the wallet
            self.wallet += (price - self.entry_price[o.symbol]) * (qty if pos > 0 else -qty)
        new = round(pos + signed, 12)
        self.position[o.symbol] = new
        fee = price * qty * (self.maker if maker else self.taker)
        self.wallet -= fee
        o.fills.append(Fill(o.order_id, price, qty, fee, "USDT", 0.0, self.time, maker, o.side))
        o.avg = ((o.avg or 0.0) * o.filled + price * qty) / (o.filled + qty)
        o.filled = round(o.filled + qty, 12)
        o.status = "filled" if o.filled >= o.qty - 1e-12 else "partially_filled"
        if new == 0:  # Binance cancels reduce-only orders of a closed position... we keep them, like a careful test
            pass

    def _trigger(self, a: _Algo) -> None:
        cid = f"{a.client_id}-mkt"
        o = _Order(cid, str(next(self._ids)), a.symbol, a.side, "MARKET", a.qty, None, True)
        self.orders[cid] = o
        self._fill(o, a.qty, self.prices[a.symbol], maker=False)
        a.status, a.actual = "triggered", o.order_id

    @staticmethod
    def _state(o: _Order) -> OrderState:
        return OrderState(o.client_id, o.order_id, o.status, o.filled, o.avg, price=o.price, side=o.side)

    def _algo_state(self, a: _Algo) -> OrderState:
        if a.actual:
            o = next(x for x in self.orders.values() if x.order_id == a.actual)
            return OrderState(a.client_id, a.algo_id, "triggered", o.filled, o.avg, actual_order_id=a.actual,
                              price=a.trigger, side=a.side)
        return OrderState(a.client_id, a.algo_id, a.status, price=a.trigger, side=a.side)


class FakeMarket:
    """Public candles (venues.MarketData.fetch_ohlcv): rows [open_time, o, h, l, c, v] per (ccxt symbol, timeframe)."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], list[list[float]]] = {}
        self.candle_limit = 1500
        self.venue = None

    def add(self, ref: str, tf: str, rows: list[list[float]]) -> None:
        self.rows.setdefault((ref, tf), []).extend(rows)
        self.rows[(ref, tf)].sort(key=lambda r: r[0])

    def fetch_ohlcv(self, ref: str, timeframe: str, since: int | None = None, limit: int | None = None) -> list[list[float]]:
        rows = [r for r in self.rows.get((ref, timeframe), []) if since is None or r[0] >= since]
        return rows[: limit or self.candle_limit]


__all__ = ["FakeExchange", "FakeMarket", "Rejected", "Unreachable"]
