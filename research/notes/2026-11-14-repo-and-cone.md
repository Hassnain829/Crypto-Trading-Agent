# 2026-11-14: forecast cones ("5-6 directions") and the tradermonty/claude-trading-skills repo

## The user's question

The user (11-14) has seen trading agents that predict the next move "in 5-6 directions" from the current candle and price action. The predictions and probabilities change as each candle changes. They sent three screenshots:
- TrendSpider: auto trendlines, patterns and Fibonacci
- a "SELF-IMPROVING" thumbnail of many simulated paths
- a TradeIQ video frame: an ETHUSDT 1h forecast cone, "7 in 10 inside the outer cone"

They also asked for a review of https://github.com/tradermonty/claude-trading-skills.

## What such tools do

A probabilistic model draws several possible futures (paths). The share of paths going up becomes the "probability", and the fan of paths becomes the cone. Each new candle redraws them, so the numbers move.

The forecast has two parts:
- **The range** (how far the price may go): partly predictable, because volatility clusters.
- **The direction** (which way): the hard part.

Two consequences:
- "Inside the cone" measures the range only.
- With 5-6 paths, each path is worth about 17%, so the probabilities are very coarse.

## The no-AI cone on our coins (research/tools/cone_check.py)

**Method:** journal 1h candles, 2026-06..11-14. The cone is the last 14 days' hourly volatility × √horizon.

**Results:**

| Coin | Next 4h inside ±1σ | Next 24h inside ±1σ | Next 24h inside the 90% cone | "Same way as the last 24h" right |
|---|---|---|---|---|
| XRP | 79.5% | 75.3% | 90.6% | 45.8% |
| SOL | 77.8% | 74.6% | 91.6% | 47.2% |
| ETH | 80.2% | 77.3% | 89.6% | 45.8% |

The 4h direction was right 47.8-48.9% of the time. Windows overlap: about 880 independent at 4h and 145 at 24h.

**Conclusions:**
- A cone with no prediction contains the price 7-8 times in 10, and its 90% cone holds about 90%. "7 in 10 inside the outer cone" therefore needs no AI.
- The naive direction is a coin flip, slightly mean-reverting.
- Judge a forecast tool by:
  - its direction calibration: when it says 70% up, does the price go up about 70% of the time?
  - whether it beats this no-AI cone
- An "inside the cone" rate alone tells nothing about direction.

## The repo: tradermonty/claude-trading-skills

Cloned read-only into the session scratchpad at commit 3bd4b7a (2026-11-13). Nothing from it was run.

**What it is:**
- 74 Claude skills (the skills-index.yaml SSoT) plus workflows and skillsets, MIT licence.
- A "decision-process OS" for part-time US-stock swing traders and long-term investors.
- It needs the FMP, Finviz and Alpaca APIs, mostly for US stocks.

**Its own stance:**
- "The goal of this project is not to predict markets better than everyone else."
- "Process over prediction."
- It is not a signal engine, and not a fully automated bot.

**Validation:** none of the 74 skills is empirically validated (54 not_verified, 11 beta/unknown, 9 not applicable).

**Crypto:** only crypto-regime-analyzer (beta), a 0-100 market-mood score:

| Component | Weight |
|---|---|
| BTC trend | 25% |
| alt breadth | 20% |
| BTC dominance | 15% |
| funding | 15% |
| drawdown/vol | 15% |
| 30-day momentum | 10% |

- Its data is CoinGecko plus Binance funding.
- The author calls its zones "descriptive heuristic bands, not validated allocation rules".
- Our regime tests (BTC slow trend, HMM) failed as filters.

**Ideas worth borrowing:**

1. **residual-edge-analyzer:** split a strategy's returns into the baseline exposure (holding BTC or the coin) and the residual edge, using OLS with Newey-West standard errors, rolling stability and alternate baselines.
   - Our time-shifted chance copies already do this per trade.
   - Use it to judge the daily trend engine against simply holding the coins.
2. **backtest-expert's red-flag checklist:** v4 passes almost every item except "no catastrophic drawdowns (> 50%)". v4's 4-year account backtests reached a DD of about 60%. This is one more reason for an independent second engine and for keeping risk at 2-3%.
3. **strategy-pivot-designer's 8 archetypes:** trend breakout, mean-reversion pullback, earnings drift, volatility contraction, regime carry, rotation momentum, event fade and statistical pairs.
   - For our coins, the untested ones are rotation momentum (move monthly into the strongest coins) and statistical pairs.
   - Rotation fits the daily trend engine (Zarattini et al.: a top-20 monthly rotation).

**Not useful for this agent:** CANSLIM, VCP, dividends, earnings, 13F, Stockbee, options, the 18-month news scenarios, and weekly chart-image analysis.

## Offered to the user (each needs a yes)

1. **The daily trend engine:** a pre-registered test first. It covers the ensemble of lookbacks, the volatility target, 3 vs 10-15 coins, and the monthly rotation. It also checks the residual edge against holding BTC and the coins.
2. **The Kronos test:** a multi-path AI forecast on our coins after June 2024. It measures:
   - the direction hit rate and calibration against 50% and against this no-AI cone
   - its value as a v4 filter
   - If it passes, its cone and probabilities could show on the Brain page as a reading, next to its measured accuracy.
