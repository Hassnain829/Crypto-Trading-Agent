# 2026-11-18 (2): how often Q-Trend is right, the odds of a signal, what the shadow proved, and the new data the user wants

The user (11-18, after the first answer of the day):
- Fixing the strategy or the risk is not enough. The agent should understand the market like a professional, trade the right way at the right time in high volatility, and learn from its trades. What has it learned since August, and what proved good in the shadow?
- It should read whales and the order book (in backtests too), calculate liquidations (the heatmap: which ones are near and which can be grabbed), use funding and open interest, see market cap, circulating supply and 24 h volume, and the S&P 500, with free resources. TradingView has more than charts.
- Higher-timeframe volume should make lower-timeframe setups more accurate.
- **The important one:** not fit for live while it follows one buy/sell indicator with its eyes closed. Have we counted how many of its signals were right and wrong? Is there a probability that a signal works, and how often did such signals hit before?

Read-only analysis; the agent is unchanged.

## 1. How often Q-Trend is right (research/tools/signal_report.py, signal_odds.py)

**The agent's own TradingView signals since 08-10** (XRP/SOL/ETH 15m, replayed v4 to 10-24, then live):

| Group | Signals | Won (R > 0) | R a trade |
|---|---|---|---|
| Every Q-Trend arrow, traded at once (no costs) | 566 | 42.0% | +0.022 |
| Arrows Klinger + candle did not confirm | 44 | 25.0% | -0.389 |
| Arrows with a stop under 1.5% | 378 | 37.1% | -0.082 |
| **Taken by v4's rules** | 173 (153 closed) | **54.2%** | **+0.322** (+49.3R) |
| Taken, tier A | 53 | 60.0% | +0.509 |
| Taken, tier B | 120 | 51.9% | +0.245 |
| Skipped by the 1.5% minimum stop | 332 | 33.1% | -0.246 (-68.5R) |
| Skipped by BTC against | 9 | 33.3% | -0.353 |

**4 years, 2022-10..2026-10** (Python copies of the indicators, fastbt):

| Group | Signals | Won | Target hit | R a trade |
|---|---|---|---|---|
| Every arrow at once (costs) | 7,410 | 42.1% | 40.0% | -0.025 |
| Confirmed by Klinger + candle | 6,564 | 41.6% | 39.4% | -0.023 |
| Skipped by a filter | 3,519 | 40.0% | 39.5% | -0.078 |
| **Taken by v4** | 3,045 | **43.4%** | 39.2% | **+0.041** |

A 1.5R target breaks even at 40% won before costs and about 42% after them.

- **The arrow alone is a coin flip after costs.** v4's confirmation and filters are what make the small 4-year edge, and the large recent one.
- **The agent does not follow the arrow blindly.** It took 31% of the arrows since 08-10.

**The odds of one signal (signal_odds.py part 3).** A probability per signal from all the measurable groups:
- the groups: coin, side, stop size, BTC 12 h move, last 1h/4h candle volume vs its 20 before, the 15m trigger volume, 24 h volatility vs 30 days, and the UTC session
- the method: a logistic model fitted on one half and scored on the other
- the result: AUC 0.498 and 0.512, no skill. Forecasts of 33% and of 56% both won about 42%.
- Earlier tries: the derivatives ML grade 0.50-0.53 (11-08), ML 0.55, Kronos fails (11-18).

**The user's volume idea:**
- H1: after a high-volume 1h candle (> 1.5x) +0.177R vs -0.030R low.
- H2: +0.018R vs +0.063R. The 4h candle behaves the same way.
- It does not hold over time.

**Other groups over 4 years:**
- Consistent in both halves:
  - shorts +0.095/+0.098R vs longs -0.016/-0.023R; but forward since Aug, longs did better (+0.376R vs +0.278R)
  - BTC's 12 h move with the trade +0.185/+0.081R vs flat -0.033/-0.007R; already tier A
- Not consistent: volatility third, session, stop size and the 15m trigger volume flip between the halves.

## 2. What the shadow proved since August

**Proven, in 4 years and forward:**
- the 1.5% minimum stop
- the Klinger + candle confirmation
- tier A (60% vs 52% won since 08-10)
- the BTC-against skip
- the opposite skip (-5.42R avoided since v4)

**Challengers since 10-24 (taken, closed):**

| Variant | Trades | Won | R a trade |
|---|---|---|---|
| baseline v4 | 35 | 49% | +0.240 |
| news_filters | 24 | 67% | +0.733 |
| no_dip | 35 | 49% | +0.145 |
| no_btc_skip | 41 | 44% | +0.080 |
| short_strong_sell | 14 | 43% | -0.055 |

- **news_filters** (skip when Fear & Greed is outside 20-80, or after a 2% BTC shock) is the only challenger well ahead.
- The baseline's own trades agree: Fear & Greed under 25 gave 15 trades at -0.108R, over 75 gave 2 at -1.043R, and 25-75 gave 136 at +0.390R.
- It needs more trades. Over 4 years the evidence was moderate (about 77% bootstrap confidence).

**Forward splits (small samples), on the baseline's 153 taken trades since 08-10:**
- OI up more than 1% in 4 h: 19 trades, +0.482R, vs +0.300R
- taker flow 1h with the trade: 13, +0.526R; against: 6, -0.672R (11-08 on 4 years: no edge)
- 1h/4h trend agreement: no advantage
- squeeze fired: worse (23, +0.041R vs 15, +0.472R)
- CRT and RSI divergence: too few

## 3. The new data: what exists for free, what was tested

| Data | In the agent / tested | Free history |
|---|---|---|
| Open interest | tier A since 10-19; 4 years as a feature: no edge alone | Binance 5m metrics since 2021-12 (have it) |
| Funding, long/short ratios (top traders), taker flow | recorded on every trade since 11-08; 4 years: AUC 0.44-0.54 | have it |
| Volume, higher timeframes | tested today: flips between halves | have it |
| **Order book depth** | **not tested** | Binance bookDepth: cumulative depth at ±1..5% every ~30 s since 2023-01 for XRP/SOL/ETH (~0.3-0.5 MB a day a coin). Some days are broken (2025-11-17: bid side flat at $0.42M), so it needs cleaning. |
| **Quarter-hour order flow** | **not tested** | taker-buy volume in Binance 1m klines (data.binance.vision), ~300 MB for 4 years. Kim and Hansen (arXiv 2607.09426, Binance perps): order imbalance at the quarter-hour opening predicts returns over 4-12 h. |
| **Whale trades** (large single trades) | **not tested** | aggTrades history is free but tens of GB, so record forward |
| **Liquidations, real** | **not tested** | no free Binance history (no UM liquidationSnapshot). Coinalyze free API (key needed, 40 calls/min) keeps only 1,500-2,000 intraday points (1h about 2-3 months; 4h about 10 months) and all daily data. CoinGlass history and heatmaps are paid. Live: the Binance forceOrder stream, free. |
| **Liquidation heatmap** | **not tested** (sweeps, pools and liquidity targets failed 10-19 and 11-10) | it is a model (OI + assumed leverage), so it can be rebuilt from our 4 years of 5m OI |
| Market cap, supply | not useful at 15m-72h | supply barely moves in days, so market cap moves with price |
| **BTC.D, USDT.D, TOTAL** | **not tested** | TradingView CRYPTOCAP symbols, CoinGecko daily |
| **S&P 500, Nasdaq, DXY, VIX** | **not tested** | daily for years (FRED, stooq), hourly ~2 years (Yahoo), TradingView |
| **Economic calendar** (CPI, FOMC, NFP) | **not tested** | official release dates |

**Web evidence:**
- Book imbalance predicts Binance perp moves at seconds to a minute (arXiv 2602.00776; practitioner reports, IC 0.01-0.05).
- Evidence at hours is thin, except the quarter-hour paper.

## Offered (each needs the user's yes)

- **B. Research with new free data, pre-registered.** Each must be better in both halves and on each coin, then pass the account test; nothing enters the agent without the user's yes.
  1. Quarter-hour order flow from 1m klines.
  2. Order book depth imbalance (bookDepth 2023-01..now, cleaned).
  3. Liquidations: our own liquidation-level map from 5m OI; Coinalyze 4h/daily history if the user makes a free key.
  4. Macro and market: S&P 500/Nasdaq/DXY/VIX, the economic calendar, BTC.D/USDT.D/TOTAL.
  - Downloads are throttled; all work runs at Idle priority between cycles.
- **C. Forward recording** of what has no free history (a code change and a restart): the live liquidation stream, large trades, and an order book snapshot at every signal. The brain's scoreboard judges them after about 3 months.
- **A. A signal card** (display only): for each signal, how often similar signals won since Aug and over 4 years, with n.
- **Live:** stays off (the user's call); agreed.
