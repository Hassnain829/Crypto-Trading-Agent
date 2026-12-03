"""The live trader's phone messages (ntfy), in the demo's layout (alerts.trade_messages): a short headline, then the
prices and the risk, then what only live has (the fill, the size, the orders on Binance), then the signal card. One
message a trade event: opened, closed, skipped, not filled (the user, 2026-12-02: the live messages were long single
lines, two or three a trade, with fewer details than the demo's)."""

from __future__ import annotations

import json
from typing import Any


def price(value: float | None) -> str:
    return f"{value:.6g}" if value is not None else "-"


def trade_name(t: Any) -> str:
    return f"{t['symbol']} {t['timeframe']} {t['side']}"


def held(ms: int) -> str:
    minutes = max(int(ms // 60_000), 0)
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    return f"{days}d {hours}h" if days else f"{hours}h {mins:02d}m"


def context(t: Any) -> dict[str, Any]:
    try:
        return json.loads(t["context_json"] or "{}")
    except (TypeError, ValueError):
        return {}


def opened(label: str, t: Any, *, stops_ok: bool, targets_ok: bool, fill: str | None = None) -> str:
    """`t`: the live trade once its entry is done; `fill`: how it filled when not simply at the limit."""
    sign = 1 if t["side"] == "long" else -1
    entry, stop, target = t["entry_fill"], t["stop"], t["target"]
    unit = abs(entry - stop)
    lines = [f"{label} opened {trade_name(t)}",
             f"Entry {price(entry)}, SL {price(stop)} ({unit / entry * 100:.2f}% away), TP {price(target)}"
             + (f" ({sign * (target - entry) / unit:+.2f}R)" if unit else "")]
    balance = t["balance_before"]
    share = f" = {t['risk_usd'] / balance * 100:.1f}% of the balance" if balance else ""
    lines.append(f"Risk {t['risk_usd']:.2f} USDT{share}" + (f", quality {t['quality']}" if t["quality"] else ""))
    why_a = (context(t).get("plan") or {}).get("quality_reason")
    if t["quality"] == "A" and why_a:
        lines.append(f"Why A: {why_a}")
    coin = t["symbol"]
    size = f"Size {t['qty']:g} {coin} = {t['qty'] * entry:.2f} USDT"
    if balance:
        size += f" ({t['qty'] * entry / balance:.1f}x the balance)"
    lines.append(size)
    lines.append(f"On Binance: SL {'✓' if stops_ok else '✗ (closing it)'}, TP {'✓' if targets_ok else '✗ (the trader watches it)'}")
    if fill:
        lines.append(fill)
    return "\n".join(lines)


REASONS = {"manual": "closed on Binance, not by the agent", "dashboard": "closed by you from the dashboard"}  # exit reasons that need words on the phone


def closed(label: str, t: Any, *, balance: float | None, totals: tuple[int, int, float] | None, who: str) -> str:
    """`totals`: (closed, won, net USDT) of every closed trade of this environment; `who`: "Live" or "Binance Demo"."""
    pnl = t["pnl_usd"] or 0.0
    r = t["r_net"] if t["r_net"] is not None else (pnl / t["risk_usd"] if t["risk_usd"] else 0.0)
    reason = REASONS.get(t["exit_reason"] or "", t["exit_reason"] or "closed")
    lines = [f"{label} closed {trade_name(t)}: {reason}, {r:+.2f}R, {pnl:+.2f} USDT"]
    move = ""
    if t["entry_fill"] and t["exit_fill"]:
        sign = 1 if t["side"] == "long" else -1
        change = sign * (t["exit_fill"] - t["entry_fill"]) / t["entry_fill"] * 100
        move = f" ({change:+.2f}%)"
    lines.append(f"Entry {price(t['entry_fill'])}, exit {price(t['exit_fill'])}{move}, held "
                 f"{held((t['exit_time'] or t['entry_time']) - t['entry_time'])}")
    funding = t["funding_usd"] or 0.0  # positive: the trade paid it
    lines.append(f"Fees {t['fees_usd'] or 0:.2f} USDT, funding {'paid' if funding >= 0 else 'received'} "
                 f"{abs(funding):.2f} USDT (in the result)")
    tail = f"Balance {balance:.2f} USDT" if balance is not None else ""
    if totals and totals[0]:
        n, won, net = totals
        tail += (". " if tail else "") + f"{who} so far: {n} closed, {won} won, {net:+.2f} USDT"
    if tail:
        lines.append(tail)
    return "\n".join(lines)


def skipped(label: str, name: str, reason: str) -> str:
    return f"{label} skipped {name}: {reason}"


def not_filled(label: str, t: Any, why: str) -> str:
    return f"{label} entry not filled: {trade_name(t)} at {price(t['entry_ref'])}\n{why}"


def result_tags(label_tag: str, pnl: float | None) -> str:
    return f"{label_tag},{'white_check_mark' if (pnl or 0) > 0 else 'x'}"
