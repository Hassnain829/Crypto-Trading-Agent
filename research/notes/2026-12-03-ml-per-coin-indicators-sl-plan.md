# Machine learning, second round: per coin, judged on accuracy and stop losses; the indicators' track records; training on SL trades (pre-registered 2026-12-03)

## The user's points (2026-12-03)

1. The first test (2026-12-03-ml-win-probability-plan.md) was not the right backtest. Test on each coin separately: XRP, SOL and ETH.
2. More profit is not the only measure. The model's job is accuracy: to avoid SL trades and the useless trades that history shows, the ones that should never have been opened.
3. A separate idea: a model that learns from the indicators themselves. How many of each indicator's buy and sell signals were right or wrong, and the decision taken from that. Then the same for the signals that passed v4's volume and rules: how many of those succeeded.
4. A separate idea: train and test the model on the SL trades.
5. Keep the tasks apart. Some parts relate, some do not.

So there are three tasks with one shared method. Task 1 and Task 3 use v4's own trades. Task 2 uses the indicators' signals.

This file is written before any result is seen.

## Shared method

### Windows

- **Training only:** 2022-10..2023-09, the first year.
- **T1:** 2023-10..2024-09.
- **T2:** 2024-10..2026-07.
- **Fwd:** since 2026-08-01.
  - In Tasks 1 and 3, these are the agent's own v4 trades on its TradingView data, 199 trades.
  - In Task 2, this is the Python indicator replay from 2026-08-01 to 2026-10-18. The agent's TradingView snapshots carry several indicator setting versions and backfills in these months, so one consistent signal history exists only in the replay.

### Walk-forward

The model always learns from the past only.
- **History:** 3-month test blocks. Each block's model learns from every earlier trade that closed at least 3 days before the block starts.
- **Fwd:** monthly blocks (Aug, Sep, Oct, Nov, Dec). Each month's model learns from the history plus the agent's own trades that closed 3 days before the month. The model keeps learning as new trades close, as the user described.

### The decision

The model skips the trades it rates worst:
- **V20:** the worst 20%.
- **V30:** the worst 30%.

The cut-off comes from the model's own predictions on its training trades, never from the test trades.

### What is measured, for each coin and window (the user's measures first)

- **Accuracy:** the win rate (R > 0) of all trades, and of the kept trades.
- **SL avoided:**
  - the share of SL trades among the skipped trades, against the share among all trades
  - SL trades avoided, and winners lost, as counts
- **Useless trades avoided:** straight-to-SL trades among the skipped ones. A straight-to-SL trade is stopped without ever reaching +0.5R first. This is the agent's own learning-pack split.
- **Money, as context:**
  - the R a trade of the skipped and the kept trades
  - net R
  - profit factor
  - the largest drawdown in R
  - for Tasks 1 and 3, the demo account with all three coins
- **Random-skip check:** 20,000 random skips of the same number of trades from the same window. p is the share of those random skips whose SL share is at least as high as the model's.

### The pass rule (accuracy, not profit, as the user asked)

A combination is a model + training pool + skip level + coin. It passes if:

- **In each of T1, T2 and Fwd:**
  - the skipped trades hit SL more often than the kept trades
  - AND they make less R a trade than the kept ones.
  - The R condition keeps a model from "raising accuracy" by skipping the trades that lose more often but pay more when they win. Those are not useless trades.
- **And in T1 + T2 together:** the random-skip p < 0.05.

Profit does not have to rise. The money is still reported in full.

### Checks against a bug or a leak

- **C1, reproduction:**
  - Tasks 1 and 3: the per-coin counts and R equal the 12-03 data, and the demo account since 1 Aug is $706 again.
  - Task 2: fastbt's confirmed signals equal the agent engine's 4-year replay (fastbt.validate). The at-once funnel equals data/research/signal_odds.txt.
- **C2, shuffled labels:** every combination is run again with its training labels shuffled. The number of shuffled passes is the chance level that the real pass count must beat.
- **C3, canary:** a diagnostic feature holds the trade's own result plus noise. The AUC must jump, which shows the pipeline can see a real signal.
- **C4, no look-ahead (asserted in the code):**
  - every candle a feature uses closed at or before the decision
  - a track record uses only signals resolved before the decision
  - every training trade closed 3 days before its test block
- **C5:** the feature means are printed per window, so a unit or source mismatch shows.

## Task 1: the model on v4's trades, per coin

- **Trades:** the 3,267 of the 12-03 data (history 2022-10..2026-07 plus the agent's 199 since 1 Aug). Per coin: XRP, SOL and ETH.
- **Label:** a win (R > 0).
- **Features:** the 27 of 12-03, all known at the entry. `quality_a` stays out, for the reason found by C5 on 12-03.
- **Models, settings fixed now:**
  - M1: logistic regression, C = 0.1
  - M2: gradient boosting, depth 3, learning rate 0.05, 200 rounds, 50 trades a leaf, L2 1.0
  - M3: random forest, 500 trees, 30 trades a leaf, sqrt features, seed 0
- **Training pool:**
  - "coin": only that coin's trades
  - "all": the three coins, with the coin flags
  - Both are judged per coin.
- **36 combinations:** 3 models × 2 pools × 2 skip levels × 3 coins.

## Task 3: the model trained on SL trades

Same trades, features, windows and pools as Task 1. The difference is what the model learns from.

- **S1, SL trades only (one-class):**
  - An Isolation Forest (300 trees, seed 0) learns only from the training block's SL trades.
  - A new trade's score is how typical it is of those SL trades.
  - The most SL-like 20% / 30% are skipped. The cut-off comes from the scores of all training trades.
- **S2, similar past trades:**
  - The SL share among the 50 most similar earlier trades (standardized features), all closed before the test block.
  - The highest 20% / 30% are skipped.
- **S3, straight-to-SL as the label:**
  - The label is a stop hit without +0.5R first, the useless trades.
  - Models M1 and M2; the highest 20% / 30% are skipped.
  - Its first measure is the straight-to-SL share of the skipped trades.
- **48 combinations:** (S1, S2, S3-M1, S3-M2) × 2 pools × 2 skip levels × 3 coins.

A plain "SL vs no SL" label is not run separately. 94% of v4's losing trades are SL trades, so it is the same as Task 1's label.

## Task 2: the model on the indicators' signals

Data:
- fastbt, which reproduces the agent engine 7,606 of 7,606.
- The Python Q-Trend, Klinger, Squeeze and Zero Lag of the research journal, 15m, XRP/SOL/ETH, 2022-10..2026-10-18.

**Each indicator's own buy and sell signals:**
- Q-Trend: the buy / sell arrow.
- Klinger: the histogram crosses zero.
- Squeeze: the momentum crosses zero.
- Zero Lag: the trend flips (the band changes side).

**Right or wrong:**
- From the next 15m open, the price must move 1.5% the signal's way before it moves 1.5% against (1.5% is v4's minimum stop). 1m candles are used; both in one minute counts as wrong.
- When neither is reached within 24 h, the sign of the 24 h move decides.
- A signal counts in a track record only from the moment it is resolved.

**Features at each decision:**
- **Track records:**
  - for each indicator, the share right of its last 20 resolved signals on this coin, and of its last 20 on the decision's side
  - the share won of the last 20 resolved Q-Trend arrows traded at once
- **The indicators' state:**
  - the Klinger histogram toward the side, as a sign and as a size against its own 30-day spread
  - the Squeeze momentum toward the side (relative to the price) and whether the squeeze is on
  - the Zero Lag trend toward the side and the distance from its basis in %
  - Q-Trend's strong flag and the distance from its trend line in %
- **Volume:** the trigger candle's volume against the 20 before it; the last complete 1h and 4h volume against the 20 before them.
- **The stop:** the 10-candle swing distance in %.

**B1, the indicators decide on every Q-Trend arrow.**
- Population: every arrow traded at once with v4's stop and 1.5R target, before any confirmation or filter (the funnel's first line).
- Label: the at-once trade won.
- Compared on the same at-once results:
  - all arrows
  - v4's choice (the arrows v4 turned into a taken trade)
  - the model alone: its best 30% and best 50% of the arrows
  - v4's choice minus the model's worst 30%
- "Model alone" passes if its choice beats v4's choice on the win rate AND the R a trade in T1, T2 and Fwd. "v4 minus the worst 30%" uses the shared pass rule.

**B2, the signals that passed the volume and rules.**
- Population: v4's confirmed signals (Klinger, the volume oscillator, plus the candle), with v4's entry. This includes the ones that failed the 1.5% minimum stop or the BTC rule, followed as counterfactuals.
- The track record adds the results of the last 20 resolved confirmed signals on this coin and side: how many signals that passed the rules succeeded.
- Label: the trade won.
- Compared:
  - v4's filters
  - the model alone on all confirmed signals (best 30% / 50%)
  - v4's taken trades minus the model's worst 30%
- Same pass rules as B1.

**Models and pools:** M1 and M2; pools "all" and "coin".
- B1 and B2 each: 2 models × 2 pools × 3 decisions × 3 coins = 36 combinations.

## How the answer is given

- For each task: the pass count against the shuffled-label count.
- Per coin: a backtest table of v4 against v4 + model, with trades, win rate, SL count, straight-to-SL count, R a trade, net R, profit factor and drawdown.
- When the accuracy rises but the R falls, the report says which trades were skipped and why.
- No trading rule changes without the user's yes.

## Results (2026-12-03 ~01:40 UTC; research/tools/ml_coin_sl.py, ml_coin_sl_account.py, ml_indicator_data.py, ml_indicators.py, ml_eval.py; outputs in data/research/ml/: coin_sl_2026-12-03.txt, coin_sl_account_2026-12-03.txt, indicators_2026-12-03.txt, ind_data.log)

**In all, 2 of 156 combinations pass, both on XRP and both marginal since 1 Aug. With shuffled training labels, 0 of 156 pass. No model improves the account since 1 Aug. v4 stays as it is.**

### The checks passed

- **C1:**
  - The feature table is the 12-03 one plus one SOL agent trade that closed since; every other row is identical. The account since 1 Aug is $735 on 199 trades ($706 on 198 before).
  - fastbt with the indicator loader reproduces the 11-18 funnel exactly: 8,450 arrows, 7,587 confirmed; 7,410 at once, 42.1%, -0.025R; 3,045 taken, +0.041R. The loader's Q-Trend and Klinger values equal fastbt.snapshot_flags (asserted).
- **C2:** the shuffled labels give an AUC of 0.48-0.53.
- **C3:** the canary gives 0.88-0.92.
- **C4:** the asserts held, for closed candles, known results only and the 3-day embargo.
- **The measures** were checked against sklearn's AUC and 20,000 random skips (exact p 0.0500 vs 0.0501).

### Task 1, per coin: 1 of 36 pass (shuffled 0 of 36)

- **XRP, history:** the models do find SL-heavy trades.
  - M1 per-coin model, skip 30%:
    - 2023-24: the skipped trades hit SL 61% vs 48% for the kept ones. Kept trades won 48.8% vs 43.7%; 66 of 124 SL trades were avoided and 41 winners lost.
    - 2024-26: 64% vs 50%.
    - p = 0.001.
  - SOL and ETH are weaker (p 0.06-0.6).
- **Since 1 Aug, the agent's own trades, it reverses:**
  - The skipped trades were worse in only 7 of 36 combinations, against 20 of 36 for the shuffled models.
  - On XRP the same model skipped 21 trades (8 SL, 13 winners) at +0.53R vs +0.24R kept.
  - On SOL it skipped 27 (9 SL, 17 winners) at +0.73R vs +0.21R.
  - SOL's AUC since 1 Aug is 0.41-0.44: anti-predictive.
- **The one pass:** M3 forest, all coins pool, skip 20%, on XRP. Since 1 Aug it skipped 7 trades (4 SL), at +0.15R vs +0.34R kept.
- **The account since 1 Aug falls with every model:** $309-$456 vs $735. Used on XRP alone, the pass gives $671 vs $735 since 1 Aug and $222 vs $237 in 2024-26.

### Task 3, the SL trades: 1 of 48 pass (shuffled 0 of 48)

- **S1, trained only on SL trades:** AUC 0.47-0.55 and fails everywhere. On everything known at the entry, SL trades look the same as the winners. This is the direct answer to "train on the SL trades".
- **S2, similar past trades:** AUC 0.48-0.57; fails since 1 Aug.
- **S3, straight-to-SL as the label:**
  - The history is good on XRP (p 0.002-0.07).
  - The one pass is M1, all coins pool, skip 30%, on XRP. Since 1 Aug it skipped 28: SL 43% vs 40% kept, R +0.319 vs +0.325. A tie.
  - On XRP alone the account is $597 vs $735 since 1 Aug and $205 vs $237 in 2024-26, but $431 vs $281 in 2023-24.
- **The accounts since 1 Aug:** $286-$668 vs $735 for every Task 3 model.

### Task 2, the indicators: 0 of 72 pass (shuffled 0 of 72)

**Each indicator's own signals are right about half the time** (1.5% the signal's way before 1.5% against, 24 h). Q-Trend arrows, Klinger crosses, Squeeze crosses and Zero Lag flips:
- 44-56% by side, coin and window
- buys right more in rises and sells more in falls
- no indicator above about 52% on both sides

**B1, every Q-Trend arrow:**
- The model alone never beats v4's rules in all windows. It beat v4's choice in 0 of 24 window checks since 1 Aug.
- "v4 minus the model's worst 30%" worked in 9 of 12 in 2023-24, 4 of 12 in 2024-26 and 3 of 12 since Aug.

**B2, the confirmed signals:**
- The model alone beat v4's filters in 10 of 24 window checks in 2023-24 but 1 of 24 since Aug.
- The best veto is XRP, M1 all coins pool: 2024-26 SL 62% skipped vs 48% kept, kept won 48.9% vs 44.5%, p 0.002. Since Aug it skipped 17 at +0.48R vs +0.14R kept.

**Task 2's since-Aug window is the same Python replay as its training data.** So the reversal is not a TradingView vs Python mismatch; it is the market since August.

### What this means

- The models learn a small real pattern from the history, clearest on XRP: they skip trades that hit SL 60-65% of the time against about 48-50% for the kept ones.
- Since August that pattern has run the other way. The trades the history calls bad have been among the agent's best, on every coin, in Tasks 1, 2 and 3.
- A filter trained on the history would have cut the agent's winners since August and lowered every account.
- The two XRP passes are at the chance level for 156 tries and do not raise the money. At most they are a forward record (shadow only), with the user's yes.
