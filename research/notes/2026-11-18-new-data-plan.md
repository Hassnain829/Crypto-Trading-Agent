# 2026-11-18: the new-data tests (pre-registered) and the forward recording

The user approved (11-18): "B and C start krdo full", and A (the signal card) after both are complete. This note fixes
every test and pass rule before any result is seen.

## Common rules

- **Trades:** v4's taken trades on XRP/SOL/ETH from fastbt.py:
  - Python Q-Trend/Klinger flags of the research journal (fastbt.snapshot_flags), to 2026-10-20.
  - The same rules as the agent (validated 7606/7606).
  - Outcome: R with costs, and won = R > 0.
- **Factor test** (a split of v4's trades into "with" and "against", or the top third against the rest):
  1. The difference is at least +0.05R a trade in both halves of the test's period, in the same direction.
  2. It has the same sign on each of XRP, SOL and ETH over the whole period.
  3. It is above the 95th percentile of 100 shuffles of the labels over the whole period.
  4. Then the account test: the user's rules, $150, the factor as a filter and as a 3% tier. It must be better in both halves, not worse since Aug, and the drawdown at most 5 points worse.
  - Only then is it proposed for the agent, and it goes in only with the user's yes.
- **Standalone signal test** (a new trade source):
  - The hit rate of the predicted direction at +4h and +12h is at least 52% pooled, above 50% in both halves and on each coin, and above the shuffles' 95th percentile.
  - The after-cost check is positive in both halves: enter at the next open, hold, exit at market, 0.05% fee plus 0.02% slippage per side.
  - If it passes, it is a candidate engine that needs its own design.
- **Multiple tests:** about 20 tests are run, so by chance about 1 would pass a 5% rule. The report states how many passed against that count.
- **How it runs:** at Idle priority between the agent's cycles. Downloads go one file at a time and pause during cycles.

## B1. Quarter-hour order flow (Binance 1m klines with taker-buy volume, 2022-10..2026-10; halves split 2024-10-01)

Kim and Hansen (2026, arXiv 2607.09426): the order imbalance at quarter-hour openings on Binance perps predicts returns over 4-12 h.

- **Taker imbalance** TI = (2 × taker buy − volume) / volume, signed the trade's way.
- **B1a** (known at the order): TI of the confirming 15m candle, with (> 0) vs against.
- **B1b** (known before the dip entry): TI of the first minute after the order time (the quarter-hour opening), with vs against.
- **B1c** (standalone, the paper): at every quarter-hour opening, the sign of the first minute's TI predicts the return from that minute's close to +4h and +12h.
  - Hit rates on all openings.
  - The after-cost check only on openings whose |TI| is in the top 10% of the trailing 30 days.

## B2. Order book depth (Binance bookDepth, 2023-01-01..2026-10-20; halves split 2024-12-01)

**The data:** cumulative bid and ask notional within ±1..5% of the mid, about every 30 s.
- A snapshot is valid when, on each side, the 5% notional is more than 1.05 × the 1% notional (a broken side is flat).
- A day is used when at least 80% of its snapshots are valid.
- The value at a time is the last valid snapshot at most 5 minutes before it.

**DI = ln(bid notional / ask notional), signed the trade's way.**
- **B2a:** DI within 1% at the order, with vs against.
- **B2b:** DI within 5% at the order, with vs against.
- **B2c:** the change of DI within 1% over the previous 60 minutes, with vs against.
- **B2d** (standalone): every hour on the hour, the sign of DI within 1% predicts the +4h / +12h return.

## B3. Liquidations

- **B3a** (Coinalyze, real Binance liquidations, 12h bars, 2024-10-26..2026-10-20; halves split 2025-11-01):
  - LQ = (long liquidations − short liquidations) / (long + short) in the last two complete 12h bars before the order. It is signed so that > 0 means the side against the trade was flushed: longs for a long trade, the capitulation idea. Test with vs against.
  - **B3a2:** the total liquidations in those 24 h in the top third of the trailing 90 days, against the rest.
- **B3b** (our own liquidation map from Binance 5m open interest, 2022-10..2026-10; halves split 2024-10-01):
  - **The model:**
    - Each 5m bar with rising OI adds the new contracts at the bar's close price. They split into longs and shorts by the bar's taker buy share.
    - Leverage is 10x / 25x / 50x / 100x, weighted 0.4 / 0.3 / 0.2 / 0.1. A long is liquidated at P(1 − 1/L + 0.5%), a short at P(1 + 1/L − 0.5%), in 0.1% price buckets.
    - A falling OI removes positions in proportion. A bucket is removed when the 5m high or low crosses its liquidation price.
  - **Feature:** ln(the estimated liquidation notional between the order price and the target / the same between the order price and the stop). Test > 0 vs ≤ 0.
- **B3c** (standalone "magnet"): every hour, the estimated liquidation notional within 3% above vs within 3% below predicts a move toward the larger side at +4h / +12h.

## B4. Macro and market (2022-10..2026-10; halves split 2024-10-01; daily values known before the trade's day)

- **B4a:** the S&P 500 above its 50-day average (risk-on). "Agrees" means a long in risk-on or a short in risk-off. Test agrees vs disagrees.
- **B4b:** the S&P 500's previous-day return agrees with the trade.
- **B4c:** the broad dollar index (FRED DTWEXBGS) falling over 20 days agrees with longs and rising agrees with shorts.
- **B4d:** VIX ≥ 25 vs below, all trades.
- **B4e:** event windows. The order is within 24 h before or 12 h after a US CPI, FOMC or jobs (NFP) release. Test inside vs outside the window, expecting inside to be worse.
- **B4f:**
  - the coin's 7-day return minus BTC's, agreeing with the trade
  - total stablecoin supply growth over 30 days (DefiLlama), positive agreeing with longs and negative with shorts

## C. Forward recording (agent code; recorded only, no decision changes)

- **C1. A streams process** (`tradeagent streams`, its own data/streams.db, low priority, respawned by the agent, exits when the agent stops):
  - Binance liquidations (`!forceOrder@arr`) for XRP/SOL/ETH/BTC.
  - aggTrades per minute: taker buy/sell USD, and buy/sell USD and counts of large trades at $50k / $250k / $1M or more.
  - The order book every minute (REST, 1000 levels): bid and ask notional within 0.25/0.5/1/2% and the largest level within 1%.
- **C2. Coinalyze:** hourly, the 1m liquidation history of the Binance perps, kept for good (Coinalyze deletes intraday data), with a backfill of what it still has.
- **C3. Every trade's context_json:** the last 15m/1h/4h taker flow and large-trade flow, the last 1h/4h/12h liquidations, and the latest book imbalance.
- **C4. Judging:** a research report after about 3 months of trades, using the same splits as B.

## A. After B and C: the signal card (display only)

For each new signal: how often similar signals won since Aug and over 4 years (coin, side, tier, stop band, BTC), with n, and any B factor that passed.

## Results (2026-11-18)

### C: built and running (04:10 UTC)
- flow/ (store, recorder, context, commands); config `flow:`; COINALYZE_API_KEY in .env; the agent's `_flow_recorder`; the engine's `context_json.flow`. 240 tests pass.
- Deployment: the agent and dashboard were restarted between cycles (04:05 cycle done, back 04:06). The recorder started after the 04:10 cycle and writes every table.
- Binance moved the futures market streams to wss://fstream.binance.com/market/stream. The old /stream URL connects but sends nothing.
- The 1000-level REST book reaches only about ±0.6% on ETH, against ±10-13% on SOL/XRP; `reach_pct` records it.
- research/tools/flow_forward.py is the forward judge (C4).

### B1 quarter-hour order flow (newdata_b1.py; data/research/newdata_b1.txt): 0 of 6 pass
- B1a, the confirming candle's taker imbalance with the trade: +0.037 / +0.097R. Inside the shuffles and below 0.05 in H1.
- B1b, the first minute after the order: worse with the trade.
- B1c, the paper's claim on XRP/SOL/ETH: the hit rate is 49.9% at +4h and 50.1% at +12h. After costs: -0.10% / -0.12% a trade.

### B4 macro and market (newdata_b4.py; newdata_b4.txt): 1 of 7 pass
- **B4b passes, reversed:** trades AGAINST the S&P 500's previous-day move did better.
  - Split: -0.035 vs +0.116R (H1) and -0.069 vs +0.133R (H2).
  - All three coins: XRP -0.09, SOL -0.25, ETH -0.17. Outside the shuffles.
- **Account test (newdata_account.py b4b), as a 3% tier: PASS.**
  - 4 years $3,756 vs $1,751, DD 56.2% vs 59.7%.
  - H1 $628 vs $408. H2 $903 vs $647, but its DD was 52.7% vs 44.3%.
  - Since Aug $620 vs $517.
  - As a filter: fails (since Aug $247 vs $517).
- Fail:
  - S&P 50-day regime: also reversed, but ETH's sign differs
  - dollar index
  - VIX ≥ 25: -0.11 / -0.15R, inside the shuffles
  - CPI/FOMC/NFP windows: the halves flip
  - coin vs BTC 7 days
  - stablecoin growth

### B3 liquidations (newdata_b3.py; newdata_b3.txt): 1 of 6 pass
- **B3a2 passes:** the last 24 h of liquidations in the top third of 90 days (Coinalyze 12h, 2024-10-26..).
  - Split: +0.135 vs -0.018R (H1) and +0.118 vs +0.045R (H2).
  - All coins positive. Outside the shuffles.
- **Account test (b3a2, its own period 2025-01-25..2026-10-20, split 2025-11-01), as a 3% tier: PASS, narrowly.**
  - Whole $790 vs $667, DD 48.1% vs 44.2%.
  - H1 $230 vs $195. H2 $516 vs $514.
  - Since Aug $597 vs $517.
  - As a filter: fails.
- B3a, which side was flushed: fails.
- B3b, our OI liquidation map toward the target: degenerate (3,025 of 3,032 trades had more toward the target).
- **B3c, the magnet:** the price moved toward the larger estimated cluster only 47.8% (+4h) and 48.6% (+12h) of the time, so slightly away from it. After costs it is negative either way.

### B2 order book depth (newdata_b2.py; newdata_b2.txt): 0 of 6 pass
- The data: about 1.4k usable days a coin (2023-01..2026-10), 2,803 of v4's 2,886 trades with a value.
- B2a, more bids than asks within 1% on the trade's side: -0.014R (H1) and -0.070R (H2), so slightly worse, inside the shuffles.
- B2b, within 5%: -0.083 / -0.047R, also worse and inside the shuffles. XRP -0.18.
- B2c, the 60-minute change of the 1% imbalance: -0.020 / +0.019R, the halves flip.
- B2d, the standalone signal (every hour, the sign of the 1% imbalance):
  - The hit rate is 50.8% at +4h and 50.2% at +12h; the 95th percentile of the shuffles is 50.4%, but the pre-registered bar is 52%.
  - After costs, the top 10% |imbalance| loses -0.13% (H1) and -0.12% (H2) a trade; it won 46%.
- The visible book does not help v4, and it does not predict direction by itself. A book that "leans" on the trade's side is, if anything, slightly worse (resting orders are often absorbed or pulled).

### Count of B
- 2 of 25 checks pass: B4b and B3a2. About 1.25 would pass by chance.
- Both need the forward record before any change. flow_forward.py records them as flags on every new trade.

### A: the signal card, built (11-18 ~07:30 UTC; display and record only)
- setups/card.py; each baseline signal's `context_json.card`; the demo trade's phone message (`alerts.signal_card`); the trade detail and the Performance page's "Signal record" in the dashboard.
- 4 years: research/signal_card_history.json (research/tools/signal_card_history.py; data/research/signal_card_history.txt), the replay journal-news.db v0-e78944 without the trades against BTC, 3,054 v4 trades.
- Since 1 Aug: the agent's own v4 trades, one per signal, rebuilt from the journal once a day: 160 taken, 54% won, +0.32R; 340 filtered, 35% won, -0.19R.
- **The funnel:**

  | Stage | 4 years (won, avg R) | Since 1 Aug (won, avg R) |
  |---|---|---|
  | Every Q-Trend arrow at once | 42%, -0.03R (7,410; with costs) | 42%, +0.04R (631; before costs) |
  | Confirmed by Klinger and the candle | 42%, -0.02R (6,576) | 41%, -0.03R (500) |
  | Taken by v4 | 43%, +0.04R (3,054) | 54%, +0.32R (160) |
  | Filtered by v4 | 40%, -0.08R (3,522) | 35%, -0.19R (340) |
- **4-year groups that held in both halves** (H1 / H2):
  - tier A +0.10 / +0.19R vs tier B +0.03 / +0.00R
  - BTC 2%+ the trade's way +0.13 / +0.18R
  - S&P against (B4b) +0.12 / +0.13R vs with -0.03 / -0.07R
  - busy liquidations (B3a2) +0.13 / +0.12R vs normal -0.02 / +0.04R
  - XRP short +0.10 / +0.24R vs XRP long -0.14 / -0.07R
  - stop 2-3% +0.14 / +0.09R
- These are descriptions. The groups are not added into one probability (AUC 0.50/0.51 in signal_odds.py).
- **The card's own forward check:** after a few hundred trades, whether the card's groups held, from `context_json.card`.
- **The two passes on the agent's own trades since 1 Aug** (the card's since-Aug part, 160 v4 trades; flags from the recorder's S&P and Coinalyze 12 h data):
  - B4b S&P against: 54% +0.30R (85) vs with: 55% +0.34R (75). No difference.
  - B3a2 busy liquidations: 47% +0.14R (79) vs normal: 62% +0.49R (81). Reversed.
  - The standard error is about 0.13R a group, so neither is proof against them. But neither shows on the agent's own data, and Aug..Oct 20 was inside both tests' periods. This is one more reason to change nothing and judge them only on the forward record.
