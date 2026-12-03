# Lessons

One entry per experiment decision, newest last. Written by the Experiment Manager (marked "(auto)") and by Claude's research. Read this before proposing anything.

## Before the learning loop (research of 2026-10-03 and 2026-10-04)

- **A minimum stop distance is what makes the strategy work.** Skipping setups whose swing stop is closer than 1.5% turned −0.159R into +0.116R; fees and slippage eat tight stops. Lowering it destroys the edge: 1% gives about +0.03R, and no minimum gives −0.175R.
- **Limit entries beat market entries.** The maker fee is cheaper and there is no slippage. Only fills where the first minute trades through count.
- **Coins matter more than tuning.** XRP, SOL and ETH stayed positive in both halves.
  - LINK, ADA and SUI chop: only 35–37% of their trades reach 1.5R, against 45–48% on XRP and SOL, and 43–46% of their stopped trades had first reached +0.5R.
  - BTC, BNB, DOGE and AVAX were negative.
- **Holding until the opposite 15m signal was worse than the fixed 1.5R target.**
- **Pullback limit entries** (waiting for a better price) filled too rarely to help.
- **Promising, being tested forward:** 5m signals only with the 15m trend (`trend15`) gave +0.276R against +0.237R, with fewer trades, and was the steadiest across quarters. Only 15m signals (`tf_15m`) gave +0.257R.

## 2026-10-04 · min_stop_1pct · {"filters":{"min_stop_pct":1.0}}
History on XRP/SOL/ETH: +0.072R a trade over 429 trades against the baseline's +0.237R, worse in both halves (+0.060R and +0.082R against +0.253R and +0.221R). Stops between 1% and 1.5% lose to costs. Retired before the forward test.

## 2026-10-04 · min_stop_2pct · {"filters":{"min_stop_pct":2.0}}
History: +0.142R over 100 trades against +0.237R, worse overall and in the first half (+0.012R against +0.253R). Half the trades and no better: 1.5% stays the minimum. Retired before the forward test.

## 2026-10-04 · confirm_0 · {"confirmation":{"window":0}}
History: +0.204R over 175 trades against +0.237R, worse in both halves (+0.201R and +0.207R). Letting the confirmation come up to 3 candles after the trigger adds good trades. Retired before the forward test.

## 2026-10-04 · stop_1h_swing · {"stop":{"anchor":"1h"}}
History: +0.183R over 209 trades against +0.237R, worse in both halves (+0.209R and +0.158R). The stop beyond the 1h swing wins more often (56% against 52%) but earns less a trade. Retired before the forward test.

## 2026-10-04 · trigger_strong · {"trigger":{"long":"strong_buy","short":"strong_sell"}}
History: +0.219R over only 83 trades against +0.237R; +0.368R in the first half but +0.041R in the second. Unstable, and too few trades. Retired before the forward test.

## 2026-10-04 · be_1r · {"exit":{"breakeven_r":1.0}}
(auto) Rejected on history before any forward trade: expectancy +0.189R is not 0.05R above the baseline's +0.237R; profit factor 1.46 below the baseline's 1.50; half 1: +0.208R, below the baseline's +0.253R; half 2: +0.169R, below the baseline's +0.221R
Break-even at +1R gives back more than it saves: many winners dip back to the entry after +1R and still reach 1.5R.

## 2026-10-04 · tp_125 · {"exit":{"take_profit_r":1.25}}
(auto) Rejected on history before any forward trade: expectancy +0.188R is not 0.05R above the baseline's +0.237R; profit factor 1.41 below the baseline's 1.50; half 1: +0.206R, below the baseline's +0.253R; half 2: +0.170R, below the baseline's +0.221R
A 1.25R target wins only slightly more often and gives up 0.25R on every winner; 1.5R stays better.

## 2026-10-04 · tp_2 · {"exit":{"take_profit_r":2.0}}
(auto) Rejected on history before any forward trade: expectancy +0.135R is not 0.05R above the baseline's +0.237R; profit factor 1.24 below the baseline's 1.50; max drawdown 14.0R vs 11.1R; half 1: +0.149R, below the baseline's +0.253R; half 2: +0.120R, below the baseline's +0.221R
Most moves do not reach 2R before the stop: 1.5R stays the better target.

## 2026-10-04 · session_04_20 · {"filters":{"session_utc":[4,20]}}
(auto) Rejected on history before any forward trade: expectancy +0.268R is not 0.05R above the baseline's +0.237R; half 1: +0.142R, below the baseline's +0.253R
The late hours are weak only in the second half of the history; cutting them hurts the first half. Hour filters look regime-dependent, so the running session challengers must prove themselves forward.

## 2026-10-04 · lookback_15 · {"stop":{"lookback":15}}
(auto) Rejected on history before any forward trade: expectancy +0.076R is not 0.05R above the baseline's +0.237R; profit factor 1.14 below the baseline's 1.50; max drawdown 19.2R vs 11.1R; half 1: +0.044R, below the baseline's +0.253R; half 2: +0.108R, below the baseline's +0.221R
A 15-candle stop is wider, so many more setups pass the 1.5% minimum, and those extra setups lose. The 10-candle swing and the 1.5% minimum work as a pair.

## 2026-10-18 · video_original · {"entry":{"mode":"market"},"filters":{"min_stop_pct":0.0}}
Reference only. Forward 4-18 Oct on XRP/SOL/ETH: 306 trades, -0.225R a trade, -68.8R in total, profit factor 0.70, against the baseline's +0.373R on 38 trades. The video's original rules lose money; the minimum stop distance (1.5%) and limit entries carry the edge. Retired.

## 2026-10-18 · research round (no experiment recorded; full numbers in research/notes/2026-10-18.md)
- Long and short open on the same coin at once: 18 pairs in 42 demo trades; one stop and one target in 10 of 11; net about 0R a pair. No skip/close rule beat "every signal" in all three periods (history halves + forward).
- Smaller targets for counter-trend trades lose: the win rate rises to 75-82% but each win shrinks more than the losses saved. 1.5R stays best for with-trend and counter-trend trades. The 4h trend flips between periods (+0.41R vs -0.29R): no 4h rule.
- Signals skipped by the 1.5% minimum stop lose in every stop-width bucket at every target 0.5-1.5R; min stop 1% with a 2.5R target doubles the trades at about 0R.
- Tested on the history and NOT better in all three periods: no Klinger, no candle direction, window 5 (no effect), hybrid partial exits at 0.75R/1.0R (worse in all three), pullback limit 0.25R/30 min (loses 70% of trades, negative forward), target 1.75R, 1h signals without Klinger, 5m+15m+1h. Do not propose these again against this baseline.
- Chart research 2026-10-18: continuation entries on a VWAP reclaim inside the Q-Trend trend (same risk rules) decay +0.188R -> +0.047R -> -0.162R (history halves, forward). Do not propose. Entries on the cheap side of VWAP did best (+0.60R, 28 trades): a hint only.
- Indicators 2026-10-18: SMC Pro [RFX] is not machine-readable (0 plots). LuxAlgo and Liquidity Sweep signals have no robust standalone edge on 1h over 14 months. Trendline breakout (RFX) as a same-direction confirmation within 1-4 h before the agent's trades: about +0.55R vs +0.20R. Pending the repaint test (closed-source, pivot-based).
- Repaint test 2026-10-18 (bar replay, warmed-up XRP): Trendline, LuxAlgo, Liquidity Sweep and Q-Trend never repaint; signals depend on the loaded history length. Quality sizing (3% when a Trendline breakout confirms within 2 h, else 2%) beat flat risk at the same average risk in both halves (+292% vs +233% over 3.5 months). ADX and UT Bot add nothing.

## 2026-10-19 · session_08_24 · {"filters":{"session_utc":[8,24]}}
(auto) Rejected on history before any forward trade: half 1: +0.165R, below the baseline's +0.198R

## 2026-10-19 · exit_opposite_signal · {"exit":{"opposite_signal":true}}
(auto) Rejected on history before any forward trade: expectancy +0.122R is not 0.05R above the baseline's +0.254R; profit factor 1.41 below the baseline's 1.55; half 1: +0.065R, below the baseline's +0.198R; half 2: +0.179R, below the baseline's +0.310R

## 2026-10-19 · session_08_24 · {"filters":{"session_utc":[8,24]}}
The night hours (00-08 UTC) are weak only in the 2nd half of the history: cutting them helped overall but made the 1st half worse (+0.165R vs +0.198R). Like session_04_20, hour filters are regime-dependent on this history; only forward data (session_07_21, session_13_21) can settle them.

## 2026-10-19 · exit_opposite_signal · {"exit":{"opposite_signal":true}}
Closing on the opposite Q-Trend trigger of the same chart cuts more winners than it saves losers: worse in both halves (+0.065R and +0.179R) and PF 1.41. A flip on the trading chart is mostly noise inside the trade; the fixed 1.5R target and swing stop stay better, as with be_1r.

## 2026-10-19: liquidity ideas on past data (research/notes/2026-10-19-liquidity-plan.md)

- **Liquidity pools in the way of the target** (previous day or 4 h range, equal highs/lows) do not separate good trades from bad ones in both halves. The prior range lies before the target in 97% of trades.
- **Stop hunts are rare for this strategy:** only 9% of stop-outs swept back 0.5R inside within 30 minutes. Do not widen stops past liquidity pools.
- **Open interest rising more than 1% in the 4 hours before a signal marks better trades.**
  - Taken trades: +0.63R vs +0.22R.
  - Skipped signals: +0.04R vs -0.22R.
  - It holds in both halves of both samples. The effect is strongest on longs.
  - Candidate for a quality tier, after an overlap check with the Trendline tier.
- **OI flushes** (15m OI -1.5% with a 1% price move) are too rare to test. TradingView's `_OI` symbols match Binance's OI history (XRP and ETH closely, SOL loosely).

## 2026-10-19: fake signals (research/notes/2026-10-19-fake-signals-plan.md)

- Of 1,593 Q-Trend triggers on XRP, SOL and ETH, the agent took 254 (53% won, +0.25R).
  - The 1,015 confirmed signals it skipped for a stop under 1.5% won 37% (-0.19R). Those are the chart's "fake" signals.
  - The confirmation and the minimum stop already remove most fakes.
- Chop (signals in the last 48 candles), late entries (distance from the trend line), weak candle bodies, low volume and weak Klinger do not separate the taken losers from the winners in both halves. Do not propose them as filters.

## 2026-10-19: more volatile coins (research/notes/2026-10-19-coin-screen.md)

- Of ZEC, NEAR, 1000PEPE, ENA, INJ, TIA, ARB and TAO, none qualifies with the baseline rules.
  - ZEC +0.075R is the best of them, and is positive in both halves. The others are negative.
  - The current coins over the same windows: ETH +0.40R, SOL +0.32R, XRP +0.23R.
- More volatility gives more trades but less follow-through: the target is hit 34–44% vs 46–51%. On these coins the 1.5% minimum stop no longer filters the chop.
- Do not swap ETH: it is the best coin per trade.
- The screen pipeline (research/tools/coin_screen.py) reproduces the live journal: XRP +0.20R vs +0.23R.

## 2026-10-19: volatility-scaled minimum stop (research/notes/2026-10-19-vol-stop-plan.md)

- A minimum stop of 1.5% × (the coin's 7-day median 15m range / 0.53%):
  - ZEC rises from +0.075R to +0.211R (both halves positive, PF 1.41, target 49%), a near miss against the +0.231R bar.
  - The other volatile coins end around 0 or below.
- On XRP, SOL and ETH the scaled minimum drops to 0.7–1.0% and the edge disappears. Never go below the 1.5% floor; max(1.5%, scaled) is the untested form for volatile coins.
- **Entry timing is not late.**
  - Entries come at the 1m open after the signal candle closes, at practically the signal's close price.
  - 83% of trades confirm on the trigger candle itself. The 42 that confirmed 1–3 candles later did better (+0.45 to +0.63R): a small sample and a new hypothesis.
  - Winners take a median of 13.8 hours and first go about 0.34R against: the price of the 1.5% minimum stop.

## 2026-10-20: ZEC with max(1.5%, scaled) stop; late confirmation (research/notes/2026-10-20-three-tests-plan.md)

- With a minimum stop of max(1.5%, volatility-scaled), ZEC makes +0.202R (131 trades, PF 1.39, both halves positive), about XRP's level, but it misses the +0.231R bar. The other volatile coins stay around 0 or below.
- A confirmation 1–3 candles after the trigger is not better out of sample: it is worse on the current coins' skipped signals. Do not propose it.

## 2026-10-20: 1h engine (research/notes/2026-10-20-three-tests-plan.md)

- The baseline rules on 1h charts (Q-Trend + Klinger, 404 days, 422 trades) make +0.002R with a 1.5R target and -0.020R with 1.0R. The recent half is negative on both. Do not propose a 1h engine with these rules.

## 2026-10-20: high win rate, drawdown sizing, VWAP mean reversion (research/notes/2026-10-20-mr-and-drawdown-plan.md)

- **Smaller targets raise the win rate and cut the return.** With a 0.25R target, 85% win and +22% over 116 days. With 1.5R, 53% win and +237%. The drawdown is about the same. Do not chase win rate.
- **Halving the risk while 8% or more below the peak** cuts the drawdown by 14–25% but the return by 10–22%. No.
- **VWAP #2 band mean reversion** (close back inside the band, target the VWAP, 2-candle stop): 2,510 trades on 11 coins, 35% won, -0.15R. Crypto band breaks continue rather than revert at 5m/15m.

## 2026-10-20: Supertrend, WaveTrend, Squeeze, and two YouTube Supertrend strategies (research/notes/2026-10-20-supertrend-plan.md)

- **Video 2's strategy** (Supertrend 12/3 + DEMA 200, exit on the opposite flip) on XRP, SOL, ETH, DOGE and LTC 15m: 818 trades, 25–32% won, about 0R. Its claim of 60% won and +130% does not hold. A Supertrend stop can sit on the entry (one trade was -1,540R): never trade without a minimum stop.
- **Supertrend exits** (trail on the flip, or a runner after 1.5R) are 0.12–0.17R worse than the fixed 1.5R target on our trades.
- **Supertrend direction adds nothing:** 95% of our trades already agree with it. The 15m Supertrend, a fresh flip and the DEMA 200 side gave no robust edge.
- **Squeeze released in the trade's direction:** taken trades +0.40R vs +0.21R in both halves, and additive to tier A (both flags +0.66R). Not confirmed on the skipped signals. Record it forward before any size change.
- **WaveTrend at oversold before a long** (or overbought before a short) is mildly worse in both samples.

## 2026-10-20: signal version 6 replayed on the past charts (research/notes/2026-10-20-v6-backtest.md)

- The whole agent on the v6 TradingView history of XRP, SOL and ETH (2026-07-13 to 10-18): 188 trades, 54% won, +0.285R, PF 1.63, positive in both halves and on every coin.
  - Quality A: 66% won, +0.58R. Quality B: +0.13R.
- The demo account with today's rules: $150 to $503 (+235%, max DD 16%), against +161% (DD 20%) with a flat 2%. These are in-sample numbers for the tiers.

## 2026-10-20 · stop_floor_1_5pct · {"stop":{"min_pct":1.5}}
(auto) Rejected on history before any forward trade: expectancy -0.016R is not 0.05R above the baseline's +0.254R; profit factor 0.97 below the baseline's 1.55; max drawdown 66.1R vs 11.1R; half 1: -0.076R, below the baseline's +0.198R; half 2: +0.034R, below the baseline's +0.310R

## 2026-10-20 · limit_rest_5min · {"entry":{"limit_minutes":5}}
(auto) Rejected on history before any forward trade: expectancy +0.229R is not 0.05R above the baseline's +0.254R; profit factor 1.48 below the baseline's 1.55; half 1: +0.170R, below the baseline's +0.198R; half 2: +0.288R, below the baseline's +0.310R

## 2026-10-20 · stop_floor_1_5pct · {"stop":{"min_pct":1.5}}
Widening tight swing stops to 1.5% instead of skipping them adds about 920 trades that lose (-0.016R overall, -0.076R in half 1, max DD 66.1R vs 11.1R). The 1.5% minimum does not work by keeping costs low per R: it removes bad entries. A tight swing means a choppy, low-range setup, and a wider stop does not fix it. Keep skipping them.

## 2026-10-20 · limit_rest_5min · {"entry":{"limit_minutes":5}}
A limit order resting 5 minutes fills 10 more trades, and they lose: +0.229R vs +0.254R, worse in both halves. If the price only comes back to the limit after the first minute, the move has already stalled (adverse selection). Fill in the first minute or skip, as now; market_entry's extra fills are not worth chasing either.

## 2026-10-20: 5% risk, a 20% open-risk budget, and long and short on one coin (research/notes/2026-10-20-risk-and-opposite.md)

- **Flat 5% a trade is too much for clustered signals.** Past: +616% but a 36% max drawdown. The bootstrap median drawdown is 46%, with a 37% chance of more than 50%. 3–4 signals come in the same move, so 5% a trade is 15–20% on one move.
- **Raising only the open-risk budget to 20% (A 3% / B 2%)** is the cleanest gain: past +294% vs +235% at the same drawdown. Forward it equals what the demo did before the 12% budget (+39% vs +23%).
- **A 5% / B 3% with a 20% budget** is the middle way: past +544%, max DD 26%.
- **Long and short on one coin:** the newer signal usually wins (37 to 23 past, 13 to 2 forward). The older position after an opposite signal loses: older B -0.47R past and -0.65R forward; older A -0.06R.
  - Half-size rules for counter trades are not better.
  - Closing the older **B** position when the opposite signal enters is better in both halves of both samples (+0.323R vs +0.285R past, +0.520R vs +0.372R forward) with a smaller drawdown.
  - The A/B split was found on the same data, so this is a shadow-challenger candidate only.

## 2026-10-20: linking the 5m and 15m signals; weak B trades (research/notes/2026-10-20-coordination-plan.md)

- **Letting the 15m trend decide the 5m signals loses:** past +45.4R vs +53.5R, forward +9.3R vs +16.4R, and not replicated. 5m pullback signals against the 15m pay.
- **One direction per coin (newest wins)** fails past half 1 and the replication sample.
- **Closing the older B position on an opposite signal** is better in both past and both forward halves (+335% vs +236% past, +62% vs +24% forward at today's rules). It is slightly worse on the skipped-signal sample, so it is a shadow-challenger candidate only.
- **Do not skip B trades.** Only A: +153% vs +236%. B trades without a later opposite signal make about +0.35R. The weak B group at entry is B without a squeeze release (about +0.05R on 66 trades); forward check from 2026-10-20.

## 2026-10-20: one decision per coin from both charts (research/notes/2026-10-20-one-position-plan.md)

- **Duplicate signals are weak everywhere.** A second signal in the same direction while the coin already has a position makes +0.06R past, +0.01R forward, and -0.24R on the replication sample.
  - Skipping them (D1) keeps the money: +235% vs +236% past, +39% vs +24% forward. It cuts the drawdown from 10.0R to 5.8R.
- **"One position per coin, the better signal wins"** (score: A = 2, squeeze = 1; an opposite signal replaces the open position unless the open one scores higher):
  - +308% vs +236% past and +48% vs +24% forward, with half the drawdown and no long-and-short double stops.
  - It is in-sample for the score, and slightly worse on the replication sample.
- **One position per coin with "the first wins"** (`max_positions_per_coin = 1`) is the worst: +171%.

## 2026-10-20: today's ideas on the 51 real demo signals (research/notes/2026-10-20-demo-ideas.md)

- With the tiers filled in from the v6 charts:
  - A +0.52R vs B +0.24R.
  - Squeeze fired +0.54R vs +0.17R.
  - B without squeeze -0.02R.
  - Duplicates -0.02R.
  - Counter signals +0.57R.
- One position per coin with the newer or better signal winning: +53% vs +29% on the demo at today's rules, DD 7.2% vs 10.6%, no double stops.
  - Closing the older B: +47%. No duplicates: +45%.
- 15m decides, only-A and first-wins lose again.
- 51 trades over 15 days: no rule beats "now" in more than 84% of the bootstrap samples. That is evidence, not proof.

## 2026-10-20: the current strategy and every idea on 1.5 and 4 years (research/notes/2026-10-20-long-test-plan.md)

Python copies of Q-Trend, Klinger and Squeeze ran on Binance candles. On the v6 window they gave +0.340R against TradingView's +0.285R.

- **The baseline has almost no long-run edge.**
  - XRP/SOL/ETH, 4 years: 7,193 trades, +0.008R. The demo at today's rules goes $150 to $63, with a 92% max drawdown.
  - 1.5 years: +0.015R (gross +0.047R).
  - The years swing from +104% to -91%. The forward +0.37R is a good regime.
- **5m signals lose in every year. 15m signals make +0.035R.**
- **15m decides (5m only with the 15m Q-Trend, the trend15 challenger)** is the only idea better in every third of 4 years: +0.039R, +719% vs -58%. It also helps on 1.5 years and on the check coins. The drawdown is still 79% at 2–3% risk, and 48% at 1%.
- **The ideas from the 98-day and demo tests fail on 4 years:** P3, no duplicates, close-the-older, one per coin. Bigger risk is ruinous.
- **The session challengers that lead forward (+0.80R) are about 0R on 4 years.** A 100-day history screen cannot catch regime luck; long data must screen proposals.

## 2026-10-21: one decision per coin, 4 years (research/notes/2026-10-21-mtf-plan.md)

- **15m only + one position per coin (C6) is the only design positive in every year** on XRP/SOL/ETH:
  - +0.061R a trade.
  - +519% vs -58% over 4 years at today's risk, max DD 59% vs 92%.
  - Out-of-sample (2024-10 to 2026-10): +232% vs -88%, DD 39%.
  - Long and short are never open together.
  - It helps on the check coins too; on BTC it loses less money but more per trade.
- **5m entries with an exit on the 15m flip (the user's design) fail.** The flip exit cuts winners.
- **1h/4h Q-Trend agreement filters fail.**
- **The squeeze filter on C1** has the lowest drawdown (49%) but fails in-sample. Watch it forward.

## 2026-10-21: a second same-direction position per coin (research/notes/2026-10-21-addon-test.md)

- **A 15m add-on with its own 1.5R** makes more over 4 years (+617% vs +519%) but less in the last 2 years (+160% vs +232%). It has a higher drawdown (52% vs 39% out-of-sample), 27 double stops vs 1, and it is worse on BTC and the check coins.
- **A smaller (1.0R) or shared target for the add-on is worse.**
- **5m add-ons lose** (out-of-sample -29%).
- One position per coin on 15m (C6) stays the best.

## 2026-10-21: other ways to trade the same coins (research/notes/2026-10-21-outside-plan.md)

- **Daily trend following, long only (Donchian 20/10, 2×ATR stop), is the most robust edge found.**
  - XRP/SOL/ETH/BTC over 6 years: +1.71R a trade, $150 to $2,034 (+1,256%) at 2% risk, max DD 30%.
  - Both halves positive, every coin positive.
  - About 22 trades a year; costs are tiny per R.
- **Shorts lose in every trend system tested** (daily, SMA100, 4h).
- **Funding carry earns 0–4% a year** (optimistic). Not worth it.
- **v6 with one trade per coin** (5m and 15m, first wins) is still -57% over 4 years. The 5m first signals block the 15m ones. C6 (15m only + one per coin) is the intraday fix.
- **Half C6 + half daily trend:** +340% over 4 years with DD 44%, vs C6 +519% / DD 59% and trend +161% / DD 26%.
- **One-position variants (2026-10-21):**
  - An opposite 15m signal that only closes the position (V2): fewer stops (37% vs 52%) but +229% vs +519%.
  - Reversing on it (V3) fails: +69%, out-of-sample -17%.
  - The squeeze filter on C6 (V1): +186%.
  - C6 stays the best.

## 2026-10-21: the 5m times the 15m entry (research/notes/2026-10-21-entry-timing-plan.md)

- **Waiting for the first 5m candle that closes against the trade** (within 1 h, else enter at the 1-hour mark), entering at the next 5m open and keeping the 15m target price (E3), is better in both halves:
  - C6: +737% vs +519%, 2024-26 +331% vs +232%.
  - A1: +1,307% vs +617%.
  - It is not worse on BTC or the check coins per trade. The gain per trade is small.
- **Limit dips 0.25R/0.5R miss 40–73% of the trades; Klinger timing fails out-of-sample.**

## 2026-10-21: the second entry on a 5m dip; drawdown levers (research/notes/2026-10-21-second-entry-and-dd.md)

- **The first position from 15m and the second from a later 15m signal entered on a 5m dip (F1):** +793% over 4 years.
  - Both entries on the dip (A1+E3) is better: +1,307%.
  - A 5m-signal add-on (F3) and averaging down at a 0.5R dip (F4) fail.
- **At most 2 same-direction positions across XRP/SOL/ETH (corr2)** raises the return and lowers the drawdown: C6+E3 +1,127% with DD 46%, and 2024-26 +349% with DD 36%.
  - Adding a half-risk brake 10% below the peak brings the drawdown to about 30% and halves the return.
- **Max 2 per coin with up to 6 open (no cross-coin cap):** +1,307%, DD 62%. With at most 2 same-direction positions across the coins (4 open at most): +1,825%, DD 50%. Six open positions happen at only 1% of entries.
- **Crowded positions (2026-10-21):**
  - With up to 6 open, the worst day was -12.8%. The 12% budget caps one move.
  - 4–5 same-direction positions happened only 5 times in 4 years.
  - With the 2-same-direction cap, the worst day was -10.4% and the max DD 49.5% vs 62.5%.
- **The user's constraints (2026-10-21):** every coin may always open its first position, up to 5 same-direction positions in total.
  - Result: +1,368%, DD 62%; with the brake +646%, DD 42%.
  - Adding the second only when the first is in profit or at +0.5R is worse.
  - Blocking the third coin's same-direction first position (B) stays better: +1,825%, DD 50%.
- **Implementation check (2026-10-21), the agent's own engine and account on 4 years:**
  - The 15m signal with the dip + limit entry and the user's rules: +773% (DD 63%).
  - Entering at once: +508%. A market order after the dip: +323%.
  - The research's +1,357% assumed every dip entry fills; 342 limit entries miss, often the runaways. Always validate a research entry rule with the engine's own fill logic.

## 2026-10-21 · stop_mult_075 · {"stop":{"multiplier":0.75}}
(auto) Rejected on history before any forward trade: expectancy +0.293R is not 0.05R above the baseline's +0.259R; profit factor 1.53 below the baseline's 1.56; half 1: +0.195R, below the baseline's +0.198R

## 2026-10-21 · stop_mult_080 · {"stop":{"multiplier":0.8}}
(auto) Rejected on history before any forward trade: expectancy +0.297R is not 0.05R above the baseline's +0.259R

## 2026-10-21 · stop_mult_075 · {"stop":{"multiplier":0.75}}
A stop at 0.75 of the swing (same target price) is past the sweet spot: +0.293R vs +0.259R but PF 1.53 vs 1.56 and half 1 +0.195R vs +0.198R. Tightening further stops out more winners that first dip about 0.3-0.8R against, and the cost per R rises; the gain from 0.8 to 0.75 is gone. Do not tune the multiplier lower.

## 2026-10-21 · stop_mult_080 · {"stop":{"multiplier":0.8}}
A stop at 0.8 of the swing is better in both halves (+0.224R vs +0.198R, +0.370R vs +0.320R) with the same PF 1.56, but only +0.038R overall, below the 0.05R bar, with DD 13.2R vs 11.1R. Most of the gain is the bigger win in R on the same exits, not better trades; 0.75 is already worse, so it is a flat, small edge on a 100-day sample. Worth a 4-year check in research tools before any new proposal.

## 2026-10-21: 1m and 3m charts (research/notes/2026-10-21-lowtf-test.md)

- **On one year of XRP/SOL/ETH, the baseline rules lose on 1m** (-0.19R a trade; costs about 0.30R a trade) **and break even on 3m** (+0.01R).
- 5m was -0.01R and 15m +0.06R in the same year.
- Lower charts mean more signals but smaller stops, so fees eat the edge.

## 2026-10-21: FOMC and 8:30 news days (research/notes/2026-10-21-macro-events.md)

- **The hour after FOMC is about 3x a normal hour's range** (BTC 1.77% vs 0.60%), with 0.5%+ both ways in about 40%. After 8:30 releases it is about 2x.
- **The planned design's trades open over events did better** (FOMC +0.19R, 8:30 +0.16R, vs +0.05R otherwise). Its 1.5%+ swing stops survive the wicks, and the moves reach targets.
- **Keep-away rules** (no entries ±1 h, closing before the event) cut the 4-year return from +783% to +540–647% without lowering the drawdown. Do not black out events.
- The live risk is slippage on stops during spikes. Measure it before going live.

## 2026-10-21: daily news through price shocks and Fear & Greed (research/notes/2026-10-21-news-proxies.md)

- **Entries within 1 h after BTC moved 2%+ in 5 minutes lose:** -0.22R on the main coins, -0.84R on the other coins.
  - Waiting 1 h after such a move: +985% vs +783% over 4 years, better in both halves, and fewer than 2% of trades are affected.
- **No trades when the Fear & Greed Index is below 20 or above 80:** +1,272% vs +783%, both halves better.
  - Replicated on the other coins (+0.034R vs +0.007R).
  - Extreme-greed longs are the worst group (-0.41R).
- **Contrarian or with-the-crowd side rules by Fear & Greed fail.**
- **Coin-level shock waits** cut the drawdown but are not proven.
- **Both candidates need the agent's own engine on 4 years before a change.** Fear & Greed needs the user's approval as a new external input.

## 2026-10-22 · min_stop_175 · {"filters":{"min_stop_pct":1.75}}
(auto) Rejected on history before any forward trade: expectancy +0.146R is not 0.05R above the baseline's +0.258R; profit factor 1.30 below the baseline's 1.56; half 1: -0.012R, below the baseline's +0.178R; half 2: +0.286R, below the baseline's +0.336R

## 2026-10-22 · lookback_8 · {"stop":{"lookback":8}}
(auto) Rejected on history before any forward trade: expectancy +0.199R is not 0.05R above the baseline's +0.258R; profit factor 1.41 below the baseline's 1.56; half 1: +0.071R, below the baseline's +0.178R; half 2: +0.302R, below the baseline's +0.336R

## 2026-10-22 · max_candles_48 · {"exit":{"max_candles":48}}
(auto) Rejected on history before any forward trade: expectancy +0.148R is not 0.05R above the baseline's +0.258R; half 1: +0.040R, below the baseline's +0.178R; half 2: +0.253R, below the baseline's +0.336R

## 2026-10-22 · be_125 · {"exit":{"breakeven_r":1.25}}
(auto) Rejected on history before any forward trade: expectancy +0.229R is not 0.05R above the baseline's +0.258R; profit factor 1.51 below the baseline's 1.56; half 1: +0.142R, below the baseline's +0.178R; half 2: +0.313R, below the baseline's +0.336R

## 2026-10-22 · min_stop_175 · {"filters":{"min_stop_pct":1.75}}
A 1.75% minimum stop is worse in both halves (-0.012R and +0.286R against +0.178R and +0.336R), PF 1.30. The setups with stops between 1.5% and 1.75% are not the marginal ones; they carry much of the edge. With 1.0%, 1.75% and 2.0% all worse, 1.5% is a clear peak: do not tune min_stop_pct again.

## 2026-10-22 · lookback_8 · {"stop":{"lookback":8}}
An 8-candle swing stop is worse in both halves (+0.071R and +0.302R against +0.178R and +0.336R), PF 1.41. With lookback 15 also worse, 10 candles is the right swing for this setup: a shorter swing lets different, weaker setups pass the 1.5% minimum instead of only the strong ones. Do not tune stop.lookback around 10.

## 2026-10-22 · max_candles_48 · {"exit":{"max_candles":48}}
Closing at market after 48 chart candles lowers the drawdown (7.0R vs 11.1R) but cuts the slow winners: +0.148R vs +0.258R, worse in both halves (+0.040R vs +0.178R). Trades that run long still reach the target often enough; the 26 history timeouts already earn +0.18R. A time exit is not the fix for the 44 stops that first reached +0.5R.

## 2026-10-22 · be_125 · {"exit":{"breakeven_r":1.25}}
Break-even at +1.25R is worse in both halves (+0.142R and +0.313R against +0.178R and +0.336R), PF 1.51, just like be_1r. Winners often touch 1.25R, dip back to the entry and still reach 1.5R. Break-even rules do not work with this 1.5R target at any level tested; do not propose more.

## 2026-10-22: the 9 shadow variants and the news filters with the agent's own engine (long_results; data/research/news_validate.txt)

- **3 years, XRP/SOL/ETH/BTC, the current demo rules:** only the 15m variants are positive.
  - trend15: +0.032R, demo +239%, DD 76%
  - dip15: +0.034R, demo +56%, DD 69%
  - tf_15m: +0.020R, demo +17%
  - v0 is -0.002R, demo -83%, DD 97%.
- **The 3-week forward leaderboard misleads:** every variant shows +0.3 to +0.6R there.
- **The news filters on the design (4 years, the user's rules):**
  - design alone: +773%, DD 62.7%
  - both filters: +1,123%, DD 49.5%
  - The BTC-shock wait removed only 42 trades, so most of its gain is timing luck.
  - The trades Fear & Greed removed were losers with about 77% confidence only.

## 2026-10-23: TradingView replay since June, BTC trend, the quiet drop (research/notes/2026-10-23-gate-replay.md)

- **The replay on the agent's own TradingView snapshots is exact:** v0 since 10-02 matched the live agent on all 438 shared signals and all 390 closed results.
- **TradingView vs the Python indicator copies:** the new strategy's results are almost equal (09-15 to 10-19: +0.405R vs +0.413R, 49 of 62 trades the same). The 4-year Python replays are a fair stand-in.
- **The new strategy (15m + 5m dip) since 09-15:** +0.380R, PF 1.94, 1.7 signals a day; demo at the user's rules +56.7% vs v0's +42.7%.
  - From 06-25 the Fear & Greed filter removed 27 winning trades (+5.9R, extreme fear in late June). Without filters: +210% vs +173%.
  - The filter is not proven either way.
- **BTC's direction (daily or 4h trend) does not help as a filter:** it flips between halves.
- **BTC moving a lot does help:** after a ±3% BTC day, trades did better in both directions (+0.137R / +0.099R vs +0.019R).
- A 2% BTC move within 4-7 15m candles comes before better-than-average trades (+0.081R vs +0.030R). Do not wait after it.
- **A slow 4-5% drop with small swings gives no trades:** every signal failed the 1.5% minimum stop.
  - Taking them anyway would have lost 13.1R in 72 hours.
  - The minimum stop is doing its job.

## 2026-10-23: candlestick and chart patterns (research/notes/2026-10-23-patterns-plan.md)

- **Patterns traded on their own lose on 5m, 15m and 1h after costs.**
  - They improve with the timeframe; the best are small: 1d bullish engulfing +0.088R, 4h morning star +0.050R, 4h double bottom +0.012R.
  - Inverted hammer, hanging man and tweezers are worse than chance everywhere.
- **As context for the agent's own trades, they look useful:**
  - a pattern in the trade's direction on the coin's last 1h candle: +0.099R vs -0.004R
  - the same on the last daily candle: +0.139R vs +0.022R
  - both in both halves
  - These are size-factor candidates, not filters. The next step is the account test and the overlap with tier A.
- **Any pattern on BTC's last 4h candle comes with worse trades:** -0.04R vs +0.07R.
- **Second pass, same day (research/notes/2026-10-23-patterns2-plan.md):**
  - On the first sample alone the 1h/1d pattern gap could be luck (rotation p 0.23-0.32 over 12 looks).
  - It replicated on unseen trades in both halves: dip15 on BTC +0.091R vs -0.092R, v0 +0.015R vs -0.014R, trend15 +0.070R vs +0.005R.
  - Tier A for "pattern in the trade's direction on the last 1h or 1d candle" at 3%: 4 years +1,083% (DD 67.5%) vs +848% (DD 71.5%) for flat sizing at the same 2.48% average risk; TradingView since June +278% vs +260%. The 2024-26 DD was worse than flat.
  - A bigger tier A raises return and drawdown together. On TradingView the DD jumps at 5% (22.3%).
  - The remaining candlestick patterns and the chart patterns add nothing on their own. Gap patterns never form in crypto.
  - A chart breakout in either direction marks an active market, where the design does better.
- **Higher-timeframe candle patterns as the direction for 15m/5m scalps (research/notes/2026-10-23-htf-bias-plan.md):**
  - The direction of a 1h/4h/1d candlestick pattern is no better than a coin flip; every version loses after costs.
  - The one exception: a 4h chart-pattern breakout as the bias with a 15m pullback entry and the agent's stop rules. +0.056R, about 1 trade a day on 3 coins, both halves, XRP and SOL positive, ETH negative. It is one of about 20 tests, so it is a candidate second engine that needs validation.
- **Indicators plus candle patterns (research/notes/2026-10-23-confluence.md):**
  - 31% of the design's 15m signal candles are a recognisable pattern. A same-way marubozu on the signal candle did better (+0.19 to +0.37R, small samples).
  - A signal after three same-coloured candles (identical three crows) is late: -0.21R.
  - The three-line strike in its strike direction beats chance on 1h, but it still loses after costs.
  - The working combination is the agent's indicators plus a same-way pattern on the higher timeframe (1h/1d).
- **BTC leads the alts (research/notes/2026-10-23-btc-and-engine2.md):**
  - On BTC -3% days, XRP/SOL/ETH fell on 93-99% of them.
  - BTC's slow trend does not help, but BTC's move over the last 12 h (2%+) known at the decision does: with it +0.158R, against it +0.005R. It replicated on v0.
  - The tier-A package (1h/1d pattern, 4h chart breakout, BTC 12h move with the trade), with trades against a 2%+ BTC 12h move skipped: 4 years +1,430%, DD 59.3% vs +728%, DD 62.7% for flat 2%. Both halves are better.
  - The second engine (4h chart breakout -> 15m) adds trades and money but does not replicate on 9 other coins (+0.017R). Shadow first.
- **Tier-A package checked on 13 coins and a second replay (research/notes/2026-10-24-patterns-per-coin-plan.md):**
  - The 1h/1d candle-pattern factor (b) is fragile. It fades after 2025, flips between two replays of the same window, and fails on 9 other coins. Drop it.
  - The 4h chart breakout (c) and the BTC 12h move (d) hold on XRP/SOL/ETH in both replays and windows, but not on other coins.
  - Skipping trades against a 2%+ BTC 12h move cuts the drawdown in every data set.
  - Revised package a+c+d + skip: 4 years +1,089% (DD 59.7%); 13-coin XRP/SOL/ETH +120% (DD 54.3%); TradingView +219% (DD 12.2%). It beats today's tiers everywhere, with a lower DD everywhere.
  - The design itself is weak on most other coins (+0.017R average), so coin choice matters.
- **Trades a day with the revised package (research/notes/2026-10-24-patterns-per-coin-plan.md):**
  - About 1.6 a day over 4 years; 1.1 a day in the quieter last 4 months.
  - Quiet BTC days give 0.8 a day at about 0R. Volatile days give 2.2 a day at +0.09R to +0.45R.
  - On high-volume days: 2.3 a day at +0.12R to +0.24R. The strategy earns on active days.

## 2026-10-28 · macd_trend_filter · {"filters":{"macd_trend":true}}
(auto) Rejected on history before any forward trade: expectancy +0.233R is not 0.05R above the baseline's +0.264R; profit factor 1.49 below the baseline's 1.58; half 2: +0.335R, below the baseline's +0.415R

## 2026-10-28 · confirm_window_2 · {"confirmation":{"window":2}}
(auto) Rejected on history before any forward trade: expectancy +0.264R is not 0.05R above the baseline's +0.264R; profit factor 1.57 below the baseline's 1.58; half 1: +0.097R, below the baseline's +0.109R

## 2026-10-28 · htf_1h_4h · {"filters":{"htf":"1h+4h"}}
(auto) Rejected on history before any forward trade: only 13 trades in half 1 (needs 15)

## 2026-10-28 · stop_mult_120 · {"stop":{"multiplier":1.2}}
(auto) Rejected on history before any forward trade: expectancy +0.217R is not 0.05R above the baseline's +0.264R; profit factor 1.53 below the baseline's 1.58; half 2: +0.321R, below the baseline's +0.415R

## 2026-10-28 · macd_trend_filter · {"filters":{"macd_trend":true}}
MACD trend filter is worse in both halves on v4 (half 2: +0.335R vs +0.415R, PF 1.49 vs 1.58). Unlike ZL or HTF filters that hurt only half 1, this hurts the strong period too. Like Supertrend direction, most trades already agree with the MACD side; the trades removed are not the bad ones.

## 2026-10-28 · confirm_window_2 · {"confirmation":{"window":2}}
Removing only 3rd-candle confirmations still hurts: half 1 +0.097R vs +0.109R. Late confirmations (candles 2-3) are good trades; every reduction of the confirmation window removes value. Window=3 is the right setting on this baseline, confirmed now from both ends (window=0 and window=2 both worse).

## 2026-10-28 · htf_1h_4h · {"filters":{"htf":"1h+4h"}}
htf=1h+4h has only 13 trades in half 1 (needs 15). With 4 months of history, any filter requiring both 1h and 4h ZL agreement is too restrictive to screen. Do not propose htf=1h+4h or any stricter HTF combination until the history grows to at least 2 years.

## 2026-10-28 · stop_mult_120 · {"stop":{"multiplier":1.2}}
A 1.2x wider stop earns less per trade (+0.217R vs +0.264R, PF 1.53 vs 1.58), consistent with the 1h anchor result (wider stops = higher win rate, lower R per trade). The trade's 15m swing at 1.0x is the right width; widening it in either direction on the standard or 1h scale reduces expectancy. Do not test wider multipliers.

## 2026-10-29 · stop_mult_080_v4 · {"stop":{"multiplier":0.8}}
(auto) Rejected on history before any forward trade: expectancy +0.299R is not 0.05R above the baseline's +0.268R; profit factor 1.57 below the baseline's 1.59; max drawdown 12.3R vs 9.5R; half 2: +0.394R, below the baseline's +0.396R
A 0.8 stop on v4 gains only +0.031R (+0.299R vs +0.268R), with PF 1.57 vs 1.59, DD 12.3R vs 9.5R and half 2 just below (+0.394R vs +0.396R). On the old baseline the same change was +0.038R and better in both halves; with the 5m dip entry the gain shrank and the second half no longer improves. The dip entry already takes most of what a tighter stop gave: the extra R per win is offset by more stop-outs and a deeper drawdown. Now tested on two baselines, short of the bar both times: stop.multiplier stays 1.0; do not tune it again (0.75, 0.8 and 1.2 all fail).

## 2026-10-29: wider stops and the dip entry (research/notes/2026-10-29-stop-and-dip.md)
- Only 22% of v4's stops since 1 Aug (11 of 51) reached the target within the 72 h hold. They needed a median 2.4x stop. In 78% the price never came back to the entry within 24 h.
- Wider stops with the same target lose money on both samples:
  - since 1 Aug, demo from $150: 1.25x $326, 1.5x $281, 2x $226, vs $391 at 1x
  - 4 years: +0.037R at 1x, +0.034R at 1.25x, +0.028R at 1.5x, +0.016R at 2x
  - A wider stop with a wider target is worse still.
  - **Do not propose wider stops again.**
- No dip since 1 Aug: +0.302R vs +0.328R, demo $409 vs $391, a draw. The dip stays (4 years +773% vs +508%); the no_dip challenger decides forward.

## 2026-10-29: engine 2 and the daily trend, tested again (research/notes/2026-10-29-engines.md)
- A wider stop with a bigger position is just more % risk. At equal risk, today's stop wins. More risk than 2% / 3% adds little over 4 years (DD 70-80%).
- Engine 2 re-run on 1m with the agent's rules:
  - 4 years +0.064R (halves +0.032R / +0.093R), but since 1 Aug -0.064R (68 trades)
  - in the account, 2022-24 ended below v4 alone
  - Shadow at most.
- The daily Donchian 20/10 long-only as its own part of the account, 2% a trade, 6% budget:
  - it beats v4 alone in every window (4 years +2,958% vs +1,215%, both halves, since 1 Aug +169% vs +156%)
  - the DD is a little higher (63.7% vs 59.7%)
  - It is the next trade source to build, if the user agrees.

## 2026-10-29: smart targets and early exits, rules and ML (research/notes/2026-10-29-exits-plan.md)
- The user asked for a target that follows the chart (swing highs/lows, support/resistance) and an exit plan for wrong
  trades. Tested on v4's 3,054 trades over 4 years and 128 since 1 Aug. The 1m walk matched the tracker on every trade.
- **Nothing beats the fixed plan** (+0.039R over 4 years, +0.330R since Aug):
  - support/resistance targets (15m/1h swings; front, extend, both): -0.009 to -0.034R
  - runners after the target with a +1R/+1.25R lock (ATR or candle trail, whole or half): about 0 over 4 years, worse
    since Aug
  - early exits (Q-Trend or Klinger against, BTC 1% against, no progress at 2/4/8 h, a fast move to the stop): all worse
  - ML (scikit-learn, cross-fitted halves): the exit model's test R2 was negative in every test, and the account ended at
    $24. The runner and target models were no better than the plan, and worse since Aug.
- **Why:**
  - Holding beats exiting in every state at every hour. At 2 h, trades at -0.5R or worse still won 16%: -0.61R if held,
    -0.69R if exited.
  - After the target touch the price reached 2R within 24 h in 72%, but it came back to +1R in 75%. It reached 2R before
    +1R in only 54%: a fair coin.
- The closest was the no-progress exit at 8 h. It frees account slots ($2,030 vs $1,675 over 4 years), but it is worse in
  2024-26 per trade and in the account. It fails.
- **Do not propose these exits or targets again.** Big moves belong to a separate trend engine (the daily Donchian).
  Wrong trades are a matter for the entry and the sizing.
- The ML runner's best account ($1,893 vs $1,675) was luck. Running the runner on random touches at the model's rate gave
  $976-$2,506 (5-95%), and the model's gain per touch equalled the coin flip's (-0.006R). A 4-year account total can swing
  by about 50% from which trades get the slots: judge versions by the R a trade in both halves.

## 2026-10-29: HMM regimes and volatility sizing, from the ML repo (research/notes/2026-10-29-regime-plan.md)
- **HMMs on BTC (daily 2 and 3 states, 4h 2 states; fitted on 2020-22; filtered probabilities only):**
  - The states are sensible (calm 3.8% range days, volatile 12.8%), but trade results by state flip between the halves
    and since Aug. None passes.
  - The volatile-state gain disappears inside tier B. It is the BTC 12 h factor that tier A already uses.
- **Kalman volatility percentile (BTC, coin) and the coin's 24 h against 30 days:** none passes.
  - Sizing x1.25/x0.75 at the same average risk loses in at least one window every time. The best 4-year account (F6,
    $2,635 vs $1,675) is worse since Aug.
  - On new coins (AVAX 4 years, BTC 4 years, ten coins 1.5 years), "calm coins are better" did not replicate. F6 was
    mixed.
- **Keep today's sizing. Do not propose HMM or volatility-percentile sizing again.** F6 can be a group the proposed
  Bayesian scoreboard follows forward.

## 2026-10-29: Bayesian factor scoreboard, walk-forward validation (research/notes/2026-10-29-scoreboard-validation-plan.md)
- **The 90-day forecasts are about a coin flip** (Brier 0.2544 in 2023-24, 0.2477 in 2024-26, 0.2487 since Aug). Group
  edges of about 0.1R are far below three months of noise.
- Learning tier A from zero took two years: P(A > B) was 50% in 2023 and 90% in 2025.
- **Sizing by it loses** (S1 adaptive tier $1,501, S2 regression picks $1,232, vs $1,675 now). The regression's 3%
  picks were worse than the fixed tier A even since Aug (+0.442R vs +0.574R).
- **Not built.** The fixed tier rule stays. Do not propose factor-scoreboard sizing again without a much larger forward
  sample.
- Split by coin (research/notes/2026-10-29-per-coin-check.md), every conclusion of 2026-10-29 holds:
  - No exit, target or ML version beats the plan on any coin over both 4 years and since Aug.
  - The few coin-and-factor pairs that agree in both halves are about as many as chance gives (4-5 of 18), and each
    fails since Aug or on other coins.
  - Tier A beats B on all three coins over 4 years. Do not make per-coin rules from these tests.

## 2026-10-30 · htf_against_4h_v4 · {"filters":{"htf":"against_4h"}}
(auto) Rejected on history before any forward trade: half 1: +0.064R, below the baseline's +0.184R
Trading only against the 4h Zero Lag trend passes overall but fails half 1 badly (+0.064R vs +0.184R), the same regime split as zl_own and htf=1h on 10-28: HTF filters help in the strong trending half and hurt in the choppy one. The pack's 10-trade split (4h-against +1.11R vs 4h-with +0.04R) was a regime effect, not an edge. With htf 1h, 1h+4h, against_4h and zl_own all failing half 1 on v4, every filters.htf value and zl_own are now settled on this baseline: do not propose HTF or Zero Lag trend filters again until the history covers several regimes.

## 2026-11-05 · session_04_24_v4 · {"filters":{"session_utc":[4,24]}}
(auto) Rejected on history before any forward trade: expectancy +0.288R is not 0.05R above the baseline's +0.274R; half 1: +0.114R, below the baseline's +0.211R
Skipping 00-04 UTC on v4 gains only +0.014R overall (+0.288R vs +0.274R) and fails half 1 badly (+0.114R vs +0.211R). The forward bucket (5 trades, -0.500R, 4 of 6 stops) is the same story as session_08_24 and session_04_20: the night hours are weak only in the recent regime, and in the earlier half they carry good trades. Now tested on three baselines (04-20, 08-24, 04-24), every time failing one half: do not propose session_utc filters again until the forward test has about 100 trades per hour bucket or the history covers several regimes. Five losing night trades are not evidence.

## 2026-11-08: opposite signals while a position is open, on v4 (research/notes/2026-11-08-opposite-plan.md)

- **Keep "opposite skipped".** The test ran on v4's 4 years with the agent's own account engine, which was checked
  against the real demo trade by trade. Skip ends highest at $1,751. The others:
  - reverse $303
  - hedge $491
  - the user's probability rule $771 to $1,028
  - expected profit $1,044
  - the older B closes $557
  - a losing position closes $1,024
- **Per opposite signal (706 of them):**
  - The open trade held made -0.227R; closed at the new fill it would have made -0.304R.
  - The new trade made +0.024R.
  - The gain from switching is about 0 (t from -0.70 to +0.51).
- **Only an open trade at -0.5R or worse gains from a switch** (+0.11R a pair).
  - As an account rule that still loses over 4 years and in 2024-26.
  - The -0.25R line had the best 4-year account, but it failed 2024-26, the last year and since Aug.
- **Since Aug, the opposite trades were good** (+0.31R on 34 pairs), and two switch versions would have made a little
  more. That is the strong recent regime, the same one that made v4 +0.34R a trade against +0.04R over 4 years.
- **Do not propose reverse, hedge or switch rules again** without a much larger forward sample. Re-run
  opposite_test.py on new data instead.
- **v3.1 (the strategy before v4):**
  - since Aug $496 (DD 24%) against v4's $408 (DD 12%)
  - since 10-24 +10.6% against +7.0%
  - over 4 years -58% against +1,067%
  - Do not go back.

## 2026-11-08: independent audit, scalping, predictability (research/notes/2026-11-08-audit-and-scalp.md)

- **The data and the simulation are right.** The checks were written fresh:
  - no missing candles
  - random candles identical to Binance's API
  - 765/765 trade results re-walked
  - live trades rebuilt from the candles 16/16
  - the opposite accounts reproduced by a plain account
  - no look-ahead in the engine
- **The Python Q-Trend copy matches TradingView on about 80% of XRP/SOL flags but only about 30% on ETH** (path
  dependence of the trend line). The results evened out in Aug-Oct (+0.348R vs +0.353R).
- **A new v4 trade's success is barely predictable** (out-of-sample AUC 0.55-0.56). Tier, STRONG and squeeze add
  nothing beyond the target's distance. Probability rules on today's features act close to random.
  - Any new data must lift this AUC clearly above 0.55 out of sample to be worth building on.
- **Scalping fails:**
  - every signal taken at once: 4 years $150 to $64-$74, since 10-24 -36%
  - a 1R scalp target: $2
  - 5m signals: $10
  - Entering at once with the minimum stop (= the no_dip challenger) is the only close one, and the forward test
    decides it.
- **After BTC -2% hours, XRP and SOL bounced about +1.2% over 12 h on average, in both halves** (descriptive). Do not
  build "short the crash". The bounce is a hypothesis to test.

## 2026-11-08: new information, market states, ML grading, indicator tournament (research/notes/2026-11-08-new-info-plan.md)

- **The tool:** fastbt.py reproduces the agent's engine (7606/7606 setups, 6576/6576 trades). Use it for fast research
  on v4's rules.
- **Indicator tournament:** Q-Trend is the best of 19 triggers in v4's framework (+0.042R a trade, both halves +0.042).
  - Supertrend, Donchian, MACD, Chandelier, Ichimoku and EMA cross are lower.
  - UT Bot, Range Filter, SSL, PSAR, WaveTrend, Heikin-Ashi, HalfTrend, Hull, KAMA and Zero Lag are about 0 or negative
    and ruin the account.
  - Do not swap the trigger for another standard indicator.
- **Binance 5m derivatives data** (open interest, long/short ratios, taker flow, funding): every feature has AUC 0.44-0.54.
  The ML grade's walk-forward AUC is 0.50 / 0.53, so it fails.
  - The small consistent effects: taker flow with the trade is better; crowded funding and top-trader positioning with
    the trade are worse.
- **Trend pullbacks (-0.068R) and the post-crash bounce (-0.095R) lose in both halves.**
- **v4 trades at a 24 h efficiency ratio of 0.2 or more made +0.185R** against +0.031R (only 7% of trades). Record it
  forward; do not filter on it.

## 2026-11-08: the confirmation slot and the chart studies (research/notes/2026-11-08-new-info-plan.md, follow-up)

- **On v4's 4 years, Klinger is the weakest of 11 confirmations:** +0.042R a trade against +0.053R with no
  confirmation, CMF or taker buying, and +0.051R with MFI.
- **Since Aug it is the best:** +0.337R and the highest account.
- None passes the fixed rule (the since-Aug check). Test "no Klinger" as a shadow challenger rather than switching.
- **Tier A works forward:** 38 trades +0.573R vs B +0.255R; the Trendline reason +0.556R.
- **Squeeze adds nothing** (forward +0.008R on 10 trades). Zero Lag and ATP MACD do not affect any decision.
- **No variant uses the 5m charts.**
- **The trades now record `market_flow`** (efficiency ratio, taker flow, long/short ratios, funding) for a forward check.

## 2026-11-10: no trade for five days in a falling market (research/tools/skip_check.py)

- **The v4 code is not broken.** A fresh rebuild from the TradingView snapshots and Binance candles, written without the
  agent's code, matched all 24 baseline signals since 11-05: every confirmation, expiry and stop. No 15m read was
  missed.
- **The pause was the 1.5% minimum stop.** BTC fell 5.5% on 11-05, then crept lower in small 15m candles: XRP -17%,
  ETH -13%, SOL -11% in five days. Of 20 confirmed signals, the minimum stop skipped 17, one limit did not fill, the
  opposite rule skipped one, and the XRP short of 11-10 09:20 opened.
- **This week the rule cost a little.** The 8 skipped shorts made +7.56R (6 targets) and the 5 skipped longs -5.60R
  (all stops): +1.96R in total.
- **Since 1 Aug it saved a lot.** 313 skipped signals closed at -55.3R: -36.6R in the replay to the switch and -18.7R
  live since 10-24.
  - Shorts only: -8.9R.
  - With the 4h Zero Lag trend: -32.6R.
  - With the 1h trend: -8.6R.
- No exception to the minimum stop by side or by trend survives since Aug. Catching slow multi-day falls needs a
  slower engine, not a looser 15m stop.

## 2026-11-10: the minimum stop on v4, raised and lowered (research/tools/min_stop_sweep.py)

- **1.5% is the peak on v4, over 4 years and since Aug.**
  - 4 years: +0.042R, $150 -> $1,248.
  - Since Aug (TradingView flags): +0.344R, $346 (DD 10%).
  - Lower: 1.25% gives $494 / $279, 1.0% $482 / $256, 0.75% $83 / $217, none $9 / $181.
  - Higher: 1.75% gives $741 / $266, 2.0% $649 / $221, 3.0% $271 / $143.
- **Every stop band under 1.5% loses since Aug** (-0.18R to -0.34R a trade, 1.0-1.25% about 0). Over 4 years they are
  at -0.10R to -0.15R, except 1.0-1.25%, which is about 0 but negative in half 1.
  - The profit is in 1.5-3% stops (since Aug +0.37R and +0.62R).
- **Sudden moves are never blocked.** After a 1.5%+ move in the confirming candle and the one before, 100% of the
  signals had a stop of 1.5% or more (4 years 470, since Aug 17): the move itself widens the 10-candle swing. They did
  about average (4 years +0.055R; since Aug -0.03R). The minimum stop blocks only slow, small-candle markets.
- fastbt with the TradingView flags reproduces the agent's trades since Aug (138 trades, +0.344R vs +0.343R).

## 2026-11-10: the swing stop over fewer candles (research/tools/lookback_sweep.py)

- **A shorter swing puts the stop closer, so the 1.5% minimum blocks even more signals.**
  - Median stop by lookback: 3 candles 0.70%, 5 candles 0.96%, 7 candles 1.18%, 10 candles 1.47%.
  - Signals passing 1.5%: 17%, 27%, 37% and 48%.
  - Trades since 11-05: 0, 1, 2 and 2.
- **With the 1.5% minimum, 10 candles stays best since Aug.** The accounts:
  - 3 candles: $102 over 4 years, $168 since Aug
  - 5 candles: $42 / $221
  - 7 candles: $1,065 / $250
  - 10 candles: $1,299 / $360
- **Lowering the minimum as well makes it worse.** Over 4 years every 3/5/7-candle combination with a 0–1.25% minimum
  ends between $0 and $357. 7 candles with 0.5% gives $314 since Aug but $3 over 4 years.
- **8 candles is better over 4 years but fails.** It gives $1,912 against $1,299, and +0.081R against +0.042R in
  2022-24. But it is weaker in 2024-now (+0.039R vs +0.043R) and since Aug ($313 vs $360). It also failed on the older
  baseline (10-22).
- 12, 15 and 20 candles are all worse. Keep 10.

## 2026-11-10: SMC (LuxAlgo) and CRT, with and without v4 (research/notes/2026-11-10-smc-crt-plan.md)

- **smc_port.py is an exact copy of Smart Money Concepts [LuxAlgo] v7.0** with the user's settings: 17,917/17,917 values
  equal TradingView's on the user's chart.
  - The script runs from the symbol's first candle.
  - Pine's for...in with remove() skips the next element.
- **CRT loses after costs.**
  - 4h + 15m CISD/FVG (the reel): 917 trades, 57% won, -0.035R, $150 -> $61.
  - 1h + 5m: -0.057R, $8.
  - It wins often, but a win (~0.7R) is smaller than a loss.
- **The SMC ladder loses badly** (4h trend, 15m CHoCH, order-block entry, tight stop, 3R): 24% won, -0.255R. Tight
  stops lose here again.
- **With v4, SMC makes things worse or fails a half:**
  - 3% with the 4h SMC trend: those trades are worse (+0.019R vs +0.064R).
  - Skip against the 4h trend: $143.
  - Stop at the 15m structure: $130.
  - Target at SMC liquidity: $718 vs $1,299.
  - 3% after a 4h CRT: better in 2024-now, worse in 2022-24, DD 69%.
- Do not propose SMC/CRT entries, stops, targets or trend filters again on these coins. B2 (CRT as a tier) is the only
  idea worth a forward record.

## 2026-11-10: how the coins behaved by half-year (research/tools/regime_look.py)

- **Trend strength did not change much.** The 30-day efficiency ratio averaged 0.16-0.24 in every half since 2022-10:
  about 0.19 before 2024-10 and 0.20 after.
- **The last two years were not one regime:**
  - 2024-10: XRP +250%
  - 2025-04: up
  - 2025-10: a crash, -52% to -63%
  - 2026-04 to now: the quietest half (volatility 54% against 68-102% before)
- **In the current half the median 10-candle 15m swing is 1.0-1.15%**, below the 1.5% minimum stop. That is why v4
  takes few trades now.
- **Judged on 2024-10..now alone, the SMC/CRT ideas still fail.** Only the CRT tier (B2) is better there: +0.068R
  against +0.022R.

## 2026-11-10: adaptive selection, "use what works now" (research/notes/2026-11-10-adaptive-plan.md)

- **Quarterly re-picking on the last 12 months (S12) passes**: from 2023-10, $1,280 vs v4's $798. Each half is higher,
  half 1 barely ($277 vs $272). Since Aug (TradingView flags) $408 vs $360.
- **On the last 24 months (S24) it fails**: half 1 is $117 vs $140.
- **Most of the gain is MFI 14 in Klinger's slot (P2)**, picked from 2025-10 on. Alone, from 2023-10: $1,535 vs v4's
  $798. Since Aug on the exact TradingView flags: $366 vs $360.
- Klinger's 4-year weakness keeps showing. The forward test of MFI (and candle-only) as shadow challengers is the next
  step. Do not switch the demo on this alone.

## 2026-11-13: SMC setup mining (research/notes/2026-11-10-smc-setup-mining-plan.md, smc_mining.py)

- **The search:** 5,848 setups.
  - 17 starts: the plan's T1-T9, plus 8 popular SMC/ICT models (sweep-shift-FVG, BOS + OB retest, OTE on 15m/1h/4h legs, breaker, turtle soup, Judas swing).
  - Each alone or with 1-2 of 18 conditions: HTF trends, premium/discount, HTF OB/FVG, liquidity taken, candles, BTC, 4h CRT, the fib OTE zone, killzones.
- **Passes equal chance:** 4 pass all three steps vs 3.0 by chance (mirror / shuffled labels). The passes lean on BTC's 12 h move (already v4's tier A) or on premium/discount, and the v4 tiers fail the drawdown rule.
- **Every SMC model alone loses or is about 0 after costs** (accounts from $150 over 4 years: $9 to $282).
  - The famous sweep-shift-FVG model made +0.14R on 2022-24 longs, then turned negative.
  - The three best setups of 2022-24 lost money from 2024-10.
- **OTE on a 15m leg (Fibonacci 0.705, stop at the leg's start) is the least bad.** It makes +0.061R a trade over 4 years, and its mirror is negative in all periods.
  - With v4 the account is $4,576 vs $1,359. About $600 of that is slot interplay, and since Aug it is lower ($364 vs $377).
  - It failed the fixed per-side bar and was found after many looks. Test it only pre-registered, on unseen coins.
- **Lesson:** a combined account can rise a lot just because one book's positions block the other's trades: slots alone gave +$624 here. Compare against the same trades at R = 0, and judge by R a trade.
- Do not propose SMC/ICT models, sweeps, OB/FVG entries, killzones or HTF-trend filters again on these coins.

## 2026-11-13: SMC location + chart/candle pattern triggers, higher > lower timeframe (smc_patterns.py)

- **The search:** 4,224 setups (pairs 4h>15m, 1h>15m, 4h>1h, 1d>4h).
  - triggers: 8 candle formations, 6 chart patterns at 3 frame sizes, Quasimodo, SFP, CHoCH
  - locations: 7 SMC zones or none
- **Chance checks:** the mirror, plus time-shifted trades (the same trade 1-30 days away). The mirror alone is biased when stops sit at structure levels.
- **Candle formations on 15m/1h lose after costs, and their shifted copies lose as much.** On 4h they are about 0.
- **SMC locations do not improve patterns on average.** Only a recent 4h liquidity sweep helped 15m patterns: 14 of 33 better in both halves vs 4/4 by chance.
- **Robust setups equal chance** (57 vs 56/57), mostly shorts riding the period's drift.
  - "Works now" exceeds chance (95 vs 63/40): the mood changed.
  - **But picking last year's best each quarter lost badly** (picks -0.07R a trade; v4 + picks ruined).
- **Frame size:** bigger patterns (k5-k8 pivots, about 100-160 candles) lose less than small ones (k3, about 60 candles) on 15m.
- **Lesson:**
  - Single setups that are positive every year appear by chance in a search this size. Check their neighbours (frame, timeframe, stop rule) and the shifted copy before believing them.
  - Do not pick strategies by their last 12 months' results on these coins.

## 2026-11-13: the SMC/pattern candidates on unseen coins (unseen_test.py; notes 2026-11-13-unseen-coins-plan.md)

- **The test:** pre-registered rules, on BTC and AVAX (2022-10..2026-10) and 8 coins never used (ADA, BNB, DOGE, LINK, LTC, NEAR, SUI, ZEC; 2025-06..2026-10).
- **All five candidates fail:**
  - OTE-15m: +0.025R a trade (752 trades), BTC/AVAX negative in both halves, half the coins positive.
  - Bearish 15m CHoCH at a 4h key level: +0.056R, but its time-shifted copies made +0.085R.
  - Bearish 4h SFP: +0.030R (k5), -0.005R (k8). Bearish 15m H&S k5: -0.010R.
  - The 4h sweep as a place for 15m patterns: 7 of 33 triggers better, against 14 for the mirror.
- **The OTE short side:** +0.212R on the 1.5-year coins (the 2025-26 fall) but -0.241R on BTC/AVAX in 2022-24. A side that rides the period's trend is the mood, not an edge.
- **v4 on BTC/AVAX: -0.017R a trade.** v4 is tuned to XRP/SOL/ETH.
- **Lesson:** the "least bad" setup of a search of thousands does not survive new coins. Each candidate had looked positive in every year on XRP/SOL/ETH.
- **Also found:** the ctypes call meant to run research at Idle priority had failed silently in every tool (a 64-bit handle). Fixed with `ctypes.c_void_p(-1)`. Before 11-13 the research ran at Normal priority.

## 2026-11-13: the video list (RSI divergence, stochastic, volume profile, moon, Renko, Elliott, harmonics) (list_methods.py)

- **Alone, no method beats chance:** robust 4 vs 7 / 6 by chance. On 15m every method loses after costs; on 1h/4h they are about 0. The three candidates (1h Elliott wave 5 shorts, 4h value-area breakout shorts) fail on the unseen coins.
- **Moon phases:** new moon long / full moon short lost (-0.34R in 2024-now); the opposite won only because of the period's drift.
- **Harmonics with exact ratios are rare** (a few dozen a frame in 4 years) and noisy.
- **On v4, only the 15m regular RSI divergence passed the R split** (+0.085 / +0.113R with it vs +0.034 / +0.031R without, above all 5 shuffles). As a 3% tier the account rose ($1,808 vs $1,359; since Aug $441 vs $377), but the drawdown went from 58% to 63%, just over the limit. As a filter half 1 was lower. **It fails by the rule**; it is a candidate for a forward record only.
- **One-half wonders again:** entry below the 15m point of control was +0.23R better in 2022-24 and slightly worse after; the 4h Elliott setup was the reverse.
- **Gann angles were not tested:** an angle needs a price-per-candle unit that is a free choice on crypto.
- **Per coin (11-13, per_coin_1113.py):** the candidates were positive on XRP/SOL/ETH (the bearish 15m H&S k5 on all three in both halves) and failed on ten new coins. The 15m RSI divergence split on v4 comes from SOL and ETH (2024-now); XRP shows none.

## 2026-11-14: web research: how others build trading agents and what predicts (notes 2026-11-14-web-research-agents.md)

- **LLMs as the trader lose live.**
  - Alpha Arena season 1 (real money, BTC/ETH/SOL/BNB/DOGE/XRP perps, 17 days): 4 of 6 models lost (GPT-5 about -63%, Claude Sonnet 4.5 about -31%).
  - The 2026 season: 6 of 32 results were profitable.
  - Production LLM fleets on Hyperliquid had no directional edge.
  - LLM backtests are inflated by memorized history ("profit mirage": about -50% after the model's cutoff).
- **What funds do instead:** the LLM researches (data mining, code, backtests), and strict tests plus people decide (Man Group AlphaGPT, Microsoft RD-Agent(Q)). This is this project's design.
- **Short-horizon prediction is weak everywhere.**
  - Crypto prices are close to Brownian noise, and naive forecasts beat ML/DL models.
  - Time-series foundation models barely beat a random walk on returns.
  - Deep RL results are mostly backtest overfitting.
  - No live evidence was found of a self-learning agent beating the market.
- **The strongest outside evidence is daily trend following**, matching our 10-21/10-29 tests.
  - Zarattini, Pagani & Barbon 2025: an ensemble of 9 Donchian lookbacks with a 25% annual volatility target, long-only.
  - Man Group: best with 10-15 coins.
- **Lesson:** to tell a +0.1R difference needs about 600-1,200 trades, which is 1-2+ years for this agent. Do not propose fast self-learning, LLM trade decisions, RL agents or price-forecast entries. The next gain is a second, independent engine (the daily trend), tested pre-registered first.

## 2026-11-14: forecast cones and the claude-trading-skills repo (cone_check.py; notes 2026-11-14-repo-and-cone.md)

- **A no-AI cone is already "accurate".** The last 14 days' hourly volatility × √horizon contained the next 24 h close 75-77% of the time inside ±1σ, and 90-92% inside the 90% cone, on XRP/SOL/ETH 1h (2026-06..11).
- **Direction is a coin flip.** "The same way as the last 4 h / 24 h" was right 46-49%.
- **How to judge a forecast tool:** "inside the cone" measures the range only. Judge it by its direction calibration and against this no-AI cone.
- **tradermonty/claude-trading-skills:**
  - 74 Claude skills for part-time US-stock traders, "process over prediction", none empirically validated.
  - The only crypto skill is a heuristic regime score.
  - Borrow the ideas only: a residual-edge check (strategy vs holding the coin), the > 50% drawdown red flag (v4's 4-year DD is about 60%), and rotation momentum as an untested family for the daily trend engine.

## 2026-11-18: opposite skips forward, huge candles, the Kronos result (notes 2026-11-18-opposite-bigcandles-kronos.md)

- **The opposite rule keeps paying forward.** Since the v4 switch it rejected 10 signals: 2 targets, 8 stops, net -5.42R avoided. In the 11-15..11-17 chop the shadow baseline lost -9.20R while the account made +$2.34. The ETH short that "hit its target" on 11-17 was skipped by the minimum stop; the two the opposite rule blocked lost.
- **A real reversal stops the old position first;** the opposite rule only blocks signals inside the old trade's range (chop), where both sides lose.
- **Huge 15m candles (big_candles.py, 2024-07..11-14):** only 1.6% of v4 trades were on the wrong side; stops held (worst -1.10R, gaps modelled). Trades chasing the candle in the next 6 h lost (-0.117R, 34), trades against it won (+0.693R, 18). The worst moment was 4 stops in one 15 minutes (-4.1R). The risk is correlation across XRP/SOL/ETH, not the single candle.
- **Kronos fails its pre-registered test:** +24h direction 50.1%, Brier 0.45 (overconfident), its cone held 14% instead of 68%. Trades it agreed with did worse (+4h about -0.19R in both halves), not explained by momentum (kronos_vs_momentum.py): a post-hoc lead for unseen coins only. Do not put Kronos into decisions; use the no-AI cone for any range display.

## 2026-11-18 (2): the odds of a signal, the shadow since August, the free data (notes 2026-11-18-signal-odds-and-new-data.md)

- **Q-Trend alone is a coin flip after costs:** every arrow traded at once won 42% (4 years, 7,410; since 08-10, 566); a 1.5R target needs about 42%. v4's confirmation and filters make the edge: taken trades won 43.4% (+0.041R) over 4 years and 54.2% (+0.322R) since 08-10, while the signals they skipped won 33% since 08-10 (-68.5R).
- **One probability per signal from coin, side, stop size, BTC 12 h, 1h/4h/15m volume, volatility and session has no skill:** AUC 0.50/0.51 across halves. Higher-timeframe volume helped in 2022-24 and not in 2024-26.
- **The shadow's best challenger is news_filters** (24 trades +0.733R vs the baseline's 35 at +0.240R since 10-24); extreme Fear & Greed trades lost forward. Still a small sample.
- **Free history exists for order book depth (Binance bookDepth since 2023-01, with broken days) and quarter-hour order flow (1m klines' taker volume); not for liquidations** (Coinalyze keeps ~2,000 intraday points; CoinGlass is paid). Liquidation heatmaps are models from OI and leverage.

## 2026-11-18 (3): the new data, pre-registered (notes 2026-11-18-new-data-plan.md)

- **2 of 25 checks pass; about 1.25 would by chance.**
  - Quarter-hour order flow: 0 of 6. The paper's 4-12 h claim is 50% on XRP/SOL/ETH.
  - Order book depth (Binance bookDepth 2023-01..2026-10): 0 of 6. A book leaning the trade's way was slightly worse (-0.01 to -0.08R); the hourly imbalance sign is right 50.2-50.8% and loses after costs.
  - Liquidations: 1 of 6. Trades after a busy 24 h (the top third of 90 days) did better, +0.12 to +0.15R; as a 3% tier the account test passes narrowly. The liquidation-map "magnet" was wrong: price moved toward the bigger estimated cluster only 48% of the time.
  - Macro: 1 of 7. Trades against the S&P 500's previous-day move did better in both halves and on every coin; as a 3% tier the account test passes, with a deeper half-2 drawdown. Regime, dollar, VIX, the CPI/FOMC/NFP windows and stablecoins fail.
- **Lesson:** order flow, the order book and the liquidation map, as free data on 15m-12h horizons, do not add to v4 and do not predict by themselves. The two passes are recorded forward (flow_forward.py) and change nothing without the forward record and the user's yes.

## 2026-12-02: sideways markets, the daily range (notes 2026-12-02-sideways-plan.md, sideways_test.py)
- **The question:** live lost 4 stops in 2 days in the chop after the November fall, and the user asked for a sideways strategy.
- **Pre-registered, all fail:**
  - S1/S2/S3: skipping trades when CHOP14 ≥ 61.8, ADX14 < 20 or ER10 < 0.30
  - L1: the range location
  - H1: half risk in a range
  - P1/P2: pauses after losses
  - R1: a daily-range engine (limits 15% inside the 20-day range, stop 0.25 ATR outside, target the middle)
- **v4's trades in daily ranges did as well as or better than in trends** (CHOP: +0.07/+0.11/+0.49R vs +0.04/+0.03/+0.30R).
- ER10 < 0.30 is the only weak spot: flat in H1, but +28R and +21R of winners in H2 and since Aug.
- **R1 loses** in every window and on BTC (-0.18 / -0.41 / -0.33R).
- **P1** (no entries 24 h after 3 losses) splits by regime: H1 and since Aug better, H2 $172 vs $477.
- Do not propose daily-range filters, range mean reversion or loss pauses again. Drawdowns are a matter of risk size: the 4-year account fell 54-63% at 2%/3%.

## 2026-12-03: the Zero Lag band break, and more chop ideas (notes 2026-12-03-zerolag-band-and-chop-plan.md, zerolag_chop_test.py)
- **The user's rule** ("a red candle closing below the green band turns the market") is the Zero Lag script's own trend flip.
- **5m-4h:** after a break the price is back inside more often than not (on the break's side after 3 candles: 42-49%, base 50%). On its own it loses: 15m -0.13 to -0.15R over 10,670 breaks; 5m -0.26R.
- **1D:** trend following. Strong in trending years (2024-26 +8.2% a trade, 2020-22 +19.9%), flat in 2022-24 (PF 1.08). Too few trades since Aug. It belongs in the daily trend engine, not v4.
- **In v4 all fail:** the exit on an opposite break (15m: H1 account $390 → $73), the aligned tier (worse in H2), and the 1D trend filter (the trades against it made money).
- **Chop, all fail:**
  - the 7-day consolidation breakout: since Aug -0.11R, BTC H2 -0.11R
  - 4h CHOP / Bollinger squeeze / ER12 skips. The squeeze skip is the nearest miss, worse since Aug.
  - a 1R target or break-even in chop
- With 12-02, about 15 sideways ideas are tested and none passes. Do not propose HTF/Zero Lag filters, chop skips or chop exits again without a much longer forward record.

## 2026-12-03 (2): range strategies alone and with v4; the volume-confirmed Zero Lag direction (notes 2026-12-03-range-strategies-and-htf-bias-plan.md)
- **Three range strategies (ADX14 < 20) lose on their own,** and every one makes v4's account worse:
  - the 4h box: -0.07 / -0.12 / +0.09R
  - the 1h Bollinger return: -0.24 / -0.30 / -0.50R
  - 1h RSI 30/70: -0.17 / -0.17 / -0.81R
- With the 12-02 daily range and the 12-03 consolidation breakout, five range strategies fail on XRP/SOL/ETH. **Do not propose range or mean-reversion engines again without new data.**
- **The Zero Lag break with high volume (1.5x / 2x the 20-candle mean) as the direction on 4h / 1D fails as v4's filter or sizing.**
  - v4's trades against that direction were the better ones (+0.08 to +0.09R in H1). The higher-timeframe flip comes after v4's 15m turn.
  - Volume helps 4h breaks only a little (44-46% vs 40% on their side after 3 candles; still under 50%).
  - The 1D high-volume break is positive in H2 and on BTC, on 10-24 breaks: a daily-trend-engine idea, not a v4 rule.

## 2026-12-03 (3): a machine-learning win probability for v4's trades (notes 2026-12-03-ml-win-probability-plan.md)
- **The test:**
  - logistic regression and gradient boosting on 27 features known at the entry (the trade, the 15m/4h/1D candles, BTC, Fear & Greed, v4's last 10 results)
  - walk-forward with a 3-day embargo, on 3,267 trades
  - checks: the account equals 12-02, shuffled labels give 0.50, a canary gives 0.91, and no candle after the entry is used
- **AUC:** 0.54-0.57 on the history, 0.48-0.51 on the agent's trades since Aug.
- **Skipping the bottom 30%, or sizing 3/2/1% by the prediction,** helped in 2023-24 for the logistic model but cut the account since Aug from $706 to $285-$482. The trades the model disliked were the best ones (+0.57R).
- Together with 11-08 (AUC 0.50/0.53) and 11-18 (0.50/0.51), **do not propose ML trade filters or probability sizing again** until the agent has 1,000+ forward trades of its own, or new information.

## 2026-12-03 (4): machine learning, second round: per coin, judged on SL trades and accuracy; the indicators' track records; training on SL trades

- Pre-registered in research/notes/2026-12-03-ml-per-coin-indicators-sl-plan.md (results at the end).
- 156 combinations: 3 tasks × models × pools × skip levels × coins. Walk-forward with a 3-day embargo, monthly retraining since Aug with the agent's own trades.
- **2 pass (both XRP, marginal since Aug); shuffled labels pass 0.** No account improves since 1 Aug ($286-$668 vs $735).
- **In the history the models do find SL-heavy trades,** best on XRP: skipped trades 61-65% SL vs about 48-50% kept, p ≈ 0.001.
- **Since August the pattern reverses on every coin:** the skipped trades were better in most combinations (7 of 36 vs 20 of 36 shuffled), and SOL's AUC is 0.41-0.44.
- **Trained only on SL trades (one-class):** AUC ≈ 0.5. SL trades look like winners at the entry.
- **Each indicator's own buy/sell signals** (Q-Trend, Klinger, Squeeze, Zero Lag) are right 44-56%, about a coin flip. Models on their track records and state never beat v4's rules in all windows.
- Do not add an ML filter. Retest only with a much larger forward sample or new information.

## 2026-12-03 · exit_hybrid_partial_1r · {"exit":{"mode":"hybrid"}}
(auto) Rejected on history before any forward trade: expectancy +0.184R is not 0.05R above the baseline's +0.289R; profit factor 1.48 below the baseline's 1.63; half 1: +0.170R, below the baseline's +0.255R; half 2: +0.199R, below the baseline's +0.323R

## 2026-12-03 · confirm_window_4 · {"confirmation":{"window":4}}
(auto) Rejected on history before any forward trade: expectancy +0.289R is not 0.05R above the baseline's +0.289R

## 2026-12-03 · exit_hybrid_partial_1r · {"exit":{"mode":"hybrid"}}
A partial close at +1R with a trail on the rest is worse in both halves (+0.170R and +0.199R against +0.255R and +0.323R), PF 1.48 vs 1.63, -0.105R a trade overall. The 21 stops that first reached +0.5R do not make up for it: the trail gives back the 1.5R target's full payout on the winners (40 targets at +1.59R carry the system), the same failure as be_1r and be_125. With break-even, time, opposite-signal and hybrid exits all failing, the fixed 1.5R target is settled on this baseline; do not propose exit.mode hybrid or partial_r tuning again.

## 2026-12-03 · confirm_window_4 · {"confirmation":{"window":4}}
Confirmation window 4 gives exactly the baseline's +0.289R: no setup confirms on the 4th candle that did not already confirm on candles 1-3, or the extra ones are absent from the history. The window is saturated at 3; with 0 and 2 worse and 4 identical, confirmation.window is settled at 3. Do not propose 4 or 5.

## 2026-12-03 (5): ML with the market trend, and indicator signals judged on 60 candles per timeframe
- The user's ideas: (A) the model must know the trend; (B) judge each indicator signal on the 60 candles after it, learn from the 60 before, one timeframe at a time. Plan and results: research/notes/2026-12-03-ml-trend-and-60-candles-plan.md.
- A: the long trend (50/200 days, 30/90 days, regime) of the coin and BTC, signed by side; regime-only training; trend rules. 2 of 60 ML combinations pass (both XRP), shuffled 2 of 60; rules 0 of 9. "With the trend" won since August (XRP +0.54R vs +0.15R) but not in 2023-26 history, so the model learns the opposite lesson. Since August was not one long downtrend: 50-67% of days were in the up regime; the fall came in November.
- B: each indicator's signals are right about 50% on every timeframe (1d 51.8%, 4h 50.7%, 1h 50.7%, 15m 49.9%). Models: 1d 0/12, 4h 2/12 (XRP only), 1h 0/12, 15m 1/12 (XRP, gaps under 3 points); shuffled 1/48. The v4 bridge (B5): 1/12, XRP only, and it lowers XRP's net R since August (10 winners lost vs 8 SL avoided). The test windows cover 2023-10..2026-12, not only since August.
- XRP keeps showing a small learnable pattern in every round; SOL and ETH reverse. Build check: BTC daily data stopped at 10-29 until the journal's 5m days were added.
