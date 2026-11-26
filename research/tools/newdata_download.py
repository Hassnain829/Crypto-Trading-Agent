r"""Downloads for the new-data tests (research/notes/2026-11-18-new-data-plan.md). Research only; the agent's journal is
not touched. Everything goes into data/research/orderflow/ and a stopped run resumes where it stopped.

    .venv\Scripts\python -u research\tools\newdata_download.py klines1m      (B1: Binance UM 1m klines with taker volume)
    .venv\Scripts\python -u research\tools\newdata_download.py bookdepth     (B2: Binance UM bookDepth, cleaned per minute)
    .venv\Scripts\python -u research\tools\newdata_download.py coinalyze     (B3a: Coinalyze liquidations, every interval)
    .venv\Scripts\python -u research\tools\newdata_download.py macro         (B4: FRED series, DefiLlama stablecoins)

Downloads run at Idle priority, one file at a time, at most RATE bytes a second, and wait for the agent's 5-minute
cycle to finish before each file (kronos_test.wait_for_quiet): on 2026-11-10 big downloads at Normal priority made the
agent's TradingView reads late. The zip files are parsed in memory as CSV text (nothing in them is run) and not kept.
"""
from __future__ import annotations

import csv
import ctypes
import datetime as dt
import io
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from kronos_test import wait_for_quiet  # noqa: E402

OUT = ROOT / "data" / "research" / "orderflow"
DB = OUT / "orderflow.db"
BASE = "https://data.binance.vision/data/futures/um"
COINS = ("XRP", "SOL", "ETH")
RATE = 1_500_000  # bytes a second
UA = {"User-Agent": "Mozilla/5.0 (research download)"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS done (name TEXT PRIMARY KEY, rows INTEGER, at INTEGER);
CREATE TABLE IF NOT EXISTS klines1m (symbol TEXT, t INTEGER, open REAL, high REAL, low REAL, close REAL, volume REAL,
    taker_buy REAL, PRIMARY KEY (symbol, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS depth1m (symbol TEXT, t INTEGER, bid1 REAL, ask1 REAL, bid2 REAL, ask2 REAL, bid5 REAL,
    ask5 REAL, valid INTEGER, PRIMARY KEY (symbol, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS depth_days (symbol TEXT, day TEXT, snapshots INTEGER, valid INTEGER, PRIMARY KEY (symbol, day));
CREATE TABLE IF NOT EXISTS cz_liq (symbol TEXT, interval TEXT, t INTEGER, long_usd REAL, short_usd REAL,
    PRIMARY KEY (symbol, interval, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS macro (series TEXT, day TEXT, value REAL, PRIMARY KEY (series, day)) WITHOUT ROWID;
"""


def connect() -> sqlite3.Connection:
    OUT.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    return c


def fetch(url: str, headers: dict | None = None, rate: int = RATE) -> bytes | None:
    """GET with a rate limit; None on 404."""
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                chunks, t0, got = [], time.monotonic(), 0
                while True:
                    b = r.read(65536)
                    if not b:
                        break
                    chunks.append(b)
                    got += len(b)
                    ahead = got / rate - (time.monotonic() - t0)
                    if ahead > 0:
                        time.sleep(ahead)
                return b"".join(chunks)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After") or 30))
                continue
            time.sleep(5 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"download failed: {url}")


def csv_rows(blob: bytes) -> list[list[str]]:
    z = zipfile.ZipFile(io.BytesIO(blob))
    text = z.read(z.namelist()[0]).decode("utf-8", "replace")
    rows = list(csv.reader(io.StringIO(text)))
    return [r for r in rows if r and r[0][:1].isdigit()]  # drops a header row when there is one


def months(a: dt.date, b: dt.date) -> list[str]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def days(a: dt.date, b: dt.date) -> list[str]:
    return [(a + dt.timedelta(d)).isoformat() for d in range((b - a).days + 1)]


def klines1m(c: sqlite3.Connection) -> None:
    today = dt.datetime.now(dt.UTC).date()
    first_of_month = today.replace(day=1)
    jobs = [(f"{k}USDT", f"monthly/klines/{k}USDT/1m/{k}USDT-1m-{m}.zip") for k in COINS
            for m in months(dt.date(2022, 9, 1), first_of_month - dt.timedelta(days=1))]
    jobs += [(f"{k}USDT", f"daily/klines/{k}USDT/1m/{k}USDT-1m-{d}.zip") for k in COINS
             for d in days(first_of_month, today - dt.timedelta(days=1))]
    run_jobs(c, jobs, store_klines)


def store_klines(c: sqlite3.Connection, symbol: str, rows: list[list[str]]) -> int:
    vals = [(symbol[:-4], int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[9]))
            for r in rows]
    c.executemany("INSERT OR REPLACE INTO klines1m VALUES (?,?,?,?,?,?,?,?)", vals)
    return len(vals)


def bookdepth(c: sqlite3.Connection) -> None:
    today = dt.datetime.now(dt.UTC).date()
    jobs = [(f"{k}USDT", f"daily/bookDepth/{k}USDT/{k}USDT-bookDepth-{d}.zip") for d in
            days(dt.date(2023, 1, 1), today - dt.timedelta(days=1)) for k in COINS]
    run_jobs(c, jobs, store_depth)


def _ms(stamp: str) -> int:
    if stamp.isdigit():
        return int(stamp)
    return int(dt.datetime.fromisoformat(stamp).replace(tzinfo=dt.UTC).timestamp() * 1000)


def store_depth(c: sqlite3.Connection, symbol: str, rows: list[list[str]]) -> int:
    snaps: dict[int, dict[int, float]] = {}
    for r in rows:
        snaps.setdefault(_ms(r[0]), {})[int(float(r[1]))] = float(r[3])
    per_minute: dict[int, tuple] = {}
    n_valid = 0
    for t in sorted(snaps):
        s = snaps[t]
        if not all(k in s for k in (-5, -2, -1, 1, 2, 5)):
            continue
        valid = int(s[-5] > 1.05 * s[-1] and s[5] > 1.05 * s[1] and s[-1] > 0 and s[1] > 0)
        n_valid += valid
        m = t // 60000 * 60000
        if valid or m not in per_minute:
            per_minute[m] = (s[-1], s[1], s[-2], s[2], s[-5], s[5], valid)
    sym = symbol[:-4]
    c.executemany("INSERT OR REPLACE INTO depth1m VALUES (?,?,?,?,?,?,?,?,?)",
                  [(sym, m, *v) for m, v in per_minute.items()])
    if snaps:
        day = dt.datetime.fromtimestamp(min(snaps) / 1000, dt.UTC).date().isoformat()
        c.execute("INSERT OR REPLACE INTO depth_days VALUES (?,?,?,?)", (sym, day, len(snaps), n_valid))
    return len(per_minute)


def run_jobs(c: sqlite3.Connection, jobs: list[tuple[str, str]], store) -> None:
    have = {r[0] for r in c.execute("SELECT name FROM done")}
    todo = [j for j in jobs if j[1] not in have]
    print(f"{len(todo)} of {len(jobs)} files to fetch", flush=True)
    t0 = time.monotonic()
    for i, (symbol, path) in enumerate(todo):
        wait_for_quiet()
        blob = fetch(f"{BASE}/{path}")
        n = store(c, symbol, csv_rows(blob)) if blob else 0
        c.execute("INSERT OR REPLACE INTO done VALUES (?,?,?)", (path, n if blob else -1, int(time.time())))
        c.commit()
        if i % 25 == 0 or i == len(todo) - 1:
            print(f"  {i + 1}/{len(todo)} {path.rsplit('/', 1)[-1]}: {n} rows ({time.monotonic() - t0:.0f} s)", flush=True)


def coinalyze(c: sqlite3.Connection) -> None:
    key = os.environ.get("COINALYZE_API_KEY") or next(
        (ln.split("=", 1)[1].strip() for ln in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
         if ln.startswith("COINALYZE_API_KEY=")), "")
    if not key:
        raise SystemExit("COINALYZE_API_KEY missing in .env")
    def get(sym: str, interval: str, frm: int, to: int) -> list[dict]:
        url = (f"https://api.coinalyze.net/v1/liquidation-history?symbols={sym}&interval={interval}&from={frm}&to={to}"
               f"&convert_to_usd=true")
        data = json.loads(fetch(url, {"api_key": key}, rate=10_000_000) or b"[]")
        time.sleep(1.6)  # 40 calls a minute
        return data[0]["history"] if data else []

    for coin in COINS + ("BTC",):
        sym = f"{coin}USDT_PERP.A"
        for interval in ("1min", "5min", "15min", "30min", "1hour", "2hour", "4hour", "6hour", "12hour", "daily"):
            to, total = int(time.time()), 0
            while True:  # a reply holds at most ~1,500-3,000 points, so page backwards while older data comes back
                hist = get(sym, interval, 1577836800, to)  # from 2020-01-01
                c.executemany("INSERT OR REPLACE INTO cz_liq VALUES (?,?,?,?,?)",
                              [(coin, interval, int(h["t"]), float(h["l"]), float(h["s"])) for h in hist])
                c.commit()
                total += len(hist)
                if not hist or int(hist[0]["t"]) - 1 >= to:
                    break
                to = int(hist[0]["t"]) - 1
            first = c.execute("SELECT MIN(t) FROM cz_liq WHERE symbol = ? AND interval = ?", (coin, interval)).fetchone()[0]
            print(f"  {coin} {interval}: {total} points from {dt.datetime.fromtimestamp(first or 0, dt.UTC):%Y-%m-%d %H:%M}",
                  flush=True)


def macro(c: sqlite3.Connection) -> None:
    # Yahoo Finance's public chart API (FRED's CSV answered a bot check from the VPS); daily closes, dated by the
    # market's own day (the bar's UTC date: US sessions open at 13:30/14:30 UTC)
    for series, ticker in (("SP500", "%5EGSPC"), ("NASDAQ", "%5EIXIC"), ("VIX", "%5EVIX"), ("DXY", "DX-Y.NYB")):
        data = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=10y",
                                rate=10_000_000))
        res = data["chart"]["result"][0]
        closes = res["indicators"]["quote"][0]["close"]
        vals = [(series, dt.datetime.fromtimestamp(t, dt.UTC).date().isoformat(), float(v))
                for t, v in zip(res["timestamp"], closes) if v is not None]
        c.executemany("INSERT OR REPLACE INTO macro VALUES (?,?,?)", vals)
        print(f"  Yahoo {series}: {len(vals)} days, {vals[0][1]} .. {vals[-1][1]}", flush=True)
        time.sleep(2)
    data = json.loads(fetch("https://stablecoins.llama.fi/stablecoincharts/all", rate=10_000_000))
    vals = []
    for p in data:
        usd = (p.get("totalCirculatingUSD") or {}).get("peggedUSD")
        if usd:
            vals.append(("STABLES", dt.datetime.fromtimestamp(int(p["date"]), dt.UTC).date().isoformat(), float(usd)))
    c.executemany("INSERT OR REPLACE INTO macro VALUES (?,?,?)", vals)
    print(f"  DefiLlama stablecoins: {len(vals)} days, {vals[0][1]} .. {vals[-1][1]}", flush=True)
    c.commit()


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    c = connect()
    for what in sys.argv[1:]:
        print(f"== {what}", flush=True)
        {"klines1m": klines1m, "bookdepth": bookdepth, "coinalyze": coinalyze, "macro": macro}[what](c)
    print("done", flush=True)


if __name__ == "__main__":
    main()
