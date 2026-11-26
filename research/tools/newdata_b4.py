r"""B4: macro and market (research/notes/2026-11-18-new-data-plan.md, pre-registered). v4's taken trades 2022-10..2026-10,
halves split 2024-10-01. Daily values are the last ones dated before the trade's UTC day. Read-only; Idle priority.

- B4a: the S&P 500 above its 50-day average (risk-on); "agrees" = a long in risk-on or a short in risk-off.
- B4b: the S&P 500's previous-day return agrees with the trade.
- B4c: the dollar index (DXY) falling over 20 days agrees with longs, rising with shorts.
- B4d: VIX >= 25 against below.
- B4e: the order within 24 h before or 12 h after a US CPI, FOMC or jobs (NFP) release.
- B4f1: the coin's 7-day return minus BTC's, the trade's way.
- B4f2: total stablecoin supply growth over 30 days (DefiLlama): positive agrees with longs, negative with shorts.

Data: newdata_download.py macro (Yahoo daily closes, DefiLlama); release dates from the official pages
(federalreserve.gov fomccalendars.htm; bls.gov news-release archives cpi.htm and empsit.htm), fetched 2026-11-18.
CPI and jobs come out at 08:30 New York time, the FOMC statement at 14:00.

    .venv\Scripts\python research\tools\newdata_b4.py      (data/research/newdata_b4.txt)
"""
from __future__ import annotations

import bisect
import ctypes
import datetime as dt
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fastbt as fb  # noqa: E402
import newdata_common as nc  # noqa: E402

NY = ZoneInfo("America/New_York")
FOMC = """2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14 2023-02-01 2023-03-22
2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13 2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31
2024-09-18 2024-11-07 2024-12-18 2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-08-22 2025-09-17 2025-10-29
2025-12-10 2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09""".split()
CPI = """2022-01-12 2022-02-10 2022-03-10 2022-04-12 2022-05-11 2022-06-10 2022-07-13 2022-08-10 2022-09-13 2022-10-13
2022-11-10 2022-12-13 2023-01-12 2023-02-14 2023-03-14 2023-04-12 2023-05-10 2023-06-13 2023-07-12 2023-08-10 2023-09-13
2023-10-12 2023-11-14 2023-12-12 2024-01-11 2024-02-13 2024-03-12 2024-04-10 2024-05-15 2024-06-12 2024-07-11 2024-08-14
2024-09-11 2024-10-10 2024-11-13 2024-12-11 2025-01-15 2025-02-12 2025-03-12 2025-04-10 2025-05-13 2025-06-11 2025-07-15
2025-08-12 2025-09-11 2025-10-24 2025-12-18 2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 2026-06-10 2026-07-14
2026-08-12 2026-09-11 2026-10-14 2026-11-10""".split()
NFP = """2022-02-04 2022-03-04 2022-04-01 2022-05-06 2022-06-03 2022-07-08 2022-08-05 2022-09-02 2022-10-07 2022-11-04
2022-12-02 2023-01-06 2023-02-03 2023-03-10 2023-04-07 2023-05-05 2023-06-02 2023-07-07 2023-08-04 2023-09-01 2023-10-06
2023-11-03 2023-12-08 2024-01-05 2024-02-02 2024-03-08 2024-04-05 2024-05-03 2024-06-07 2024-07-05 2024-08-02 2024-09-06
2024-10-04 2024-11-01 2024-12-06 2025-01-10 2025-02-07 2025-03-07 2025-04-04 2025-05-02 2025-06-06 2025-07-03 2025-08-01
2025-09-05 2025-11-20 2025-12-16 2026-01-09 2026-02-11 2026-03-06 2026-04-03 2026-05-08 2026-06-05 2026-07-02 2026-08-07
2026-09-04 2026-10-02 2026-11-06""".split()


def at_ny(day: str, hour: int, minute: int) -> int:
    y, m, d = map(int, day.split("-"))
    return int(dt.datetime(y, m, d, hour, minute, tzinfo=NY).timestamp() * 1000)


def series(name: str) -> tuple[list[str], np.ndarray]:
    rows = nc.ro().execute("SELECT day, value FROM macro WHERE series = ? ORDER BY day", (name,)).fetchall()
    return [r[0] for r in rows], np.array([r[1] for r in rows], dtype=float)


def before(days: list[str], day: str) -> int:
    """Index of the last value dated before `day` (-1 when none)."""
    return bisect.bisect_left(days, day) - 1


def main() -> None:
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)
    t0 = time.monotonic()
    trades = nc.v4_trades()
    lines = ["B4: macro and market (pre-registered, research/notes/2026-11-18-new-data-plan.md)", "",
             f"v4's taken trades 2022-10..2026-10: {len(trades)}"]
    spx_d, spx = series("SP500")
    vix_d, vix = series("VIX")
    dxy_d, dxy = series("DXY")
    st_d, st = series("STABLES")
    events = sorted([at_ny(d, 14, 0) for d in FOMC] + [at_ny(d, 8, 30) for d in CPI + NFP])
    btc = fb.load("BTC", "5m", True, "open, close")
    m15 = {c: fb.load(c, "15m", True, "open, close") for c in nc.COINS}

    def close_before(s, t: int) -> float | None:
        k = int(np.searchsorted(s.t, t - s.step, side="right")) - 1  # the last candle closed by t
        return float(s.cols[k, 1]) if k >= 0 else None

    vals: dict[str, list] = {k: [] for k in ("a", "b", "c", "d", "e", "f1", "f2")}
    for tr in trades:
        day = dt.datetime.fromtimestamp(tr["order_time"] / 1000, dt.UTC).date().isoformat()
        s = tr["sign"]
        i = before(spx_d, day)
        if i >= 50:
            risk_on = spx[i] > spx[i - 49:i + 1].mean()
            vals["a"].append(float((risk_on and s > 0) or (not risk_on and s < 0)))
            vals["b"].append(float(np.sign(spx[i] / spx[i - 1] - 1) == s))
        else:
            vals["a"].append(np.nan)
            vals["b"].append(np.nan)
        j = before(dxy_d, day)
        vals["c"].append(float(np.sign(dxy[j - 20] - dxy[j]) == s) if j >= 20 else np.nan)  # falling dollar: longs
        k = before(vix_d, day)
        vals["d"].append(float(vix[k] >= 25) if k >= 0 else np.nan)
        e = bisect.bisect_left(events, tr["order_time"] - 12 * nc.H)
        vals["e"].append(float(e < len(events) and events[e] <= tr["order_time"] + 24 * nc.H))
        c_now, c_then = close_before(m15[tr["coin"]], tr["order_time"]), close_before(m15[tr["coin"]], tr["order_time"] - 168 * nc.H)
        b_now, b_then = close_before(btc, tr["order_time"]), close_before(btc, tr["order_time"] - 168 * nc.H)
        if None in (c_now, c_then, b_now, b_then):
            vals["f1"].append(np.nan)
        else:
            vals["f1"].append(float(s * ((c_now / c_then - 1) - (b_now / b_then - 1)) > 0))
        q = before(st_d, day)
        vals["f2"].append(float(np.sign(st[q] / st[q - 30] - 1) == s) if q >= 30 else np.nan)
    names = {"a": "B4a S&P 500 regime (50-day average) agrees", "b": "B4b S&P 500 previous day agrees",
             "c": "B4c dollar index 20-day move agrees", "d": "B4d VIX >= 25",
             "e": "B4e within 24h before / 12h after CPI, FOMC or NFP",
             "f1": "B4f1 the coin beat BTC over 7 days, the trade's way",
             "f2": "B4f2 stablecoin supply 30-day growth agrees"}
    passes = 0
    for key, name in names.items():
        v = np.array(vals[key])
        ok = ~np.isnan(v)
        sub = [tr for tr, k in zip(trades, ok) if k]
        passes += nc.factor_test(name, sub, v[ok] > 0.5, nc.SPLIT_4Y, lines)
    lines += ["", f"B4: {passes} of {len(names)} checks pass ({time.monotonic() - t0:.0f} s)"]
    text = "\n".join(lines)
    print(text)
    (nc.ROOT / "data" / "research" / "newdata_b4.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
