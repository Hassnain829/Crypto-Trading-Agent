# 2026-11-08 (part 2): an independent audit, scalping, and how predictable a trade is

The user, after the opposite-signal results (research/notes/2026-11-08-opposite-plan.md):
- What would the "probability x profit" version do if implemented?
- Indicator signals are not written in stone. Find another way that makes the trades and the accuracy better.
- Think apart from the project's memory and notes. The user doubts the data, the research and the analysis.
- The agent should not miss opportunities, should enter at the right time and price with a better win rate, should
  not take bad trades, and should not skip good trades because of a hard-coded rule.
- What if the agent scalps, opening a trade the moment a signal comes?
- Other indicators could be tested on Market_check.

## 1. Audit: written fresh, without the tracker's or the earlier walks' code

Tools: research/tools/data_audit.py and opposite_recheck.py. Outputs: data/research/data_audit.txt.

| check | result |
|---|---|
| missing 1m candles, 4-year research journal (XRP/SOL/ETH/BTC, 2022-09 to 2026-10) | 0 of 2,149,920 per coin |
| missing candles, live journal (1m XRP/SOL/ETH since June, 5m BTC since 10-15) | 0 |
| random 1m candles against Binance's own USDT-M API | 36/36 (research) and 36/36 (live) identical |
| trade results re-walked on 1m candles with new code | 765/765 the same exit and R: 16 live trades, 49 live skipped signals, 400 + 300 4-year trades and skipped signals |
| live forward trades rebuilt from the candles (order price, 15m swing stop, minimum stop, 5m dip, target) | 16/16 exact |
| the opposite-signal accounts in a plain account without any agent code | skip $1,760 (engine $1,751), reverse $303 ($303), hedge $492 ($491), losing-closes $1,025 ($1,024), -0.5R $1,507 ($1,503) |
| look-ahead in the engine (src/tradeagent/setups/engine.py, read line by line) | none: the signal uses the closed candle, the entry is the next minute's open, and the stop, filters, dip and tier use data known by then |

**One real limitation:**
- The Python Q-Trend copy behind the 4-year sample matches TradingView's flags on about 80% of the XRP and SOL bars.
  On ETH it matches only about 30% (Aug-Oct 2026, 7,680 bars per coin).
- The inputs are the same on every chart (200 / ATR 32 / x1 / smoothing 10). ETH's trend line runs about 0.06% off
  TradingView's (XRP and SOL about 0.005%), because Q-Trend depends on where its history starts. That moves flips by a
  bar or so.
- Klinger matches 99.6-100%.
- On the trades it evens out: in the same window the Python sample made +0.348R a trade (120 trades) and TradingView
  +0.353R (119).
- So the 4-year ETH trades are a close cousin of the live ones, not a copy.

## 2. How predictable a trade is (research/tools/predictability_check.py)

Out of sample, each half scored by a model fitted on the other half:

| question | AUC (0.5 = coin flip) |
|---|---|
| will a new v4 trade reach its target? learned model / the reward's geometry alone | 0.552 / 0.554 (2024-26), 0.564 / 0.565 (2022-24) |
| will an open trade reach its target when an opposite trade fills? | 0.675-0.686 (geometry alone 0.630-0.660) |

- A new signal's chance is barely predictable, and tier, STRONG and squeeze add nothing beyond how far the target is.
  The Brier score is 0.234 against 0.238 for the base rate.
- On average the groups differ (tier A +0.151R vs +0.016R, STRONG +0.093R vs +0.014R, squeeze +0.057R vs +0.024R), but
  that is too weak to pick single trades. This is why every probability rule tested so far acts close to random.
- A better decision needs information that predicts better. The test of any new data is whether this AUC rises clearly
  above about 0.55, out of sample.

## 3. Scalping: enter the moment a signal comes (research/tools/scalp_test.py)

Versions fixed before the results. 4 years on the Python copies; since Aug a fresh replay with the agent's engine on its
TradingView data. Accounts use the agent's AccountEngine at the user's rules, from $150.

| version | 4y trades | won | R a trade | 4y account | 2022-24 | 2024-26 | since Aug | since 10-24 |
|---|---|---|---|---|---|---|---|---|
| V0 v4 today | 3,054 | 43% | +0.040 | **$1,751** (DD 60%) | $408 | **$647** | $408 | $160 (+7.0%) |
| S1 enter at once, minimum stop | 3,104 | 44% | +0.036 | $1,473 (DD 55%) | $409 | $542 | **$441** | **$176 (+17.6%)** |
| S2 every signal, at once | 6,346 | 42% | -0.025 | $64 (DD 81%) | $81 | $105 | $194 (DD 51%) | $96 (-36%) |
| S3 every signal, no BTC skip | 6,688 | 42% | -0.021 | $74 (DD 83%) | $89 | $110 | $203 (DD 48%) | $101 (-33%) |
| S4 S2 with a 1R scalp target | 6,346 | 51% | -0.043 | $2 (DD 99%) | $11 | $21 | | |
| S5 5m signals, at once | 4,295 | 41% | -0.019 | $10 (DD 94%) | $55 | $19 | 87 trades +0.146R | 11 trades -0.271R |

- **Taking every signal at once loses money in every window.** In the last two weeks it would have taken the demo to
  -36% (66 trades, 30% won).
- **A small scalp target lifts the win rate to 51% and still ruins the account.**
- **5m scalping loses over 4 years.**
- **Only S1 is close.** S1 is entering at once but keeping the 1.5% minimum stop, which is the running `no_dip`
  challenger.
  - It is level with v4 in 2022-24, behind in 2024-26, and ahead since Aug and since 10-24.
  - The learning loop decides it on forward trades (now 19 vs 16, +0.41R vs +0.35R).

## 4. After a BTC shock (research/tools/btc_shock_followthrough.py; descriptive, before costs)

There were 152 hours with BTC -2% or more (86 in 2022-24, 66 in 2024-26). Over the next 12 hours the coins mostly
bounced back:
- XRP +1.20% on average (it fell further only 36% of the time)
- SOL +1.21%
- ETH +0.46%
- the bounce shows in both halves

After a BTC +2% hour the coins drift slightly further on average, but the halves are mixed.
- "Short the crash" is the weaker side in the data, and a post-crash bounce is the better hypothesis. It is not tested
  as a strategy (no entries, stops or costs yet).

## Conclusion

- **No fault was found.** The data, the trade results and the opposite-signal accounts were checked independently. The
  results stand.
- **The real weakness is the edge, not a bug.** v4's signal predicts its own success barely better than a coin flip
  (+0.04R a trade over 4 years). That is why it sometimes takes bad trades and skips good ones.
- **Since Aug the market was unusually kind (+0.34R a trade).**
- **What could improve it is new information, not more rules on the same information:**
  - derivatives positioning and flow: open interest, top-trader and global long/short ratios, and the taker buy/sell
    ratio, 5m from 2021-12 in Binance's public data.binance.vision metrics files (checked: available)
  - taker volume from the klines files
  - regime playbooks: trend continuation in trends, standing aside in tight ranges, the post-crash bounce
  - judged by out-of-sample AUC and R a trade in both halves
- **Open-source indicators can be tested in Python on 4 years without TradingView.** Closed-source ones need
  recording on Market_check, forward only.