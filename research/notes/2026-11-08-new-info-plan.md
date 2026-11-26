# 2026-11-08 (part 3): new information, market regimes, ML grading, and an indicator tournament (plan, written before the results)

The user approved (2026-11-08):
1. Binance's public derivatives data:
   - open interest
   - long/short ratios
   - the taker buy/sell flow
2. Different play for different market states:
   - trend pullbacks
   - standing aside in tight ranges
   - the post-crash bounce
3. ML grading of each signal with the new data
4. The pass rules fixed before the results
5. Indicators: "find them yourself and see which one could beat ours". Nothing in the agent changes; whatever passes
   goes to the shadow book first, then to the demo only with the user's yes.

Why: a new v4 trade's success is barely predictable from today's information (out-of-sample AUC 0.55-0.56,
research/notes/2026-11-08-audit-and-scalp.md). Only new information can make decisions better.

## Data

- **Binance data.binance.vision, USDT-M futures, XRP/SOL/ETH/BTC:**
  - daily metrics files, 5m from 2021-12: open interest, top-trader and global long/short ratios, the taker buy/sell
    volume ratio
  - monthly 5m klines (with the taker buy volume)
  - monthly funding rates
  - Stored in data/research/deriv/deriv.db.
- **Candles:** the 4-year research journal (2022-09 to 2026-10-20), then the live journal to now.
- **No look-ahead:** a value counts at a decision only when its 5m period ended at least 5 minutes before the decision.

## Tools

- research/tools/binance_history.py: the download.
- research/tools/fastbt.py: a fast research copy of v4's rules. It must reproduce the agent engine's 4-year v4 trades
  before it is used:
  - 15m trigger
  - Klinger and candle confirmation within 3 candles
  - order at the next 1m open
  - 10-candle swing stop and the 1.5% minimum
  - BTC 12 h skip
  - 5m dip within 60 minutes and the limit fill
  - target 1.5R of the swing from the order price
  - the tracker's exits and costs
- The account is the agent's AccountEngine at the user's rules, from $150.
- Halves: 2022-10 to 2024-09 and 2024-10 to now. "Since Aug" = 2026-08-01 to now, on the same Python pipeline.

## Stage 1: derivatives information as a grade on v4's signals

Features at the decision:
- the coin's open-interest change over 1, 4 and 24 h, and its 30-day z-score
- funding (the last settled rate)
- top-trader position and account long/short ratios, and the global account ratio, each with its 4 h change
- the taker buy/sell ratio over 1 h and 4 h
- the 5m-klines buy share (CVD) over 1 h and 4 h
- the same for BTC
- each expressed in the trade's direction where that has a meaning

Reported: R a trade by quintile in both halves, and the AUC of each feature for "target reached".

## Stage 2: market states

**2a. Trend pullback** (a new source of trades):
- A 1h trend: the close is beyond the 1h EMA 50, and EMA 20 is beyond EMA 50, in the same direction.
- The pullback: a 15m candle touches the 1h EMA 20, then the next 15m candle closes in the trend's direction.
- Entry at the next 1m open; stop at the 10-candle 15m swing (1.5% minimum); target 1.5R.
- One open trade a coin, 72 h at most.

**2b. Tight range, stand aside** (a filter on v4): skip a signal when the coin's 24 h efficiency ratio is below 0.2.
The ratio is the net move divided by the sum of 15m moves.

**2c. Post-crash bounce** (a new source of trades):
- After a closed BTC 1h candle of -2% or worse, buy each coin at the next 1m open.
- Stop below its lowest low of the last 2 hours, at least 1.5% and at most 5% away.
- Target 1.5R, a market exit after 12 h.
- One entry a coin a shock.

## Stage 3: ML grading

- Gradient boosting (scikit-learn, in a separate venv in the scratchpad; the agent's .venv is untouched).
- Inputs: the Stage 1 features plus price and volatility context, BTC context, hour and tier.
- Output: "target reached" for v4's signals.
- Walk-forward: train on one half, score the other.
- Use: skip the lowest 30%, or risk 1.5x on the top 30% (both tried).

## Stage 4: indicator tournament (Q-Trend replaced, everything else in v4 the same)

Triggers (open-source formulas, closed 15m candles only, so nothing repaints):
- Q-Trend (reference)
- Supertrend 10/3
- UT Bot 1/10
- Range Filter (DonovanWall 100/3)
- SSL Channel 10
- HalfTrend 2/2
- Chandelier Exit 22/3
- Hull MA 55 direction
- MACD 12/26/9 cross
- EMA 9/21 cross
- Donchian 20 breakout
- Parabolic SAR 0.02/0.2
- WaveTrend 10/21 cross
- Squeeze Momentum zero cross
- Zero Lag Trend (AlgoAlpha 70/1.2)
- Ichimoku TK cross 9/26
- Heikin-Ashi colour flip
- KAMA 10/2/30 direction
- RSI 14 crossing 50

## Pass rules (fixed now)

- **Grading (stages 1 and 3):**
  - out-of-sample AUC of at least 0.58 in both halves
  - with the grade, R a trade above v4's in both halves
  - the 4-year account higher with a drawdown at most 5 points deeper
  - both halves higher
  - since Aug not lower
- **A new trade source (2a, 2c):**
  - at least 100 trades over 4 years
  - at least +0.05R a trade after costs in both halves
  - positive since Aug
  - next to v4 in one account: the 4-year account and both halves higher, the drawdown at most 5 points deeper
- **A filter (2b):** R a trade and the account higher in both halves, and since Aug not lower.
- **An indicator:**
  - R a trade above Q-Trend's in both halves
  - the 4-year account higher with the drawdown at most 5 points deeper
  - since Aug not lower
  - its two neighbouring settings also beat Q-Trend over 4 years
  - With about 18 candidates, the best one looks good by luck alone, so a winner goes to the shadow book before
    anything else.

## Results (written after the run)

Tools:
- binance_history.py: data/research/deriv/deriv.db holds 519k 5m metric rows per coin (99.97%), the 5m klines and the
  funding.
- fastbt.py: validated 7606/7606 setups, and 6576/6576 closed trades with the same entry, exit and R as the engine.
- indicator_tournament.py and tournament_indicators.py
- deriv_grade.py (in the scratch venv)
- regime_playbooks.py

Outputs: data/research/indicator_tournament.txt, deriv_grade.txt, regime_playbooks.txt.

**Checks:**
- The downloaded 5m klines equal the live journal's (about 1% of the live ones lack the last second's trades: a tick on
  the close).
- Funding is identical.
- The tournament's Python Q-Trend and Klinger equal the engine's 4-year input on 100.0000% of bars.

**Nothing passes.**

### Stage 4: indicator tournament (Q-Trend replaced, everything else v4; 2022-10 to now; accounts at a flat 2%)

| trigger | trades | R a trade | 2022-24 | 2024-now | since Aug | account all / 22-24 / 24-now |
|---|---|---|---|---|---|---|
| **Q-Trend (now)** | 3,063 | **+0.042** | +0.042 | +0.042 | +0.337 | **$1,248** (DD 58%) / $397 / $473 |
| Supertrend 10/3 | 3,968 | +0.029 | +0.029 | +0.029 | +0.108 | $245 / $145 / $253 |
| Donchian 20 | 3,521 | +0.024 | +0.010 | +0.034 | +0.167 | $122 |
| Ichimoku TK | 4,607 | +0.017 | +0.025 | +0.009 | +0.124 | $40 |
| MACD cross | 6,191 | +0.016 | +0.022 | +0.012 | +0.190 | $137 |
| Chandelier Exit | 4,805 | +0.016 | -0.012 | +0.038 | +0.099 | $161 |
| EMA 9/21 | 4,679 | +0.013 | +0.048 | -0.018 | +0.135 | $50 |
| SSL Channel | 6,004 | +0.009 | | | | $169 |
| UT Bot | 6,887 | +0.007 | | | | $16 |
| Range Filter | 5,201 | +0.007 | | | | $23 |
| Squeeze cross | 4,979 | +0.002 | | | | $14 |
| RSI 50 | 6,623 | -0.000 | | | | $12 |
| Parabolic SAR | 6,284 | -0.003 | | | | $15 |
| WaveTrend | 7,331 | -0.003 | | | | $15 |
| Heikin-Ashi | 10,368 | -0.004 | | | | $15 |
| HalfTrend | 5,406 | -0.010 | | | | $11 |
| Hull MA 55 | 4,861 | -0.013 | | | | $8 |
| KAMA | 7,284 | -0.016 | | | | $5 |
| Zero Lag | 4,072 | -0.026 | | | | $14 |

- **Q-Trend is the best of the 19, and no trigger passes even the first three checks.** The faster ones trade more
  and lose more.
- Since Aug a few (MACD $339, Chandelier / Zero Lag $306) were at or slightly above Q-Trend's $304, and all of them lose
  over 4 years.
- **Limit:** v4's framework (Klinger and candle confirmation, the swing stop with the 1.5% minimum, the dip, the 1.5R
  target) was built around Q-Trend. The test answers "which indicator in our agent", not "which indicator in its own
  best system".

### Stage 1: derivatives information, each feature alone (3,063 v4 trades; AUC for "target reached")

- **Every feature is between 0.44 and 0.54 in both halves.** The most consistent:
  - the 4 h taker flow with the trade: 0.538 / 0.526, and the top quintile +0.31R / +0.13R
  - funding with the trade (crowded = worse): 0.444 / 0.466
  - top-trader account positioning with the trade (contrarian): 0.463 / 0.473
- Real but tiny.

### Stage 3: ML grading (gradient boosting, fixed settings, walk-forward)

- **Out-of-sample AUC: 2022-24 0.502, 2024-now 0.533.** The plan needs 0.58 in both, so it fails.
- **Skipping the lowest 30%:**
  - 2022-24: worse (+0.022R kept; the skipped made +0.104R)
  - 2024-now: better (+0.088R vs +0.042R)
  - accounts: $914 vs $1,248 over 4 years, $197 vs $397 and $696 vs $473 by half, $266 vs $304 since Aug
- **On the agent's TradingView trades since Aug** (trained before Aug): AUC 0.631, kept +0.394R vs skipped +0.197R. The
  account is still lower ($276 vs $345): fewer trades and the skipped ones were positive. The strong recent regime
  again.

### Stage 2: market states

- **2b, efficiency ratio under 0.2, skip:** 93% of v4's signals fall under 0.2.
  - The 7% kept made +0.185R a trade (+0.067 / +0.295 by half, PF 1.36), but the account falls ($311 vs $1,248)
    because the rest still make +0.031R.
  - So it fails. Trending conditions are better per trade but too rare to trade alone (a sizing idea for the forward
    record, found here and not proven).
- **2a, trend pullback:** 1,857 trades at -0.068R (-0.074 / -0.062 by half, since Aug -0.206). Next to v4 the account
  is $385 vs $1,248. Fails.
- **2c, post-crash bounce:** 429 trades at -0.095R (-0.160 / -0.019 by half, since Aug -0.667). Next to v4 the account
  is $540 vs $1,248. Fails. The average bounce after a BTC -2% hour does not survive stops, a 12 h exit and costs.

## Conclusion

- **No new information, play or indicator beats v4 on 4 years in both halves.** Q-Trend is the best trigger of the 19
  tested in v4's framework.
- **The derivatives data holds only weak information for 15m trades** (AUC at most about 0.55). The ML grade fails the
  walk-forward.
- **The recent months (since Aug) flatter almost every version**, so they cannot pick one.
- **Worth keeping forward, as records only:**
  - the 24 h efficiency ratio
  - the 4 h taker flow
  - funding and top-trader positioning
  - Storing them on each trade costs nothing and lets a larger forward sample decide.
- The daily trend engine (2026-10-29) is still the only tested addition that adds money in every window.

## Follow-up the same day: which indicator should confirm, and how each chart study performs

**Built and deployed (approved by the user):** every trade now records `context_json.market_flow`, from data known at
the decision. No decision uses it; a few months of forward trades will show whether the small effects are real. The
values:
- the 24 h efficiency ratio
- the 1 h and 4 h taker buy/sell ratio
- the top-trader account and position long/short ratios and the global account ratio, now and 4 h before
- the last funding rate

Details:
- Binance's 5m statistics are synced into the table `market_flow` (migration 17).
- The timestamps: taker periods are stamped at their start; the long/short snapshots at the moment taken (the archive
  files stamp those 5 minutes earlier).
- Checks: 218 tests pass; the live client's values equal the research archive's 200/200; the agent restarted between
  cycles at 17:19 UTC and its first cycle was fine.

**The studies on the AGENT charts:** 6 different indicators on 8 charts, 36 instances.

| study | where | role in v4 | evidence |
|---|---|---|---|
| Q-Trend | 15m (also 5m, 1h, 4h) | the trigger | best of 19 triggers (+0.042R a trade on 4 years) |
| Klinger | 15m (also 5m, 1h, 4h) | the confirmation | see below: the weakest confirmation on 4 years, the best since Aug |
| Dynamic Trendline Breakout [RFX] | 15m | tier A (3% risk) | agent's trades since Aug: Trendline reason 11 trades +0.556R vs +0.324R; tier A 38 trades +0.573R vs B 100 +0.255R |
| Squeeze Momentum | 15m, 5m | recorded only | since Aug 10 trades +0.008R vs +0.369R; 4 years +0.057R vs +0.024R |
| Zero Lag Trend Signals | 15m, 5m, 1h, 4h | recorded only | every HTF / Zero Lag filter failed (lessons 10-28 / 10-30) |
| ATP MACD Signal System | 5m | not used | macd_trend rejected (+0.233R vs +0.264R) |

The 5m charts are read every 5 minutes, but no running variant uses them. The dip entry uses Binance's 5m candles.

**Confirmation tournament** (research/tools/confirm_tournament.py; Klinger's slot replaced, everything else v4,
2022-10 to now, accounts at a flat 2%):

| confirmation | trades | R a trade | 2022-24 | 2024-now | since Aug | account all / 22-24 / 24-now / since Aug |
|---|---|---|---|---|---|---|
| Chaikin Money Flow 20 | 2,809 | +0.053 | +0.045 | +0.059 | +0.234 | $1,476 (DD 48%) / $432 / $513 / $235 |
| taker buying (1 h) | 2,814 | +0.053 | +0.031 | +0.070 | +0.297 | $1,046 (DD 69%) |
| no confirmation | 3,224 | +0.053 | +0.043 | +0.061 | +0.247 | $1,823 (DD 59%) / $341 / $803 / $257 |
| MFI 14 vs 50 | 3,089 | +0.051 | +0.037 | +0.062 | +0.338 | $3,120 (DD 55%) / $399 / $1,176 / $295 |
| MACD histogram | 3,118 | +0.048 | +0.035 | +0.058 | +0.303 | $1,790 |
| Squeeze momentum | 3,115 | +0.048 | +0.038 | +0.055 | +0.282 | $1,977 |
| candle only | 3,119 | +0.047 | +0.034 | +0.058 | +0.303 | $1,755 |
| RSI 14 vs 50 | 3,120 | +0.047 | +0.033 | +0.057 | +0.302 | $1,717 |
| OBV vs EMA 20 | 3,037 | +0.045 | +0.030 | +0.056 | +0.310 | $1,200 |
| **Klinger (v4 now)** | 3,063 | **+0.042** | +0.042 | +0.042 | **+0.337** | $1,248 (DD 58%) / $397 / $473 / **$304** |

- **None passes the fixed rule.** CMF and "no confirmation" are better in both halves and in the 4-year account, but
  lower since Aug; MFI has the best account ($3,120) but is weaker in 2022-24.
- **On 4 years Klinger is the weakest of the 11, even below no confirmation.** Only since Aug is it the best. The
  earlier "keep Klinger" lesson (2026-10-19) came from about 100 days on the old baseline.
- **Next step, if the user agrees:** a shadow challenger without the Klinger check. It needs no chart change; the
  learning loop decides it on forward trades. CMF or MFI would need a study on the 15m charts (Squeeze or Zero Lag's
  slot, both unused) and engine support.
