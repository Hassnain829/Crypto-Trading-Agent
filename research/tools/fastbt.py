r"""A fast research copy of v4's trade rules (2026-11-08), so new triggers, filters and grades can be tested on years of
data in seconds. It must reproduce the agent engine's trades before it is used: `python fastbt.py validate` compares
it with the engine's 4-year design trades (data/replay/journal-news.db, v0-e78944) on the same Python indicator values.

The rules, as src/tradeagent/setups/engine.py and sim/simulator.py do them:
- A trigger flag on a closed 15m candle starts a pending setup and cancels pending setups on the other side.
- The setup confirms on the first candle within 3 candles after the trigger (the trigger candle counts) whose Klinger
  histogram is >= 0 (long) / < 0 (short) and whose candle closes up (long) / down (short); otherwise it expires.
- Order price: the 1m open right after the confirming candle. Stop: the lowest low / highest high of the last 10 15m
  candles up to the confirming one. The swing (order price to stop) under 1.5% of the order price fails min_stop_pct.
- BTC: its change over the 12 h before the order (5m closes) of 2% or more against the trade fails btc_against.
- Dip entry: the first 5m candle within 60 minutes that closes against the trade; entry at the next 5m open (or at 60
  minutes without one). Not entered when the stop or the planned target was reached while waiting, or the price left
  the range. The limit at that minute's open fills only if the minute trades below it (long) / above it (short).
- Target: the order price + 1.5 x the swing. Exits on 1m candles: the stop first, a market exit with the taker fee and
  slippage (at the open when the candle opens beyond it); the target a maker limit, never in the fill minute; a market
  exit at the open after 72 h. Maker entry. R on the planned risk |entry - stop|. Funding left out.
A signal that fails a filter is still followed (taken = 0), like the engine's counterfactuals.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
LONG4 = ROOT / "data" / "research" / "long4" / "journal.db"
LIVE = ROOT / "data" / "journal.db"
NEWS = ROOT / "data" / "replay" / "journal-news.db"
CUT = 1792454400000  # 2026-10-20: the research journal's candles before, the live journal's from here
M1, M5, M15, H = 60_000, 300_000, 900_000, 3_600_000
HOLD = 72 * H
MAKER, TAKER, SLIP = 0.0002, 0.0005, 0.0002


def ro(p: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)


class Series:
    """Contiguous candles of one timeframe as arrays, looked up by open time."""

    def __init__(self, rows: list[tuple], step: int):
        a = np.array(rows, dtype=float)
        self.t = a[:, 0].astype(np.int64)
        self.step = step
        if len(self.t) and np.any(np.diff(self.t) != step):
            raise ValueError(f"candles are not contiguous ({int(np.sum(np.diff(self.t) != step))} gaps)")
        self.cols = a[:, 1:]

    def idx(self, t: int) -> int | None:
        k = (t - int(self.t[0])) // self.step
        return int(k) if 0 <= k < len(self.t) and int(self.t[k]) == t else None


def load(symbol: str, tf: str, live_after: bool = True, cols: str = "open, high, low, close, volume") -> Series:
    """The research journal's candles (to CUT), then the live journal's (from CUT) when live_after."""
    step = {"1m": M1, "5m": M5, "15m": M15}[tf]
    rows = ro(LONG4).execute(f"SELECT open_time, {cols} FROM candles WHERE symbol = ? AND timeframe = ?"
                             + (" AND open_time < ?" if live_after else "") + " ORDER BY open_time",
                             (symbol, tf, CUT) if live_after else (symbol, tf)).fetchall()
    if live_after:
        rows += ro(LIVE).execute(f"SELECT open_time, {cols} FROM candles WHERE symbol = ? AND timeframe = ? AND open_time >= ?"
                                 " ORDER BY open_time", (symbol, tf, CUT)).fetchall()
    return Series(rows, step)


@dataclass
class Market:
    symbol: str
    m1: Series  # open, high, low
    m5: Series  # open, close
    m15: Series  # open, high, low, close, volume

    @classmethod
    def of(cls, symbol: str, live_after: bool = True) -> "Market":
        return cls(symbol, load(symbol, "1m", live_after, "open, high, low"), load(symbol, "5m", live_after, "open, close"),
                   load(symbol, "15m", live_after))


@dataclass
class Trade:
    symbol: str
    side: str
    trigger_time: int
    confirm_time: int
    order_time: int
    order_price: float
    stop: float
    target: float | None = None
    entry_time: int | None = None
    entry_ref: float | None = None
    failed: list[str] = field(default_factory=list)
    status: str = "open"  # open -> closed / missed / invalid
    reason: str | None = None
    exit_time: int | None = None
    exit_reason: str | None = None
    r: float | None = None
    dip_found: bool | None = None

    @property
    def taken(self) -> int:
        return int(not self.failed)

    @property
    def sign(self) -> int:
        return 1 if self.side == "long" else -1


def btc_change(btc5: Series, at: int, hours: int = 12) -> float | None:
    """BTC's 5m close at `at` (the last 5m candle that closed by then, at most 15 minutes old) against the same `hours`
    before, as the engine's _btc_change."""
    def close(t: int) -> float | None:
        last_open = (t - M5) // M5 * M5  # the newest candle with open_time + 5m <= t
        for k in range(0, 4):
            o = last_open - k * M5
            if o + M5 + M15 <= t:
                return None
            i = btc5.idx(o)
            if i is not None:
                return float(btc5.cols[i, 1])
        return None
    now, before = close(at), close(at - hours * H)
    return now / before - 1 if now and before else None


def walk(m: Market, tr: Trade) -> None:
    """The tracker's exits from the fill (see the module text)."""
    i0 = m.m1.idx(tr.entry_time)
    n = HOLD // M1
    seg = m.m1.cols[i0:i0 + n + 1]
    ts = m.m1.t[i0:i0 + n + 1]
    s, stop, target, ref = tr.sign, tr.stop, tr.target, tr.entry_ref
    o, h, l = seg[:, 0], seg[:, 1], seg[:, 2]
    inside = ts < tr.entry_time + HOLD
    hit_s = ((l <= stop) if s > 0 else (h >= stop)) & inside
    hit_t = ((h >= target) if s > 0 else (l <= target)) & inside
    hit_t[0] = False
    i_s = int(np.argmax(hit_s)) if hit_s.any() else None
    i_t = int(np.argmax(hit_t)) if hit_t.any() else None
    risk = abs(ref - stop)
    if i_s is not None and (i_t is None or i_s <= i_t):
        lvl = o[i_s] if ((o[i_s] <= stop) if s > 0 else (o[i_s] >= stop)) else stop
        px, fee, reason, k = lvl * (1 - s * SLIP), TAKER, "stop", i_s
    elif i_t is not None:
        px, fee, reason, k = target, MAKER, "target", i_t
    else:
        after = np.nonzero(~inside)[0]
        if not len(after):
            tr.status, tr.reason = "open", "still open"
            return
        k = int(after[0])
        px, fee, reason = o[k] * (1 - s * SLIP), TAKER, "timeout"
    tr.r = (s * (px - ref) - ref * MAKER - px * fee) / risk
    tr.exit_time, tr.exit_reason, tr.status = int(ts[k]), reason, "closed"


def run(m: Market, btc5: Series | None, longs: np.ndarray, shorts: np.ndarray, klinger: np.ndarray,
        window: int = 3, min_stop_pct: float = 1.5, dip_minutes: int = 60, take_profit_r: float = 1.5,
        lookback: int = 10, start: int = 0, end: int | None = None, use_klinger: bool = True, candle: bool = True,
        extra: np.ndarray | None = None) -> list[Trade]:
    """v4's rules on one coin. longs/shorts/klinger are aligned with m.m15 (one value per 15m candle; NaN klinger = no
    value). Returns every confirmed setup as a Trade (taken or not, closed, missed or invalid).
    For research on the confirmation (defaults = v4): use_klinger / candle switch the two checks off; `extra` is one more
    check with Klinger's sign rule (>= 0 confirms a long, < 0 a short, NaN neither)."""
    t15 = m.m15.t
    o15, h15, l15, c15 = (m.m15.cols[:, k] for k in range(4))
    pending: list[tuple[str, int]] = []  # (side, trigger index)
    out: list[Trade] = []
    last = len(t15) if end is None else int(np.searchsorted(t15, end))
    first = int(np.searchsorted(t15, start))
    for i in range(first, last):
        order_time = int(t15[i]) + M15
        j1 = m.m1.idx(order_time)
        if j1 is None:
            continue  # no entry candle (the engine skips the candle)
        for side, flag in (("long", longs[i]), ("short", shorts[i])):
            if flag:
                pending = [p for p in pending if p[0] == side]
                if not any(p == (side, i) for p in pending):
                    pending.append((side, i))
        keep = []
        for side, ti in pending:
            if i > ti + window:
                continue  # expired
            ok = True
            if use_klinger:
                hist = klinger[i]
                ok = not np.isnan(hist) and ((hist >= 0) if side == "long" else (hist < 0))
            if ok and extra is not None:
                x = extra[i]
                ok = not np.isnan(x) and ((x >= 0) if side == "long" else (x < 0))
            if ok and candle:
                ok = (c15[i] > o15[i]) if side == "long" else (c15[i] < o15[i])
            if not ok:
                keep.append((side, ti))
                continue
            out.append(open_trade(m, btc5, side, int(t15[ti]), i, order_time, j1, min_stop_pct, dip_minutes,
                                  take_profit_r, lookback))
        pending = keep
    return out


def open_trade(m: Market, btc5: Series | None, side: str, trigger_time: int, i: int, order_time: int, j1: int,
               min_stop_pct: float, dip_minutes: int, take_profit_r: float, lookback: int) -> Trade:
    s = 1 if side == "long" else -1
    t15 = m.m15.t
    order_price = float(m.m1.cols[j1, 0])
    tr = Trade(m.symbol, side, trigger_time, int(t15[i]), order_time, order_price, float("nan"))
    if i + 1 < lookback:
        tr.status, tr.reason = "invalid", "not enough candles for the stop"
        return tr
    lows, highs = m.m15.cols[i + 1 - lookback:i + 1, 2], m.m15.cols[i + 1 - lookback:i + 1, 1]
    stop = float(lows.min()) if s > 0 else float(highs.max())
    tr.stop = stop
    if s * (order_price - stop) <= 0:
        tr.status, tr.reason = "invalid", "stop on the wrong side of the entry"
        return tr
    reference = abs(order_price - stop)
    target = order_price + s * take_profit_r * reference
    entry_time, entry_ref, missed = order_time, order_price, None
    if dip_minutes:
        end = order_time + dip_minutes * M1
        entry_time, tr.dip_found = end, False
        t = order_time
        while t + M5 <= end:
            k = m.m5.idx(t)
            if k is not None and s * (m.m5.cols[k, 1] - m.m5.cols[k, 0]) < 0:
                entry_time, tr.dip_found = t + M5, True
                break
            t += M5
        a, b = m.m1.idx(order_time), m.m1.idx(entry_time)
        if b is None:
            missed = "no 1m candle at the dip entry"
        else:
            if b > a:
                lo, hi = float(m.m1.cols[a:b, 2].min()), float(m.m1.cols[a:b, 1].max())
                if (lo <= stop) if s > 0 else (hi >= stop):
                    missed = "stop reached before the dip entry"
                elif (hi >= target) if s > 0 else (lo <= target):
                    missed = "target reached before the dip entry"
            if missed is None:
                entry_ref = float(m.m1.cols[b, 0])
                if s * (entry_ref - stop) <= 0 or s * (target - entry_ref) <= 0:
                    missed = "the price left the planned range before the dip entry"
        j1 = b if b is not None else j1
    filled = missed is None and ((m.m1.cols[j1, 2] < entry_ref) if s > 0 else (m.m1.cols[j1, 1] > entry_ref))
    if min_stop_pct and reference / order_price * 100 < min_stop_pct:
        tr.failed.append("min_stop_pct")
    if btc5 is not None:
        ch = btc_change(btc5, order_time)
        if ch is not None and -s * ch >= 0.02:
            tr.failed.append("btc_against")
    tr.target, tr.entry_time, tr.entry_ref = target, entry_time, entry_ref
    if missed or not filled:
        tr.status, tr.reason = "missed", ", ".join([*tr.failed, missed or "limit not filled"])
        return tr
    tr.reason = ", ".join(tr.failed) or None
    walk(m, tr)
    return tr


# ---- validation against the agent engine's 4-year trades ------------------------------------------------------------

def snapshot_flags(symbol: str, t15: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Q-Trend buy/sell flags and the Klinger histogram of the research journal's Python snapshots, aligned to t15."""
    longs, shorts = np.zeros(len(t15), bool), np.zeros(len(t15), bool)
    kl = np.full(len(t15), np.nan)
    pos = {int(t): k for k, t in enumerate(t15)}
    for bar, vj in ro(LONG4).execute("SELECT bar_time, values_json FROM snapshots WHERE symbol = ? AND timeframe = '15m'"
                                     " AND problems_json IS NULL ORDER BY bar_time, signal_version, id", (symbol,)):
        k = pos.get(bar)
        if k is None:
            continue
        v = json.loads(vj)
        q = v.get("qtrend") or {}
        longs[k], shorts[k] = q.get("buy") == 1, q.get("sell") == 1
        h = (v.get("klinger") or {}).get("hist")
        kl[k] = np.nan if h is None else h
    return longs, shorts, kl


def validate() -> None:
    t0 = time.monotonic()
    news = ro(NEWS)
    total = Counter()
    for sym in ("XRP", "SOL", "ETH"):
        m = Market.of(sym, live_after=False)
        longs, shorts, kl = snapshot_flags(sym, m.m15.t)
        mine = run(m, None, longs, shorts, kl)
        theirs = {(r[0], r[1]): r for r in news.execute(
            "SELECT side, confirm_time, trigger_time, entry_time, taken, status, reason, entry_ref, stop_initial, target,"
            " exit_reason, r_net, funding_r FROM trades WHERE variant_id = 'v0-e78944' AND symbol = ?", (sym,))}
        mk = {(t.side, t.confirm_time): t for t in mine}
        both = mk.keys() & theirs.keys()
        total["engine"] += len(theirs)
        total["fast"] += len(mk)
        total["both"] += len(both)
        for k in both:
            a, b = mk[k], theirs[k]
            total["same_status"] += a.status == b[5]
            total["same_taken"] += a.taken == b[4]
            if a.status == b[5] == "closed":
                total["closed"] += 1
                total["same_exit"] += a.exit_reason == b[10]
                total["same_r"] += abs(a.r - (b[11] + (b[12] or 0))) < 0.001
                total["same_entry"] += a.entry_time == b[3] and abs(a.entry_ref - b[7]) < 1e-9
        only_e = [theirs[k] for k in theirs.keys() - mk.keys()][:3]
        only_f = [mk[k] for k in mk.keys() - theirs.keys()][:3]
        if only_e or only_f:
            print(f"   {sym}: engine-only e.g. {[(r[0], time.strftime('%Y-%m-%d %H:%M', time.gmtime(r[1] / 1000)), r[5]) for r in only_e]};"
                  f" fast-only e.g. {[(t.side, time.strftime('%Y-%m-%d %H:%M', time.gmtime(t.confirm_time / 1000)), t.status) for t in only_f]}")
    print(f"validate: engine {total['engine']} setups, fast {total['fast']}, the same {total['both']}; same status"
          f" {total['same_status']}/{total['both']}, same taken {total['same_taken']}/{total['both']}; closed in both"
          f" {total['closed']}: same entry {total['same_entry']}, same exit {total['same_exit']}, same R {total['same_r']};"
          f" {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "validate":
        validate()
