# Can a machine-learning model trained on v4's backtest trades pick better trades? (pre-registered 2026-12-03)

## The question (the user, 2026-12-03)

v4 follows fixed rules and has no machine learning. Could a model trained on the backtest's trades (about 1,000 or more) estimate each new trade's chance to win? v4 would then take or size trades by that estimate, and the model would keep learning as new trades come in.

The user asked for great care: no bug or flaw that could give a wrong answer.

**What was tested before, so this test must go further:**
- **11-08, an ML grade from Binance derivatives data:** walk-forward AUC 0.50 / 0.53. Also: a new trade is barely predictable (AUC 0.55).
- **11-18, a per-signal probability** (coin, side, stop, BTC 12 h, volume, volatility, session): AUC 0.498 / 0.512.
- **10-29:** the Bayesian scoreboard (forecasts a coin flip) and the ML exits (negative test R²).

**What is new here:**
- a wider feature set, with the daily regime, the higher timeframes, Fear & Greed and the strategy's own recent results
- two model types
- a strict walk-forward with an embargo
- built-in checks that the pipeline itself is right

This file is written before any result is seen.

## Data

- **Trades:** v4's design, 2022-10..2026-07 (journal-news v0-e78944), and the agent's v4 trades since 2026-08-01 (v0-d1d9b2 + its replay). Closed, taken. The label is a win (R net > 0).
- The history's Aug-Oct 2026 trades are the same signals as the agent's, so they are never trained on when the agent's trades are tested.

## Features (all known at the entry, from candles closed before it)

**The trade:**
- side
- coin
- quality A
- stop distance %
- target in R
- hour (sin / cos)
- weekend

**The coin's 15m candles:**
- the return over 1 h, 4 h, 24 h and 72 h, toward the trade's side
- the volatility of 15m returns over 24 h
- 24 h volume against the 7 days before
- RSI14, toward the trade's side

**The coin's 4h candles:** the Zero Lag trend toward the side, and the distance from its basis in band widths.

**The coin's daily candles (the day before):**
- ER10
- CHOP14
- ADX14
- the place in the 20-day range, toward the side
- the Zero Lag trend toward the side

**BTC (4h):** the 12 h and 72 h change, toward the side.

**Fear & Greed:** the last value before the entry's day.

**v4's own last 10 trades closed before the entry:** the share won and their R.

## Models (settings fixed now, never tuned on test data)

- **M1:** logistic regression with L2 regularization, C = 0.1, on standardized features.
- **M2:** gradient boosting (scikit-learn HistGradientBoosting): depth 3, learning rate 0.05, 200 rounds, at least 50 trades a leaf, L2 1.0.

## Walk-forward (the model is always trained on the past only)

- **History:** the first 12 months (2022-10..2023-09) are training only. Then 3-month test blocks follow, from 2023-10 to 2026-07.
  - Each block's model learns from every earlier trade that closed at least 3 days before the block starts (the embargo, so no training trade overlaps a test trade).
- **Since 1 Aug:** a model learned from the history's trades that closed before 2026-07-29 predicts the agent's own trades.
- **The windows reported:**
  - T1: 2023-10..2024-09
  - T2: 2024-10..2026-07
  - Fwd: since 2026-08-01

## How it is judged

1. **Skill:** the AUC with its bootstrap 95% range in each window.
2. **Calibration:** in tenths of the prediction, the predicted vs the actual win rate.
3. **Money,** with the demo's account rules, each window from $150. The thresholds come from each model's own training predictions:
   - **E1:** skip the trades in the bottom 30% of the training predictions.
   - **E2:** risk 3% for the top third, 2% for the middle and 1% for the bottom third (in place of A 3% / B 2%).
4. **It passes only if:** the AUC's lower bound is above 0.50 in all three windows, AND E1 or E2 beats v4's account in all three, with a max drawdown at most 5 points worse.

## Checks against a bug or a leak (reported first)

- **C1:** the account without ML must equal the 12-02 numbers for the same trades.
- **C2:** the labels are shuffled inside each training set. The AUC must fall to about 0.50 (a higher one would mean a leak).
- **C3, a canary:** one diagnostic run adds the trade's own result plus noise as a feature. The AUC must jump far above 0.5, which shows the pipeline can see a real signal. It is never used for the decision.
- **C4:** every candle a feature uses closed at or before the entry. This is asserted in the code.
- **C5:** the feature means are printed for the history and for the agent's data, so a unit or source mismatch shows.

## Deviation found by check C5 (before any model was trained)

`quality_a` is 3.8% of the history's trades against 29% of the agent's. The history replay (built 10-21) lacks three of today's four tier-A rules: the Trendline study is closed source, and the 4h breakout and BTC-move rules came on 10-24. The feature would teach the model a difference between the two sources, not between trades. It is left out of the models. Account sizing still uses each trade's stored tier, as in every earlier test.

## Results (2026-12-02 22:10 UTC; research/tools/ml_features.py, ml_walkforward.py, ml_account.py; data/research/ml/)

**It fails. ML does not pick v4's trades better. v4 stays as it is.**

**The checks passed, so the pipeline is right:**
- **C1:** the agent's 198 trades since 1 Aug give $706, DD 14%, as on 12-02.
- **C2:** with shuffled labels the AUC is 0.45-0.55, about a coin flip.
- **C3:** the canary gives 0.91-0.92, so a real signal is seen.
- **C4:** every candle closed before the entry (asserted), and the 3-day embargo is asserted in every block.
- **C5:** found the tier-A mismatch, which was left out before training.

**Skill** (AUC with its 95% range):

| Model | T1 2023-10..2024-09 | T2 2024-10..2026-07 | Since 1 Aug |
|---|---|---|---|
| M1 logistic | 0.542 [0.502-0.583] | 0.567 [0.538-0.593] | 0.482 [0.400-0.562] |
| M2 boosting | 0.478 [0.437-0.516] | 0.558 [0.529-0.584] | 0.513 [0.431-0.592] |

There is a little skill on the history and none on the agent's own trades.

**Calibration:** M1's tenths run 0.26 → 0.37 up to 0.58 → 0.53, so the spread of real win rates is only 37-53%. The strongest weight is the target's size in R: small targets win more often but pay less.

**Money** (the demo's account; E1 skips the bottom 30%, E2 risks 3/2/1% by third):
- **E1 with M1:** better in T1 ($316 vs $281) and T2 ($273 vs $237), but $285 vs $706 since 1 Aug. The skipped trades made +0.569R and the kept ones +0.196R.
- **E2 with M1:** better in T1, worse in T2 (DD 60% vs 54%), and $422 vs $706 since 1 Aug.
- **M2:** worse in T1. Since 1 Aug its bottom third made +0.52R and its top third +0.35R.

**Why:** an edge of a few points of win rate learned on 2022-26 does not carry into the agent's forward trades. The trades the models liked least since 1 Aug were the best ones.

**What would change this:** many more of the agent's own forward trades (1,000+, about 1-2 years at today's rate) with the same features, or truly new information. Until then, a model learns noise.
