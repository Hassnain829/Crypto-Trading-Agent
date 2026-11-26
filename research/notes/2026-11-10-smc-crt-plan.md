# 2026-11-10: phase 3, SMC and CRT with and without v4 (plan, fixed before any result)

The user watched three reels (CRT, the multi-timeframe ladder, liquidity; research/notes/2026-11-10-videos-crt-mtf-liquidity.md)
and put Smart Money Concepts [LuxAlgo] on Market_check. Then the user's idea: a copy of the script with numeric outputs
(research/pine/smc_luxalgo_agent_values.pine, on Market_check since 11-10 as "SMC + Agent Values").

The user's questions:
- Can SMC give a better stop, more quantity (size) and better profit in v4?
- Does SMC work without v4?
- Does the video's CRT work on 4h or 1h?

## Tools

- **smc_port.py**: a Python port of the LuxAlgo script (version 7.0) with the user's settings.
  - Internal structure 5 and swing structure 50, confluence filter on.
  - Order blocks: ATR(200) filter, High/Low mitigation.
  - EQH/EQL: 3 bars, 0.1 ATR.
  - FVG: auto threshold.
  - It must reproduce TradingView's values on the user's chart before it is used. The test data is BTCUSDT 1W on
    Market_check (438 candles), compared with Binance's own weekly candles: the 16 alert flags, trends, levels, order
    blocks, FVGs and the premium/discount position.
- 4h and 1h candles are built from the 15m candles on the UTC grid.
- v4 trades come from fastbt.py, the copy validated against the engine: 4 years with the Python Q-Trend/Klinger flags,
  since Aug with the agent's TradingView flags.
- Fills and exits as v4:
  - limit entries at the maker fee, filling when a minute trades through the price
  - stop first when stop and target fall in the same minute
  - no target fill in the entry minute
  - stops pay the taker fee plus 0.02% slippage
  - a 72 h time stop
- Accounts:
  - the user's rules at a flat 2% (indicator_tournament.account): 12% open-risk budget, max 5 open, 2 a coin,
    opposite signals skipped
  - 3% for a tier-A test
  - every account starts at $150
- Periods: the 4-year halves (2022-10 to 2024-09, 2024-10 to now), and since 1 Aug 2026.

## A. Without v4

| | Strategy | Rules |
|---|---|---|
| A1 | CRT 4h + 15m (the video) | C1 is a closed 4h candle. C2 sweeps C1's high and closes inside C1's range (bearish; bullish mirrors). After C2 closes and until C3 ends, there must be a 15m internal bearish structure break (CHoCH or BOS, the stand-in for CISD) after C2's high, and a 15m bearish FVG formed since C2 opened. Limit sell at the newest such FVG's lower edge, valid until C3 ends. Stop at C2's high, target C1's low. |
| A2 | CRT 1h + 5m | The same on 1h candles, with 5m structure and FVGs; valid until the next 1h candle ends. |
| A3 | SMC multi-timeframe ladder (the second reel) | The 4h swing trend (SMC on 4h candles) is bullish (bearish mirrors). A 15m internal bullish CHoCH. Limit buy at the top of the newest bullish internal order block the 15m structure stored, valid for 12 candles (3 h). Stop at that block's bottom, target 3R (the reel's "small stop, big target"). |

The reel's 1h key levels and 3m entry are left out: the agent has no 3m chart, and levels as targets are tested in B5.

**Pass rule for A:**
- R a trade > 0 after costs in both 4-year halves
- profit factor ≥ 1.1
- the flat-2% account above $150 over 4 years and since Aug

## B. With v4 (only v4's signals; one change each)

| | Change | Rule |
|---|---|---|
| B1 | Quantity | 3% risk when the 4h SMC swing trend agrees with the trade, otherwise 2%. |
| B2 | Quantity | 3% risk when a CRT the trade's way (A1's 4h condition only) closed in the last two 4h candles, otherwise 2%. |
| B3 | Filter | Skip v4 signals against the 4h SMC swing trend. |
| B4 | Stop | The stop at the 15m SMC internal structure level (the last internal pivot low for a long, high for a short) instead of the 10-candle swing, when it is on the right side. The target stays 1.5 × that distance, and the 1.5% minimum stop still applies. |
| B5 | Target | The target at the nearest SMC liquidity at least 1R beyond the entry: internal or swing high/low, EQH/EQL, or the previous day's high/low. If there is none within 3R, keep 1.5R. |

**Pass rule for B** (the same as the tournaments):
- B1 and B2: tier-A trades beat the others in R a trade in both halves.
- B3, B4 and B5: R a trade above v4's in both halves.
- All: the 4-year account above v4's, with the drawdown at most 5 points deeper, and the since-Aug account not lower.

**Then:**
- A change that passes goes to the shadow book first. It is not a switch.
- Eight candidates are tested, so one may pass by chance. Both halves plus the since-Aug check are the guard.

## Results (2026-11-10 19:12 UTC; research/tools/smc_tests.py, data/research/smc_tests.txt)

**Checks first:**
- smc_validate.py: the Python port equals TradingView's "SMC + Agent Values" on 17,917 of 17,917 values (437 closed
  BTC weeks, every output and alert). Two Pine details had to be copied:
  - the script runs from the symbol's first candle
  - removing an element inside for...in skips the next element on that candle
- open_custom reproduces v4's own trades 927/927, 1352/1352 and 785/785.

**A. Without v4 (flat 2%, $150):**

| | Trades | Won | R a trade | PF | 2022-24 | 2024-now | Since Aug | Account 4 years (DD) | Account since Aug |
|---|---|---|---|---|---|---|---|---|---|
| A1 CRT 4h + 15m | 917 | 57% | -0.035 | 0.92 | -0.002 | -0.063 | -0.055 | $61 (63%) | $141 |
| A2 CRT 1h + 5m | 2132 | 60% | -0.057 | 0.86 | -0.090 | -0.031 | -0.062 | $8 (96%) | $133 |
| A3 SMC ladder | 2200 | 24% | -0.255 | 0.73 | -0.223 | -0.286 | -0.224 | $0 | $69 |

- CRT wins often, but a win is about 0.7R and a loss a full 1R. The entry comes after part of the move to the
  range's other side, and costs are paid on top.
- The ladder's order-block stops are tight: noise and fees take them.

**B. With v4** (v4 at a flat 2%: 4 years +0.043R, $1,299, DD 58%; since Aug +0.356R, $360, DD 10%):

| | Result | 4-year account (DD) | Since Aug |
|---|---|---|---|
| B1 3% with the 4h SMC trend | the trades WITH the 4h trend are worse: +0.019R vs +0.064R, in both halves | $689 (76%) | $436 |
| B2 3% after a CRT the trade's way | better in 2024-now (+0.068R vs +0.022R), worse in 2022-24 (+0.029R vs +0.054R) | $1,494 (69%, 11 points deeper) | $467 |
| B3 skip against the 4h trend | +0.014R | $143 (86%) | $289 |
| B4 stop at the 15m internal structure | +0.017R | $130 (77%) | $230 |
| B5 target at SMC liquidity | +0.031R | $718 (64%) | $338 |

**Verdict:** all eight fail the fixed rule. v4 stays as it is. B2 is the only mixed one: better overall and since Aug,
but worse in 2022-24 and with a deeper drawdown.

The agent's reads stayed normal during the run (idle priority): 7 s and 15 s.
