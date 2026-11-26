# 2026-11-18: the user's questions after the kill switch: opposite skips, recent accuracy, learning, huge candles; the Kronos result

The user (11-18 ~01:40 UTC), after pressing the kill switch:
- An ETH long was open, a short signal came and was skipped, and the short "hit its target". How can this be overcome?
- How correct were the recent trades?
- Solve this before live; the agent should be smart, not follow one rule blindly.
- What has the agent learned from the shadow, the demo, the backtests and the trades since August?
- A sudden huge candle against open positions: all stops hit, and no chance to trade the other way in the same move?
- The trend engine budget (A/B): not now.

Everything here is read-only analysis. No agent, config or chart change.

## The kill switch

- 11-17 22:35 UTC, from the dashboard: close_all. It closed four longs: XRP #76 +0.14R, ETH #77 -0.12R, SOL #78 +0.51R and SOL #80 +0.80R, together +$10.56. Then pause, and off at 22:37.
- With the SOL slots free, the SOL long #90 (22:45) hit its target at 23:09: +$7.41.
- Without the kill switch, the four would be at about +$13.35 at 01:49, and #90 would have been rejected (2 a coin). So the kill switch cost nothing.
- The account is flat at $310.42, its all-time high.

## The ETH day (11-17), from the journal

| Time (UTC) | Signal | What happened | Shadow result |
|---|---|---|---|
| 09:15 | short, stop 1.25% | skipped by the 1.5% minimum stop (the open longs would also have blocked it) | target 15:46, +1.62R |
| 10:00 | short | rejected: ETH long open | low 1750.05 at 15:52, $0.39 from the target 1749.66, then stopped 23:11, -1.04R |
| 10:56 | long #84 (from 11-16) | stopped | -1.03R, -$9.42 |
| 13:15 | long #86 | taken, stopped 15:42 | -1.04R, -$6.21 |
| 16:15 | short | rejected: ETH long open | stopped 23:11, -1.03R |

- The short that hit its target was the 09:15 one, skipped by the minimum stop, not by the opposite rule.
- The two shorts the opposite rule blocked would have lost 2.07R.
- ETH ranged between 1750 and 1866 from 11-15 to 11-17. In the shadow book, ETH's signals in both directions were stopped one after another: the problem was chop, not the direction.

## The opposite rule, forward

- Since the v4 switch (10-24), it rejected 10 signals: 2 would have hit the target (+2.93R: XRP 11-04, SOL 11-05) and 8 would have been stopped (-8.37R; all 8 between 11-15 and 11-17). Net, the rule saved 5.42R.
- **Since 11-14:** the shadow baseline (every signal, no account limits) lost -9.20R on 11 closed trades (1 won). The account, with the rules, made +$2.34 on 7.
- **Since the v4 switch:** the account made +15.15R on 29 trades, against +8.40R on 35 for the shadow baseline.
- Over 4 years (11-08, opposite_test.py) the skip rule ended at $1,751; taking both sides (hedge) $491; reversing $303; the 4 "smart" rules $557-$1,044. The 568 opposite trades in the hedge account averaged -0.076R.
- **Why:**
  - In a real reversal, the old position's stop is hit first. Then the coin is free and the next signal in the new direction is taken as usual.
  - The rule only blocks signals that come before the old stop is hit, inside the old trade's range: that is chop, where both directions lose.
- **No change.** Do not propose hedge, reverse or switch rules again without a much larger forward sample (as on 11-08).

## Accuracy

- **Since the start (10-04, $150):**
  - 79 closed, 58% won, +0.415R a trade, +$160.42
  - profit factor 2.13, maximum drawdown 9.1%
  - balance $310.42 (+107%)
- **Since v4 (10-24, $219.06):**
  - 29 closed, 62% won, +0.522R, +$91.36, profit factor 2.48
  - Longs: 14, 50% won, -0.02R. Shorts: 15, 73% won, +1.03R. This is the falling market's mood; the sides flip over 4 years.
  - Tier A: 11, +0.733R. Tier B: 18, +0.393R. The 3% / 2% split holds forward.
- **skip_check.py since 11-14:** 0 signals differ from a rebuild without the agent's code, and there are no snapshot gaps.
- **The filters forward since v4:**
  - 1.5% minimum stop: 71 skipped signals closed at -24.46R
  - BTC against: 6 at -5.11R
  - opposite: 10 at -5.42R
  - About 35R of losses avoided.
- **Expectation:** the forward +0.52R a trade is far above the 4-year average (+0.04-0.07R a trade, DD about 60% at these risk levels). The recent falling market suited the strategy; weaker periods will come.

## What the agent has learned

- **The software itself does not change its rules.** It records every signal and follows every skipped one to its end in the shadow book. It runs challengers: 40 experiments so far (22 failed on history, 14 stopped, 4 running). It scores the pattern brain's setups forward.
- **Rule changes come from the research and the user's yes.** The versions:
  - v0, the video checklist: -0.159R a trade
  - v2, the 1.5% minimum stop and limit entries: +0.116R
  - v3.1, XRP/SOL/ETH: +0.237R
  - v4: 15m only, the 5m dip, one decision per coin, the BTC filter, tier A
- **Kept for later judgement:** the forward records market_flow, crt, rsi_div, squeeze and OI. An effect of about 0.1R needs about 600 trades to prove.
- **The pattern brain since 11-13 22:56:**
  - It saw about 6,000 pattern events.
  - The 71 setups that looked "robust" on history had 7 events forward at -0.68R. The 129 "now" setups had 22 events at -0.44R.
  - The sample is tiny, but there is no sign of an edge.

## Huge candles (big_candles.py; v4 trades 2024-07..11-14, fastbt)

- **Huge** means a 15m body at or above the coin's 99.9% quantile: XRP 3.6%, SOL 3.0%, ETH 2.6%. There were 252 such candles.
- **Open on the wrong side:** 31 of 1,941 trades (1.6%). The 19 stopped inside the candle lost -1.035R each. Over all 1,051 stops the worst was -1.10R, and gaps are modelled: the exit is at the 1m open when a minute opens beyond the stop.
- **In the next 6 h:**
  - trades WITH the candle (chasing it): 34, -0.117R a trade, 16 won
  - trades AGAINST it (the bounce): 18, +0.693R a trade, 13 won
  - The big move usually bounces, as in the 11-08 finding (XRP and SOL +1.2% in 12 h after BTC -2% hours). A short "in the same move" after a huge red candle would on average lose.
- **The biggest crashes:**
  - 2024-08-05, 2025-02-03 and 2025-04-07: no v4 trade was on the wrong side.
  - 2025-10-10: v4 was short XRP and SOL. Both hit their targets at 20:56 and 20:59, just before the 21:00-21:15 crash candles (XRP's 21:15 candle had a 50% range).
- **The worst moment:** 4 stops in one 15-minute window (2025-10-21 04:00, all longs, -4.12R), then several 3-stop windows. At 2-3% a trade that is about -8% to -12% at once. The 12% open-risk budget is the ceiling, plus slippage.
- **The real risk is correlation.** XRP/SOL/ETH move together. On 11-16 the account held 5 longs at 12.3% open risk, all one bet.
- **Live:** stops must sit on the exchange (they fire even when the VPS is slow), and slippage in extreme wicks has to be measured on the testnet. Both are already in the Phase 6 design (deferred).

## The Kronos result (the pre-registered test of 11-14: FAILS)

- 4,542 forecasts (small, context 400, 20 paths), 12.2 s each, finished 11-14 21:43 UTC. Report: data/research/kronos/report.txt.
- **Part A, +24h (the pass rule):**
  - Hit rate 50.1%, below the shuffles' 95th percentile of 51.3%. SOL 48.3%, XRP 51.0%, ETH 50.9%.
  - Brier 0.452 against a coin flip's 0.25: overconfident.
  - Its 16-84% cone held the close only 14% of the time (the no-AI cone 73%), at about half the width.
  - **Fails.**
- **Part A, +4h:** hit 53.5% against the shuffles' 52.1%, so a slight lean. Brier 0.315, still overconfident. In calibration, P(up) above 0.7 went up 54% of the time and P(up) below 0.3 went up 46%.
- **Part B:**
  - The trades Kronos agreed with did WORSE: +24h -0.097R (H1) / -0.084R (H2); +4h -0.189R / -0.185R, outside the 5 shuffles. This holds on all three coins.
  - The pre-registered rule (agree beats against by at least 0.05R) fails.
- **Post-hoc check (kronos_vs_momentum.py):**
  - It is not simple momentum. Kronos' agree flag matches "the last 4 h ran the trade's way" on only 42% of trades, with a correlation of about 0.
  - Within the trades whose last 4 h ran with the trade (about 90%), Kronos-against did +0.136R / +0.151R vs agree -0.088R / -0.033R in both halves.
  - This is a lead found after looking, and it needs an unseen test.
- **Decision:**
  - Kronos does not go into the agent's decisions.
  - The Brain-page cone, if wanted, should be the no-AI cone (calibrated), not Kronos' (far too narrow).
  - The only open lead is "against Kronos' 4h view", to be confirmed on unseen coins first.

## Offered (each needs the user's yes)

1. **Rules scoreboard** on the dashboard (display only): for each rule (minimum stop, BTC against, opposite, 2 a coin, budget scaling), the skipped signals and what they made, live.
2. **Same-direction risk cap** (pre-registered research test, v4 4 years, AccountEngine): the open risk on one side across XRP/SOL/ETH capped at 6% / 8% / 10%, scaled and not skipped, vs today's 12% on any side.
   - Report the money and DD on 4 years, both halves and since Aug, and the worst 15-minute loss.
   - Pass: the 4-year DD at least 5 points lower and the money not lower in both halves and since Aug.
3. **Kronos-against on unseen coins** (BTC and AVAX v4 trades since 2024-07, about 4-5 h at Idle with the cycle guard).
   - Pass: against beats agree by at least 0.05R in both halves, outside 5 shuffles.
   - Only then an account test, and a forward record in the agent.
4. **Phase 6 (when approved):** exchange-side stops with every entry and a testnet slippage check on big candles (already in the design).
