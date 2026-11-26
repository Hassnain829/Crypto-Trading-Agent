# 2026-11-14: the Kronos test (pre-registered): can a K-line foundation model forecast XRP/SOL/ETH, and does it help v4?

## Why

- The user (11-14) wants the "5-6 directions with probabilities" kind of forecast built into the agent and tested.
- Kronos (arXiv 2508.02739, MIT, github.com/shiyu-coder/Kronos) is the open model behind such cones:
  - It turns candles into tokens and samples many future candle paths.
  - It was pre-trained on 12 billion+ K-lines from 45 exchanges, crypto included (Binance spot, OHLC only).
- Its pre-training data ends in June 2024. Only July 2024 onwards is used here, so it cannot have memorized the test.

## Setup (fixed before any forecast is scored)

- **Code and model:**
  - research/tools/kronos_lib.py: `sample_paths()` is Kronos' own sampling loop, but it keeps every path; KronosPredictor averages them.
  - It runs in data/kronos/venv (CPU PyTorch 2.15), never in the agent's .venv, at Idle priority between the agent's reads.
  - Model, context and paths are set by the speed check below, not by any result.
- **Data:** 1h candles built from the 15m candles of the research journal (to 2026-10-20) and the live journal (from 2026-10-20), on XRP, SOL and ETH.
- **Input:** OHLC only, as in the paper's crypto setup, from the last `context` complete hourly candles.
- **Output:** `paths` sampled paths of the next 24 hourly candles (T = 1.0, top-p = 0.9, the README's defaults; a fixed seed for each forecast).
  - P(up at +k h) = the share of paths whose close at +k is above the last close.
  - The cone = the 5/16/84/95% quantiles of the paths' closes.
- **Halves:** H1 2024-07..2025-08, H2 2025-09..now.

## Part A: a forecast every day at 00:00 UTC (about 865 a coin)

**Scored at +24h (primary) and +4h (secondary):**
- the hit rate of the side with more paths (ties not counted)
- the Brier score of P(up) (a coin flip scores 0.25)
- calibration by P(up) bin
- the cone's coverage and width against the no-AI cone (the last 14 days' hourly volatility × √k, ±1σ and ±1.645σ; research/tools/cone_check.py)

**Chance:** 1,000 shuffles of the forecasts within the pool.

**Pass (direction), at +24h, all of these:**
- pooled hit rate at least 52%, and above the shuffles' 95th percentile
- above 50% on each coin
- above 50% in both halves
- Brier below 0.25 in both halves

**Range:** reported, but no pass rule. The cone is useful only if it covers about as well as the no-AI cone while being narrower.

## Part B: at every v4 trade's decision

- **Trades:** v4's closed, taken trades from 2024-07 to now (research/tools/v4_trades_export.py, fastbt.py).
- **When:** the forecast uses the hourly candles up to the last complete hour before the order.
- **Groups:** "agree" means more paths go the trade's way at +24h (primary) or +4h (secondary).
- **Pass:** "agree" beats "against" by at least 0.05R a trade in both halves, and every one of 5 shuffles of the agree flags is lower.
- **If it passes:** the account test, as a filter and as a 3% tier, with the usual rules: better in both halves, since August not worse, drawdown at most 5 points worse. Only then would it become a v4 factor, and only with the user's yes.

## In the agent (the user: "implement it and test it in our agent")

The step after this test:
- A forecast step after each 1h close, in its own process with the Kronos venv, at Idle priority.
- It stores P(up) at +4h/+24h, the cone and six sample paths per coin in data/brain.db, and scores them when the hours have passed.
- The Brain page shows the cone, the six paths and P(up), next to the measured hit rate so far.
- Every v4 trade records the latest forecast (recorded only, like rsi_div).
- No trade decision uses it unless Part B and its account test pass and the user agrees.

## Speed check (data/kronos/venv, Xeon E5-2640 v2, 3 cores, AVX without AVX2)

Measured with research/tools/kronos_speed.py on XRP 1h, horizon 24 h, at Idle priority beside the agent.

**PyTorch 2.15 CPU runs at "DEFAULT" capability** (no AVX2): about 17 GFLOPS on a 512×512 matmul, less beside TradingView.

**Kronos' own loop is too slow:** it reruns the whole context at every step, so one mini forecast of 20 paths took 91 s.

**kronos_lib.sample_paths_cached() caches three parts:**
- the model's transformer
- the s2 cross-attention, whose rotary embedding is the identity at inference
- the tokenizer's causal decoder

Each context is run once and shared by its paths. check_cache() compares it with Kronos' own decode_s1/decode_s2 and tokenizer decode on the same tokens:

| Check | Largest difference |
|---|---|
| logits | 1.1e-5 |
| prices | 1.2e-7 |

It is the same model output.

| Setting | Seconds a forecast |
|---|---|
| mini, context 256, 20 paths | 6.0 |
| small, context 256, 20 paths | 17.9 |
| small, context 480, 20 paths | 17.2 |
| small, context 480, 40 paths | 28.7 |
| small, context 400, 20 paths, 8 windows batched | 17.6 |

The run is compute-bound, so batching does not help.

**Chosen:**
- **Kronos-small**, the paper's open main model.
- **Context 400 hours**, the lookback of the authors' prediction_example.py (400 + 24 fits the 512 limit).
- **20 paths:** P(up) in 5% steps, standard error about 11 points.

At about 17 s, Part A (about 2,600 forecasts) plus Part B (about 1,940) take about 21 hours at Idle priority.
- The run is resumable and detached from the session.
- Its log is data/research/kronos/forecast.log.

**A note from the trial forecasts:** a few sampled paths can jump to the normalization clip (±5 standard deviations of the window, about ±30% on XRP), so the cone's tails can be absurd. The median and P(up) are more robust, and the report shows coverage, not only tails.

## Result (2026-11-18): FAILS

The run finished on 11-14 at 21:43 UTC: 4,542 forecasts at 12.2 s each. Report: data/research/kronos/report.txt.

- **Part A, +24h:**
  - Hit 50.1% vs the shuffles' 95th percentile of 51.3% (SOL 48.3%).
  - Brier 0.452, worse than a coin flip's 0.25.
  - The 16-84% cone held the close 14% of the time; the no-AI cone held it 73%.
- **Part A, +4h:** hit 53.5% vs 52.1%. Brier 0.315 (overconfident).
- **Part B:** the trades Kronos agreed with did worse (+4h: -0.189R in H1, -0.185R in H2), so the pass rule fails.
  - The reverse split is not simple momentum (kronos_vs_momentum.py). It is a post-hoc lead for an unseen-coin test only.
- **Decision:**
  - Kronos does not go into the agent's decisions.
  - A Brain-page range would use the no-AI cone.

Details: research/notes/2026-11-18-opposite-bigcandles-kronos.md.
