# 2026-11-08: opposite signals while a position is open, and the market since 11-05 (plan, written before the results)

The user's questions (2026-11-08):
1. The agent's performance is poor and it opens few trades. Look at the market myself since the last closed position
   (SOL long, stopped 11-05 15:01 UTC): what opportunities were there, with the rules and indicators put aside?
2. The strategy before v4 opened more trades and made money.
3. Trades that would have made money were skipped because of the opposite direction. Find a way: when the new opposite
   signal has a higher probability, a stronger signal and more profit than the open trade, close the open trade and
   take the new one; or a better way.
4. Did the v4 research check the opposite skip since August? Re-run v4's 4-year account backtest and compare the ways
   of handling an opposite signal.

What was known before this test:
- 10-20 (on v6, 5m + 15m): the newer of two opposite positions usually wins (37 to 23 past, 13 to 2 forward); closing
  the older B position was better in all four halves (+0.323R vs +0.285R past, +0.520R vs +0.372R forward), a
  shadow-challenger candidate only.
- 10-21 (on C6, 15m only + one position a coin): an opposite signal that only closes (V2) halved the return; reversing
  (V3) failed (+69%, out-of-sample -17%).
- v4's own results (since Aug, 4 years) always used "opposite skipped". The other ways were never run on v4.

## Samples

- **4 years:** the design's trades (data/replay/journal-news.db, v0-e78944, XRP/SOL/ETH, 2022-10 to 2026-10-20).
  v4 = without the trades against a 2%+ BTC 12 h move; tier A = a (OI/Trendline) or c (4h chart breakout) or d (BTC
  12 h move with the trade), as in stop_size_test.py and exit_tp_data.py. The market price at a switch comes from the
  1m candles of data/research/long4/journal.db. Funding is left out, as before.
- **Since 2026-08-01:** v4's trades from the agent's own engine on its TradingView data: the gate replay
  (replay-v0-d1d9b2, 08-01 to 10-23) and the live shadow (v0-d1d9b2, from 10-24), as the gate and the live preview
  count them. Funding included.
- **Since the switch (10-24 01:30):** the same trades. The skip version must reproduce the real demo account (14 closed
  trades, 2 rejected for the opposite rule, $234.46): this checks the simulation.

## The account

The agent's own AccountEngine and rules: sizing, the 12% open-risk budget, max 5 open, the first position of a coin
always allowed, max 2 a coin, A 3% / B 2%, the 10x leverage cap, the market limits; $150. Only what happens on an
opposite signal changes.

An opposite signal: a new v4 trade fills while the account holds one or two positions on the same coin in the other
direction.

## Versions (fixed before the results; no tuning)

1. **skip** (today): the new trade is skipped.
2. **reverse**: close the open position(s) at market at the new fill (taker fee and slippage), then take the new trade.
3. **both** (hedge): keep the open position and also take the new one (allow_opposite true). On Binance this needs
   hedge mode.
4. **the user's idea, as probabilities:** p_old = the chance the open trade still reaches its target from here,
   p_new = the chance the new trade reaches its target. Switch (as reverse) when p_new > p_old, otherwise skip.
   - **4a, from the chart geometry only (nothing fitted).** A price walk without drift reaches the target before the
     stop with probability (distance to the stop) / (distance to the stop + distance to the target):
     p_old = (m + 1) / (R_old + 1) and p_new = 1 / (1 + R_new). m is the open trade's R at the moment, R_old and R_new
     the planned rewards in R from the fill (the dip entry changes them; the target stays at the trigger's).
   - **4b, learned.** Two logistic regressions, target-first as the outcome. The new trade: the geometry probability,
     tier, a STRONG signal and squeeze fired. The open trade at the moment of an opposite fill: the geometry
     probability, tier, hours open and side. Walk-forward: trained on one half of the 4 years and used on the other;
     for the since-Aug sample, trained on the 4 years before Aug.
5. **the user's idea, as expected profit** (my version). EV_new = p_new * R_new - (1 - p_new) - 0.06 (costs) in R of
   the new trade, times its $ risk. EV_keep = p_old * (R_old - m) - (1 - p_old) * (m + 1) in R of the open trade, times
   its $ risk. Switch when EV_new minus the closing cost is larger than EV_keep. The p's come from 4b.
6. **the older B closes** (the 10-20 candidate): switch when the open position is tier B; keep a tier-A position.
7. **a losing position closes:** switch when the open position is in a loss at that moment (m < 0).

With equal rewards 4a is the same as 7. They differ only where the dip entry changed the rewards.

## Pass rule (the same bar as the earlier research)

A version passes when, compared with skip:
- the 4-year account ends higher, with a max drawdown at most 5 points deeper;
- both halves (2022-10 to 2024-09 and 2024-10 to 2026-10, each from $150) end higher;
- since 1 Aug it ends at least as high;
- per opposite signal, the paired gain (the version's result minus skip's, in R at equal risk) is positive in both
  halves, with t >= 2 over the 4 years.

For 4b and 5 only out-of-sample decisions count. Anything that passes is proposed to the user. Nothing in the agent
changes without the user's yes.

## Market review (since 11-05 15:01 UTC)

- Charts of BTC, XRP, SOL and ETH with every v4 signal: taken or skipped, why, and what it would have made.
- What other rule sets would have done in the same days, with the agent's engine on its own TradingView data:
  - v3.1, the strategy before v4: 5m and 15m signals, no dip, no BTC skip, no position caps, opposite allowed
  - v4 without the minimum stop (the shadow already follows the skipped signals)
  - v4 with each opposite version
- The same comparison since 1 Aug and over 4 years. v3.1's 4 years are in data/research/long4/baseline.txt.

## Results (written after the run)

Tools:
- research/tools/opposite_test.py (the plan)
- opposite_detail.py (why)
- opposite_followup.py (exploratory: threshold rules, written after the results)
- old_vs_v4_replay.py (v3.1 against v4 since Aug)
- market_charts.py (charts)

Outputs: data/research/opposite_test.txt, opposite_detail.txt, opposite_followup.txt, old_vs_v4_replay_2026-08-01.txt and
charts_2026-11-08/.

**Checks:**
- The skip version, started on 10-24 at $219.06, reproduces the real demo account trade by trade: 14 closed, 2 rejected
  for the opposite rule, $234.46.
- Since 1 Aug the skip version equals the gate's live preview: $408.09, 103 closed.
- The v4 replay from 1 Aug matches the live shadow since 10-24: 80/80 signals, 80/80 taken or skipped, 16/16 results.
- The v3.1 replay matches the live v0-773ea9 shadow on its 1,335 shared signals, including 200/200 closed results.
- A hand check of the two real cases agrees with the simulation.

### No version passes

Accounts, $150, the user's rules; only the opposite handling differs.

| version | 4 years | 2022-24 | 2024-26 | since 1 Aug | since 10-24 |
|---|---|---|---|---|---|
| 1 skip (today) | **$1,751** (DD 59.7%) | **$408** | **$647** | $408 (DD 12.2%) | $160 |
| 2 reverse | $303 (DD 67.8%) | $219 | $208 | $393 | $176 |
| 3 both (hedge) | $491 (DD 61.0%) | $295 | $252 | $367 | $172 |
| 4a probability, chart geometry | $1,028 | $390 | $400 | $397 | $167 |
| 4b probability, learned | $771 | $341 | $343 | $401 | $176 |
| 5 expected profit, learned | $1,044 | $304 | $514 | **$443** | $169 |
| 6 the older B closes | $557 | $267 | $315 | $349 | $167 |
| 7 a losing position closes | $1,024 | $423 | $364 | $434 | $176 |

- Only version 7 beats skip in 2022-24, and only 5 and 7 beat it since 1 Aug.
- Every version loses over 4 years and in 2024-26.

**Each year from $150:**

| year | skip | reverse | hedge | 4a | 5 | 7 |
|---|---|---|---|---|---|---|
| 2022-10 to 2023-09 | $246 | $258 | $196 | $203 | $272 | $292 |
| 2023-10 to 2024-09 | $264 | $135 | $254 | $305 | $178 | $231 |
| 2024-10 to 2025-09 | $159 | $166 | $134 | $179 | $162 | $153 |
| 2025-10 to 2026-09 | **$565** | $120 | $223 | $254 | $305 | $260 |

- The selective versions win about half the years, never steadily.
- In the last full year skip is far ahead.

### Per opposite signal (4 years, 706 pairs)

Each open trade is counted once, with the first opposite trade that filled while it was open.

- The open trade held to its own exit made -0.227R and won 34%.
- Closed at the new fill instead, it would have made -0.304R.
- The new trade made +0.024R.
- The gains over skip are near zero (t from -0.70 to +0.51), and none is positive in both halves.
- Since Aug (34 pairs) the new trades did well (+0.312R) and switching would have helped, but t was at most 1.35.

| the open trade at the new fill | pairs | held | closed there | the new trade | reverse's gain |
|---|---|---|---|---|---|
| -0.5R or worse | 251 | -0.671R (target 12%) | -0.689R | +0.132R | +0.113R (both halves) |
| -0.5R to 0 | 287 | -0.170R | -0.292R | -0.037R | -0.159R |
| 0 to +0.5R | 136 | +0.210R | +0.161R | +0.034R | -0.016R |
| +0.5R or better | 32 | +0.887R | +0.645R | -0.307R | -0.549R |

**Why switching loses:**
- An opposite signal mostly comes in a choppy market.
- Closing the open trade there is worse than holding it, because the price often swings back. The new trade is about a
  coin flip.
- Only a trade already at -0.5R or worse gains nothing from holding. There, the new trade made +0.13R.
- Inside the accounts, the switches cost more:
  - Reverse closed 703 positions early at -0.302R each, and 125 of its 672 switches were switched again (whipsaw).
  - The hedge took 568 opposite trades at -0.076R each and crowded out 83 of skip's trades (+0.186R each).

### Exploratory follow-up (after the results): switch only at X R or worse

- **-0.5R** (the bucket edge of the 10-29 exits table): +0.040R a pair, t +1.01, positive in both halves. But the
  account loses over 4 years ($1,503 vs $1,751), in 2024-26 ($437 vs $647) and since Aug ($387 vs $408).
- **-0.25R:** the best 4-year account ($1,874, DD 47.7%). But 2024-26 $482 vs $647, the last year $352 vs $565, since Aug
  $386 vs $408, and +0.012R a pair.
- **-0.75R:** $1,578 over 4 years, and a little better since Aug ($424).
- None passes. The effect flips between periods.

### The two real cases since 10-24

Reverse would have done this:
- XRP: closed the short at -0.88R instead of -1.04R, and taken the long (+1.18R).
- SOL: closed the long at -0.43R instead of -1.02R, and taken the short (+1.75R).

The demo would be at $256.88 instead of $234.46. Over 4 years, cases like these are outweighed by the others.

### v3.1 (the strategy before v4) on the agent's own data

| | v3.1, with its own account rules (no caps, opposite allowed) | v4, today's rules |
|---|---|---|
| since 1 Aug | $496 (+230%), DD 23.7%, 212 trades | $408 (+172%), DD 12.2%, 103 trades |
| since 10-24 | $166 (+10.6%), 33 trades, +0.084R a trade | $160 (+7.0%), 14 trades, +0.190R |
| since 11-05 15:01 | 2 trades, +0.4R (+$3.36) | none |
| 4 years (data/research/long4/baseline.txt) | $63 (-58%), DD 92%, one year -91% | $1,751 (+1,067%), DD 60% |

- v3.1 trades about twice as often and did better since Aug, at twice the drawdown.
- Over 4 years v3.1 loses money (+0.001R a trade on 8,134 trades).
- v3.1 also had idle days: none on 10-25, 10-26, 10-31, 11-01, 11-03, 11-07 and 11-08.

### The market since the last closed position (11-05 15:01 UTC)

- **The 11-05 drop** (12:00-16:00 UTC: BTC -5.5%, XRP -5.6%, SOL -6.6%, ETH -7.0%). v4 signalled a short on all three
  coins, and all three were right. The account took none of them:
  - SOL: an opposite position was open; the short made +1.75R
  - XRP: the stop was 1.05%, under the 1.5% minimum; the short made +1.79R
  - ETH: the stop was 1.19%, and no 5m dip came; no_dip would have made +1.47R
- **After the drop:**
  - XRP slid a further 7.8% to 1.1477 (11-07 21:31) without a new Q-Trend signal. The strategy only enters on a flip.
  - SOL, ETH and BTC moved in 2-4% ranges.
- **v4's 8 signals since then all had stops under 1.5%** (0.48-1.06%). 3 closed, together -3.39R; 4 are open and 1 was
  not filled.
- Since 10-24, the 49 skipped signals that closed made -25.3R.

## Conclusion

- **Keep "opposite skipped".** The user's idea (switch to the more probable, stronger, bigger trade) does not pass in
  any form tested. It would have helped in the last two weeks and in some past years, but not steadily.
- Do not go back to v3.1.
- The opposite versions can be re-checked on more forward data with one command (opposite_test.py).
