# 2026-11-10: finding trade setups from SMC (approved by the user on 2026-11-13)

The user: the SMC indicator gives no signal of its own. It shows where things are on the chart: structure, order blocks,
FVGs, liquidity. Use its boxes and labels across timeframes, plus candle shapes, to find the setups that made money in
the past, and trade them when they form again.

## Building blocks (smc_port.py, identical to TradingView's values)

**Starts (where a trade can begin):** a closed 15m candle with one of these events. The side follows the event.

| | Event |
|---|---|
| T1 | internal CHoCH |
| T2 | internal BOS |
| T3 | swing BOS or CHoCH |
| T4 | liquidity sweep: a wick beyond the latest internal or swing high/low, or an EQH/EQL, and a close back inside |
| T5 | a touch of an unbroken order block of the trade's side, closing outside it |
| T6 | a touch of a fair value gap of the trade's side |
| T7 | a 1h CRT just completed |
| T8 | a 4h CRT just completed |
| T9 | v4's own signal |

**Conditions (yes/no), from closed candles only:**

| | Condition |
|---|---|
| C1-C3 | the swing trend on 15m / 1h / 4h is the trade's way |
| C4-C5 | the internal trend on 1h / 4h is the trade's way |
| C6-C7 | the price is in discount (long) or premium (short) on 1h / 4h |
| C8-C9 | the price is inside an order block of the trade's side on 1h / 4h |
| C10 | the price is inside a 1h FVG of the trade's side |
| C11 | liquidity was taken against the trade in the last 8 candles (EQL/EQH, or the previous day's low/high) |
| C12 | the start candle is an engulfing |
| C13 | the start candle is a pin bar (wick ≥ 2× body, against the trade) |
| C14 | the start candle's body is ≥ 1.5× ATR(14) |
| C15 | BTC moved ≥ 1% the trade's way in 12 h |
| C16 | a 4h CRT the trade's way in the last 2 candles |

**One trade rule for every setup (v4's), so only the setup differs:**
- a limit order at the next 1m open
- the stop at the 15m internal structure point, or the sweep's extreme for T4
- v4's 1.5% minimum stop
- a 1.5R target and 72 h at most
- the same costs as v4

## The search

Every start alone, and with one or two conditions: 9 × (1 + 16 + 120) = 1,233 setups a side.

## Validation (fixed now)

1. **Choose** only on 2022-10..2024-09. A setup needs ≥ 150 trades, R ≥ +0.10 a trade and PF ≥ 1.2.
2. **Confirm** on 2024-10..2025-12, never used for choosing: R ≥ +0.05 a trade, PF ≥ 1.1, ≥ 60 trades.
3. **Final check** on 2026-01..now: R > 0 a trade. For T9 setups also since Aug on the agent's TradingView flags.
4. **Chance check:** the same pipeline on mirrored trades (the opposite side). Setups that pass on mirrored data show
   how many passes chance alone gives. A real edge needs clearly more passes than the mirror.

**Then:**
- A setup that passes 1-3 and beats the chance check goes to the shadow book first. The demo never trades it directly.
- If nothing beats the chance check, SMC stays a picture for the user's own analysis.

## Addendum 2026-11-13 (written before any result)

The user approved the search ("2 SMC setup ki talash shuru karo"). They also asked two more questions:
- How do SMC traders build setups, and which setups are the most popular?
- What do SMC setups make alone, with v4, and both together?

Web research of 11-13 (TradingView ideas, LuxAlgo and ICT-education pages; no peer-reviewed source, and no independent
test that found an edge) gives one common sequence. The trader first marks the higher-timeframe bias and the liquidity
pools. Then they wait for a sweep, then a structure shift on the lower timeframe, then an entry in a fair value gap, an
order block or the Fibonacci OTE zone (0.62-0.79). The target is the opposite liquidity.

### Popular models, added as starts

Each model keeps its own entry and stop. The rest stays as before: 1.5R, 72 h, v4's 1.5% minimum stop, the same costs.
Shorts are the mirror image.

| | Model | Rule (long) |
|---|---|---|
| T10 | Sweep, structure shift, FVG (the "confirmation model") | **Trigger:** a T4 sweep, then an internal break up within 12 candles, then a new bullish FVG within 3 more candles.<br>**Order:** a limit at the FVG's top for 12 candles.<br>**Stop:** the lowest low since the sweep. |
| T11 | BOS, then an order block retest (continuation) | **Trigger:** an internal or swing BOS up that stores an order block.<br>**Order:** a limit at the block's top for 24 candles.<br>**Stop:** the block's bottom. |
| T12 / T13 / T14 | OTE (Fibonacci) on a 15m / 1h / 4h leg | **Trigger:** a new internal pivot high is confirmed while the internal trend is up. The leg runs from the last internal low to that high.<br>**Order:** a limit at the 0.705 retracement for 24 candles of that timeframe. It is cancelled if the price first goes above the high. It is skipped if the price already reached 0.705 before the pivot was confirmed.<br>**Stop:** the leg's low. |
| T15 | Breaker block retest | **Trigger:** a bearish order block broken by a close above it.<br>**Order:** a limit at its top for 24 candles.<br>**Stop:** its bottom. |
| T16 | Turtle soup | **Trigger:** a 15m wick below the previous day's low, with a close back above it and the previous close above it.<br>**Order:** enter at the next open.<br>**Stop:** the wick. |
| T17 | Judas swing (Power of 3) | **Trigger:** the Asian range is 00:00-06:00 UTC. The first 06:00-11:00 candle that wicks below its low and closes back above it, with no earlier close below it in the window.<br>**Order:** enter at the next open.<br>**Stop:** the window's low. |

Not added:
- **Silver Bullet:** T10 inside the New York 10-11 window, so T10 + C18 covers it.
- **Unicorn** (breaker + FVG): too rare.
- **CRT:** tested on 11-10.

### Two more conditions

- **C17:** the 15m close is in the 0.62-0.79 retracement of the leg of the last 48 1h candles. For a long, the low comes before the high.
- **C18:** the ICT killzones in New York time: London 02:00-05:00 and New York 07:00-11:00, with US daylight saving time.

So there are 17 starts with 172 condition sets each: 2,924 setups a side.

### Clarifications of the trade rule

- **Stops:**
  - T1-T3, T5 and T6: the 15m internal pivot low (long) when it is below the order price, else v4's 10-candle low.
  - T4, T7, T8, T16 and T17: the sweep's extreme. For CRT that is candle 2's low (long) or high (short).
- **One position at a time:** a setup holds one trade a coin and side. A new start while its trade is open is ignored.
- **Mirror:** the uniform rule on the opposite side, at the same decision candle, with the opposite structure stop.

### T9 (SMC conditions on v4's own trades)

- **Beat the rest of v4:** in each period the condition's trades must also beat the rest of v4's trades (R a trade higher).
- **Then the account:** as tier A (3% vs 2%) or as a filter, it must beat flat v4:
  - over 4 years and in each half
  - with the drawdown at most 5 points deeper
  - since Aug on the TradingView flags, not lower
- **Chance check:** the same pipeline with the condition labels shuffled among v4's trades (5 shuffles).

### SMC alone, with v4, and both together

- **SMC alone:** the passing setups as their own account (the user's rules, flat 2%, $150).
- **Both together:** v4 and the passing setups in one account. It must beat v4 alone over 4 years, in each half and since Aug, with the drawdown at most 5 points deeper.
- **Descriptive only:**
  - the 3 best setups picked on 2022-10..2024-09 alone (at least 150 trades), traded from 2024-10 on alone and together with v4
  - this shows what picking SMC setups in 2024 would have done afterwards

**Change after the XRP code check (11-13, before the full run):** the mirror above made almost no trades. Right after a
start, the opposite structure point is next to the price, so v4's 1.5% minimum stop skipped nearly every mirrored trade,
and the chance count meant nothing. The mirror is now the same trade reflected: the same entry moment and price, with the
stop and the target at the same distances on the other side. A mirror exists exactly when the real trade does, so
both sides have the same trades and only the direction differs. The real trades and the pass rules are unchanged.

## Results (2026-11-13; research/tools/smc_mining.py, data/research/smc_mining.txt and .json)

5,848 setups: 17 starts x 172 condition sets x 2 sides, on XRP/SOL/ETH from 2022-10. The run takes 216 s at idle
priority. Run twice: identical results.

**The chance check fails.** Passing setups at each step, real vs chance (the mirror; for T9 the shuffled labels):

| | Chosen | Confirmed | All three |
|---|---|---|---|
| Real | 21 | 5 | 4 |
| Chance | 39.6 | 5.2 | 3.0 |

**The four that pass all three steps** (R a trade in choose / confirm / final):
- T9 short + C15 (v4's shorts when BTC fell >= 1% in 12 h): +0.231 / +0.087 / +0.339; the rest of v4 +0.034 / +0.032 /
  +0.184. As tier A: $2,346 vs $1,359, but the drawdown is 65% vs 58%, so it fails. This is v4's own tier-A BTC factor
  at a lower threshold.
- T9 short + C4 + C16: +0.125 / +0.062 / +0.570. It fails the account (tier $1,407, DD 65%).
- T9 short + C6 + C7 (v4's shorts in the 1h and 4h premium): +0.135 / +0.058 / +0.245. As tier A: $2,454, but DD 63%, so
  it fails narrowly.
- T2 long + C1 + C15 (an internal BOS up in a 15m uptrend while BTC rose >= 1% in 12 h): +0.122 / +0.068 / +0.097.
  - Alone: $278 over 4 years (DD 24%).
  - With v4: $1,890 vs $1,359 (DD 50% vs 58%), both halves higher, since Aug $409 vs $377.
  - It is the only SMC-alone pass. The mirror gives about 1 such pass by chance, and its strength is the BTC condition,
    which v4 already uses.

**Each start alone** (long and short; R a trade over the three periods; account from $150 over 4 years):
- **Lose or stay about 0:**
  - internal CHoCH ($31)
  - internal BOS ($77)
  - liquidity sweep ($50)
  - order block touch ($21)
  - FVG touch ($40)
  - 1h CRT ($9) and 4h CRT ($9)
  - breaker ($75)
  - turtle soup ($96)
- **Do not hold up afterwards:** the popular "sweep, shift, FVG" model made +0.141R on longs in 2022-24, then -0.048R
  and -0.104R ($282, half 2 $137). BOS + OB retest has too few trades (the 1.5% minimum stop removes most OB stops).
- **The least bad: OTE (Fibonacci 0.705 on a 15m leg).**
  - Both sides together: +0.033 / +0.096 / +0.066. Its mirror: -0.046 / -0.13 / -0.245.
  - It fails the fixed per-side bar: too few trades, and longs were -0.059R in 2022-24.
  - The 1h and 4h legs are mixed.
- **v4 by side** in this sample: longs -0.016 / +0.004 / -0.074, shorts +0.095 / +0.047 / +0.230.

**SMC conditions on v4's trades (section 5):**
- **The trend conditions (15m/1h/4h agreement) make v4's longs worse in most periods**, as on 11-10.
- **1h discount/premium is the most even.** Longs: +0.043 / +0.145 / -0.038 vs the rest -0.055 / -0.107 / -0.104. It does
  not reach the +0.10 bar.

**Descriptive:**
- **The three best setups of 2022-24, traded from 2024-10:** alone $150 to $98; with v4 $356, against v4 alone $515.
  Picking SMC setups by their past would have hurt.
- **Each start with v4** (section 8): most are below v4 alone.
- **OTE is the exception** (smc_mining_ote.py, data/research/smc_mining_ote.txt). OTE on a 15m leg with v4 makes $4,576
  vs $1,359 (halves $559 / $1,230 vs $397 / $515).
  - About $600 of that is slots alone: the same trades at R = 0 give $1,983. They block 72 v4 trades that made -11.9R.
  - The rest is the OTE trades' own +49R.
  - Its mirror with v4 gives $483.
  - Since Aug it is lower: $364 vs $377.
  - This was found after looking at many results, so it is a hypothesis, not a pass.

**Verdict by the plan:**
- Nothing beats the chance check. SMC stays a chart for the user's own reading, and v4 is unchanged.
- The one idea worth its own fresh test is OTE on a 15m leg. The test would be pre-registered, on coins it has never seen
  (BTC 4 years and the 13-coin set), before any shadow test. It needs the user's yes.
