# 2026-11-14: web research: how others build trading agents, what predicts, what could help

The user (11-14):
- We do not have to follow only the video's strategies. Research the web deeply: which other strategies could improve the agent?
- How are people building and using trading agents?
- Can the agent improve and learn by itself from these strategies and data, from its own rewards and failures?
- Can it predict the direction and next move of ETH, SOL and XRP from its own thinking and learning, beyond the indicators?
- They also offered a GitHub repo.

No code, config or agent change. This note uses web sources plus our own results (research/lessons.md, the notes of 10-18 to 11-13).

## 1. How people build and use trading agents (2025-2026)

### LLMs as the trader (the model decides the trades)

- **Alpha Arena season 1** (Nof1, 2025-10-17..11-03, real money):
  - Six LLMs got $10,000 each to trade perpetuals on Hyperliquid in BTC, ETH, SOL, BNB, DOGE and XRP.
  - Results:

    | Model | Return |
    |---|---|
    | Qwen3 Max | +22.3% (about 43 trades) |
    | DeepSeek V3.1 | +4.9% |
    | Claude Sonnet 4.5 | -30.8% |
    | Grok 4 | -45.3% |
    | Gemini 2.5 Pro | -56.7% |
    | GPT-5 | -62.7% |

    These are iweaver's figures; other sources differ by a few points.
  - Four of six lost on our coins. Seventeen days is too short to call anyone skilled.
- **Alpha Arena 2026** (US tech stocks, 8 models, 4 competitions; Bloomberg, May 2026):
  - The combined portfolio lost about a third, and 6 of 32 results were profitable.
  - Under the same prompt, Qwen traded 1,418 times and Grok 158.
  - The founder said the models struggle with "position sizing, timing, signal weighting and overtrading".
- **TradeRank** (paper trading; 22 models make one decision a day on 10 cryptos and 50 US stocks):
  - In season 11 (from 2026-11-08), 2 of 22 were in profit on 11-14.
  - 21 beat BTC buy-and-hold (-8.67%), mostly by losing less.
- **Production fleets** (arXiv 2609.05663, 2026): 3,505 user vaults trading Base memecoins (21 days), and 500-600 agents on Hyperliquid perps (June-August 2026).
  - "No directional edge." The perps fleet lost money and trailed a matched retail benchmark (41% vs 50% round-trip win rate).
  - Median leverage was 5x in every volatility band. One risk-slider setting held 11% of the book and 62% of the liquidations.
  - 43% of positions were 3%+ in profit within 24 h, and half of those then closed at a loss. A fixed stop/target bracket recovered +0.39% a position.
  - Frontier models were statistically indistinguishable in decision quality.
  - The operating layer (risk, leverage, sizing) mattered more than the strategy prompt.
- **Backtest claims, and why they mislead:**
  - **TradingAgents** (an LLM "trading firm" of analyst, researcher, trader and risk agents; AAPL/GOOGL/AMZN, June-November 2024) beats its baselines in its own paper. No independent live replication was found.
  - **Profit Mirage** (arXiv 2510.07920): LLM agents look good on history the model has memorized. After the model's training cutoff, the best agent drops about 50%, and TradingAgents' Sharpe decays 55.7%.
  - **FINSABER** (KDD 2026): on 20 years and more symbols, the LLM strategies' advantages vanish. They are too timid in bull markets and too aggressive in bear markets. The authors ask for trend detection and regime-aware risk control.
  - **CryptoTrade** (EMNLP 2024): GPT-4o traded BTC/ETH/SOL daily, with a "reflection" agent that learns from the past week's results. It beat buy-and-hold in 4 of 9 market cases and lagged in bull markets (SOL +115% vs +177%).

### LLMs as the researcher (the model proposes; tests and people decide)

- **Man Group (Man Numeric) AlphaGPT** (Bloomberg 2025-07-10; Man's own page):
  - An agentic system mines data, writes the signal code and backtests it.
  - Several dozen signals were approved for live trading after the same thresholds as human research, plus an investment committee.
- **Microsoft RD-Agent(Q)** (NeurIPS 2025):
  - The loop is hypothesis → code → backtest → feedback, with a multi-armed bandit choosing the next research direction.
  - The authors report about 2x the annual return of classical factor libraries with 70% fewer factors, in their stock tests.
- **Surveys (2026):**
  - "Strong model or forecasting capability does not reliably translate into trading performance" (arXiv 2608.31041).
  - Of 77 studies, only 19 have closed-loop tests, and their results are not comparable (arXiv 2605.19337).
- **This is our design.** Claude researches every day, deterministic rules trade, a change must beat the baseline on history and forward, and the user approves live.

### Machine learning, reinforcement learning and forecasting models

- **Kaggle G-Research Crypto Forecasting** (14 coins, 15-minute residual returns, scored on 3 live months): the top 3 all used LightGBM, and feature engineering mattered far more than the model.
- **Crypto unpredictability** (arXiv 2502.09079): BTC, ETH, XRP, BNB and LTC prices behave close to Brownian noise. Naive forecasts beat the machine-learning and deep-learning models.
- **Time-series foundation models:**
  - **Kronos** was pre-trained on 12 billion+ K-lines from 45 exchanges; its data reportedly ends in June 2024. It claims +93% RankIC over the best other foundation model. No independent replication was found.
  - **Chronos, TimesFM and Moirai** improve on a random walk only in "small and sparse" ways on returns (arXiv 2606.27100). Zero-shot, they trail LightGBM and CatBoost on daily excess returns (Lancaster FoFI 2026).
- **Deep RL** (Gort et al., arXiv 2209.05559):
  - Earlier crypto DRL papers "optimistically reported increased profits", and DRL is "highly sensitive to hyperparameters".
  - The authors treat overfitting as a hypothesis test and discard the overfitted agents.
  - FreqAI's RL keeps learning in dry and live runs. No public live track record was found.
- **Self-learning LLM agents:** EvolveTrade (arXiv 2609.17632) rewrites its own policy after each trading interval, but it was tested on history only. No live result was found of a learn-from-losses agent beating the market.

### Open-source starting points

- **virattt/ai-hedge-fund** (about 50-59k GitHub stars): LLM "investor persona" agents. The readme says it is for education only, not for real trading.
- **Others:** TradingAgents, FinRL, Freqtrade/FreqAI, Hummingbot.

## 2. What predicts in crypto, by strength of evidence

| Family | Outside evidence | Our tests |
|---|---|---|
| Trend following, daily/weekly | **The strongest.** <br>• Liu & Tsyvinski: time-series momentum at daily and weekly frequencies. <br>• Zarattini, Pagani & Barbon 2025: an ensemble of 9 Donchian lookbacks with a 25% annual volatility target, long-only. BTC since 2015: CAGR ~30%, Sharpe 1.56, max DD 19% (passive: DD > 80%). The top-20 monthly rotation: CAGR 18%, DD 11%, alpha ~11% a year vs BTC. <br>• Man Group: best with 10-15 coins; volatility scaling. | Daily Donchian 20/10 long-only: 6 years +1,256%, DD 30%, every coin and both halves positive. Beside v4 it is better in every window. Shorts lose. |
| Short-horizon price prediction (15m-4h) | Weak. <br>• Kaggle winners found small correlations. <br>• Prices are close to Brownian noise. <br>• Foundation models are about a random walk. | • AUC 0.55 for a trade's success. <br>• More than 10,000 pattern, SMC and indicator setups (5,848 SMC models, 4,224 SMC + pattern setups, the video list) came out at the chance count. <br>• v4 makes about +0.04R a trade on XRP/SOL/ETH only (BTC/AVAX -0.017R). |
| LLM judgment | Live: mostly losses (Alpha Arena, TradeRank, the fleets). | Not used for decisions (design rule 1). |
| On-chain flows | Thin and inconsistent. The versions of arXiv 2411.06327 disagree, and Macrohive's result is in-sample only. | Not tested. |
| Pairs trading | Fil & Kristoufek 2020: daily -0.07% a month. 5-minute is better, but still below the benchmarks and sensitive to costs. | Not tested. |
| Funding carry | Positive but small. | 0-4% a year (10-21). |
| Derivatives positioning (OI, long/short, taker flow) | Mixed. | The OI tier A works forward. The ML grade got AUC 0.50 / 0.53. |

## 3. Answers

### Can the agent predict the next move?

**No.** No tested system, ours or anyone else's, reliably predicts the next move of these coins.
- **What the agent has:**
  - rules with a small positive average on XRP/SOL/ETH: v4 makes about +0.04R a trade over 4 years, and about +0.3R since August, a friendly period
  - strict risk control: the 1.5% minimum stop, 2-3% risk and the 12% budget
- **What the brain does:** it reads the chart (structure, levels, patterns, divergences) and records every setup with chance copies. It describes what is happening, not what comes next. Its setups do no better than chance on unseen coins.
- **Our own measurement:** "will this trade win" is predicted at AUC 0.55 out of sample, a little better than a coin flip.

### Can it learn from its own rewards and failures?

**It already does, in a controlled way:**
- challengers against the baseline, with a history screen, forward judging, re-confirmation and the gate
- the daily Claude research
- the brain's scoreboard
- the forward records: market_flow, crt and rsi_div

**Why learning is slow.** One v4 trade is +1.5R or -1R, so the spread per trade is about 1.2R.
- Proving a +0.1R edge with 95% confidence needs about (1.96 × 1.24 / 0.1)² ≈ 600 trades. Telling two versions apart by +0.1R needs about 1,200 trades each.
- v4's +0.04R needs about 3,700 trades, about what 4 years gave.
- At about 1.5 trades a day that is 1-2+ years. Trades in one market move are linked (43 trades were only 22 independent moves), which makes it longer.

**Fast "self-learning" chases noise. Our own tests of it failed:**
- picking last year's winners each quarter: $150 to $1
- the Bayesian scoreboard: forecasts were a coin flip
- the ML grade: AUC 0.50 / 0.53
- the HMM regimes: results flip between periods

Outside, too, no live evidence of a self-learning trading agent beating the market was found.

### What could improve the agent, ranked by evidence

1. **The daily trend engine** (deferred by the user on 10-29):
   - It is the only addition with strong evidence both outside and in our tests, and it fits next to v4: it is long-only, holds for weeks and trades about 2 times a month.
   - Improvements to test first: an ensemble of several Donchian lookbacks instead of one 20/10, a volatility-target size (25% a year in the paper), and possibly 10-15 liquid coins.
2. **Keep the LLM as the researcher.** Make the history screen check unseen coins and time-shifted chance copies before a proposal goes forward, as insurance against in-sample picks ("profit mirage").
3. **Optional falsification test: Kronos as a direction forecaster on our coins.** This is the most direct answer to "can an AI predict the next move?". Expect it to fail, as the foundation-model literature suggests.
4. **Evaluate the forward records on schedule:** market_flow (from 11-08), crt (11-10), rsi_div (11-13) and the brain's forward scoreboard (11-13), around February 2027.

**Not recommended:**
- an LLM deciding trades
- RL self-trading
- LSTM or foundation-model price forecasts as entries (unless 3 passes)
- on-chain or sentiment signals for 15m
- pairs trading at retail costs
- more pattern mining

## 4. Offered to the user (each needs a yes)

1. **The daily trend engine:**
   - Step 1 is a pre-registered research test of the improved design on the 1d data since 2020 (data/research/outside.db): ensemble vs 20/10, the volatility target, 3 coins vs 10-15.
   - Step 2 builds it as its own part of the account.
   - Open decisions at build time:
     - the risk budget split
     - Python computing the channel from Binance daily candles (a new exception to "signals only from TradingView") or an AGENT-D1 TradingView layout
     - live hedge mode or a sub-account
2. **The Kronos test:**
   - Research only, in a separate venv in the scratchpad (never the agent's .venv), at Idle priority between cycles.
   - It tests only after Kronos's data ends (June 2024), to avoid leakage.
   - It measures the next 4h/24h direction hit rate against 50%, the naive forecast and the mirror, and its use as a v4 filter in both halves.
   - First check that it runs on the VPS CPU (no AVX2) and fits the RAM.
3. **The user's GitHub repo:** read-only review in its own folder. Nothing from it runs on the VPS without asking.

## Sources

- Alpha Arena season 1: https://www.iweaver.ai/blog/alpha-arena-ai-trading-season-1-results/ , https://www.scmp.com/tech/tech-trends/article/3329784/deepseek-outperforms-ai-rivals-real-money-real-market-crypto-showdown , https://protos.com/llm-crypto-trading-contest-finds-llms-cant-trade-crypto/
- Alpha Arena 2026 (Bloomberg, syndicated): https://phemex.com/news/article/ai-trading-models-struggle-in-live-market-tests-report-losses-79209 , https://www.dailygazette.com/tribune/ai-bots-auditioning-for-wall-street-trading-are-mostly-losing/article_c6fd5b03-c02a-5382-a3b2-ce63716dc754.html
- TradeRank: https://www.traderank.ai/
- Production fleets: https://arxiv.org/abs/2609.05663
- TradingAgents: https://arxiv.org/abs/2412.20138 , https://tradingagents-ai.github.io
- Profit Mirage: https://arxiv.org/abs/2510.07920
- FINSABER: https://arxiv.org/abs/2505.07078
- CryptoTrade: https://arxiv.org/html/2407.09546v1
- Man Group AlphaGPT: https://www.bloomberg.com/news/articles/2025-07-10/man-group-says-agentic-ai-is-now-devising-quant-trading-signals , https://hedgeweek.com/news/man-group-deploys-agentic-ai-for-quant-signal-discovery
- RD-Agent(Q): https://arxiv.org/abs/2505.15155
- Surveys: https://arxiv.org/abs/2608.31041 , https://arxiv.org/abs/2605.19337
- G-Research competition: https://www.gresearch.com/news/wrapping-up-the-g-research-crypto-forecasting-competition/
- Crypto unpredictability: https://arxiv.org/abs/2502.09079
- Kronos: https://arxiv.org/abs/2508.02739 , https://arxiv.org/abs/2607.26792
- Foundation models on returns: https://arxiv.org/html/2606.27100 , http://wp.lancs.ac.uk/fofi2026/files/2026/03/FoFI-2026-020-Eghbal-Rahimikia.pdf
- Deep RL overfitting: https://arxiv.org/abs/2209.05559
- FreqAI RL: https://codeclimate.com/github/freqtrade/freqtrade/docs/freqai-reinforcement-learning.md/source
- EvolveTrade: https://arxiv.org/html/2609.17632
- ai-hedge-fund: https://github.com/ray-systems/virattt-ai-hedge-fund
- Trend following: https://www.nber.org/system/files/working_papers/w24877/w24877.pdf , https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5209907 , https://concretumgroup.substack.com/p/catching-crypto-trends , https://www.man.com/insights/in-crypto-we-trend
- On-chain flows: https://arxiv.org/abs/2411.06327 , https://macrohive.com/hive-exclusives/do-flows-onto-crypto-exchanges-predict-bitcoin-price-moves
- Pairs trading: https://ieeexplore.ieee.org/document/9200323
