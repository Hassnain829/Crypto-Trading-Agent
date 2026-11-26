# 2026-11-13: SMC location + pattern trigger, on higher and lower timeframes (plan, fixed before any result)

## What the user asked

On 11-13 the user said what they meant earlier:
- SMC is not an indicator and gives no signal. It is for analysis, and for the setup and its confirmation.
- The setup itself comes from chart patterns and candlestick formations, on the higher and the lower timeframe.
- The agent now depends only on indicators. The user wants it to have its own logic that finds patterns and candle
  formations and builds a trade from them.
- They also asked how many candles a chart pattern needs.
- They also said: an idea that fails a backtest should not be thrown away, because the market's mood changes every
  year, and it changed a lot in the last two years.

This is research only: no agent or TradingView change.

## How traders combine them (web research 11-13; teaching material, not tested evidence)

They work top-down:
- **The higher timeframe** gives the bias and the place (point of interest):
  - the structure trend
  - an order block or FVG
  - discount or premium
  - a swept liquidity pool (equal lows, previous lows)
  - a key swing level
- **The lower timeframe** gives the moment: a candle formation (engulfing, pin bar, morning star), a chart pattern (double
  bottom, inverse H&S, a flag or wedge breakout), or an SMC structure pattern (Quasimodo, swing failure, CHoCH).
- **Common stacks:** 4h > 1h > 15m (day trading) and 1d > 4h > 1h (swing).
- **Patterns read the SMC way:**
  - equal highs/lows (double tops/bottoms) are liquidity that gets swept
  - the Quasimodo is "over and under": a new high that sweeps, then a break of the low, and an entry back at the left
    shoulder
  - the swing failure pattern (SFP) is a wick beyond a swing that closes back inside
  - Wyckoff's spring is a sweep of a range low

## The setups

A setup = a **location** on the higher timeframe + a **trigger** on the lower timeframe + one trade rule.

### Timeframe pairs

| Higher timeframe (where) | Lower timeframe (when) |
|---|---|
| 4h | 15m |
| 1h | 15m |
| 4h | 1h |
| 1d | 4h |

5m triggers are left out: 5m signals lost every year after costs (2026-10-20).

### Locations

SMC values come from smc_port.py (the user's settings). The higher-timeframe candle is the last one closed at the
decision. Each location is shown for a long; a short is the mirror image.

| | Location |
|---|---|
| L0 | none (the pattern alone, the baseline) |
| Z1 | the trigger candle touches a higher-timeframe bullish order block (internal or swing) |
| Z2 | it touches a higher-timeframe bullish FVG |
| Z3 | its close is in the higher-timeframe discount (below the equilibrium of the trailing range) |
| Z4 | a higher-timeframe candle swept a low (internal or swing pivot, or equal lows) and closed back above, in the last 3 higher-timeframe candles |
| Z5 | the higher-timeframe swing trend is up |
| Z6 | its low is within 0.5 higher-timeframe ATR(14) of the higher-timeframe internal or swing low |
| Z7 | any point of interest: Z1 or Z2 or Z4 or Z6 |

### Triggers on the lower timeframe

Each trigger is shown for a long; a short is the mirror image.

**Candle formations** use the definitions of patterns_test.py / patterns_more.py, including their prior-trend
condition:

| | Formation |
|---|---|
| K1 | engulfing |
| K2 | hammer or dragonfly doji (pin bar) |
| K3 | morning star, morning doji star, abandoned baby |
| K4 | piercing line, kicker, counterattack |
| K5 | harami, harami cross, three inside up |
| K6 | tweezer bottom, matching low |
| K7 | three white soldiers, three outside up |
| K8 | marubozu (a momentum candle) |

**Chart patterns** (breakout close), with the logic of patterns_test.py / patterns_more.py:

| | Pattern |
|---|---|
| C1 | double bottom |
| C2 | inverse head and shoulders |
| C3 | triple bottom |
| C4 | wedge broken up (falling or rising) |
| C5 | bull flag |
| C6 | triangle or rectangle broken up |

**Structure patterns:**

| | Pattern |
|---|---|
| S1 | Quasimodo. Pivots in order: a high H0, a low L1, a high H1, a lower low L2 (the head, a sweep of L1), then a close above H1. A limit at L1 (the QML) for 24 candles, the stop at L2. |
| S2 | Swing failure: the candle wicks below the last confirmed pivot low and closes back above it. |
| S3 | An internal CHoCH up (smc_port on the lower timeframe). |

### Frame size (how many candles a pattern uses)

C1-C6, S1 and S2 run with three pivot sizes:

| Pivot k | Pattern windows |
|---|---|
| 3 candles each side | as now: double tops 5-60 candles apart, H&S up to 80, triples up to 100, triangles and wedges 60, flags 5-20 |
| 5 | the windows x 5/3 |
| 8 | the windows x 8/3 |

So a pattern uses about 60, 100 or 160 candles.

### The trade

- **Entry:** at the 1m open after the trigger candle closes, with v4's limit rule (it fills when that minute trades
  through). S1 uses its limit at the QML.
- **Stop:** the pattern's extreme (the formation's lowest low for a long; the chart pattern's stop as in the catalog;
  the sweep wick; for S3 the internal low).
- **Target and hold:** 1.5R, at most 72 h (96 h for 4h triggers), v4's costs (fastbt).
- **Two stop rules:**
  - (a) skip stops under 0.3% (costs dominate below that)
  - (b) v4's rule, skip stops under 1.5%
- **One position at a time:** a setup holds one trade a coin and side.
- **Chance check:** the reflected trade (the same entry, stop and target at the same distances on the other side).

All of this gives 4 pairs x 33 triggers (K1-K8 and S3, plus C1-C6, S1 and S2 at three frames) x 8 locations x 2 stop
rules x 2 sides: 4,224 setups.

## Judging (fixed now)

**Periods:**
- **H1:** 2022-10..2024-09, the old market
- **H2:** 2024-10..now, the last two years
- also by year, for the report

**Categories** (the mirror gives the chance count of each):

| Category | Rule |
|---|---|
| Robust | n >= 60, R >= +0.05 and PF >= 1.1 in both H1 and H2, and R > 0 in the latest 12 months (2025-11..now) |
| Works now | in H2 n >= 80, R >= +0.10 and PF >= 1.2, and R > 0 in the latest 12 months; anything in H1 |
| Worked before | in H1 n >= 80, R >= +0.10 and PF >= 1.2; in H2 R <= 0. Kept in the "memory" library. |

**Does SMC help patterns?**
- For each trigger and pair: R with each location, against the same trigger with no location (L0).
- Real against mirror.

**The user's "mood changes" test (walk-forward):**
- **Each quarter from 2023-10:**
  - Score every setup on the trades it closed in the last 12 months: total R, with at least 30 trades.
  - Trade the 5 best in the next quarter. A trade at the same coin, side and minute counts once.
- **Chance:** the same procedure on the mirrored setups.
- **Accounts:** the user's rules, flat 2%, $150. The picks alone, v4 alone, and v4 + the picks. From 2023-10, in two
  halves (2023-10..2025-03 and 2025-04..now), and since Aug (v4 on TradingView flags).
- **It passes when:**
  - the picks make R > 0 a trade, above the mirror picks, in both halves
  - v4 + the picks beat v4 alone in both halves, with the drawdown at most 5 points deeper
  - since Aug it is not lower

**Then:**
- A robust setup that beats chance, or a passing walk-forward, is proposed for the agent: first as shadow records
  (counterfactual), then for the demo, only with the user's yes.
- Everything else goes into a library and is still recorded forward, so a setup that fits a returning market can be
  seen. Nothing is deleted.

**Added after the XRP code check, before the full run (11-13):** a second chance check, time-shifted trades.
- **Why:** the mirror is biased for trades whose stop sits at a structure level (the formation's low, the head of a
  Quasimodo). The reflected trade's target then lies beyond that level, so the mirror loses more often than chance.
  "Better than the mirror" can come from the stop's place, not from the pattern's timing.
- **How it works:** every real trade is repeated at a random moment 1-30 days earlier or later on the same coin and
  side, with the same stop distance in %, the same fill rule, 1.5R and hold.
- A setup family must beat both checks.
- The walk-forward's picks must also beat the picks made the same way among the shifted setups.

## Results (2026-11-13; research/tools/smc_patterns.py, data/research/smc_patterns.txt and .json)

4,224 setups: 4 timeframe pairs x 33 triggers x 8 locations x 2 stop rules x 2 sides, on XRP/SOL/ETH from 2022-10.
Each setup also has its mirror and its time-shifted trades. The run takes 1,200 s at idle priority. The agent's cycles
stayed normal (about 4 s).

**Triggers alone (no location):**
- **15m:** every candle formation loses after costs, -0.10R to -0.21R. Their time-shifted copies lose as much, so the
  formation's timing adds nothing. Chart patterns: -0.04R to -0.10R.
- **1h:** about 0 or below.
- **4h:** about 0, for example engulfing +0.006 / +0.009 and three soldiers/outside +0.049 / +0.024.
- With the 1.5% minimum stop, the results are about 0.

**Does an SMC location help?**
- On average, no. Order block, FVG, discount/premium, HTF trend, key level and "any POI" leave R unchanged or lower.
- **The one exception: a 4h liquidity sweep in the last 3 4h candles.** On 4h>15m it improves 14 of 33 triggers in both
  halves (mirror 4, shifted 4), by +0.022 / +0.030R on average.

**Categories** (real vs mirror / shifted):

| | Real | Mirror | Shifted |
|---|---|---|---|
| Robust | 57 | 56 | 57 |
| Works now | 95 | 63 | 40 |
| Worked before | 36 | 68 | 37 |

- **Robust equals chance.** 52 of the 57 robust setups are shorts. The shifted shorts are robust as often (46), so this is
  the period's drift for shorts, not pattern timing.
- **More setups worked in the last two years than chance gives**, mostly bearish patterns in the 2025-26 fall. The
  user's "the mood changed" shows in the data.
- The most even single setups do not hold on their neighbours (another frame, timeframe or stop rule):
  - 15m head-and-shoulders top (k5, 1.5% stop): every year positive, but k3, k8 and the 1h version are not
  - 15m bearish CHoCH at a 4h key level (1.5% stop): every year positive, but the 0.3% version, the 1h>15m and the 4h>1h
    versions are not
  - 4h bearish SFP: works at k5/k8; the bullish SFP loses
  - These are what luck gives among 4,224 setups.

**Frame size:** bigger patterns lose less.
- On 15m, k8 (about 160 candles) beats k3 (about 60) for double, H&S, triple and triangle. Double: -0.046 / -0.042 at k3,
  -0.016 / +0.005 at k8.
- On 4h, k5 (about 100 candles) is the best for triple, flag and Quasimodo, but with few trades (57-72).

**The walk-forward fails.** Every quarter, the 5 setups with the most R in the last 12 months were traded next:
- the picks: -0.077R and -0.063R a trade in the two halves
- the mirror picks: +0.007 / -0.073; the shifted picks: -0.040 / -0.042
- the picks alone: $150 to $1; v4 + the picks: $4, against v4 alone $835 (from 2023-10)

Last year's winners did not keep winning. The mood shows only after the fact.

**Verdict by the plan:**
- Nothing passes, and v4 is unchanged.
- **Candidates for a pre-registered test on coins never seen** (BTC 4 years, the 13-coin set), together with OTE-15m:
  - the 4h liquidity sweep as a location for 15m patterns
  - the bearish 15m CHoCH at a 4h key level
  - the bearish 4h SFP
- The pattern brain (chart reading, library, forward records) is proposed separately:
  research/notes/2026-11-13-pattern-brain-design.md.
