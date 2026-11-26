# 2026-11-10: three reels from the user (CRT, multi-timeframe analysis, liquidity) — phase 1, what they teach

The user downloaded three Facebook reels (two by @tradewithsampati; the CRT one in the same style) and asked what they
teach and whether the agent can use them. Frames were taken every 2 s (ffmpeg). The audio is Hindi, transcribed with
faster-whisper large-v3-turbo in a scratch venv (not the agent's .venv).
- The liquidity reel's audio was not transcribed: Claude Code stopped the job when the VPS ran low on memory. Its
  frames are clear.
- While the tools were installed (17:00-17:15 UTC), the agent's reads slowed:
  - two 5m candles were read late
  - the SOL and ETH 1h snapshots of 16:00 failed
  - no 15m read or signal was missed
  Heavy jobs on this VPS must run at idle priority, between cycles.

## 1. Candle Range Theory (CRT) for Beginners (65 s)

What it says, translated:
- Every candle has a high and a low. If price sweeps a candle's high but closes back below it, the market may now go to
  that candle's low. The reverse works the same way.
- On the 4H chart, wait for the side whose liquidity price takes. Bearish: price goes above the high and closes back
  below it. That is the CRT high (CRH), and the target is the CRT low (CRL).
- Go to the 15-minute chart for the entry. There, a change in state of delivery (CISD) lines up with a clear fair value
  gap (FVG).
- Enter inside the FVG, stop just above the swing high, target the CRT low.

The frames show the same steps:
1. A big 4h candle defines CRH and CRL.
2. The next 4h candle wicks above CRH and closes inside the range.
3. On 15m, price breaks below the last up-leg's start (CISD) and leaves an FVG.
4. A short at the FVG with the stop above CRH reaches CRL.

## 2. Multi Timeframe Analysis (49 s, @tradewithsampati)

| Timeframe | What to look at |
|---|---|
| 4H | the major trend, bullish or bearish |
| 1H | key levels: support, resistance and liquidity |
| 15m | a structure shift: is the trend reversing? |
| 5m | the setup forming, with order blocks and FVGs |
| 3m | the precise entry: a small stop and a big target |

## 3. Liquidity in 50 seconds (42 s, @tradewithsampati; frames only)

- "Liquidity swap": a wick goes above an obvious high and the candle closes back below it. Breakout buyers are trapped
  and price falls.
- "Liquidity sweep": a long wick goes below an obvious low and the candle closes back above it. Breakdown sellers are
  trapped and price rises.

## What the agent already has, and what is new

**Already in v4, or tested:**
- The 15m Q-Trend flip is v4's "structure shift".
- The 5m dip entry is v4's lower-timeframe entry.
- Tier A uses the 4h chart breakout and BTC's 12 h move.
- 1h and 4h trend filters failed half 1 on v4. They help in trends and hurt in chop.
- Liquidity (10-18, 10-19):
  - "Liquidity Sweep" and LuxAlgo signals alone on 1h had no robust edge over 14 months.
  - Only 9% of our stop-outs were sweeps.
  - Liquidity pools before the target do not separate good from bad trades.
- Small stops: every stop tighter than v4's loses on these coins (11-10: the minimum-stop and lookback sweeps; the 0.75
  and 0.8 stop multipliers). This argues against "small stop, big target".

**Not tested yet:**
- CRT on 4h or 1h, with or without the 15m CISD + FVG entry.
- Order block / FVG zones for the entry, stop or target.
- 1h liquidity levels as targets.
- A 4H-trend + 15m-shift + 5m-zone stack built from SMC structure, rather than from Zero Lag trends.

## Rules exact enough to test (draft; the phase-3 plan fixes them before any result)

**CRT, bearish** (bullish is the mirror):
- C1 is a closed 4h candle: CRH is its high, CRL its low.
- C2 is the next 4h candle, with high > CRH and close < CRH, closing inside C1's range.
- After C2 closes and before C3 ends, a 15m CISD: a close below the open of the last up-close 15m candle run that made
  C2's high, with a bearish 15m FVG in that move.
- Entry: a limit inside the FVG.
- Stop: above C2's high, the swing high.
- Target: CRL.
- Same costs and 72 h timeout as v4.

**With v4:**
- tier A when a v4 signal agrees with a CRT of the last 4h candle
- the target at CRL/CRH instead of 1.5R
- the stop beyond an order block

**Without v4:**
- CRT alone
- an SMC stack: 4h structure, 15m CHoCH, then a 5m order block or FVG entry, with the stop beyond the zone and the
  target at the next 1h liquidity

Phase 2 (reading the user's SMC indicator on Market_check) decides which structure and zone definitions to use.
