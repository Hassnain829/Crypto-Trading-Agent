# Two separate tasks: a sideways strategy, and a volume-confirmed Zero Lag direction on 4h/1D (pre-registered 2026-12-03)

The user corrected the 12-02/12-03 work, which had mixed two tasks:
1. **Find a strategy for sideways markets.** It must work on its own, without v4. Then check whether it helps when it runs together with v4: the range strategy in ranges, v4 in trends.
2. **The Zero Lag band on the higher timeframes as the agent's direction.**
   - A break counts only when the candle closes beyond the band and its volume is high. "Volume plays the key role."
   - It should show a trend reversal on 4h/1D, so the agent knows whether to go long or short with the trend.
   - On the lower timeframes the user sees that it does not work (12-03 agreed: 5m-4h breaks alone lose).

This file is written before any result is seen.

## Data and costs (as 2026-12-03)

- **History:** data/research/long4, 2022-09..2026-10, XRP/SOL/ETH, with BTC as the unseen coin. H1 is before 2024-10-01, H2 after.
- **Since 1 Aug 2026:** the journal.
- **4h and 1h** are summed from 15m, volume included. **1D** is outside.db plus the journal's 1h.
- **Costs:** taker 0.05% + 0.02% slippage on market entries, stops and time exits; maker 0.02% on limits and targets.
- **v4's trades:** journal-news v0-e78944 (history) and v0-d1d9b2 + its replay (since 1 Aug), as on 12-02.
- **The account:** $150, the demo's rules (A 3% / B 2%, 12% budget, max 5, 2 a coin, opposite skipped).

## Task 1: range strategies (they trade only when that timeframe's ADX14 is below 20)

**A. The 4h box**
- The box is the high H and low L of the last 30 closed 4h candles (5 days), W = H − L.
- During the next 4h candle, two limits rest: a long at L + 0.15W (if the price is above it) and a short at H − 0.15W (if the price is below it). A 15m candle trading through the level fills it.
- The stop is 0.25 × ATR14(4h) beyond the box, the target the middle (L + 0.5W). At most 3 days.

**B. The Bollinger return on 1h**
- BB(20, 2). A long when a 1h close back inside the lower band follows a close below it; a short is the mirror.
- The entry is the next open. The stop is the lowest low (highest high) of the last 3 candles; the target the middle band at the entry.
- Skipped when the target is under 1R. At most 24 candles.

**C. RSI on 1h**
- A long when RSI14 crosses up through 30, a short when it crosses down through 70.
- The entry is the next open. The stop is 1.5 × ATR14(1h), the target 1.5 × ATR14 (1R). At most 24 candles.

**Rules for all three:** one position per coin.

**A strategy passes alone if it:**
- is positive in H1, H2 and since 1 Aug
- has PF ≥ 1.1 in each
- has at least 60 trades in each half
- is not negative on BTC in H1 and H2

**With v4** (in each window, one account, every range trade at 2% risk):
- (i) v4 alone
- (ii) v4 plus the range strategy
- (iii) v4 paused while that strategy's own ADX says range, plus the range strategy

(ii) or (iii) passes if the account beats (i) in all three windows with a max drawdown at most 5 points worse.

## Task 2: the volume-confirmed Zero Lag direction on 4h and 1D

**The confirmed break** (Zero Lag 70 / 1.2):
- The candle closes beyond the band (the script's flip) and has the break's colour.
- Its volume is at least k × the mean volume of the 20 candles before it, with k = 1.5 or 2.0.

**The bias** flips only on a confirmed break. An unconfirmed flip leaves the bias as it was.

**Measures:**
- **2a. Does the volume matter?** The direction after confirmed breaks (3, 12 and 48 candles) against the base rate, with the unconfirmed breaks beside them. Plus the 12-03 plan trade (stop at the basis, 1.5R) for the confirmed breaks.
- **2b. The direction for v4 (4 rules: 4h or 1D × k):** skip v4 trades against the bias. Each uses the 12-02 skip-rule pass:
  - the skipped trades lose in all three windows
  - the kept trades beat all trades
  - random p < 0.05
  - the account is better, with DD at most 5 points worse
- **2c. Half risk against the bias:** the account test only.

Nothing changes in the agent without the user's yes.

## Results (2026-12-02 21:40 UTC; research/tools/range_and_bias_test.py; data/research/range_and_bias_2026-12-03.txt)

**Nothing passes. v4 stays as it is.**

**Task 1: range strategies alone** (R a trade, H1 / H2 / since 1 Aug):

| Strategy | Results | Trades |
|---|---|---|
| A, the 4h box | -0.070 / -0.120 / +0.091 | 473 / 453 / 76 |
| B, the Bollinger return on 1h | -0.242 / -0.302 / -0.497 | |
| C, RSI 30/70 on 1h | -0.167 / -0.169 / -0.814 | 63 / 66 / 11 |

- On BTC: A -0.07 / +0.06, B -0.24 / -0.52, C -0.40 / -0.22.
- **With v4, every combination is worse in every window.** For example, v4 + A in H2 ends at $71 vs $477; v4 + B since 1 Aug at $498 vs $706.
- With the 12-02 daily-range engine and the 12-03 consolidation breakout, five range strategies have now failed on XRP/SOL/ETH. A range's moves are small next to the costs and the stops.

**Task 2: the volume-confirmed Zero Lag direction.**

On 4h, volume helps a little. After 3 candles, high-volume breaks are on their side 44-46% of the time, low-volume ones 40%. That is still under 50%: the price first comes back. The plan trade is about 0 (+0.02 / -0.03R at 2x).

On 1D the high-volume breaks look better, but on tiny samples:
- H1: -0.08R (17 at 2x), +0.11R (24 at 1.5x)
- H2: +0.60R (10), +0.41R (19)
- BTC: +0.33R (14), +0.56R (6)
- since 1 Aug: 1-3 breaks

**As v4's direction, all fail:**
- **v4's trades against the bias were the better ones.**
  - 4h bias at 1.5x: the skipped trades made +0.094R (H1), +0.036R (H2) and +0.418R since 1 Aug; the kept ones -0.009R, +0.034R and +0.237R.
  - 1D bias at 1.5x: the skipped trades made +0.081R / +0.071R / +0.326R.
- **The higher-timeframe flip comes late.** Its band is 1.2 × the highest ATR70 of 210 candles. v4's 15m signals turn first and catch the new move.
- **Half risk against the bias** cuts the drawdown (H1 50-53% vs 63%, H2 38-46% vs 54%), but the money falls in every window.

**Lead:** the 1D high-volume break is daily trend following. If the daily trend engine is built, it can be one pre-registered entry rule next to the Donchian ensemble.
