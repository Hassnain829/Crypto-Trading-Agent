# The Zero Lag band break, and three more ideas for chop (pre-registered 2026-12-03)

## Why

The user, 2026-12-03, looking at BTC 1D on Market_check (screenshot):
- In a bullish trend, a red candle that closes below the green band starts a fall.
- In a bearish trend, a green candle that closes above the red band starts a rise.

They see it on almost every timeframe. They asked to check it on every timeframe, how v4 could use it, and how it does in sideways markets. They also approved the three chop ideas offered on 12-02.

**What the rule is in the script** (research/pine/zerolag_algoalpha.pine, AlgoAlpha v4, 70 / 1.2):
- The shaded band lies between the basis (ZLEMA 70) and the outer band (basis ± 1.2 × the highest ATR70 of 210 candles).
- A close below the lower band in an up-trend is `crossunder(close, zlema − volatility)`. That is the script's own turn to bearish, the ▼ label. The opposite close is the ▲.
- So the user's rule is the Zero Lag trend flip, with the candle's colour as a second condition.

**Tested before:**
- **The flip as v4's trigger on 15m** (with Klinger, the candle and the filters, 11-08 tournament): 4,072 trades, -0.026R, ~0.
- **The Zero Lag trend as a filter** on its own timeframe, 1h and 4h (10-28 / 10-30): every one failed half 1.

**New here:**
- The flip as a signal on its own, on 5m, 15m, 1h, 4h and 1D.
- As an exit, as a quality tier and as a daily filter for v4.
- In ranges against trends.

This file is written before any result is seen.

## Data

- **History, 2022-10..2026-10:** data/research/long4 candles (1m, 5m, 15m) for XRP, SOL, ETH and BTC. 1h and 4h are summed from 15m. 1D is from outside.db.
  - The halves are H1 before 2024-10-01 and H2 after.
- **Since 1 Aug 2026:** the agent's journal candles. 1D is outside.db plus the journal's 1h, as on 12-02.
- **v4's trades:** as on 12-02 (journal-news v0-e78944 for the history; v0-d1d9b2 + its replay since 1 Aug).
- **Zero Lag:** a numpy copy of research/tools/long_indicators.zerolag, checked equal to it.
- **Costs:**
  - market entries and stops pay taker 0.05% + 0.02% slippage
  - limit entries and targets pay maker 0.02%
- **No look-ahead:** a flip is known at its candle's close. Trades enter at the next candle's open. Daily values come from the day before.

## Part Z: the Zero Lag band break ("ZB": a flip whose candle has the matching colour)

**Z1. Does the break predict, on each timeframe (5m, 15m, 1h, 4h, 1D)?**
- **(a) Direction:** the share of ZB signals with the price on their side after 3, 12 and 48 candles, against the base rate of that side over all candles.
- **(b) Flip to flip:** enter at the next open, exit at the next open after the opposite flip. This is the script's own trend system.
- **(c) The plan:**
  - Enter at the next open.
  - The stop is at the basis, the target at 1.5R.
  - The time limit is 288 candles on 5m, 288 on 15m (3 days), 72 on 1h, 30 on 4h and 20 on 1D.
  - A candle that reaches both counts as the stop.
- **(d) Chop vs trend:** (c) split by the day's ER10 < 0.30 and CHOP14 ≥ 61.8. This is a report only.
- **A timeframe passes if (b) or (c) is:**
  - positive on XRP/SOL/ETH in H1, H2 and since 1 Aug
  - PF ≥ 1.1 in each
  - not negative on BTC in H1 and H2

**Z2. In v4**
- **Z2a, an exit:**
  - A v4 trade is closed at the next 15m open after an opposite flip on 15m.
  - A second version does the same with an opposite flip on 1h.
  - The trades are re-walked on 1m candles with the tracker's rules.
  - Passes if v4's R a trade is better in H1, H2 and since 1 Aug.
- **Z2b, a tier:**
  - A v4 trade is "ZB-aligned" when a same-side ZB happened on 15m or 1h in the 8 hours before its entry.
  - Passes if aligned trades beat the others in all three windows, and an account with the aligned trades at 3% beats today's in all three windows (DD at most 5 points worse).
- **Z2c, a daily filter:** skip v4 trades against the 1D Zero Lag trend of the day before. The pass rules are the 12-02 skip rules:
  - the skipped trades lose in all three windows
  - the kept trades beat all trades
  - random p < 0.05
  - the account is better, with DD at most 5 points worse

## Part C: chop

**C1. The consolidation breakout engine**
- **The box:** the high and low of the last 7 closed daily candles. It counts when its width is at most 2.5 × ATR14 (daily, day before).
- **The entry:** during the next day, a 15m close above the box high is a long and one below the low a short. The entry is at the next 15m open, taker.
- **The stop** is at the box's middle; **the target** is at 1.5R.
- **The limits:** 5 days at most, and one trade per coin per day.
- **It passes if:**
  - it is positive in H1, H2 and since 1 Aug
  - PF ≥ 1.1 in each
  - it has at least 60 trades in each half
  - BTC is not negative

**C2. Chop on 4h for v4's trades.** Each rule skips trades in chop, with the 12-02 skip-rule pass:
- 4h CHOP14 ≥ 61.8
- 4h Bollinger (20, 2) width in the lowest 20% of the last 120 4h candles
- 4h ER over 12 candles (48 h) < 0.20

**C3. Exits in chop only.** For v4 trades whose day had ER10 < 0.30 (the one weak spot of 12-02):
- (i) the target is at 1R when that is nearer than the plan's
- (ii) the stop moves to the entry once +0.75R is reached

They are re-walked on 1m. Each passes if those trades' R a trade beats the plan's re-walk in all three windows, and the account is better in all three (DD at most 5 points worse).

Nothing that passes changes the agent without a forward record and the user's yes.

## Results (2026-12-02 21:15-21:30 UTC; research/tools/zerolag_chop_test.py; data/research/zerolag_chop_2026-12-03.txt, the corrected 1D part in zerolag_chop_2026-12-03_1d.txt)

**Nothing passes. v4 stays as it is.** The numpy Zero Lag equals long_indicators on 6,000/6,000 candles.

**Z1, the break on its own.** On 5m-4h, the price goes back into the band more often than it follows the break. After 3 candles it is on the break's side only 42-49% of the time, against a base of 50%.

| Timeframe | Breaks (XRP/SOL/ETH) | Plan R a trade, H1 / H2 / since 1 Aug | Flip to flip, % a trade |
|---|---|---|---|
| 5m | 32,698 | -0.26 / -0.26 / -0.40 | -0.16 / -0.15 / -0.17 |
| 15m | 10,670 | -0.14 / -0.13 / -0.15 | -0.21 / -0.12 / -0.11 |
| 1h | 2,597 | -0.04 / -0.02 / -0.04 | -0.06 / +0.27 / -0.04 |
| 4h | 611 | -0.00 / -0.15 / -0.35 | -0.37 / +0.22 / -0.60 |
| 1D | 120 | +0.00 / +0.10 / +0.79 (4) | +0.9 (PF 1.08) / +8.2 (PF 1.86) / +5.7 (1) |

- **1D** is daily trend following: strong in trending years, about flat in 2022-24. It fails the rule by PF 1.08 < 1.1 in H1, and has almost no trade since 1 Aug.
  - Outside the plan, the first run wrongly counted 2020-22 in H1. 2020-09..2022-09 alone: +19.9% a trade, 32 trades.
  - Its place would be the daily trend engine (Phase 7), not v4.
- **(d), chop vs trend days:** no steady difference on any timeframe.

**Z2, in v4** (3,461 trades re-walked on 1m, equal to the stored R):
- **Exit after an opposite 15m break:** +0.038 → -0.012R (H1), +0.035 → +0.011R (H2), +0.331 → +0.189R since 1 Aug. The H1 account fell from $390 to $73.
- **The same exit on 1h:** H1 worse; H2 and since 1 Aug about equal.
- **The tier (a same-side break in the 8 h before):** aligned trades are better in H1 (+0.043 vs +0.017R) and since 1 Aug, but worse in H2 (+0.028 vs +0.076R).
- **The 1D trend filter:** the trades against the daily trend made money in H1 (+0.047R) and H2 (+0.029R).

**C1, the consolidation breakout:**
- XRP/SOL/ETH: H1 +0.039R (PF 1.09), H2 +0.109R (PF 1.25), since 1 Aug -0.114R (35 trades).
- BTC: H2 -0.110R.

**C2, 4h chop skips:**
- **CHOP14:** the skipped trades made money.
- **The Bollinger width in its lowest 20%:** the account was better in H1 ($496 vs $416) and H2 ($749 vs $478, DD 41% vs 54%), but worse since 1 Aug ($536 vs $708), and the skipped trades made money in H1 and since 1 Aug. This is the nearest miss.
- **ER12 < 0.20:** -13.5R skipped in H2, but +22.6R in H1 and +14.0R since 1 Aug.

**C3, exits in chop (a 1R target, or break-even at +0.75R):** worse in H2 and since 1 Aug.

**Two leads, not pre-registered here:**
- The daily break belongs in the planned daily trend engine.
- On 5m-4h the price usually comes back into the band after a break. A fade test would need its own plan, and small moves meet costs.
