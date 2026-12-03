"""Binance USDT-M futures with an API key: orders, algo (conditional) stops, positions, fills, income and account
settings, on Binance Live or on Binance Demo Trading (fake money, demo-fapi.binance.com).

A thin layer over ccxt's raw endpoints (ccxt signs, paces and maps the errors), so every request carries exactly
Binance's own parameters. The trader only uses this interface; the tests use a fake with the same methods.

Binance facts (2026-11-26): conditional orders (STOP_MARKET and friends) go through POST /fapi/v1/algoOrder with
algoType=CONDITIONAL since 2025-12-09 (the old endpoint answers -4120); they have their own query, list and cancel calls,
and normal order queries do not show them. When one triggers, `actualOrderId` names the market order it became.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal
from typing import Any

log = logging.getLogger("tradeagent.live")

# Binance error codes the trader handles on purpose.
IMMEDIATE_TRIGGER = -2021  # "Order would immediately trigger." (the price is already beyond the stop)
REDUCE_ONLY_REJECTED = -2022  # "ReduceOnly Order is rejected." (no position left to reduce)
WEEK_MS = 7 * 86_400_000  # the longest time range of one userTrades request
ORDER_NOT_FOUND = (-2013, -2011)  # "Order does not exist." / "Unknown order sent."
NO_CHANGE = (-4046, -4059)  # "No need to change margin type." / "No need to change position side."
OUR_FAULT = (-1111, -1013, -4003, -4164, -2019, -4131, -1102, -1106, -1116, -1117, -4014, -4015, REDUCE_ONLY_REJECTED)
# precision, filters, quantity, minimum notional, margin, price band, parameters: a problem of this order, not of Binance


class ExchangeError(Exception):
    """Something went wrong talking to Binance."""


class Unreachable(ExchangeError):
    """No answer (network, timeout, Binance overloaded or rate limit): the request may or may not have arrived."""


class AuthError(ExchangeError):
    """The key was refused (wrong key, missing permission or an IP that is not whitelisted)."""


class Rejected(ExchangeError):
    """Binance answered and refused the request."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code

    @property
    def ours(self) -> bool:
        """True when the order itself was wrong (size, price, margin), not Binance."""
        return self.code in OUR_FAULT


@dataclass
class OrderState:
    client_id: str
    exchange_id: str | None
    status: str  # new | partially_filled | filled | canceled | expired | rejected | triggered
    filled_qty: float = 0.0
    avg_price: float | None = None
    actual_order_id: str | None = None  # algo orders: the market order a triggered stop became
    update_time: int | None = None
    raw_status: str | None = None
    price: float | None = None  # the limit price (orders) or the trigger price (algo orders), as Binance holds it now
    side: str | None = None  # buy | sell


@dataclass
class Position:
    symbol: str  # Binance's id, e.g. XRPUSDT
    amount: float  # signed: + long, - short
    entry_price: float
    unrealized: float
    liquidation: float | None = None  # Binance's liquidation price (None when it gives none)
    mark: float | None = None  # Binance's mark price at the read (the price the profit or loss is valued at)


@dataclass
class Fill:
    order_id: str
    price: float
    qty: float
    fee: float  # in fee_asset
    fee_asset: str
    realized: float  # Binance's realized PnL of the fill (fees not included)
    time: int
    maker: bool
    side: str = ""  # buy | sell


@dataclass
class Account:
    wallet: float  # USDT wallet balance (realized)
    equity: float  # margin balance: wallet + unrealized PnL
    available: float
    unrealized: float


@dataclass(frozen=True)
class SymbolRules:
    symbol: str  # Binance's id
    tick: float
    step: float
    min_qty: float
    min_notional: float


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def error_code(exc: Exception) -> tuple[int | None, str]:
    """Binance's code and message inside a ccxt error ('binanceusdm {"code":-2021,"msg":"..."}')."""
    text = str(exc)
    code = re.search(r'"code"\s*:\s*(-?\d+)', text)
    msg = re.search(r'"msg"\s*:\s*"([^"]*)"', text)
    return (int(code.group(1)) if code else None), (msg.group(1) if msg else text[:300])


ORDER_STATUS = {"NEW": "new", "PARTIALLY_FILLED": "partially_filled", "FILLED": "filled", "CANCELED": "canceled",
                "CANCELLED": "canceled", "EXPIRED": "expired", "EXPIRED_IN_MATCH": "expired", "REJECTED": "rejected"}


def parse_order(raw: dict[str, Any]) -> OrderState:
    status = str(raw.get("status") or "").upper()
    return OrderState(
        client_id=str(raw.get("clientOrderId") or ""), exchange_id=str(raw["orderId"]) if raw.get("orderId") else None,
        status=ORDER_STATUS.get(status, status.lower() or "unknown"), filled_qty=_num(raw.get("executedQty")),
        avg_price=_num(raw.get("avgPrice")) or None, update_time=int(_num(raw.get("updateTime"))) or None,
        raw_status=status, price=_num(raw.get("price")) or _num(raw.get("stopPrice")) or None,
        side=str(raw.get("side") or "").lower() or None)


def parse_algo(raw: dict[str, Any]) -> OrderState:
    status = str(raw.get("algoStatus") or "").upper()
    actual = str(raw.get("actualOrderId") or "") or None
    if actual:
        mapped = "triggered"  # it became a market order: its fills tell the rest
    elif status in ("NEW", "TRIGGERING"):
        mapped = "new"
    else:
        mapped = ORDER_STATUS.get(status, "triggered" if status in ("TRIGGERED", "FINISHED") else status.lower() or "unknown")
    return OrderState(
        client_id=str(raw.get("clientAlgoId") or ""), exchange_id=str(raw["algoId"]) if raw.get("algoId") else None,
        status=mapped, filled_qty=_num(raw.get("actualQty")), avg_price=_num(raw.get("actualPrice")) or None,
        actual_order_id=actual, update_time=int(_num(raw.get("updateTime"))) or None, raw_status=status,
        price=_num(raw.get("triggerPrice")) or _num(raw.get("price")) or None, side=str(raw.get("side") or "").lower() or None)


def parse_fill(raw: dict[str, Any]) -> Fill:
    return Fill(order_id=str(raw.get("orderId")), price=_num(raw.get("price")), qty=_num(raw.get("qty")),
                fee=_num(raw.get("commission")), fee_asset=str(raw.get("commissionAsset") or "USDT"),
                realized=_num(raw.get("realizedPnl")), time=int(_num(raw.get("time"))), maker=bool(raw.get("maker")),
                side=str(raw.get("side") or "").lower())


def round_step(value: float, step: float, *, up: bool = False) -> float:
    """`value` rounded to a multiple of `step` (down, or up). A value within a millionth of a step of a multiple is
    that multiple: 101.74999999999999 (float noise of 100.1 + 1.5 x 1.1) is 101.75, not one tick less."""
    q = Decimal(str(step))
    steps = Decimal(repr(float(value))) / q
    nearest = steps.to_integral_value(rounding=ROUND_HALF_EVEN)
    if abs(steps - nearest) < Decimal("0.000001"):
        steps = nearest
    else:
        steps = steps.to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)
    return float(steps * q)


class BinanceFutures:
    """One Binance USDT-M account with an API key. env "demo" talks to Binance Demo Trading (fake money)."""

    def __init__(self, env: str, api_key: str, secret: str, timeout_ms: int = 10_000) -> None:
        import ccxt

        if env not in ("demo", "live"):
            raise ValueError(f"unknown environment {env!r}")
        self.env = env
        self.ex = ccxt.binanceusdm({
            "apiKey": api_key, "secret": secret, "enableRateLimit": True, "timeout": timeout_ms,
            "options": {"adjustForTimeDifference": True, "recvWindow": 10_000, "fetchCurrencies": False,
                        "defaultType": "swap"},
        })
        if env == "demo":
            self.ex.enable_demo_trading(True)
        self._rules: dict[str, SymbolRules] = {}

    # ---- plumbing ------------------------------------------------------------------------------
    def _call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        import ccxt

        try:
            return getattr(self.ex, method)(params or {})
        except (ccxt.AuthenticationError, ccxt.AccountSuspended) as exc:
            raise AuthError(f"{method}: {error_code(exc)[1]}") from exc
        except ccxt.NetworkError as exc:  # timeouts, Binance unavailable, rate limits, clock (InvalidNonce)
            raise Unreachable(f"{method}: {type(exc).__name__}: {str(exc)[:300]}") from exc
        except ccxt.BaseError as exc:
            code, msg = error_code(exc)
            raise Rejected(f"{method}: {msg}", code) from exc

    def load(self) -> None:
        """Markets (ticks, steps, minimums) and the clock difference to Binance. Blocking."""
        import ccxt

        try:
            self.ex.load_markets(reload=True)
            self.ex.load_time_difference()
        except ccxt.NetworkError as exc:
            raise Unreachable(f"load_markets: {str(exc)[:300]}") from exc
        except ccxt.BaseError as exc:
            raise Rejected(f"load_markets: {error_code(exc)[1]}", error_code(exc)[0]) from exc
        self._rules = {}
        for market in self.ex.markets.values():
            if not market.get("linear") or not market.get("swap"):
                continue
            info = market.get("info") or {}
            filters = {f.get("filterType"): f for f in info.get("filters") or []}
            self._rules[market["id"]] = SymbolRules(
                symbol=market["id"],
                tick=_num((filters.get("PRICE_FILTER") or {}).get("tickSize")) or _num(market["precision"].get("price")),
                step=_num((filters.get("LOT_SIZE") or {}).get("stepSize")) or _num(market["precision"].get("amount")),
                min_qty=_num((filters.get("LOT_SIZE") or {}).get("minQty")),
                min_notional=_num((filters.get("MIN_NOTIONAL") or {}).get("notional")))

    def symbol_id(self, ccxt_symbol: str) -> str:
        """Binance's id (XRPUSDT) of a ccxt symbol (XRP/USDT:USDT) or of an id."""
        if not self._rules:
            self.load()
        if ccxt_symbol in self._rules:
            return ccxt_symbol
        return self.ex.market(ccxt_symbol)["id"]

    def rules(self, symbol: str) -> SymbolRules:
        if not self._rules:
            self.load()
        return self._rules[symbol]

    def time_ms(self) -> int:
        return int(_num(self._call("fapiPublicGetTime").get("serverTime")))

    # ---- account -------------------------------------------------------------------------------
    def account(self) -> Account:
        raw = self._call("fapiPrivateV3GetAccount")
        return Account(wallet=_num(raw.get("totalWalletBalance")), equity=_num(raw.get("totalMarginBalance")),
                       available=_num(raw.get("availableBalance")), unrealized=_num(raw.get("totalUnrealizedProfit")))

    def api_restrictions(self) -> dict[str, Any] | None:
        """The key's permissions (live only: Demo Trading has no such endpoint): enableFutures, enableWithdrawals,
        ipRestrict, enableInternalTransfer, permitsUniversalTransfer, ..."""
        if self.env != "live":
            return None
        return self._call("sapiGetAccountApiRestrictions")

    def hedge_mode(self) -> bool:
        return str(self._call("fapiPrivateGetPositionSideDual").get("dualSidePosition")).lower() == "true"

    def set_one_way(self) -> None:
        try:
            self._call("fapiPrivatePostPositionSideDual", {"dualSidePosition": "false"})
        except Rejected as exc:
            if exc.code not in NO_CHANGE:
                raise

    def symbol_config(self, symbol: str) -> dict[str, Any]:
        rows = self._call("fapiPrivateGetSymbolConfig", {"symbol": symbol})
        return (rows[0] if isinstance(rows, list) and rows else rows) or {}

    def set_isolated(self, symbol: str) -> None:
        self.set_margin(symbol, cross=False)

    def set_margin(self, symbol: str, *, cross: bool) -> None:
        """CROSSED or ISOLATED margin on the symbol (only possible while it has no position and no open order)."""
        try:
            self._call("fapiPrivatePostMarginType", {"symbol": symbol, "marginType": "CROSSED" if cross else "ISOLATED"})
        except Rejected as exc:
            if exc.code not in NO_CHANGE:
                raise

    def set_leverage(self, symbol: str, leverage: int) -> None:
        self._call("fapiPrivatePostLeverage", {"symbol": symbol, "leverage": int(leverage)})

    # ---- market data ---------------------------------------------------------------------------
    def minute_open(self, symbol: str, minute_ms: int) -> float | None:
        """The open of the 1m candle starting at `minute_ms` (also while it is still forming), or None."""
        rows = self._call("fapiPublicGetKlines", {"symbol": symbol, "interval": "1m", "startTime": minute_ms, "limit": 1})
        if rows and int(rows[0][0]) == minute_ms:
            return _num(rows[0][1]) or None
        return None

    def price(self, symbol: str) -> float | None:
        return _num(self._call("fapiPublicGetTickerPrice", {"symbol": symbol}).get("price")) or None

    # ---- orders --------------------------------------------------------------------------------
    def place_order(self, symbol: str, side: str, order_type: str, qty: float, client_id: str, *,
                    price: float | None = None, reduce_only: bool = False, tif: str = "GTC") -> OrderState:
        params: dict[str, Any] = {"symbol": symbol, "side": side.upper(), "type": order_type,
                                  "quantity": _fmt(qty), "newClientOrderId": client_id, "newOrderRespType": "RESULT"}
        if order_type == "LIMIT":
            params.update(price=_fmt(price), timeInForce=tif)
        if reduce_only:
            params["reduceOnly"] = "true"
        return parse_order(self._call("fapiPrivatePostOrder", params))

    def place_stop(self, symbol: str, side: str, qty: float, trigger: float, client_id: str) -> OrderState:
        """A STOP_MARKET reduce-only order on the last price, through the Algo Order API."""
        raw = self._call("fapiPrivatePostAlgoOrder", {
            "algoType": "CONDITIONAL", "symbol": symbol, "side": side.upper(), "type": "STOP_MARKET",
            "quantity": _fmt(qty), "triggerPrice": _fmt(trigger), "workingType": "CONTRACT_PRICE",
            "priceProtect": "false", "reduceOnly": "true", "clientAlgoId": client_id})
        return parse_algo(raw)

    def get_order(self, symbol: str, client_id: str) -> OrderState | None:
        try:
            return parse_order(self._call("fapiPrivateGetOrder", {"symbol": symbol, "origClientOrderId": client_id}))
        except Rejected as exc:
            if exc.code in ORDER_NOT_FOUND:
                return None
            raise

    def get_algo(self, client_id: str) -> OrderState | None:
        try:
            raw = self._call("fapiPrivateGetAlgoOrder", {"clientAlgoId": client_id})
        except Rejected as exc:
            if exc.code in ORDER_NOT_FOUND:
                return None
            raise
        return parse_algo(raw) if raw else None

    def cancel_order(self, symbol: str, client_id: str) -> OrderState | None:
        """Cancel; None when Binance does not know it as an open order (already filled, cancelled or never placed)."""
        try:
            return parse_order(self._call("fapiPrivateDeleteOrder", {"symbol": symbol, "origClientOrderId": client_id}))
        except Rejected as exc:
            if exc.code in ORDER_NOT_FOUND:
                return None
            raise

    def cancel_algo(self, client_id: str) -> bool:
        try:
            self._call("fapiPrivateDeleteAlgoOrder", {"clientAlgoId": client_id})
        except Rejected as exc:
            if exc.code in ORDER_NOT_FOUND:
                return False
            raise
        return True

    def open_orders(self, symbol: str) -> list[OrderState]:
        return [parse_order(r) for r in self._call("fapiPrivateGetOpenOrders", {"symbol": symbol}) or []]

    def open_algos(self, symbol: str | None = None) -> list[OrderState]:
        raw = self._call("fapiPrivateGetOpenAlgoOrders", {"symbol": symbol} if symbol else {})
        rows = raw.get("orders", raw.get("rows", [])) if isinstance(raw, dict) else (raw or [])
        return [parse_algo(r) for r in rows]

    # ---- positions, fills, income --------------------------------------------------------------
    def positions(self) -> list[Position]:
        out = []
        for r in self._call("fapiPrivateV3GetPositionRisk") or []:
            amount = _num(r.get("positionAmt"))
            if amount:
                out.append(Position(str(r.get("symbol")), amount, _num(r.get("entryPrice")), _num(r.get("unRealizedProfit")),
                                    _num(r.get("liquidationPrice")) or None, _num(r.get("markPrice")) or None))
        return out

    def fills(self, symbol: str, order_id: str) -> list[Fill]:
        rows = self._call("fapiPrivateGetUserTrades", {"symbol": symbol, "orderId": order_id}) or []
        return [parse_fill(r) for r in rows]

    def trades_since(self, symbol: str, start_ms: int, end_ms: int) -> list[Fill]:
        """Every fill of the account on `symbol` from start_ms to end_ms, whoever sent the order (the agent, the
        Binance app, a liquidation). Binance answers at most 7 days per request."""
        out: list[Fill] = []
        start = start_ms
        while start <= end_ms:
            end = min(start + WEEK_MS - 1, end_ms)
            rows = self._call("fapiPrivateGetUserTrades", {"symbol": symbol, "startTime": start, "endTime": end,
                                                           "limit": 1000}) or []
            out.extend(parse_fill(r) for r in rows)
            start = end + 1
        return out

    def funding(self, symbol: str, start_ms: int, end_ms: int) -> list[tuple[int, float]]:
        """Funding settled on the position: (time, USDT; negative = paid)."""
        rows = self._call("fapiPrivateGetIncome", {"symbol": symbol, "incomeType": "FUNDING_FEE", "startTime": start_ms,
                                                   "endTime": end_ms, "limit": 1000}) or []
        return [(int(_num(r.get("time"))), _num(r.get("income"))) for r in rows]


def _fmt(value: float | None) -> str:
    """A number as Binance wants it: plain decimal, no exponent, no float noise."""
    if value is None:
        raise ValueError("a price or quantity is missing")
    return format(Decimal(repr(float(value))).normalize(), "f")


def from_settings(settings: Any, env: str) -> BinanceFutures | None:
    """The environment's client from the keys in .env (re-read each time, so a key pasted in the dashboard works
    without a restart), or None without keys."""
    from tradeagent.config import _load_secrets

    secrets = _load_secrets(settings.root / ".env")
    key, secret = ((secrets.binance_demo_api_key, secrets.binance_demo_api_secret) if env == "demo"
                   else (secrets.binance_api_key, secrets.binance_api_secret))
    if not key or not secret:
        return None
    return BinanceFutures(env, key.get_secret_value(), secret.get_secret_value())


def describe(exc: Exception) -> str:
    """A short text of an error for logs and messages (never the key)."""
    if isinstance(exc, Rejected) and exc.code is not None:
        return f"{exc} (code {exc.code})"
    return " ".join(str(exc).split())[:300]


__all__ = ["Account", "AuthError", "BinanceFutures", "ExchangeError", "Fill", "OrderState", "Position", "Rejected",
           "SymbolRules", "Unreachable", "describe", "from_settings", "round_step"]
