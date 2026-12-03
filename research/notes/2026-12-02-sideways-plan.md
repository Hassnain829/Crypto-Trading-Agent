# Sideways markets: does v4 lose when the daily chart ranges, and what helps? (pre-registered 2026-12-02)

## Why

Live since 2026-11-28 05:47 UTC. By 2026-12-02 19:50 UTC: 6 closed live trades, 1 target (+0.66R), 4 stops, 1 timeout (-0.17R), -18.59 USDT. 3 trades are open. The demo took the same trades and lost the same (-6.6%).

The user's view (2026-12-02): XRP, SOL and ETH have moved sideways in one daily region, and the agent keeps losing in such markets. They asked what would work better when the daily chart ranges.

What was tested before, so that this test is new:
- **Chop on 15m** (signals in the last 48 candles; 10-19) failed.
- **The 4h trend** flips between halves.
- **BTC HMM states** (10-29) flip.
- **ER 24 h at or above 0.2** was better (+0.185R vs +0.031R, 7% of trades). It is a forward record only.
- **VWAP band mean reversion** (10-20) lost: -0.15R.
- **No daily-range regime or daily-range position** has been tested yet.

This file is written before any result is seen.

## Data

- **History:** 3,263 closed trades of the design, 2022-10 to 2026-10 (data/replay/journal-news.db, v0-e78944: 15m with the 5m dip of 60 minutes, no BTC skip), on XRP, SOL and ETH.
  - The halves are H1 2022-10..2024-09 and H2 2024-10..2026-10.
- **Forward:** the agent's own v4 trades since 2026-08-01 (v0-d1d9b2 + replay-v0-d1d9b2 in data/journal.db). Live and the demo took the same signals.
- **Daily candles:** data/research/outside.db 1d (to 2026-10-29). Later days are aggregated from the journal's 1h candles (checked equal on the overlap).
- **No look-ahead:** every daily measure uses only daily candles closed before the trade's UTC entry day. The range position also uses the trade's entry price.

## Measures (fixed)

| Name | Sideways when |
|---|---|
| M1 CHOP14, the Choppiness Index over 14 days | at or above 61.8 |
| M2 ADX14, Wilder's | below 20 |
| M3 ER10, the efficiency ratio of the last 10 daily closes | below 0.30 |

P20 is the entry's position in the last 20 days' range: (entry − 20-day low) / (20-day high − 20-day low), clipped to 0..1.

## Rules tested (fixed set)

- **S1, S2, S3:** skip v4 trades when M1, M2 or M3 says sideways.
- **L1, the range location:** when M1 says sideways, skip longs with P20 above 2/3 and shorts with P20 below 1/3. Only trades from the outer third toward the middle are kept ("buy low, sell high" in a range).
- **H1:** half risk instead of a skip when M1 says sideways (the account test only).
- **R1, a separate range engine:**
  - It trades only when M1 says sideways, on the 20-day range (high H, low L, width W, ATR14) as of the day before.
  - **Long:** a limit at L + 0.15W during the day, entered only if the day opened above it. The stop is at L − 0.25 ATR, the target at L + 0.5W.
  - **Short:** mirrored at H − 0.15W.
  - One position per coin. 5 days at most.
  - **Costs:** maker entry and target (0.02%); stops and timeouts pay taker 0.05% + 0.02% slippage.
  - If a stop and a target fall in the same 15m candle, the stop counts first.
  - It runs on 15m candles (data/research/long4 for history, the journal since 1 Aug).
  - BTC is the unseen coin.

## Pass rules (fixed)

- **A skip rule (S1-S3, L1) passes only if:**
  - The skipped trades lose in H1, in H2 and since 1 Aug (R below 0 in each).
  - The kept trades beat all trades in R a trade in each of the three.
  - The skipped trades lose more than 95% of random same-size skips in the same window (1,000 draws).
  - The account test is better in both halves and since 1 Aug, with a max drawdown at most 5 points worse. The account starts at $150 with A 3% / B 2%, a 12% budget, max 5 positions, 2 a coin, opposite skipped and the first position a coin always.
- **H1 passes** on the account test alone (the same three windows).
- **R1 passes only if:**
  - It is positive in H1, in H2 and since 1 Aug.
  - PF is at least 1.1 in each.
  - It has at least 60 trades in each half.
  - It is not negative on BTC.
- Nothing passes means v4 stays as it is. A pass changes nothing without the forward record and the user's yes.

## Part 2, written after part 1's results and before running it: a pause after losses

The user's complaint is a run of stops in chop. Two account rules are added. They were fixed before running and use the same three windows and the same account:
- **P1:** after 3 losing trades in a row (in the order they closed), no new entries for 24 h.
- **P2:** after 2 stopped trades on one coin within 24 h, no new trade on that coin for 24 h.

Each passes only if the account is better in H1, H2 and since 1 Aug, with a max drawdown at most 5 points worse.

## Results (2026-12-02 20:10 UTC; research/tools/sideways_test.py, data/research/sideways_2026-12-02.txt)

**Nothing passes. v4 stays as it is.**

**v4 does not lose when the daily chart ranges.** R a trade, sideways vs trending:

| Measure | H1 | H2 | Since 1 Aug |
|---|---|---|---|
| CHOP14 ≥ 61.8 | +0.068 vs +0.039 | +0.107 vs +0.031 | +0.491 vs +0.304 |
| ADX14 < 20 | +0.035 vs +0.044 | +0.108 vs +0.018 | +0.020 vs +0.346 |
| ER10 < 0.30 | -0.002 vs +0.080 | +0.032 vs +0.038 | +0.260 vs +0.376 |

**The rules:**
- **S1 and S2** skip trades that made money.
- **S3 (ER10)** is the nearest. Its skipped trades were flat in H1 (-1.5R on 686), but they made +28.4R in H2 and +20.6R since 1 Aug. Its account is $448 vs $477 in H2 and $389 vs $706 since 1 Aug.
- **L1** passes only since 1 Aug, on 9 trades.
- **H1:** half risk in a range lowers every window.
- **P1, the 24 h pause after 3 losses in a row,** is the classic regime split. H1 $735 vs $428 and since 1 Aug $872 vs $706, but H2 $172 vs $477 (DD 66% vs 54%).
- **P2:** worse in all three windows.

**R1, the daily-range engine, loses everywhere:**
- On sideways days: H1 -0.179R (44 trades), H2 -0.412R (30), since 1 Aug -0.328R (9).
- On every day: -0.080R, -0.052R and -0.305R.
- BTC is negative too.
- Buying the bottom of the 20-day range and selling its top does not work on these coins after costs. This agrees with VWAP mean reversion (10-20) and the oversold tests (11-13).

**The market now is not a daily range.** On 12-01:
- ADX14 is 33-45, a strong trend: the November fall.
- The 20-day ranges are 21-32% wide.
- ER10 is 0.14-0.23: the last 10 days were choppy.

What looks sideways is the chop after the fall.

**The live period** (the shadow book since 11-28): 11 trades, -0.327R, -3.6R.
- S3 would have skipped 8 of them, -2.97R.
- The opposite rule was about neutral there. It blocked two winners (SOL +1.75R, ETH +1.48R) and three losers (-3.13R).

**The account risk:** with the demo's rules, v4's 4-year account fell 63% (H1) and 54% (H2) from a peak, against 14% since 1 Aug. A run like this week's is normal for the strategy. The lever is the size of the risk, not a sideways filter.
