r"""Download Binance's public USDT-M futures history (data.binance.vision, no API key) for the 2026-11-08 research
(research/notes/2026-11-08-new-info-plan.md). Research only; the agent's journal is not touched.

    .venv\Scripts\python -u research\tools\binance_history.py [START=2021-12-01] [END=yesterday]

Into data/research/deriv/deriv.db:
- metrics: 5m open interest (contracts and USDT), the top-trader long/short ratio by accounts and by positions, the
  global long/short account ratio and the taker buy/sell volume ratio (daily files)
- klines5m: 5m candles with the taker buy volume (monthly files, daily files for the current month)
- funding: funding rates (monthly files)
The zip files are parsed in memory as CSV text (nothing in them is run) and not kept.
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "research" / "deriv" / "deriv.db"
BASE = "https://data.binance.vision/data/futures/um"
SYMBOLS = ["XRPUSDT", "SOLUSDT", "ETHUSDT", "BTCUSDT"]
START = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date(2021, 12, 1)
END = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today() - dt.timedelta(days=1)


def fetch(url: str) -> bytes | None:
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            time.sleep(2 * (attempt + 1))
        except Exception:  # noqa: BLE001 - network hiccup: retry
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed after retries: {url}")


def rows_of(blob: bytes) -> list[list[str]]:
    z = zipfile.ZipFile(io.BytesIO(blob))
    text = z.read(z.namelist()[0]).decode("utf-8", "replace")
    rows = list(csv.reader(io.StringIO(text)))
    return [r for r in rows if r and r[0] and (r[0][0].isdigit())]  # header lines start with a letter


def ms(text: str) -> int:
    return int(calendar.timegm(time.strptime(text, "%Y-%m-%d %H:%M:%S")) * 1000)


def months(a: dt.date, b: dt.date) -> list[str]:
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def main() -> None:
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS metrics (symbol TEXT, time INTEGER, oi REAL, oi_value REAL, top_acct_ls REAL,
            top_pos_ls REAL, global_ls REAL, taker_ls REAL, PRIMARY KEY (symbol, time));
        CREATE TABLE IF NOT EXISTS klines5m (symbol TEXT, open_time INTEGER, open REAL, high REAL, low REAL, close REAL,
            volume REAL, quote_volume REAL, trades INTEGER, taker_buy_volume REAL, taker_buy_quote REAL,
            PRIMARY KEY (symbol, open_time));
        CREATE TABLE IF NOT EXISTS funding (symbol TEXT, time INTEGER, rate REAL, PRIMARY KEY (symbol, time));
    """)
    t0 = time.monotonic()
    days = [START + dt.timedelta(days=k) for k in range((END - START).days + 1)]
    jobs = []
    for sym in SYMBOLS:
        for d in days:
            jobs.append(("metrics", sym, f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d.isoformat()}.zip"))
        full_months = months(START, END)
        current = f"{END.year:04d}-{END.month:02d}"
        for m in full_months:
            if m == current:
                for d in days:
                    if d.strftime("%Y-%m") == m:
                        jobs.append(("klines", sym, f"{BASE}/daily/klines/{sym}/5m/{sym}-5m-{d.isoformat()}.zip"))
            else:
                jobs.append(("klines", sym, f"{BASE}/monthly/klines/{sym}/5m/{sym}-5m-{m}.zip"))
            jobs.append(("funding", sym, f"{BASE}/monthly/fundingRate/{sym}/{sym}-fundingRate-{m}.zip"))
    print(f"{len(jobs)} files to fetch ({START} to {END})", flush=True)
    missing = []
    done = 0

    def work(job):
        kind, sym, url = job
        return kind, sym, url, fetch(url)

    with ThreadPoolExecutor(max_workers=8) as pool:
        for kind, sym, url, blob in pool.map(work, jobs):
            done += 1
            if blob is None:
                missing.append(url.rsplit("/", 1)[1])
                continue
            rows = rows_of(blob)
            with db:
                if kind == "metrics":
                    db.executemany("INSERT OR REPLACE INTO metrics VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                   [(sym[:-4], ms(r[0]), *(float(x) if x else None for x in r[2:8])) for r in rows])
                elif kind == "klines":
                    db.executemany("INSERT OR REPLACE INTO klines5m VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                   [(sym[:-4], int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]),
                                     float(r[7]), int(r[8]), float(r[9]), float(r[10])) for r in rows])
                else:
                    db.executemany("INSERT OR REPLACE INTO funding VALUES (?, ?, ?)",
                                   [(sym[:-4], int(r[0]), float(r[-1])) for r in rows])
            if done % 500 == 0:
                print(f"  {done}/{len(jobs)} ({time.monotonic() - t0:.0f} s)", flush=True)
    print(f"done in {time.monotonic() - t0:.0f} s; {len(missing)} files not on the server", flush=True)
    for kind_prefix in ("metrics", "5m", "fundingRate"):
        miss = [m for m in missing if kind_prefix in m]
        if miss:
            print(f"  missing {kind_prefix}: {len(miss)}, e.g. {', '.join(miss[:6])}")
    for table, col in (("metrics", "time"), ("klines5m", "open_time"), ("funding", "time")):
        for sym, n, a, b in db.execute(f"SELECT symbol, COUNT(*), MIN({col}), MAX({col}) FROM {table} GROUP BY symbol"):
            print(f"  {table:9} {sym}: {n:,} rows, {time.strftime('%Y-%m-%d %H:%M', time.gmtime(a / 1000))} .."
                  f" {time.strftime('%Y-%m-%d %H:%M', time.gmtime(b / 1000))}")
    db.close()


if __name__ == "__main__":
    main()
