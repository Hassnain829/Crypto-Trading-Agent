"""Candles for the pattern brain: one coin's 15m candles, the 1h/4h/1d candles built from them, and 1m candles for
fills and exits. The brain reads the agent's own Binance candles from the journal (and, for the history, the research
journal), never TradingView.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tradeagent.brain import smc as smc_port

M1, M15, H, D = 60_000, 900_000, 3_600_000, 86_400_000
STEP = {"15m": M15, "1h": H, "4h": 4 * H, "1d": D}
TIMEFRAMES = ("15m", "1h", "4h", "1d")


@dataclass
class Frame:
    """Closed candles of one timeframe (times are open times, ms), with their SMC values and ATR(14)."""
    tf: str
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    smc: dict = field(default_factory=dict)
    atr: np.ndarray | None = None

    @property
    def step(self) -> int:
        return STEP[self.tf]

    def __len__(self) -> int:
        return len(self.t)

    def tail(self, n: int) -> "Frame":
        """The newest n candles (without SMC values: compute them again on the shorter window)."""
        k = max(0, len(self.t) - n)
        return Frame(self.tf, self.t[k:], self.o[k:], self.h[k:], self.l[k:], self.c[k:], self.v[k:])

    def analyse(self) -> "Frame":
        self.smc = smc_port.compute(self.t, self.o, self.h, self.l, self.c)
        self.atr = atr(self.h, self.l, self.c, 14)
        return self


def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int) -> np.ndarray:
    """ta.atr: Wilder's average of the true range (the first true range is the candle's range)."""
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    out = np.full(len(tr), np.nan)
    if len(tr) < n:
        return out
    s = float(tr[:n].mean())
    out[n - 1] = s
    for i in range(n, len(tr)):
        s = (tr[i] + (n - 1) * s) / n
        out[i] = s
    return out


def aggregate(f15: Frame, tf: str) -> Frame:
    """Complete higher-timeframe candles on the UTC grid from 15m candles (a candle with a missing 15m part is left
    out), as research/tools/smc_tests.aggregate."""
    if not len(f15.t):
        return Frame(tf, np.zeros(0, np.int64), *(np.zeros(0) for _ in range(5)))
    span = STEP[tf]
    key = f15.t // span * span
    starts = np.r_[0, np.nonzero(np.diff(key))[0] + 1]
    ends = np.r_[starts[1:], len(f15.t)]
    hi, lo = np.maximum.reduceat(f15.h, starts), np.minimum.reduceat(f15.l, starts)
    cs = np.r_[0.0, np.cumsum(f15.v)]
    vol = cs[ends] - cs[starts]
    full = (ends - starts == span // M15) & (f15.t[starts] == key[starts])  # unique 15m times: all of them are there
    return Frame(tf, key[starts][full], f15.o[starts][full], hi[full], lo[full], f15.c[ends - 1][full], vol[full])


def frames_from_15m(f15: Frame, keep_15m: int | None = None, keep_1h: int | None = None) -> dict[str, Frame]:
    """15m, 1h, 4h and 1d frames with SMC values. keep_* shortens the 15m / 1h windows (the forward step)."""
    out = {"15m": f15.tail(keep_15m) if keep_15m else f15}
    h1 = aggregate(f15, "1h")
    out["1h"] = h1.tail(keep_1h) if keep_1h else h1
    out["4h"] = aggregate(f15, "4h")
    out["1d"] = aggregate(f15, "1d")
    for f in out.values():
        if len(f) > 1:
            f.analyse()
    return out


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def load_15m(conns: list[tuple[sqlite3.Connection, int, int]], symbol: str) -> Frame:
    """15m candles of a symbol from one or more journals, each for [from, to) (ms)."""
    rows: list = []
    for conn, a, b in conns:
        rows += conn.execute("SELECT open_time, open, high, low, close, volume FROM candles WHERE symbol = ? AND"
                             " timeframe = '15m' AND open_time >= ? AND open_time < ? ORDER BY open_time",
                             (symbol, a, b)).fetchall()
    x = np.array(rows, dtype=float).reshape(-1, 6)
    return Frame("15m", x[:, 0].astype(np.int64), x[:, 1], x[:, 2], x[:, 3], x[:, 4], x[:, 5])


@dataclass
class Tape:
    """1m candles (open, high, low) for fills and exits; times need not be contiguous."""
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray

    @classmethod
    def load(cls, conns: list[tuple[sqlite3.Connection, int, int]], symbol: str) -> "Tape":
        rows: list = []
        for conn, a, b in conns:
            rows += conn.execute("SELECT open_time, open, high, low FROM candles WHERE symbol = ? AND timeframe = '1m'"
                                 " AND open_time >= ? AND open_time < ? ORDER BY open_time", (symbol, a, b)).fetchall()
        x = np.array(rows, dtype=float).reshape(-1, 4)
        return cls(x[:, 0].astype(np.int64), x[:, 1], x[:, 2], x[:, 3])

    def at(self, ms: int) -> int:
        """Index of the first minute at or after ms."""
        return int(np.searchsorted(self.t, ms))

    @property
    def end(self) -> int:
        """The open time after the newest minute."""
        return int(self.t[-1]) + M1 if len(self.t) else 0
