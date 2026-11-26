# 2026-11-13: the untested methods of the video list (plan, fixed before any result)

## What the user asked

On 11-13 the user said "1,2 shuru krdo". Step 2 tests the list items that were never tested, in the same way as the SMC
and pattern studies:
- RSI divergence
- stochastic
- volume profile
- moon phases
- Renko
- Elliott waves (with the video's wave rules)
- harmonic patterns

Each is tested alone, and as a condition on v4's trades.

This is research only: no agent or TradingView change.

**Already tested before, so not repeated:** about 40 candle formations, 16 chart/breakout patterns, Heikin Ashi, PSAR,
MACD, Supertrend, Donchian, RSI 50, VWAP, trendlines, SMC, FVG, order blocks, market structure, BOS/CHoCH, support and
resistance (swing levels), and Fibonacci (OTE).

**Left out:** Gann angles. A Gann angle needs a price-per-candle unit, and on a crypto chart that unit is a free choice, so
there is no rule that is not fitted.

## The video's rules (from the user's .txt of the video's on-screen text, 11-13)

- **Elliott:** 5 waves up, then a, b, c.
  - wave 2 cannot be longer than wave 1, and usually pulls back to the 0.618 Fibonacci level
  - wave 3 must be the longest of waves 1, 3 and 5
  - wave 4 must stay above the peak of wave 1, and usually pulls back to the 0.382 level
  - "BUY" at the end of the pullback
- **Moon:** the new moon is bullish, the full moon bearish.
- **Renko:** a new block for every 1% change in price.
- **Harmonics:** Bat, Gartley, Butterfly, Crab (X, A, B, C, D).
- **Oscillators** (RSI, stochastic) "work best in sideways markets"; oversold means buy.
- **Divergence:** price higher highs with lower highs on RSI means sell.
- **Volume profiles** show the strength behind the price.

## The methods as rules

Each rule is shown for a long; a short is the mirror image. "Pivot k" means a swing high/low with k candles on each
side; it is known k candles after it.

| | Method | Trigger (the candle that closes it) | Stop |
|---|---|---|---|
| D1 | RSI(14) regular divergence | two consecutive pivot lows 5-60 candles apart (x k/3): the price makes a lower low, RSI a higher low; when the second pivot is confirmed and the close is above it | the second low |
| D2 | RSI(14) hidden divergence | the price makes a higher low, RSI a lower low (trend continuation) | the second low |
| O1 | RSI(14) leaves oversold | RSI crosses above 30 | lowest low of the last 10 candles |
| O2 | stochastic (14, 3, 3) cross in oversold | %K crosses above %D with both below 20 | lowest low of the last 10 candles |
| O3 | stochastic leaves oversold | %K crosses above 20 | lowest low of the last 10 candles |
| V1 | volume profile: value-area-low rejection | the profile of the last 96 candles (volume spread over each candle's range, 50 price bins, value area 70%): the candle trades below the value-area low and closes back above it | the candle's low |
| V2 | volume profile: value-area breakout | the close moves above the value-area high from inside the value area | the profile's point of control |
| M1 | moon: new moon long, full moon short | the first 4h candle that opens after the new moon (long) or the full moon (short) | lowest low of the last 10 4h candles |
| N1 | Renko 1% reversal | percentage Renko on 15m closes, box 1% (reversal 2 boxes): the first up brick after 2 or more down bricks | the lowest brick's bottom |
| N3 | Renko 3% reversal | the same on 1h closes with a 3% box | the lowest brick's bottom |
| E3 | Elliott wave 3 | pivots P0 low, P1 high, P2 low: P2 above P0 (wave 2 shorter than wave 1) and wave 2 retraced 0.5-0.786 of wave 1; when P2 is confirmed, and the close is above P2 | P2 |
| E5 | Elliott wave 5 | pivots P0..P4: P2 above P0, wave 3 longer than wave 1, P4 above P1 (wave 4 above wave 1's peak), wave 4 retraced 0.236-0.5 of wave 3; when P4 is confirmed | P4 |
| H1 | harmonic Gartley | pivots X, A, B, C: AB = 0.618 XA, BC = 0.382-0.886 AB; a limit at D = 0.786 XA if CD is 1.27-1.618 BC; for 24 candles (x k/3) after C is confirmed | X |
| H2 | harmonic Bat | AB = 0.382-0.5 XA, BC = 0.382-0.886 AB; D = 0.886 XA, CD 1.618-2.618 BC | X |
| H3 | harmonic Butterfly | AB = 0.786 XA, BC = 0.382-0.886 AB; D = 1.27 XA, CD 1.618-2.24 BC | D - 0.13 XA |
| H4 | harmonic Crab | AB = 0.382-0.618 XA, BC = 0.382-0.886 AB; D = 1.618 XA, CD 2.24-3.618 BC | D - 0.13 XA |

- Ratio tolerances: a single ratio (0.618, 0.786) is allowed +-5% of itself.
- D1, D2, E3, E5 and H1-H4 run with pivot k = 3, 5 and 8 (about 60, 100 and 160 candles), like the chart patterns.
- **Timeframes:** 15m, 1h and 4h triggers. Exceptions: M1 is on 4h only; N1 uses 15m closes and N3 1h closes.

## The trade (as the SMC + pattern study)

- Entry at the 1m open after the trigger candle closes, with v4's limit rule (it fills when that minute trades through
  it). H1-H4 use their resting limit at D.
- 1.5R target. At most 72 h on 15m/1h triggers, 96 h on 4h triggers. v4's costs.
- Two stop rules: (a) skip stops under 0.3%; (b) v4's rule, skip stops under 1.5%.
- One position at a time per coin and side.
- **Chance checks:** the mirror (reflected) trades, and the time-shifted trades (the same side and stop % at a random
  moment 1-30 days away).

## Judging the methods alone (fixed now)

**Stage 1, on XRP/SOL/ETH, 2022-10..now:**
- A setup (method x timeframe x pivot k x stop rule x side) is **robust** when:
  - in both halves (H1 2022-10..2024-09, H2 2024-10..now): n >= 60, R >= +0.05 and PF >= 1.1
  - and R > 0 in the latest 12 months (2025-11..now)
- It is a **candidate** when it is robust and its R is above its mirror's and its shifted trades' R in both halves.
- The robust counts of the real, mirror and shifted setups are reported side by side.

**Stage 2, on the unseen coins** (the same groups as research/notes/2026-11-13-unseen-coins-plan.md):
- Every candidate runs on BTC and AVAX (2022-10..2026-10) and on ADA, BNB, DOGE, LINK, LTC, NEAR, SUI, ZEC
  (2025-06..2026-10).
- It **passes** when all four hold:
  1. pooled n >= 100, R >= +0.05, PF >= 1.1
  2. above its mirror and its shifted trades
  3. R > 0 on at least 60% of the coins with 10 or more trades
  4. R > 0 in both BTC/AVAX halves and in the 1.5-year group
- Candidates are chosen by the rule, never by hand.

## As a condition on v4's trades (fixed now)

v4's trades come from fastbt.py: 4 years on Python Q-Trend/Klinger, and since Aug on TradingView flags. Each condition
is read at the trade's decision (the confirming 15m candle's close), for the trade's side:

| | Condition "with" (for a long) | Timeframes |
|---|---|---|
| c-D1 | a regular bullish RSI divergence confirmed in the last 12 candles (pivot k = 5) | 15m, 1h |
| c-D2 | a hidden bullish RSI divergence confirmed in the last 12 candles (k = 5) | 15m, 1h |
| c-O1 | RSI under 30 in the last 3 candles | 15m, 1h |
| c-O2 | stochastic %K under 20 in the last 3 candles | 15m, 1h |
| c-V | the entry is below the point of control of the last 96 candles | 15m, 1h |
| c-M | the moon is waxing (new to full) | - |
| c-N | the last Renko brick is up (1% on 15m, 3% on 1h) | 15m, 1h |
| c-E | an Elliott wave-3 or wave-5 setup the trade's way in the last 12 candles (k = 5) | 1h, 4h |
| c-H | a harmonic D the trade's way filled in the last 12 candles (any of H1-H4, k = 5) | 15m, 1h |

**Step 1, the R split:** a condition goes on when "with" beats the rest of v4's trades by >= +0.05R in both halves,
with >= 100 trades in each half; and when that gap is larger than in 4 of 5 label shuffles (the condition's series
moved by a random 1-30 days).

**Step 2, the accounts** (only the conditions that pass step 1): the user's rules, $150, from 2022-10:
- as a tier-A reason: 3% when "with", else 2%
- as a filter: skip the trades "against" (the opposite condition holds)
- It **passes** when the account beats v4 alone in both halves, the drawdown is at most 5 points deeper, and since Aug
  (TradingView flags) it is not lower.

## Then

- **A method that passes alone:** it goes into the pattern brain's setup library with a "passed" mark and is proposed for
  the shadow records. It reaches the demo only with the user's yes.
- **A condition that passes:** proposed as a tier-A reason or filter, as a shadow challenger first, with the user's yes.
- **Everything else** also goes into the pattern brain's library and is recorded forward (the user: the market's mood
  changes; nothing is deleted).

## Results (2026-11-13; research/tools/list_methods.py and methods_lib.py, data/research/list_methods.txt and .json)

The run took 2,282 s at Idle priority (XRP/SOL/ETH from 2022-10, then stage 2 on the 10 unseen coins).

**Each method alone** (long and short together, stop rule a; R a trade in H1 / H2):
- **15m:** every method loses after costs. RSI divergence -0.01 to -0.15R, Elliott wave 3 about -0.10R, stochastic and
  RSI oversold -0.10 to -0.15R, value-area rejection -0.15/-0.17R. Renko 1% is about 0 (-0.002 / -0.026).
- **1h:** about 0 or below. The best: Elliott wave 5 (k5) -0.005 / +0.224, value-area breakout -0.013 / -0.046.
- **4h:** about 0. The best: value-area breakout +0.075 / +0.064 (mirror -0.078 / -0.065, shifted -0.001 / +0.018).
- **Harmonics** complete rarely with the exact ratios (5-60 trades a frame on 15m), and their results are noise.
- **Moon (new moon long, full moon short):** -0.061 / -0.344R; its mirror (the opposite) made +0.248R in H2, which is
  the period's drift, not the moon.

**Categories** (setups = method x timeframe x stop rule x side; real (mirror / shifted)): robust 4 (7 / 6), works now 11
(14 / 6), worked before 5 (4 / 5). **The methods are no better than chance.**

**Stage 2 (the three candidates on the unseen coins):**

| Candidate | U4 H1 | U4 H2 | U1 | All | Mirror / shifted | Coins positive | Verdict |
|---|---|---|---|---|---|---|---|
| 1h Elliott wave 5 k3, short (a) | +0.094 | +0.149 | -0.120 | -0.017 (415) | -0.142 / +0.101 | 40% | fails |
| 1h Elliott wave 5 k5, short (a) | +0.011 | +0.041 | +0.034 | +0.032 (288) | -0.062 / -0.025 | 60% | fails (R < 0.05) |
| 4h value-area breakout, short (a) | +0.006 | -0.036 | +0.009 | -0.002 (492) | -0.030 / +0.047 | 50% | fails |

**As a condition on v4's trades (4 years, 3,067 trades):**
- **Only the regular RSI divergence on 15m (in the last 12 candles, the trade's way) passes step 1:** with it +0.085 /
  +0.113R, without +0.034 / +0.031R (207 and 278 trades with it), above all 5 label shuffles.
- **Step 2, the accounts (v4 alone $1,359, DD 58%, halves $397 / $515, since Aug $377):**
  - as a tier (3% when with): $1,808, halves $439 / $618, since Aug $441, **but the drawdown is 63%**, just over the
    5-point limit, so it **fails** by the rule
  - as a filter (skip trades against a divergence the other way): $1,710, but half 1 is lower ($377 vs $397), so it
    **fails**
- Everything else fails step 1. Some looked strong in one half only, the market's mood again:
  - entry below the 15m point of control: +0.227R vs +0.002R in 2022-24, then -0.015R worse in 2024-now
  - 4h Elliott setup with the trade: -0.177R in 2022-24, +0.098R in 2024-now
- RSI or stochastic oversold in the last 3 15m candles almost never meets a v4 trade (0-2 trades): v4 confirms after a
  move, not in an oversold candle.

**Verdict by the plan:** nothing passes; v4 is unchanged.
- **The nearest miss is the 15m RSI divergence as a tier-A reason.** The R split held in both halves and against chance;
  only the drawdown rule stopped it. That is the known pattern of bigger risk on a subset (more return, deeper
  drawdown), so it should not be added without forward proof.
- All the methods are in the pattern brain's library and are recorded forward. Recording the 15m RSI divergence on every
  v4 trade (as market_flow and CRT are) would show forward whether the split holds; that needs the user's yes.

## Per coin on XRP, SOL and ETH (the user asked, 11-13; research/tools/per_coin_1113.py, data/research/per_coin_1113.txt)

From the pattern brain's history (the same triggers, fills and costs; one position at a time per coin and side) and
fastbt for v4. n and R a trade, 2022-10..2024-09 | 2024-10..now.

- **The methods alone are negative on each coin on 15m** (stochastic, RSI oversold, value-area rejection, Elliott wave 3
  about -0.05 to -0.20R on XRP, SOL and ETH alike). On 4h the value-area breakout is positive on XRP (+0.043 / +0.056)
  and SOL (+0.176 / +0.106), about 0 on ETH; it failed on the unseen coins.
- **Moon:** XRP +0.273 / -0.331, SOL -0.194 / -0.490, ETH -0.259 / -0.207.
- **The 15m RSI divergence on v4's trades, per coin (with | without):**

| Coin | 2022-10..2024-09 | 2024-10..now |
|---|---|---|
| XRP | +0.013 / -0.006 (54 with) | +0.096 / +0.110 (82 with) |
| SOL | +0.098 / +0.009 (109) | +0.062 / -0.013 (116) |
| ETH | +0.139 / +0.141 (44) | +0.203 / -0.001 (80) |

  The pooled effect comes from SOL (both halves) and ETH (only 2024-now); XRP shows none. One more reason to record it
  forward and not trade it now (and no per-coin rules: the 10-29 lesson).
