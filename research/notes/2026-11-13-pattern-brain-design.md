# 2026-11-13: the agent's own chart reading ("pattern brain"), design proposal

**Built 2026-11-13** (the user: "pattern brain bhi banado"). The evidence is in
research/notes/2026-11-13-smc-patterns-plan.md (results section). What was built is at the end of this note.

## Why

The user, 11-13: "the agent depends only on indicators; it has no logic of its own that finds chart patterns and candle
formations and builds a setup. I want that in the agent." They also said: an idea that fails a backtest should not be
thrown away, because the market's mood changes.

## What the agent already has

- **Indicator values** read from TradingView: Q-Trend, Klinger, the Trendline breakout, Squeeze, and more.
- **Its own chart-pattern code**, setups/chart_patterns.py: 16 patterns (double, triple and head-and-shoulders tops and
  bottoms, rectangles, triangles, wedges, flags), computed from its own candles on 4h. A breakout in the trade's
  direction is a tier-A reason (3% risk).
- **Its own records:** the 4h/1h CRT and the market flow on every trade.

## What the brain would add

### 1. Chart reading

The agent computes this from its own candles (Binance, already in the journal: 1m to 15m, 1h, 4h and 1d). No TradingView
script is needed, because the SMC port equals the user's TradingView values (17,917/17,917). It runs on every closed
candle:
- **SMC:** trend, BOS/CHoCH, order blocks, FVGs, equal highs/lows, premium/discount, swept liquidity.
- **Candle formations:** about 40.
- **Chart patterns:** 16, at three frame sizes.
- **Structure patterns:** Quasimodo, swing failure.

### 2. Chart notes

On the dashboard, per coin, the agent writes down what it sees right now. For example: "4h: inside a bullish order
block, in discount, equal lows swept 2 candles ago. 15m: bullish engulfing + swing failure."

### 3. Setup library

- Every setup (higher-timeframe location x lower-timeframe trigger) is written down when it forms, as a paper
  (counterfactual) trade with the fixed trade rule. No money.
- This includes the setups that failed the backtest. Nothing is deleted.

### 4. Scoreboard

- Per setup: the last 12 months, each year, and forward since the start of recording.
- It is backfilled from 4 years of history.

### 5. Trading

- v4 stays the demo strategy.
- **Shadow book:** a library setup moves there only if it passes the agreed rule (robust in both halves and better than
  both chance checks), or if the quarterly selector passes its walk-forward test.
- **Demo:** only with the user's yes.

## Cost on the VPS

- The 3 vCPU are the limit. The reading should run incrementally, on the newest candles only, after the agent's own
  cycle, at a lower priority.
- A 4-year backfill is a one-time job at idle priority.

## What the 11-13 evidence means for it

- **No pattern setup is good enough to trade yet.** Both studies fail their chance checks: SMC mining 4 passes vs 3 by
  chance; SMC location + patterns 57 robust vs 56/57.
- **So the brain would start as eyes and memory, not as a trader:** the chart reading, the chart notes, the setup library
  and the forward scoreboard.
- **Picking setups by their last 12 months lost badly in the walk-forward.** The scoreboard must not trade by itself;
  a setup moves only through the fixed rule and the user's yes.
- **What is worth checking forward first:**
  - a 4h liquidity sweep before a 15m pattern
  - bearish 15m CHoCH at a 4h key level
  - bearish 4h SFP
  - OTE on a 15m leg

## What was built (2026-11-13)

**Code:** src/tradeagent/brain/ (tests: tests/test_brain.py, plus a dashboard test).

| File | Job |
|---|---|
| smc.py | The LuxAlgo SMC port, copied from research/tools/smc_port.py (a test checks that both give the same values) |
| formations.py | About 60 candle formations (copied from patterns_test.py / patterns_more.py) |
| patterns.py | Chart patterns at pivot sizes 3/5/8, swing failure, Quasimodo, CHoCH, OTE, and patterns still forming (notes only) |
| methods.py | RSI/stochastic, RSI divergence, volume profile, moon, Renko, Elliott (the video's rules), harmonics (from research/tools/methods_lib.py) |
| frames.py | 15m candles from the journal; 1h/4h/1d built from them; 1m candles for fills |
| library.py | The setups: trigger x place x stop rule x side, on the pairs 4h>15m, 1h>15m, 4h>1h, 1d>4h |
| trades.py | Paper trades: v4's fill rule and costs, 1.5R, 72 h (96 h on 4h), mirror and time-shifted chance copies |
| reading.py | The chart reading and the notes in plain sentences |
| scores.py | The scoreboard: halves, last 12 months, years, forward, chance, categories, research marks |
| runner.py | `step` (after each agent cycle) and `backfill` (once, history from 2022-10) |
| store.py | Its own database, data/brain.db; the journal is only read |

**Running:**
- The agent starts `tradeagent brain step` after each cycle, in its own process at idle priority (skipped while the last
  one still runs). A step takes about 5-9 s.
- `tradeagent brain backfill` builds the history once, `tradeagent brain notes` prints the notes.
- The dashboard has a Brain page: chart reading, setups seen, scoreboard, how it works.

**Answer to "only on 4h?":** the brain reads every timeframe. Triggers are on 15m, 1h and 4h; the places come from 4h, 1h
and 1d; the notes cover 15m, 1h, 4h and 1d. v4's tier A still uses the 4h chart breakout only, because that is what
helped v4's trades in the 10-24 research.
