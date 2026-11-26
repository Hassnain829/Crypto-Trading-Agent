r"""Opposite signals while a position is open (2026-11-08). Research only; the plan, written before the results, is
research/notes/2026-11-08-opposite-plan.md.

The user: trades that would have made money were skipped because the coin had an open position the other way. Compare
what the demo account would have done with each way of handling such a signal, on v4's trades:
- 4 years: the design's trades (journal-news.db v0-e78944, XRP/SOL/ETH, 2022-10 to 2026-10-20) without the trades
  against a 2%+ BTC 12 h move, tier A = a or c or d (as in stop_size_test.py); the price at a switch from the 1m candles
  of the long4 journal; funding left out.
- Since 2026-08-01: v4's trades from the agent's own engine on its TradingView data (the gate replay and the live
  shadow, as live_preview counts them); funding included.

The account is the agent's own AccountEngine (sizing, 12% budget, max 5, first position always, max 2 a coin, A 3% /
B 2%, 10x cap, market limits). Only the handling of an opposite signal changes: a subclass closes the open position(s)
at the new trade's fill, at that minute's open with the taker fee and slippage (as the tracker's market exits), when
the version says so.

    .venv\Scripts\python -u research\tools\opposite_test.py
"""
from __future__ import annotations

import calendar
import importlib.util
import json
import math
import sqlite3
import statistics as st
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tradeagent.account.broker import ExitReport  # noqa: E402
from tradeagent.account.engine import ACCOUNT, AccountEngine  # noqa: E402
from tradeagent.account.rules import risk_for  # noqa: E402
from tradeagent.config import PaperAccountConfig, load_settings  # noqa: E402
from tradeagent.journal import migrate  # noqa: E402
from tradeagent.sim.simulator import Leg, TradeState, entry_fee_rate  # noqa: E402

LIVE = ROOT / "data" / "journal.db"
NEWS = ROOT / "data" / "replay" / "journal-news.db"
LONG4 = ROOT / "data" / "research" / "long4" / "journal.db"
OUT = ROOT / "data" / "research" / "opposite_test.txt"
SPLIT = 1727740800000  # 2024-10-01
AUG = calendar.timegm((2026, 8, 1, 0, 0, 0)) * 1000
SWITCH = calendar.timegm((2026, 10, 24, 1, 30, 0)) * 1000  # the demo trades v4 since then
H = 3_600_000
COST_R = 0.06  # round-trip costs of a new trade in R (fixed in the plan)
VERSIONS = ("skip", "reverse", "both", "p_geo", "p_learned", "ev_learned", "older_b", "losing")
NAMES = {
    "skip": "1 skip (today)",
    "reverse": "2 reverse",
    "both": "3 both (hedge)",
    "p_geo": "4a probability, chart geometry",
    "p_learned": "4b probability, learned",
    "ev_learned": "5 expected profit, learned",
    "older_b": "6 the older B closes",
    "losing": "7 a losing position closes",
}


def ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class Info:
    """What a decision may know about a trade (and, for the statistics, how it ended)."""
    id: int
    symbol: str
    side: str
    entry_time: int
    exit_time: int | None
    entry_ref: float
    entry_fill: float
    stop: float
    target: float
    quality: str
    strong: bool
    sqz: bool
    exit_reason: str | None
    r_net: float | None
    status: str

    @property
    def sign(self) -> int:
        return 1 if self.side == "long" else -1

    @property
    def risk(self) -> float:
        return abs(self.entry_ref - self.stop)

    @property
    def reward_r(self) -> float:
        return abs(self.target - self.entry_ref) / self.risk

    def mark(self, price: float) -> float:
        """The trade's R at this price (before exit costs)."""
        return self.sign * (price - self.entry_ref) / self.risk


class Sample:
    """One sample's v4 trades, ready to be copied into an in-memory journal, with the prices and funding a switch needs."""

    def __init__(self, name: str, rows: list[dict], variant: dict, market_info: list[dict], prices: sqlite3.Connection,
                 funding: dict[str, list[tuple[int, float]]], strong: dict[int, bool]):
        self.name = name
        self.rows = sorted(rows, key=lambda r: (r["entry_time"], r["id"]))
        self.variant = variant
        self.market_info = market_info
        self.prices = prices
        self.funding = funding
        self._price_cache: dict[tuple[str, int], float] = {}
        self.info: dict[int, Info] = {}
        for r in self.rows:
            ctx = json.loads(r["context_json"] or "{}")
            state = json.loads(r["state_json"] or "{}")
            self.info[r["id"]] = Info(
                r["id"], r["symbol"], r["side"], r["entry_time"], r["exit_time"], r["entry_ref"],
                state.get("entry_fill", r["entry_ref"]), r["stop_initial"], r["target"], ctx.get("quality") or "B",
                bool(strong.get(r["id"], False)), bool(ctx.get("sqz_fire")), r["exit_reason"], r["r_net"], r["status"])

    def price_at(self, symbol: str, t: int) -> float:
        """The open of the first 1m candle at or after t (the market price when the new trade fills)."""
        key = (symbol, t)
        if key not in self._price_cache:
            row = self.prices.execute("SELECT open FROM candles WHERE symbol = ? AND timeframe = '1m' AND open_time >= ?"
                                      " ORDER BY open_time LIMIT 1", (symbol, t)).fetchone()
            self._price_cache[key] = float(row[0])
        return self._price_cache[key]

    def funding_per_unit(self, symbol: str, sign: int, entry_time: int, t: int) -> float:
        """Funding a position paid from its entry until a market exit at minute t (positive = cost), as the tracker
        counts it: every funding time after the entry and at or before t, at the open of the minute it falls in."""
        total = 0.0
        for ft, rate in self.funding.get(symbol, []):
            if entry_time < ft <= t:
                total += sign * rate * self.price_at(symbol, ft)
        return total

    def journal(self, since: int | None = None, until: int | None = None) -> sqlite3.Connection:
        mem = sqlite3.connect(":memory:")
        mem.row_factory = sqlite3.Row
        migrate(mem)
        cols = [c[1] for c in mem.execute("PRAGMA table_info(trades)")]
        var_cols = [c[1] for c in mem.execute("PRAGMA table_info(variants)")]
        v = {k: self.variant[k] for k in var_cols if k in self.variant}
        v["role"] = "baseline"
        mem.execute(f"INSERT INTO variants ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", tuple(v.values()))
        mi_cols = [c[1] for c in mem.execute("PRAGMA table_info(market_info)")]
        for m in self.market_info:
            d = {k: m[k] for k in mi_cols if k in m}
            mem.execute(f"INSERT INTO market_info ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", tuple(d.values()))
        rows = [r for r in self.rows if (since is None or r["entry_time"] >= since) and (until is None or r["entry_time"] < until)]
        use = [c for c in cols if c in rows[0]]
        mem.executemany(f"INSERT INTO trades ({', '.join(use)}) VALUES ({', '.join('?' * len(use))})",
                        [tuple(r[c] for c in use) for r in rows])
        mem.commit()
        return mem


# ---- the learned probabilities (4b, 5) ------------------------------------------------------------------------------

def logit(p: float) -> float:
    p = min(max(p, 1e-3), 1 - 1e-3)
    return math.log(p / (1 - p))


def p_geo_new(n: Info) -> float:
    return 1.0 / (1.0 + n.reward_r)


def p_geo_old(o: Info, m: float) -> float:
    return min(max((m + 1.0) / (o.reward_r + 1.0), 0.0), 1.0)


def x_new(n: Info) -> list[float]:
    return [1.0, logit(p_geo_new(n)), float(n.quality == "A"), float(n.strong), float(n.sqz)]


def x_old(o: Info, m: float, t: int) -> list[float]:
    return [1.0, logit(p_geo_old(o, m)), float(o.quality == "A"), (t - o.entry_time) / (24 * H), float(o.side == "long")]


def fit_logistic(X: np.ndarray, y: np.ndarray, ridge: float = 1.0) -> np.ndarray:
    """Logistic regression by Newton steps, a small ridge on everything but the intercept."""
    w = np.zeros(X.shape[1])
    pen = np.r_[0.0, np.full(X.shape[1] - 1, ridge)]
    for _ in range(100):
        p = 1.0 / (1.0 + np.exp(-(X @ w)))
        grad = X.T @ (y - p) - pen * w
        hess = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen)
        step = np.linalg.solve(hess, grad)
        w += step
        if np.abs(step).max() < 1e-9:
            break
    return w


def predict(w: np.ndarray, x: list[float]) -> float:
    return float(1.0 / (1.0 + math.exp(-float(np.dot(w, x)))))


def conflicts(sample: Sample) -> list[tuple[Info, Info, int, float]]:
    """Every (open trade, new opposite trade) pair of the shadow trades: the new trade fills at t while the other trade
    on the coin, the other way, is still open (its exit after the minute t). With the open trade's R at t."""
    out = []
    by_coin: dict[str, list[Info]] = {}
    for i in sample.info.values():
        by_coin.setdefault(i.symbol, []).append(i)
    for coin, trades in by_coin.items():
        trades.sort(key=lambda i: (i.entry_time, i.id))
        for n in trades:
            t = n.entry_time
            for o in trades:
                if o.entry_time >= t:
                    break
                if o.side != n.side and o.exit_time is not None and o.exit_time > t:
                    out.append((o, n, t, o.mark(sample.price_at(coin, t))))
    return out


@dataclass
class Model:
    w_new: np.ndarray
    w_old: np.ndarray
    n_new: int
    n_old: int


def train(sample: Sample, pairs: list, a: int, b: int) -> Model:
    """Fit both models on the trades (and pairs) whose new trade filled in [a, b)."""
    news = [i for i in sample.info.values() if a <= i.entry_time < b and i.status == "closed"]
    Xn = np.array([x_new(i) for i in news])
    yn = np.array([float(i.exit_reason == "target") for i in news])
    olds = [(o, m, t) for o, n, t, m in pairs if a <= t < b and o.status == "closed"]
    Xo = np.array([x_old(o, m, t) for o, m, t in olds])
    yo = np.array([float(o.exit_reason == "target") for o, _m, _t in olds])
    return Model(fit_logistic(Xn, yn), fit_logistic(Xo, yo), len(news), len(olds))


# ---- the account with the opposite versions -------------------------------------------------------------------------

class OppositeEngine(AccountEngine):
    """The agent's account engine; an opposite signal is handled by `version` instead of always being skipped."""

    def __init__(self, settings, conn, version: str, sample: Sample, model_for=None):
        super().__init__(settings, conn)
        self.version = version
        self.sample = sample
        self.model_for = model_for  # t -> Model (walk-forward) for the learned versions
        self.events: list[dict] = []

    def _consider(self, state: dict, cand: sqlite3.Row, kill: str) -> bool:
        opp = [p for p in self._open_positions() if p["symbol"] == cand["symbol"] and p["side"] != cand["side"]]
        if opp:
            t = cand["entry_time"]
            switch = self.version not in ("skip", "both") and self.decide(state, cand, opp, t)
            self.events.append({"t": t, "symbol": cand["symbol"], "new": cand["id"], "old": [p["trade_id"] for p in opp],
                                "switch": switch})
            if switch:
                for p in opp:
                    own = self.broker.exit_report(p["trade_id"])
                    # a position whose own stop or target came in this same minute keeps its own exit
                    self._settle(state, p, own if own is not None and own.time <= t else self._switch_report(p, t))
        return super()._consider(state, cand, kill)

    def _switch_report(self, position: sqlite3.Row, t: int) -> ExitReport:
        """Close the position at market at minute t: that minute's open, the taker fee and slippage (the tracker's
        market exit), with the funding paid until then."""
        row = self.conn.execute("SELECT state_json FROM trades WHERE id = ?", (position["trade_id"],)).fetchone()
        s = TradeState.from_json(json.loads(row["state_json"]))
        price = self.sample.price_at(position["symbol"], t)
        legs = [leg for leg in s.legs if leg.time < t]
        remaining = round(1.0 - sum(leg.fraction for leg in legs), 12)
        legs.append(Leg(t, price, price * (1 - s.sign * self.costs.slippage), remaining, self.costs.taker_fee, "opposite switch"))
        funding = self.sample.funding_per_unit(position["symbol"], s.sign, s.entry_time, t)
        return ExitReport(t, "opposite switch", legs, funding, entry_fee_rate(s, self.costs))

    def decide(self, state: dict, cand: sqlite3.Row, opp: list[sqlite3.Row], t: int) -> bool:
        n = self.sample.info[cand["id"]]
        olds = [self.sample.info[p["trade_id"]] for p in opp]
        price = self.sample.price_at(n.symbol, t)
        marks = [o.mark(price) for o in olds]
        risks = [p["risk_usd"] for p in opp]
        if self.version == "reverse":
            return True
        if self.version == "older_b":
            return all(o.quality != "A" for o in olds)
        if self.version == "losing":
            return sum(r * m for r, m in zip(risks, marks)) < 0
        if self.version.startswith("loss_le_"):  # follow-up (after the plan): the open position at this R or worse
            return sum(r * m for r, m in zip(risks, marks)) / sum(risks) <= float(self.version[8:])
        if self.version == "p_geo":
            p_old = sum(r * p_geo_old(o, m) for r, o, m in zip(risks, olds, marks)) / sum(risks)
            return p_geo_new(n) > p_old
        model = self.model_for(t)
        p_new = predict(model.w_new, x_new(n))
        p_olds = [predict(model.w_old, x_old(o, m, t)) for o, m in zip(olds, marks)]
        if self.version == "p_learned":
            return p_new > sum(r * p for r, p in zip(risks, p_olds)) / sum(risks)
        if self.version == "ev_learned":
            want = state["balance"] * risk_for(self.rules, n.quality)
            ev_new = (p_new * n.reward_r - (1 - p_new) - COST_R) * want
            ev_keep = sum((p * (o.reward_r - m) - (1 - p) * (m + 1)) * r for p, o, m, r in zip(p_olds, olds, marks, risks))
            close_cost = sum(p["qty"] * price * (self.costs.taker_fee + self.costs.slippage) for p in opp)
            return ev_new - close_cost > ev_keep
        raise ValueError(self.version)


def account(sample: Sample, settings, version: str, since: int | None = None, until: int | None = None,
            start: float = 150.0, model_for=None) -> dict:
    mem = sample.journal(since, until)
    rules = settings.paper_account.model_copy(update={"starting_balance": start, "allow_opposite": version == "both"})
    s = settings.model_copy(deep=True)
    s.paper_account = PaperAccountConfig(**{k: getattr(rules, k) for k in PaperAccountConfig.model_fields})
    engine = OppositeEngine(s, mem, version, sample, model_for)
    engine.process()
    closed = mem.execute("SELECT trade_id, symbol, side, pnl_usd, r_net, balance_after, exit_time, exit_reason FROM account_trades"
                         " WHERE account = ? AND status = 'closed' ORDER BY exit_time, id", (ACCOUNT,)).fetchall()
    rejected = mem.execute("SELECT reject_reason FROM account_trades WHERE account = ? AND status = 'rejected'", (ACCOUNT,)).fetchall()
    n_open = mem.execute("SELECT count(*) FROM account_trades WHERE account = ? AND status = 'open'", (ACCOUNT,)).fetchone()[0]
    balance = mem.execute("SELECT balance FROM account_state WHERE account = ?", (ACCOUNT,)).fetchone()[0]
    peak, dd = start, 0.0
    for r in closed:
        peak = max(peak, r["balance_after"])
        dd = max(dd, (peak - r["balance_after"]) / peak)
    mem.close()
    rs = [r["r_net"] for r in closed]
    return {"balance": balance, "start": start, "dd": dd, "closed": len(closed), "open": n_open,
            "won": sum(1 for r in rs if r > 0) / len(rs) if rs else 0.0, "avg_r": st.mean(rs) if rs else 0.0,
            "opp_rejected": sum(1 for r in rejected if "opposite" in (r[0] or "")), "rejected": len(rejected),
            "events": len(engine.events), "switches": sum(e["switch"] for e in engine.events),
            "switch_closes": sum(1 for r in closed if r["exit_reason"] == "opposite switch"),
            "event_list": engine.events, "closed_rows": [dict(r) for r in closed]}


# ---- the samples ----------------------------------------------------------------------------------------------------

def strong_flags(conn: sqlite3.Connection, rows: list[dict]) -> dict[int, bool]:
    """A STRONG Q-Trend signal on the trigger candle (the snapshot of the trigger bar)."""
    out = {}
    for r in rows:
        snap = conn.execute("SELECT values_json FROM snapshots WHERE symbol = ? AND timeframe = ? AND bar_time = ?"
                            " ORDER BY id DESC LIMIT 1", (r["symbol"], r["timeframe"], r["trigger_time"])).fetchone()
        q = (json.loads(snap[0]).get("qtrend") or {}) if snap else {}
        out[r["id"]] = bool(q.get("strong_buy") if r["side"] == "long" else q.get("strong_sell"))
    return out


def sample_4y(market_info: list[dict]) -> Sample:
    fc = _load("factor_compare")
    tr = fc.trades(NEWS, "v0-e78944")  # the design's closed trades with the tier-A reasons and the BTC flag
    tr = tr[~tr["against"].to_numpy()]
    quality = {int(i): ("A" if (a or c or d) else "B") for i, a, c, d in zip(tr["id"], tr["a"], tr["c"], tr["d_btc"])}
    news = ro(NEWS)
    rows = [dict(r) for r in news.execute("SELECT * FROM trades WHERE variant_id = 'v0-e78944' AND taken = 1 AND status = 'closed'")]
    rows = [r for r in rows if r["id"] in quality]
    for r in rows:
        ctx = json.loads(r["context_json"] or "{}")
        ctx["quality"] = quality[r["id"]]
        r["context_json"] = json.dumps(ctx)
    variant = dict(news.execute("SELECT * FROM variants WHERE id = 'v0-e78944'").fetchone())
    long4 = ro(LONG4)
    return Sample("4 years", rows, variant, market_info, long4, {}, strong_flags(long4, rows))


def sample_tv(live: sqlite3.Connection, market_info: list[dict]) -> Sample:
    """v4's trades since 1 Aug as the gate and live preview count them: the replay imported for the gate and the live
    shadow, one per signal (the live trade first)."""
    ids = [r[0] for r in live.execute("SELECT id FROM variants WHERE params_hash = (SELECT params_hash FROM variants"
                                      " WHERE id = 'v0-d1d9b2')")]
    marks = ",".join("?" * len(ids))
    rows = [dict(r) for r in live.execute(f"SELECT * FROM trades WHERE book = 'exploration' AND taken = 1 AND status IN"
                                          f" ('open', 'closed') AND entry_time >= ? AND variant_id IN ({marks})", (AUG, *ids))]
    best: dict[tuple, dict] = {}
    for r in sorted(rows, key=lambda r: (r["variant_id"] != "v0-d1d9b2", r["id"])):
        best.setdefault((r["symbol"], r["timeframe"], r["side"], r["confirm_time"]), r)
    rows = list(best.values())
    for r in rows:
        r["variant_id"] = "v0-d1d9b2"
    variant = dict(live.execute("SELECT * FROM variants WHERE id = 'v0-d1d9b2'").fetchone())
    funding: dict[str, list[tuple[int, float]]] = {}
    for sym, ft, rate in live.execute("SELECT symbol, funding_time, rate FROM funding WHERE funding_time >= ? ORDER BY funding_time",
                                      (AUG - 4 * 24 * H,)):
        funding.setdefault(sym, []).append((ft, rate))
    return Sample("since 1 Aug (TradingView)", rows, variant, market_info, live, funding, strong_flags(live, rows))


# ---- the per-signal statistic ---------------------------------------------------------------------------------------

def switch_r(sample: Sample, o: Info, t: int, costs) -> float:
    """The open trade's net R if closed at market at minute t (what results() would give)."""
    price = sample.price_at(o.symbol, t)
    fill = price * (1 - o.sign * costs.slippage)
    gross = o.sign * (price - o.entry_ref)
    slip = o.sign * (o.entry_fill - o.entry_ref) + o.sign * (price - fill)
    fees = o.entry_fill * costs.maker_fee + fill * costs.taker_fee  # v4 enters with a limit (maker)
    funding = sample.funding_per_unit(o.symbol, o.sign, o.entry_time, t)
    return (gross - slip - fees - funding) / o.risk


def first_pairs(sample: Sample, pairs: list) -> list[tuple[Info, Info, int, float]]:
    """Each open trade once: with the first opposite trade that filled while it was open (both closed)."""
    seen, out = set(), []
    for o, n, t, m in sorted(pairs, key=lambda x: (x[2], x[0].id)):
        if o.id in seen or o.status != "closed" or n.status != "closed":
            continue
        seen.add(o.id)
        out.append((o, n, t, m))
    return out


def pair_decision(version: str, o: Info, n: Info, t: int, m: float, model: Model | None, costs, price: float) -> bool:
    """The version's choice for one pair, with tier weights (A 3, B 2) in place of dollars."""
    w = lambda i: 3.0 if i.quality == "A" else 2.0
    if version == "reverse":
        return True
    if version in ("skip", "both"):
        return False
    if version == "older_b":
        return o.quality != "A"
    if version == "losing":
        return m < 0
    if version.startswith("loss_le_"):
        return m <= float(version[8:])
    if version == "p_geo":
        return p_geo_new(n) > p_geo_old(o, m)
    p_new = predict(model.w_new, x_new(n))
    p_old = predict(model.w_old, x_old(o, m, t))
    if version == "p_learned":
        return p_new > p_old
    ev_new = (p_new * n.reward_r - (1 - p_new) - COST_R) * w(n)
    ev_keep = (p_old * (o.reward_r - m) - (1 - p_old) * (m + 1)) * w(o)
    close_cost = price * (costs.taker_fee + costs.slippage) / o.risk * w(o)
    return ev_new - close_cost > ev_keep


def pair_stats(label: str, gains: list[tuple[int, float]], mid: int | None) -> str:
    g = [x for _, x in gains]
    if not g:
        return f"{label}: no pairs"
    mean = st.mean(g)
    se = st.stdev(g) / math.sqrt(len(g)) if len(g) > 1 else float("nan")
    out = f"{label}: {len(g)} pairs, {mean:+.3f} a pair, t {mean / se if se else float('nan'):+.2f}, total {sum(g):+.1f}"
    if mid is not None:
        h1 = [x for t, x in gains if t < mid]
        h2 = [x for t, x in gains if t >= mid]
        out += f" | halves {st.mean(h1) if h1 else 0:+.3f} ({len(h1)}) / {st.mean(h2) if h2 else 0:+.3f} ({len(h2)})"
    return out


# ---- main -----------------------------------------------------------------------------------------------------------

def fmt(r: dict) -> str:
    return (f"${r['balance']:9,.2f} ({r['balance'] / r['start'] - 1:+7.1%}) DD {r['dd']:5.1%} | {r['closed']:4d} closed"
            f" ({r['open']} open), won {r['won']:.0%}, {r['avg_r']:+.3f}R | opposite signals {r['events']:3d},"
            f" switched {r['switches']:3d}, skipped {r['opp_rejected']:3d}")


def main() -> None:
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)  # the live agent comes first
    t0 = time.monotonic()
    settings = load_settings(ROOT)
    costs = AccountEngine(settings, sqlite3.connect(":memory:")).costs
    live = ro(LIVE)
    market_info = [dict(r) for r in live.execute("SELECT * FROM market_info")]
    out: list[str] = []

    def say(line: str = "") -> None:
        print(line, flush=True)
        out.append(line)

    four = sample_4y(market_info)
    tv = sample_tv(live, market_info)
    say(f"opposite_test: samples ready in {time.monotonic() - t0:.0f} s; 4 years {len(four.rows)} v4 trades"
        f" ({sum(i.quality == 'A' for i in four.info.values())} tier A, {sum(i.strong for i in four.info.values())} strong);"
        f" since Aug {len(tv.rows)} ({sum(i.status == 'open' for i in tv.info.values())} open)")

    # walk-forward models: each half of the 4 years by the model of the other half; TradingView by the 4 years before Aug
    pairs4 = conflicts(four)
    pairs_tv = conflicts(tv)
    m1 = train(four, pairs4, 0, SPLIT)
    m2 = train(four, pairs4, SPLIT, AUG)
    m_all = train(four, pairs4, 0, AUG)
    say(f"models: half 1 {m1.n_new} trades / {m1.n_old} pairs, half 2 {m2.n_new} / {m2.n_old}, before Aug {m_all.n_new} / {m_all.n_old}")
    for label, m in (("half 1", m1), ("half 2", m2), ("before Aug", m_all)):
        say(f"   {label:10} new [1, geo, A, strong, sqz] = {np.round(m.w_new, 3).tolist()};"
            f" open [1, geo, A, days open, long] = {np.round(m.w_old, 3).tolist()}")
    model_4y = lambda t: m2 if t < SPLIT else m1  # out of sample in both halves
    model_tv = lambda t: m_all

    say("")
    say("== CHECK: the skip version from 10-24 01:30 at the demo's balance then ($219.06) vs the real demo account")
    real = live.execute("SELECT count(*), sum(status = 'closed'), sum(status = 'rejected') FROM account_trades WHERE account = 'paper'"
                        " AND variant_id = 'v0-d1d9b2'").fetchone()
    real_bal = live.execute("SELECT balance FROM account_state WHERE account = 'paper'").fetchone()[0]
    chk = account(tv, settings, "skip", since=SWITCH, start=219.06)
    say(f"   real: {real[1]} closed, {real[2]} rejected, ${real_bal:.2f} | simulated: {chk['closed']} closed, {chk['rejected']}"
        f" rejected ({chk['opp_rejected']} opposite), {chk['open']} open, ${chk['balance']:.2f}")
    from tradeagent.account.preview import live_preview
    lp = live_preview(live, settings, rules=settings.paper_account, since=AUG, variant_id="v0-d1d9b2")
    sim = account(tv, settings, "skip", since=AUG)
    say(f"   live_preview since 1 Aug (the gate's): ${lp['balance']:.2f}, {lp['taken']} closed | simulated skip:"
        f" ${sim['balance']:.2f}, {sim['closed']} closed")

    say("")
    say("== ACCOUNTS ($150, the user's rules; only the opposite handling differs)")
    windows = [("4 years 2022-10 to 2026-10", four, None, None, model_4y),
               ("half 1: 2022-10 to 2024-09", four, None, SPLIT, model_4y),
               ("half 2: 2024-10 to 2026-10", four, SPLIT, None, model_4y),
               ("since 1 Aug (TradingView)", tv, AUG, None, model_tv),
               ("since the switch 10-24", tv, SWITCH, None, model_tv)]
    results: dict[tuple[str, str], dict] = {}
    for wlabel, sample, a, b, mf in windows:
        say(f"-- {wlabel}")
        for v in VERSIONS:
            r = account(sample, settings, v, since=a, until=b, model_for=mf)
            results[(wlabel, v)] = r
            say(f"   {NAMES[v]:32} {fmt(r)}")

    say("")
    say("== PER OPPOSITE SIGNAL (shadow trades, path-free): each open trade once, with the first opposite trade that filled"
        " while it was open; gain = the version's result minus skip's, in R at equal risk | tier-weighted (A 3, B 2)")
    for label, sample, pairs, mf, mid in (("4 years", four, pairs4, model_4y, SPLIT), ("since 1 Aug", tv, pairs_tv, model_tv, None)):
        fp = first_pairs(sample, pairs)
        say(f"-- {label}: {len(fp)} pairs")
        base = []
        for o, n, t, m in fp:
            close = switch_r(sample, o, t, costs)
            base.append((o, n, t, m, close))
        held = [o.r_net for o, *_ in base]
        say(f"   the open trade held: {st.mean(held):+.3f}R (won {sum(1 for x in held if x > 0) / len(held):.0%});"
            f" closed at the new fill: {st.mean([c for *_, c in base]):+.3f}R; the new trade: {st.mean([n.r_net for _o, n, *_ in base]):+.3f}R")
        for v in VERSIONS[1:]:
            eq, tw = [], []
            for o, n, t, m, close in base:
                model = mf(t) if v in ("p_learned", "ev_learned") else None
                if v == "both":
                    g_eq, g_tw = n.r_net, n.r_net * (3.0 if n.quality == "A" else 2.0)
                elif pair_decision(v, o, n, t, m, model, costs, sample.price_at(o.symbol, t)):
                    g_eq = (close - o.r_net) + n.r_net
                    g_tw = (close - o.r_net) * (3.0 if o.quality == "A" else 2.0) + n.r_net * (3.0 if n.quality == "A" else 2.0)
                else:
                    g_eq = g_tw = 0.0
                eq.append((t, g_eq))
                tw.append((t, g_tw))
            say(f"   {NAMES[v]:32} " + pair_stats("R", eq, mid))
            say(f"   {'':32} " + pair_stats("weighted", tw, mid))

    say("")
    say("== PASS RULE (plan): 4-year account higher with DD at most 5 points deeper; both halves higher; since Aug not lower;"
        " per pair positive in both halves with t >= 2 (R at equal risk)")
    fp4 = first_pairs(four, pairs4)
    for v in VERSIONS[1:]:
        r4, s4 = results[("4 years 2022-10 to 2026-10", v)], results[("4 years 2022-10 to 2026-10", "skip")]
        h1, sh1 = results[("half 1: 2022-10 to 2024-09", v)], results[("half 1: 2022-10 to 2024-09", "skip")]
        h2, sh2 = results[("half 2: 2024-10 to 2026-10", v)], results[("half 2: 2024-10 to 2026-10", "skip")]
        ta, sta = results[("since 1 Aug (TradingView)", v)], results[("since 1 Aug (TradingView)", "skip")]
        gains = []
        for o, n, t, m in fp4:
            close = switch_r(four, o, t, costs)
            model = model_4y(t) if v in ("p_learned", "ev_learned") else None
            if v == "both":
                g = n.r_net
            elif pair_decision(v, o, n, t, m, model, costs, four.price_at(o.symbol, t)):
                g = (close - o.r_net) + n.r_net
            else:
                g = 0.0
            gains.append((t, g))
        g_all = [g for _, g in gains]
        g1 = [g for t, g in gains if t < SPLIT]
        g2 = [g for t, g in gains if t >= SPLIT]
        se = st.stdev(g_all) / math.sqrt(len(g_all))
        tstat = st.mean(g_all) / se if se else 0.0
        checks = [("4y account", r4["balance"] > s4["balance"] and r4["dd"] <= s4["dd"] + 0.05),
                  ("half 1", h1["balance"] > sh1["balance"]), ("half 2", h2["balance"] > sh2["balance"]),
                  ("since Aug", ta["balance"] >= sta["balance"]),
                  ("pairs both halves", (st.mean(g1) if g1 else 0) > 0 and (st.mean(g2) if g2 else 0) > 0),
                  ("pairs t >= 2", tstat >= 2)]
        verdict = "PASS" if all(ok for _, ok in checks) else "fail"
        say(f"   {NAMES[v]:32} {verdict}: " + ", ".join(f"{name} {'yes' if ok else 'no'}" for name, ok in checks)
            + f" (t {tstat:+.2f})")

    say("")
    say("== THE OPPOSITE SIGNALS SINCE THE SWITCH (10-24), what each version did")
    for v in VERSIONS:
        r = results[("since the switch 10-24", v)]
        for e in r["event_list"]:
            n = tv.info[e["new"]]
            olds = ", ".join(f"{tv.info[i].side} #{i} ({tv.info[i].quality}, R now {tv.info[i].mark(tv.price_at(n.symbol, e['t'])):+.2f},"
                             f" held {tv.info[i].r_net if tv.info[i].r_net is not None else float('nan'):+.2f})" for i in e["old"])
            say(f"   {NAMES[v]:32} {time.strftime('%m-%d %H:%M', time.gmtime(e['t'] / 1000))} {n.symbol} new {n.side} #{n.id}"
                f" ({n.quality}, R {n.r_net if n.r_net is not None else float('nan'):+.2f}) vs open {olds}: {'SWITCH' if e['switch'] else 'keep'}")
    say(f"\n{time.monotonic() - t0:.0f} s")
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
