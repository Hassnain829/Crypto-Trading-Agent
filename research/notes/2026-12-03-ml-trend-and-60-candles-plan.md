# ML that knows the trend, and indicator signals judged on 60 candles (2026-12-03, written before any result)

The user's two requests after the second ML round (research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md):

1. "The trades skipped since August were the better ones, but the model did not know the trend. Since August the market
   fell; in earlier years it rose. The model must know the market's trend when it trains and tests, and predict with it."
2. "An indicator gives some right and some wrong indications. To prove which one was right, look at the 60 candles
   after it and the 60 candles before it. Do it one timeframe at a time (1d, 4h, 1h, 15m) and teach ML from the
   indications which buys and sells were right."

These are two separate tasks (A and B). They relate in one place only: B's models also get the trend features of A,
and B ends with the same check on v4's trades as A (the bridge, B5).

What the earlier rounds had: the daily Zero Lag trend, the 4h Zero Lag trend, 24 h and 72 h returns and BTC's 12 h and
72 h moves, all signed by the trade's side. They had no long trend (50 or 200 days, 30 or 90 days), no BTC long trend
and no trend regime, and no model was trained on one regime only.

Measures, as the user asked (memory test-ideas-fresh): per coin; the SL share of skipped vs kept trades; SL trades
avoided and winners lost; the kept win rate; then R, PF, DD and the account. Profit is not the only measure.

## Task A: v4's trades with the market trend

**Trades:** data/research/ml/features.csv as built on 12-03: 3,268 v4 trades.
- History replay (the agent's engine): training 2022-10..2023-09, T1 2023-10..2024-09, T2 2024-10..2026-07.
- Fwd: the agent's own trades since 2026-08-01.

**New trend features** (research/tools/ml_trend_data.py). They use only daily candles that closed before the entry
(asserted). Daily candles: outside.db (Binance futures, checked equal to the 15m sums), then the journal's 1h days.
Computed for the coin and for BTC:
- close / SMA50 - 1
- close / SMA200 - 1
- the SMA50's change over 20 days
- the 30-day and 90-day log returns
- the daily Zero Lag trend (+1/-1; BTC's is new)
- the regime:
  - up = close above the SMA200 and the SMA50 rising over 20 days
  - down = close below the SMA200 and the SMA50 falling
  - side = anything else

Each feature appears raw, and signed by the trade's side ("with the trend" is positive). The signed versions let a
linear model learn "long in an uptrend, short in a downtrend". `with_coin` and `with_btc` are +1 with the regime,
-1 against it, 0 in a side regime.

**D1 (descriptive, first):**
- per coin and window, the share of days in each regime (is "down since August, up before" true?)
- v4's trades with / against / sideways to the regime: n, win rate, SL share, R

**Methods:**
- A1: the earlier models M1 logistic (C 0.1, scaled), M2 boosting (depth 3, lr 0.05, 200 rounds, min leaf 50, l2 1)
  and M3 forest (500 trees, min leaf 30). Features: the 27 earlier ones plus the trend features.
- A2 regime-matched: M1 and M2 trained only on the training trades from the same coin regime as the test trade
  ("learn from the same kind of market"); with fewer than 60 such training trades, all training trades.
- A3 rules without ML (the simplest form of the idea):
  - A3a: skip trades against the coin's regime
  - A3b: skip trades against BTC's regime
  - A3c: skip trades against both
- Pools: all coins together (with coin flags), and each coin alone. A1/A2 skip the worst 20% or 30%, with the threshold
  taken from the training predictions.

**Walk-forward**, as in the earlier rounds:
- History in 3-month test blocks; Fwd in monthly blocks that also learn from the agent's own trades.
- Training trades closed at least 3 days before the block starts.

**Controls:**
- C1: v4's numbers per coin and window equal the earlier round's.
- C2: shuffled training labels for every combination (the chance level).
- C3: the canary (R plus noise) must give an AUC far above 0.5.
- C4: the asserts on closed daily candles.
- C6 (new): A1 with the trend features shuffled across trades. If it does as well as A1, the trend adds nothing.

**Pass rule (unchanged):** per coin, in each of T1, T2 and Fwd, the skipped trades have a higher SL share AND a lower R a
trade than the kept ones; AND the exact random-skip chance over T1+T2 is below 0.05. The pass count is read against the
shuffled count.

## Task B: indicator signals judged on 60 candles, per timeframe

**Candles** (research/tools/ml_sixty_data.py): Binance futures.
- 1d and 4h: outside.db from 2020, then the journal's candles after its end.
- 15m: long4 (2022-09-18..2026-10-20), then the agent journal's 15m.
- 1h: the 15m candles summed (complete hours only).
- The splices are checked for missing candles.

**Signals:** the Python ports of the AGENT charts' indicators (research/tools/long_indicators.py, validated against
TradingView), at a candle's close:
- the Q-Trend arrow
- the Klinger histogram crossing 0
- the Squeeze momentum crossing 0
- the Zero Lag trend flip

**The judge (pre-registered):** a signal is right when, in the next 60 candles, the price went further its way than
against it. For a buy: the highest high minus the signal's close is greater than the signal's close minus the lowest
low. A sell is mirrored; a tie counts as wrong.
- A second judge, reported but not used for the pass: the close 60 candles later is beyond the signal's close.
- The 60 candles before: the "turn" share (a buy after a fall over the previous 60 candles that was right). These
  candles are also the model's main input; they are known when the signal comes.
- 60 candles is 60 days on 1d, 10 days on 4h, 2.5 days on 1h, 15 hours on 15m.

**B1 (descriptive, the user's question):** per coin, timeframe, indicator, side and window: the number of signals and
the share right on both judges, plus the turn share.

**B2 model inputs** (all known at the signal's close; asserted):
- the indicator and the side
- the previous 60 candles:
  - the return (signed by side)
  - where the close sits in their range
  - volatility
  - the slope
  - the share of up candles
  - the volume of the last 10 vs all 60
  - the distance to their high and low
- the indicator states at the signal:
  - the Klinger histogram's sign (signed) and size
  - the squeeze state and momentum (signed)
  - the Zero Lag trend (signed) and distance
  - the distance to the Q-Trend line
- the trend (Task A's idea):
  - the next timeframe up's Zero Lag trend (signed)
  - the coin's and BTC's daily regime (signed)
  - close / SMA200 (signed)
- the track record: each indicator's last 20 judged signals on this coin and timeframe, overall and on this side. A
  signal counts only once its 60 candles closed before the new signal.

**B3 walk-forward:**
- Training on everything before the test block:
  - 1d and 4h from 2020
  - 1h and 15m from 2022-10
- Test blocks: 3 months in T1/T2 and 1 month in Fwd (since 2026-08-01, to the last judged signal).
- Purge: a training signal counts only if its 60 candles closed at least 3 days before the block starts.
- Models M1 and M2; pools: each coin alone, and all three together. Shuffled labels for every combination, plus the
  canary.

**B4 decision and pass rule:**
- The model keeps its best 50% of signals; the threshold is the median of the training predictions.
- Per coin, timeframe, model and pool, in each of T1, T2 and Fwd: the kept signals are right more often AND move more
  their way after 60 candles (close to close, signed) than the skipped ones; AND the exact chance over T1+T2 of that
  many right signals among the kept is below 0.05.
- The pass count is read against the shuffled count.

**B5 (the bridge to v4's trades and SL):**
- Each v4 trade gets the 15m model's P(right) for its trigger, the newest 15m Q-Trend arrow on its side at or before
  the entry.
- Veto the worst 30% (the threshold from the training signals' predictions).
- Judged with Task A's pass rule and measures.

## Checks against bugs

- every feature from candles closed at or before the signal / entry (asserts)
- no training signal whose judge window reaches into the test block
- shuffled labels for every combination
- the canary
- C1 reproduction of v4's numbers
- the indicator counts compared with the 12-03 round (ind_data.log, same Python ports) where they overlap: the 15m
  Q-Trend arrows per coin

## Results (2026-12-03, runs 08:40-09:25 UTC)

Logs and outputs:
- Task A: data/research/ml/trend.log and trend_2026-12-03.txt (ml_trend_data.py, ml_trend.py)
- Task B: data/research/ml/sixty_data.log and sixty.log (ml_sixty_data.py, ml_sixty.py)

**Fixed during the build:**
- The BTC days stopped at outside.db's last day (10-29), because the journal keeps no BTC 1h. ml_trend_data.daily_btc
  now adds the journal's 5m candles summed to days (overlap difference 0).

**Checks:**
- C1:
  - v4 per coin and window equals the second round exactly.
  - Task B's 15m signal counts in T1/T2 equal the 12-03 round's: XRP Q-Trend 355/355 and 640/640, Klinger 2232 and
    3866/3865, Squeeze 926 and 1641, Zero Lag 382/383 and 708/707; SOL and ETH match the same way.
- The candle splices have 0 gaps.
- Canary AUC:
  - Task A: 0.89-0.91
  - Task B: 0.67-0.89 (the canary is the 60-candle close move plus noise, only partly the excursion judge)
- Shuffled AUC: Task A 0.45-0.49; Task B 0.47-0.50. The one exception is 1d Fwd at 0.76, from very few signals.

### Task A

**D1a, regimes:**
- Since 1 Aug: XRP -13%, ETH -11%, SOL -2%, BTC -6%, yet 50-67% of the days were in the up regime. The fall came
  mostly in November.
- 2023-24 was mostly up (SOL +538%, BTC +126%). 2024-26 was mixed (XRP +78%, SOL -50%, ETH -24%).

**D1b, v4 with / against the coin's regime:**

| Coin | Since 1 Aug: with | Since 1 Aug: against | History |
|---|---|---|---|
| XRP | +0.54R | +0.15R | not better with the regime (T1 -0.07R vs +0.03R) |
| ETH | +0.38R | +0.04R | T1 +0.15R vs +0.22R; T2 +0.02R vs -0.08R |
| SOL | +0.48R | +0.47R | with the regime worse in T2 |

The trend relation flips between periods, so history teaches the opposite of what has worked since August.

**Pass counts:**
- A1 (trend features, M1/M2/M3): 1 of 36 pass; shuffled 0 of 36. The pass is M3 forest [all], skip 30%, on XRP:
  - T1: SL 71% skipped vs 49% kept; 39 of 124 SL avoided for 14 winners; won 49.4% vs 43.7%
  - T2: SL 64% vs 51%
  - Fwd: 18 skipped; SL 56% vs 37%; 10 SL avoided, 8 winners lost; won 59.6% vs 56.0%; net +24.2 -> +21.8R
- A2 (trained on the same regime only): 1 of 24 pass; shuffled 2 of 24. The pass is M2 [all], skip 30%, on XRP; in
  Fwd: 21 skipped, 13 SL and 8 winners; SL 62% vs 33%; won 63.0% vs 56.0%; R -0.17 vs +0.51; net +24.2 -> +27.7R.
- C6 (trend features shuffled): 0 of 24. Since 1 Aug its skips were worse on SL and R in 3 of 24 combinations; A1's
  in 7 of 36, shuffled labels 9 of 36. The trend adds a little in history, but nothing since August.
- A3 rules (skip against the coin's regime, against BTC's, against both): 0 of 9.
  - ETH against its regime is ok in T2 and since 1 Aug: Fwd 23 skipped, SL 48% vs 33%, won 59.3% vs 52.0%.
  - It fails in T1, where the trades against the regime made +0.22R.
- SOL: every model reverses since August (AUC 0.38-0.48). The skipped SOL trades won.

**Accounts (from $150, T1 / T2 / Fwd), v4: $281 / $237 / $735:**

| Version | T1 | T2 | Fwd |
|---|---|---|---|
| A1 forest, XRP only | $392 | $212 | $657 |
| A2 regime, XRP only | $281 | $196 | $709 |
| A3a on all coins | $160 | $120 | $389 |
| A3a on ETH only | $210 | $265 | $678 |

No version raises the money since August.

**Task A verdict:** 2 of 60 ML combinations pass, both on XRP; the shuffled labels also pass 2 of 60, so this is the
chance level. The XRP pattern is the same one as in both earlier rounds, and with the trend it now also holds since
August on SL share and win rate. It does not raise the money, and the other coins reverse.

### Task B

The first run was stopped by Claude Code for low system memory at the 15m report stage. On the user's ask
(12-03) the script was changed to read only the needed columns (1d output checked identical) and `ml_sixty.py 15m`
was rerun (2,315 s; output data/research/ml/sixty_15m.log and sixty_2026-12-03_15m.txt).

**B1, the signals right on the 60-candle judge:**
- Every timeframe is about 50%: 1d 51.8% (1,416 signals), 4h 50.7% (9,019), 1h 50.7% (23,994), 15m 49.9% (95,282).
- 15m examples since 1 Aug:
  - XRP Q-Trend: buy 47%, sell 57%
  - SOL Q-Trend: buy 43%, sell 48%
  - ETH Q-Trend: buy 48%, sell 51%
- "Turn" (a buy after a fall, or a sell after a rise, that proved right) is 20-28% everywhere.
- 1d has 3-10 Q-Trend signals per coin per window, too few to judge.

**Pass counts (per coin, M1/M2, pools coin and all):**
- 1d: 0 of 12; shuffled 0.
- 4h: 2 of 12; shuffled 0. Both are XRP [coin]:
  - M1: kept right 59.8% vs skipped 38.9% (T1), 54.5% vs 52.5% (T2), 59.1% vs 38.2% (Fwd, 93 kept of 161); p 0.001
  - M2 also passes; p 0.001
- 1h: 0 of 12; shuffled 1 of 12.
- SOL and ETH 4h models reverse (AUC 0.28-0.44 since August).

- 15m: 1 of 12; shuffled 0. The checks: canary AUC 0.71-0.74, shuffled 0.49-0.50.
  - XRP M1 [all] passes (p 0.002) on very small gaps: right kept 52.5% vs 47.6% (T1), 50.0% vs 49.7% (T2),
    51.3% vs 48.9% (Fwd); the 60-candle move +0.05/-0.01/+0.18% vs -0.11/-0.02/-0.26%. AUC 0.51-0.54.
  - SOL and ETH: every model fails; AUC 0.48-0.52.

**B5, the 15m model on v4's trades (veto the worst 30%):** 1 of 12 pass; shuffled 0. All 2,725 trades found a Python
Q-Trend arrow (median 10 minutes before the entry).
- XRP M1 [coin] passes (p 0.021):
  - T1: 81 skipped, 44 SL avoided, 34 winners lost, SL 54% vs 54%, R +0.022 vs +0.052
  - T2: 170 skipped, 104 SL avoided, 62 winners lost, SL 61% vs 50%, won 48.3% vs 44.6%, net +43.2 -> +63.1R
  - Fwd: 18 skipped, 8 SL avoided, 10 winners lost, SL 44% vs 40%, won 56.1% vs 56.0%, net +24.2 -> +21.7R
  - Since August it loses money: more winners lost than SL avoided.
- SOL and ETH: every model fails in at least one window.

**Verdict:** 3 of 48 pass (all XRP: 4h M1/M2 and 15m M1), shuffled 1 of 48; B5 1 of 12, XRP only, and it lowers
XRP's net R since August. No indicator signal on any timeframe is judged better than a coin flip by these inputs on
SOL or ETH. Nothing goes into the agent.
