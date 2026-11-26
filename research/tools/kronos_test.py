r"""The pre-registered Kronos test (research/notes/2026-11-14-kronos-plan.md): can a K-line foundation model forecast
XRP/SOL/ETH, and does it help v4?

- Part A: a forecast every day at 00:00 UTC from 1h candles, 2024-07-01 onwards (after Kronos' pre-training data):
  P(up) and the cone at +4h and +24h, against a coin flip, shuffled forecasts and the no-AI volatility cone.
- Part B: a forecast at every v4 trade's decision (the last complete 1h candle before its order), from
  data/research/kronos/v4_trades.csv (v4_trades_export.py): do trades the forecast agrees with do better?

`forecast` runs in the Kronos venv at Idle priority on 2 of the 3 cores, never during the agent's cycles
(wait_for_quiet), and stores every forecast at once in data/research/kronos/forecasts.db (sampled paths included), so a
stopped run resumes where it stopped. `report` only reads the stores.

    data\kronos\venv\Scripts\python -u -I research\tools\kronos_test.py forecast small 400 20 [A|B|AB] [batch] [threads]
    data\kronos\venv\Scripts\python -u -I research\tools\kronos_test.py report     (data/research/kronos/report.txt)
"""
from __future__ import annotations

import csv
import sqlite3
import sys
import time
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "data" / "research" / "kronos"
STORE = OUT / "forecasts.db"
COINS = ("XRP", "SOL", "ETH")
H = 3_600_000
DAY = 86_400_000
START = 1719792000000  # 2024-07-01
SPLIT = 1756684800000  # 2025-09-01: half 1 2024-07..2025-08, half 2 2025-09..
CUT = 1792454400000  # 2026-10-20: the research journal's candles before, the live journal's from it
HORIZON = 24  # hours sampled; scored at +4h and +24h
VOL_HOURS = 336  # the no-AI cone: the last 14 days' hourly volatility
AGENT_LOG = ROOT / "data" / "logs" / "agent.log"
QUIET_S = 30  # never start a forecast this close to the agent's next 5-minute cycle


def cycle_done(boundary: float) -> bool:
    """The agent finished the cycle of this 5-minute boundary: its "cycle HH:MM:" line, then the "shadow:" line."""
    try:
        with AGENT_LOG.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 8000))
            tail = f.read().decode("utf-8", "ignore")
    except OSError:
        return False
    i = tail.rfind(f"cycle {time.strftime('%H:%M', time.gmtime(boundary))}:")
    return i >= 0 and "tradeagent.agent: shadow:" in tail[i:]


def wait_for_quiet() -> None:
    """Kronos slowed the agent's TradingView reads even at Idle priority (11-14 03:30: 213 s, 2 of 6 snapshots lost),
    so a forecast starts only after this 5-minute cycle has finished and at least QUIET_S before the next one."""
    while True:
        now = time.time()
        boundary = now // 300 * 300
        to_next = boundary + 300 - now
        if to_next < QUIET_S:
            time.sleep(to_next + 2)
        elif not cycle_done(boundary):
            time.sleep(3)
        else:
            return

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    part TEXT NOT NULL, coin TEXT NOT NULL, origin INTEGER NOT NULL, tkey TEXT NOT NULL,
    model TEXT NOT NULL, context INTEGER NOT NULL, samples INTEGER NOT NULL,
    last_close REAL NOT NULL, paths BLOB NOT NULL, seconds REAL,
    PRIMARY KEY (part, coin, origin, tkey)
);
"""


def load_hourly(coin: str) -> tuple[np.ndarray, np.ndarray]:
    """Complete 1h candles from the research journal's 15m candles before CUT and the live journal's from it."""
    rows: list = []
    for path, a, b in ((ROOT / "data" / "research" / "long4" / "journal.db", 0, CUT),
                       (ROOT / "data" / "journal.db", CUT, 1 << 62)):
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        rows += conn.execute("SELECT open_time, open, high, low, close FROM candles WHERE symbol = ? AND timeframe = '15m'"
                             " AND open_time >= ? AND open_time < ? ORDER BY open_time", (coin, a, b)).fetchall()
        conn.close()
    x = np.array(rows, dtype=float)
    t15 = x[:, 0].astype(np.int64)
    g = t15 // H
    starts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    ends = np.r_[starts[1:], len(t15)]
    ohlc = np.stack([x[starts, 1], np.maximum.reduceat(x[:, 2], starts), np.minimum.reduceat(x[:, 3], starts),
                     x[ends - 1, 4]], axis=1)
    keep = (ends - starts) == 4
    return g[starts][keep] * H, ohlc[keep]


def origins_a(t: np.ndarray, context: int) -> list[tuple[int, str]]:
    """(index of the last context candle, key) for every day at 00:00 UTC with a full, gap-free context."""
    out = []
    pos = {int(v): i for i, v in enumerate(t)}
    for day in range(START, int(t[-1]) + H, DAY):
        e = pos.get(day - H)
        if e is not None and e >= context - 1 and t[e] - t[e - context + 1] == (context - 1) * H:
            out.append((e, ""))
    return out


def origins_b(t: np.ndarray, coin: str, context: int) -> list[tuple[int, str]]:
    """(index of the last complete 1h candle before each v4 order, key) for v4's trades on the coin."""
    path = OUT / "v4_trades.csv"
    if not path.exists():
        return []
    pos = {int(v): i for i, v in enumerate(t)}
    out = []
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["coin"] != coin:
                continue
            d = int(r["order_time"])
            e = pos.get(d // H * H - H)
            if e is not None and e >= context - 1 and t[e] - t[e - context + 1] == (context - 1) * H:
                out.append((e, f"{r['side']}:{d}"))
    return out


def forecast(model: str, context: int, samples: int, parts: str, batch: int, threads: int = 2) -> None:
    sys.path.insert(0, str(HERE))
    import kronos_lib as kl

    kl.idle_priority()
    kl.torch.set_num_threads(threads)  # one of the VPS's 3 cores stays free for TradingView and the agent
    OUT.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(STORE)
    conn.executescript(SCHEMA)
    tok, mod, max_ctx = kl.load(model)
    t0 = time.monotonic()
    done_total = 0
    for part in parts:
        for coin in COINS:
            t, ohlc = load_hourly(coin)
            todo = origins_a(t, context) if part == "A" else origins_b(t, coin, context)
            have = {(r[0], r[1]) for r in conn.execute("SELECT origin, tkey FROM forecasts WHERE part = ? AND coin = ?",
                                                       (part, coin))}
            todo = [(e, k) for e, k in todo if (int(t[e]) + H, k) not in have]
            print(f"part {part} {coin}: {len(todo)} forecasts to make", flush=True)
            for i in range(0, len(todo), batch):
                chunk = todo[i:i + batch]
                win = np.stack([ohlc[e - context + 1:e + 1] for e, _ in chunk])
                tx = np.stack([t[e - context + 1:e + 1] for e, _ in chunk])
                ty = np.stack([t[e] + H * np.arange(1, HORIZON + 1) for e, _ in chunk])
                seed = zlib.crc32(f"{part}{coin}{int(t[chunk[0][0]])}".encode())
                wait_for_quiet()
                s0 = time.perf_counter()
                paths = kl.sample_paths_cached(tok, mod, win, tx, ty, samples=samples, ctx=max_ctx, seed=seed)
                sec = (time.perf_counter() - s0) / len(chunk)
                rows = []
                for j, (e, key) in enumerate(chunk):
                    last = float(ohlc[e, 3])
                    rel = (paths[j, :, :, 1:] / last - 1).astype(np.float16)  # (samples, 24, [high, low, close])
                    rows.append((part, coin, int(t[e]) + H, key, model, context, samples, last, rel.tobytes(), sec))
                conn.executemany("INSERT OR REPLACE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
                conn.commit()
                done_total += len(chunk)
                if (i // batch) % 10 == 0:
                    print(f"   {coin} {part}: {i + len(chunk)}/{len(todo)}, {sec:.1f} s a forecast,"
                          f" {time.monotonic() - t0:.0f} s in total", flush=True)
    print(f"done: {done_total} forecasts in {time.monotonic() - t0:.0f} s", flush=True)


def _brier(p: np.ndarray, up: np.ndarray) -> float:
    return float(np.mean((p - up) ** 2))


def report() -> None:
    conn = sqlite3.connect(f"file:{STORE.as_posix()}?mode=ro", uri=True)
    lines = ["Kronos test (research/notes/2026-11-14-kronos-plan.md)", ""]
    rng = np.random.default_rng(7)
    trades = {}
    path = OUT / "v4_trades.csv"
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                trades[(r["coin"], f"{r['side']}:{int(r['order_time'])}")] = (r["side"], float(r["r"]), int(r["order_time"]))
    rows_a: dict[str, list] = {c: [] for c in COINS}
    rows_b: dict[str, list] = {c: [] for c in COINS}
    meta = conn.execute("SELECT model, context, samples, COUNT(*), AVG(seconds) FROM forecasts GROUP BY model, context,"
                        " samples").fetchall()
    lines.append("forecasts: " + "; ".join(f"{m} context {c} x {s} paths: {n} ({sec:.1f} s each)" for m, c, s, n, sec in meta))
    for coin in COINS:
        t, ohlc = load_hourly(coin)
        pos = {int(v): i for i, v in enumerate(t)}
        lr = np.diff(np.log(ohlc[:, 3]))
        for part, origin, key, samples, last, blob in conn.execute(
                "SELECT part, origin, tkey, samples, last_close, paths FROM forecasts WHERE coin = ?", (coin,)):
            e = pos[origin - H]
            rel = np.frombuffer(blob, dtype=np.float16).astype(float).reshape(samples, HORIZON, 3)
            out = {"origin": origin, "rel": rel, "e": e}
            for k in (4, 24):
                if e + k < len(t) and t[e + k] == t[e] + k * H:
                    out[f"r{k}"] = ohlc[e + k, 3] / last - 1
                    sig = lr[max(0, e - VOL_HOURS):e].std(ddof=1) if e > VOL_HOURS else np.nan
                    out[f"band{k}"] = sig * np.sqrt(k)
            if part == "A":
                rows_a[coin].append(out)
            elif (coin, key) in trades:
                out["side"], out["R"], _ = trades[(coin, key)]
                rows_b[coin].append(out)

    def summarize(rows, k, label):
        rows = [r for r in rows if f"r{k}" in r]
        if not rows:
            return None
        p = np.array([np.mean(r["rel"][:, k - 1, 2] > 0) for r in rows])
        act = np.array([r[f"r{k}"] for r in rows])
        up = (act > 0).astype(float)
        call = p != 0.5
        hit = float(np.mean((p[call] > 0.5) == (act[call] > 0)))
        shuffles = [float(np.mean((rng.permutation(p)[call] > 0.5) == (act[call] > 0))) for _ in range(1000)]
        q16 = np.array([np.quantile(r["rel"][:, k - 1, 2], 0.16) for r in rows])
        q84 = np.array([np.quantile(r["rel"][:, k - 1, 2], 0.84) for r in rows])
        q05 = np.array([np.quantile(r["rel"][:, k - 1, 2], 0.05) for r in rows])
        q95 = np.array([np.quantile(r["rel"][:, k - 1, 2], 0.95) for r in rows])
        band = np.array([r.get(f"band{k}", np.nan) for r in rows])
        lra = np.log1p(act)
        ok = np.isfinite(band)
        return {"label": label, "n": len(rows), "calls": int(call.sum()), "hit": hit,
                "shuffle95": float(np.quantile(shuffles, 0.95)), "brier": _brier(p, up), "up_share": float(up.mean()),
                "in68": float(np.mean((act >= q16) & (act <= q84))), "in90": float(np.mean((act >= q05) & (act <= q95))),
                "w68": float(np.mean(q84 - q16)), "noai68": float(np.mean(np.abs(lra[ok]) <= band[ok])),
                "noai90": float(np.mean(np.abs(lra[ok]) <= 1.645 * band[ok])), "noaiw68": float(np.mean(2 * band[ok])),
                "p": p, "up": up}

    lines += ["", "== Part A: a forecast every day at 00:00 UTC (hit = the side with more paths was right; Brier vs 0.25 for"
              " a coin flip; the cone's 16-84% / 5-95% bands vs the no-AI cone's +-1 / 1.645 sigma)"]
    for k in (4, 24):
        lines.append(f"-- +{k}h")
        for coin in COINS + ("all",):
            pool = sum(rows_a.values(), []) if coin == "all" else rows_a[coin]
            for half, sel in (("H1", lambda r: r["origin"] < SPLIT), ("H2", lambda r: r["origin"] >= SPLIT),
                              ("both", lambda r: True)):
                s = summarize([r for r in pool if sel(r)], k, f"{coin} {half}")
                if s:
                    lines.append(f"   {s['label']:9} n {s['n']:4d}  hit {s['hit']:.1%} (shuffle 95% {s['shuffle95']:.1%},"
                                 f" up share {s['up_share']:.0%})  Brier {s['brier']:.4f}  cone in 68/90 {s['in68']:.0%}/"
                                 f"{s['in90']:.0%} width {s['w68']:.2%}  no-AI {s['noai68']:.0%}/{s['noai90']:.0%}"
                                 f" width {s['noaiw68']:.2%}")
        s = summarize(sum(rows_a.values(), []), k, "calibration")
        if s:
            bins = [(0, .3), (.3, .45), (.45, .55), (.55, .7), (.7, 1.01)]
            lines.append("   calibration (P(up) bin: n, actual up share): " + "  ".join(
                f"{a:.2f}-{min(b, 1):.2f}: {int(((s['p'] >= a) & (s['p'] < b)).sum())}, "
                f"{s['up'][(s['p'] >= a) & (s['p'] < b)].mean() if ((s['p'] >= a) & (s['p'] < b)).any() else float('nan'):.0%}"
                for a, b in bins))

    lines += ["", "== Part B: v4's trades by the forecast at the decision (agree = more paths go the trade's way at +24h /"
              " +4h): R a trade with | against (n), and 5 shuffles of the agree flags"]
    for k in (24, 4):
        for half, sel in (("H1", lambda r: r["origin"] < SPLIT), ("H2", lambda r: r["origin"] >= SPLIT)):
            pool = [r for c in COINS for r in rows_b[c] if sel(r)]
            if not pool:
                continue
            agree = np.array([(np.mean(r["rel"][:, k - 1, 2] > 0) > 0.5) == (r["side"] == "long") for r in pool])
            R = np.array([r["R"] for r in pool])
            diff = R[agree].mean() - R[~agree].mean() if agree.any() and (~agree).any() else float("nan")
            sh = []
            for _ in range(5):
                a2 = rng.permutation(agree)
                sh.append(R[a2].mean() - R[~a2].mean())
            lines.append(f"   +{k:2d}h {half}: with {R[agree].mean():+.3f} ({int(agree.sum())}) | against"
                         f" {R[~agree].mean():+.3f} ({int((~agree).sum())})  diff {diff:+.3f}, shuffles "
                         + " ".join(f"{x:+.3f}" for x in sh))
        lines.append(f"   per coin +{k}h (both halves): " + "   ".join(
            f"{c} with {np.mean([r['R'] for r in rows_b[c] if (np.mean(r['rel'][:, k - 1, 2] > 0) > 0.5) == (r['side'] == 'long')] or [np.nan]):+.3f}"
            f" against {np.mean([r['R'] for r in rows_b[c] if (np.mean(r['rel'][:, k - 1, 2] > 0) > 0.5) != (r['side'] == 'long')] or [np.nan]):+.3f}"
            for c in COINS))
    text = "\n".join(lines)
    print(text)
    (OUT / "report.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "forecast":
        forecast(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5] if len(sys.argv) > 5 else "AB",
                 int(sys.argv[6]) if len(sys.argv) > 6 else 1, int(sys.argv[7]) if len(sys.argv) > 7 else 2)
    else:
        report()
