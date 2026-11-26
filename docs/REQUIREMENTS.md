# Requirements and Decisions

This file is the single source of truth for what we agreed. If a decision changes, update it here and add a line to the decision log at the bottom.

## 1. Vision

Build an agent that gets better at scalping by itself. It follows four rules:

| Rule | What it means in this project |
|---|---|
| Accurate | Decisions use closed candles only. Trade outcomes use real Binance prices. Fees and slippage are always included. |
| Reliable | Runs 24/7 on a Windows VPS. A watchdog restarts TradingView if it fails. A restart never loses or duplicates data. |
| Clear goal | Success is defined in numbers (see [GOALS-AND-METRICS.md](GOALS-AND-METRICS.md)). The agent always knows whether it is moving toward the goal or away from it. |
| Self-improving | Claude reviews results, forms a hypothesis and changes one variable at a time. Only changes that hold up on fresh data are kept. |

The YouTube strategies (4H range, Q-Trend + Klinger, Zero Lag) are references only. The agent is not bound to their exact rules.

## 2. Agreed decisions

### Market

| Topic | Decision |
|---|---|
| Exchange | Binance, USDT-M perpetual futures |
| Coins | XRP, LINK, SOL (more later) |
| TradingView symbols | `BINANCE:XRPUSDT.P`, `BINANCE:LINKUSDT.P`, `BINANCE:SOLUSDT.P` (same exchange as execution) |
| Trading timeframes | 5m and 15m |
| Overview timeframes | 1h and 4h (trend context and exit choice) |
| Style | Scalping, many trades |

### Signals and indicators

| Topic | Decision |
|---|---|
| Signal source | TradingView Desktop (Essential plan), read by the agent over CDP (the TradingView MCP is optional, for research sessions) |
| Webhook alerts | Not used. The agent reads the chart directly. Alerts may be added later only as a backup. |
| Indicators | Max 5 per chart (Essential limit): Q-Trend, Klinger, VWAP, AlgoAlpha Zero Lag Signals, ATP MACD Signal System |
| Indicator settings | Signal Version 1, verified on TradingView. Full list in [TRADINGVIEW-SETUP.md](TRADINGVIEW-SETUP.md). Q-Trend: ATR period 32, EMA smoother 10. Klinger (everget): fast 38, slow 60, histogram. Zero Lag: length 70, multiplier 1.2. ATP MACD: Custom 12/26/9, No Filter. VWAP: Session, bands 1 and 2. |
| Layouts | AGENT-XRP, AGENT-LINK, AGENT-SOL (5m + 15m), AGENT-HTF (1h + 4h); templates "Scalp" and "Trend" |
| Indicators in Python | None. Python never calculates indicators. It only reads TradingView values. |
| Candles | Only closed candles are used for decisions. |
| Settings tracking | Indicator settings are saved with every trade. A change creates a new "signal version". |
| Confirmation | A confirming candle may come up to 3 candles after the trigger. |

### Shadow trading

| Topic | Decision |
|---|---|
| Exploration book | Unlimited trades. No daily loss limit and no drawdown stop. It never stops learning. |
| Paper account | Live-like simulation: $150, 2% risk, max 2 positions, daily loss stop 10–12%. Runs beside exploration and never blocks it. |
| Costs | Fees and slippage always included (Binance VIP0: 0.02% maker, 0.05% taker). |
| Variants | Many variants are tested in parallel on the same signals. |
| History | TradingView Strategy Tester (~35 days of 5m data with Essential) plus forward shadow trading is enough. |

### Exits

| Topic | Decision |
|---|---|
| Fixed take-profit | Used when the higher timeframes do not confirm the trend |
| Hybrid exit | When 1h/4h confirm the trend: close 50% at 1R, move the stop to break-even, trail the rest |
| Testing | Fixed, hybrid and the HTF rule all run as parallel variants, so the data confirms whether the rule helps |

### Learning

| Topic | Decision |
|---|---|
| Research model | Claude through the Claude Pro plan (Claude Code). Using Pro usage for research is fine. |
| Method | One variable at a time. Winners are re-checked on fresh data before they become the baseline. |
| Live changes | Nothing reaches live trading without your approval in the dashboard. |

### Reporting

| Topic | Decision |
|---|---|
| What you see | Net PnL (after fees) and account % |
| What the agent learns from | R (net profit ÷ planned risk) |

### Live trading (later)

| Topic | Decision |
|---|---|
| Capital | $100–150 |
| Risk per trade | 2% |
| Max positions | 2 total (1 per coin) |
| Daily loss stop | 10–12% |
| Orders | Stop-loss and take-profit placed on Binance as orders right after entry |

### Dashboard

| Topic | Decision |
|---|---|
| Stack | Python: NiceGUI (runs on FastAPI) |
| Language | English UI |
| Security | No login for now (personal use). Listens on localhost by default. |
| API keys | Stored in the local `.env`. A user can also paste keys in Settings for a quick setup. |
| TradingView chart in the dashboard | No. TradingView Essential is used for charts. |
| Notifications | Phone notifications through the ntfy app since 2026-10-19 (Telegram is blocked from the Pakistani VPS) |

### Infrastructure

| Topic | Decision |
|---|---|
| Host for now | Your Windows PC runs everything: TradingView Desktop (debug mode) and the project. |
| Server later | Windows VPS (DatabaseMart), 8 GB RAM, 2 GPU (as reported). You will set it up yourself: install TradingView, log in to the same account (layouts sync), run the project through VS Code. Ask Claude for the steps when moving. The location must be allowed by Binance. |
| TradingView | Desktop app on the PC now; on the VPS later |

## 3. Out of scope for now

- Webhook alerts
- Indicators written in Python
- TradingView charts inside the dashboard
- Dashboard login / security
- Claude API (the Pro plan is used instead)
- Coins other than XRP, LINK, SOL

## 4. Open items

| Item | Status |
|---|---|
| Go-live gate numbers | Proposed in [GOALS-AND-METRICS.md](GOALS-AND-METRICS.md), editable in Settings |
| Definition of "HTF confirmed" | 1h only vs 1h + 4h. Decided by shadow data. |
| VWAP vs Smith VWAP | Standard VWAP first. Smith VWAP if you share its Pine source. |
| VPS capacity | Measure RAM/CPU in Phase 1 |

## 5. Decision log

| Date | Decision |
|---|---|
| 2026-10-02 | The LLM does not make trade decisions. Rules plus TradingView signals do. Claude only researches. |
| 2026-10-02 | Exchange data is used only to track outcomes and size positions, never to calculate indicators. |
| 2026-10-02 | Coins limited to XRP, LINK, SOL. |
| 2026-10-02 | Read the chart through the MCP instead of using webhook alerts. |
| 2026-10-02 | Binance chosen. Live starts at 2% risk, max 2 positions. |
| 2026-10-02 | Dashboard in Python with an English UI. No login, no TradingView chart, no Telegram. |
| 2026-10-02 | Shadow exploration never stops for losses or drawdown. |
| 2026-10-02 | TradingView Essential set up and verified as Signal Version 1 (4 AGENT layouts, Scalp/Trend templates). ATP MACD uses Custom 12/26/9 with No Filter. |
| 2026-10-02 | Everything runs on the user's PC for now. The user will move it to the VPS later, setting it up himself with Claude's instructions. |
| 2026-10-02 | Phase 0 complete. The agent talks to TradingView Desktop directly from Python over CDP. Node.js and the MCP server are optional, used only for Claude Code research sessions. |
| 2026-10-02 | Phase 1 built. Signals are read from the scripts' alert-condition plots (0/1 flags, independent of display settings). Values come from the closed candle in the internal series. Every chart keeps ≥ 1500 bars of history. The catalog lives in config/indicators.yaml. |
| 2026-10-02 | Phase 2 built. Binance candles (1m/5m/15m), funding and market info are stored in the journal. Setup rules live in config/setups.yaml: baseline v0 plus 16 variants that each change one thing. Snapshots for the history already loaded in TradingView were backfilled, so results started before the live run; coverage counts only live reads. |
| 2026-10-02 | Phase 3 built. The paper account follows the baseline's exploration trades with the same fills, so its R is identical. A second position is sized down to the free margin (10x isolated) instead of being skipped. The daily loss stop counts realized losses and only blocks new entries. A newly promoted baseline is followed from its promotion on. |
| 2026-10-03 | Strategy review ([docs/research/2026-10-03-strategy-review.md](research/2026-10-03-strategy-review.md)). History extended to TradingView's 10,000-bar limit and 120 days of Binance candles; 9 new one-change variants; 26 variants replayed. Over ~100 days the video's rules lose 0.16R per trade, mostly to costs on tight stops, and the paper account would have fallen from $150 to $71. Avoiding tight stops helps most; trading with the higher-timeframe trend did not help. No variant is ready for live trading. A new baseline (`min_stop_1pct`) is proposed and awaits the user's approval. |
| 2026-10-03 | Approved by the user: improve the strategy using past data, focus on scalping (5m/15m), go live only after a forward run of 7+ days shows enough accuracy, and trade live exactly the positions and entries the agent was trained on. Baseline v2: the video's signals, stops of at least 1.5%, and limit-order entries. Over ~100 days it made +0.116R per trade, positive in all four sub-periods, and the paper account $150 → $179. The 4-hour range fade and VWAP band fade were tested and rejected (tight stops, costs). The paper account was reset to start the forward test fresh. |
| 2026-10-03 | Go-live gate changed (the user wants a decision within 15–18 days). The sample is now the baseline's forward shadow trades, every signal it takes (~6 a day), with ≥ 100 trades and ≥ 14 days, instead of 150 paper trades (~70 days). Net PnL and drawdown are still measured on the paper account. Trade drawings on TradingView were added: entry, stop, target and result, synced to all layouts. |
| 2026-10-03 | The demo (paper) account takes as many trades as possible: no position limits, no daily stop (2% risk sizing and the 10x margin cap stay). Live limits will be chosen in the dashboard (Phase 4), with a replay of the forward trades through those limits. On history: +59.5% with every signal vs +19.5% with 2 positions and a 10% daily stop. |
| 2026-10-03 | Phase 4 built: NiceGUI dashboard with six pages, no TradingView chart (performance charts only), dark and light mode. Settings are edited in the dashboard as audited overrides that the agent applies every cycle. API keys can be pasted for Binance, Bitget (with passphrase) and MEXC, saved to the local .env, shown masked, and checked read-only. New `live_account` limits with a live preview replay. Order placement on Bitget and MEXC would come with Phase 6. |
| 2026-10-18 | **Quality tiers.** The research (research/notes/2026-10-18.md) found that the agent's trades preceded by a same-direction Dynamic Trendline Breakout on the 15m chart within 2 h won 66% at +0.59R, against +0.23R for the others. A bar-replay test showed the indicator does not repaint. The 15m AGENT charts now carry it instead of ATP MACD, which added no information. Every trade records quality A or B. The demo risks 3% on A and 2% on B: every signal is still taken, and over 3.5 months of history this gave +284% against +233% at the same average risk. Live keeps one risk level until the user approves. |
| 2026-10-19 | **Audit fixes (approved by the user).** After a senior/QA review of the code and architecture: (1) an **open-risk budget of 12%** (`max_open_risk`, the user accepts 8-12%) for the demo and the live limits: all open positions together lose at most 12% at their stops, and a trade that would go over it is made smaller, not skipped. The live limits drop their 2-position and 1-per-coin caps, so the demo tests what live will trade (live keeps the 10% daily loss stop). (2) The go-live gate adds **"edge is real"**: the 90% lower bound of the expectancy, with trades of one market move (entered within 30 minutes) resampled together, must be above 0R (43 trades were only 22 independent moves). (3) **phone alerts through the ntfy app** (Telegram is blocked from the Pakistani VPS) for failing reads, clock drift, a silent agent, TradingView restarts or updates, and every demo trade; an optional outside healthcheck ping. (4) Closed candles are enforced (the chart must show a later candle), the signal version is checked before every read, the clock every 15 minutes. (5) The daily research may no longer run `experiment promote` or `evaluate`. (6) A daily backup without keys (newest 14 kept). Phase 6 (live orders, exchange-side stops, reconciliation, a testnet fill check) comes later, when needed. |
| 2026-10-19 | **Open interest joins the quality tier (approved by the user, source: Binance API).** Liquidity ideas were tested on past data only (research/notes/2026-10-19-liquidity-plan.md). Liquidity pools in the way of the target, stop buffers past liquidity and OI flushes gave no robust result. Open interest rising more than 1% in the 4 hours before a signal did: taken trades made +0.63R against +0.22R, and the skipped signals +0.04R against -0.22R, in both halves; it hardly overlaps with the Trendline flag (3 of 38 trades). A trade is now quality A when it has a Trendline breakout or rising OI (demo risk 3%, B 2%; no trade is skipped). The OI comes from the venue's 15m open interest history (table `open_interest`, synced every cycle), which matched TradingView's `_OI` symbols that the research used. This is the first input that does not come from TradingView: it is market data like the candles, not an indicator computed in Python. Every trade records `oi_change_4h` for the forward check. |
| 2026-10-20 | **Squeeze Momentum replaces VWAP on the AGENT 5m/15m charts (signal version 6; approved by the user).** The tests of 2026-10-20 (research/notes/2026-10-20-supertrend-plan.md) found nothing useful in Supertrend (a direction flag, exits, band touches, or a YouTube Supertrend+DEMA strategy: 818 trades, 29% won, ~0R) or WaveTrend. A squeeze released in the trade's direction did help on the taken trades (+0.40R against +0.21R in both halves, additive to tier A), but was not confirmed on the skipped signals. So the agent now records `sqz_fire` on every trade from today, without changing the size. A sizing test on past trades (192, XRP, SOL and ETH): risk by flag count (1.5/2.5/3.5%) made +356% against +317% for the current tiers at the same 2.3% average risk. It is not applied until the forward data confirms it. VWAP served only the filter_vwap challenger, which was retired (+0.17R against +0.35R forward), and `filters.vwap` left the research knobs. |
| 2026-10-21 | **One decision per coin: 15m signals, a 5m dip entry, and account rules against hedged and duplicate trades (approved by the user; shadow test first).** The 2026-10-20/21 research on 1.5 years of 13 coins and 4 years of XRP/SOL/ETH/BTC (Binance candles with Python copies of the open-source Q-Trend, Klinger and Squeeze, approved for research only; the agent keeps reading TradingView) found that the baseline has almost no long-run edge (4 years +0.008R a trade; the demo at today's rules -58% with a 92% drawdown), that 5m signals lose in every year, and that a long and a short on one coin were stopped together 958 times (research/notes/2026-10-20-long-test-plan.md, 2026-10-21-*.md). Built: (1) `entry.dip_5m_minutes` in config/setups.yaml: after a confirmed signal the limit entry waits for the first 5m candle that closes against the trade (at most N minutes, else it enters at the end); the planned stop and target stay, and a setup that reaches either while waiting is not entered. Such variants run in their own engine pass (`engine:<coin>:<tf>:dip`) so the other variants never wait, and the demo account takes signals in entry order up to the slowest chart's next decision when its baseline uses dip entries. (2) Account rules for the demo and live limits: `allow_opposite` (off = a signal against a coin's open position is skipped), `first_position_always` (max_positions never blocks a coin's first position), and a drawdown brake (`drawdown_brake`, `brake_factor`: less risk while the balance is that far below its high), all editable in the dashboard. On 4 years with the agent's own engine and account (15m only, max 5 open, max 2 a coin in one direction, opposite skipped, A 3% / B 2%, 12% budget): +773% (max DD 63%) with the dip entry against +508% entering at once and +323% with a market order after the dip; with the brake at 10%/half risk +339% (DD 43%). The challenger `dip15` (15m + dip entry) runs in the shadow book first; the demo switch follows with the user's go. |
| 2026-10-21 | **Long-history screen and a leaderboard (approved by the user).** Short histories crowned lucky rules (the forward leaders session_07_21 and session_13_21 made about 0R over 4 years), so: (1) the research journal `learning.long_history` (default data/research/long4/journal.db: Binance candles, funding, open interest and research-only indicator snapshots for XRP/SOL/ETH/BTC since 2022-10, now with Zero Lag on 5m/15m and on 1h/4h built from 15m candles; Zero Lag matches TradingView exactly) is replayed with the agent's own engine through an overlay journal that never writes to it (learning/long_screen.py); (2) with `learning.screen_on_long_history` (default on, editable in the dashboard), a proposal that passes the stored-history screen waits in 'screening' and must also beat the baseline overall and in both halves of the long history (the agent's background job, about an hour) before its forward test starts; (3) the Learning page shows a leaderboard: every active strategy's forward shadow trades through today's demo rules (in-memory replay) next to its 4-year backtest (`experiment long-backtest`, table `long_results`, migration 15; the agent fills in missing results in the background). The demo account still follows only the baseline. |
| 2026-10-22 | **News filters built, off by default (the user: "try it").** Two setup filters: `filters.btc_shock_wait_minutes` with `btc_shock_pct` (skip a signal for N minutes after a BTC 5m candle moved 2%+) and `filters.fear_greed_extremes` (skip when the Crypto Fear & Greed Index is outside [low, high]). The agent now syncs BTC 5m candles (`market_data.reference_markets`) and, once a day, the Fear & Greed Index from alternative.me (`market_data.fear_greed`; migration 16 `fear_greed`), the second outside input after open interest. On 4 years with the agent's engine and the user's rules, both filters gave +1,123% (DD 49.5%) against +773% (DD 62.7%). On the TradingView replay since June, the Fear & Greed filter removed winners (+173% vs +210%), so the filters stay off until the switch decision (research/notes/2026-10-23-gate-replay.md). Also: long replays can resume (`experiment long-backtest --resume`), and the TradingView memory restart now measures private bytes. |
| 2026-10-24 | **Baseline v4 and the one-decision-per-coin demo (approved by the user: "switch when development is complete and everything works").** Strategy (config/setups.yaml): only 15m signals; the limit entry waits up to 60 min for the first 5m candle against the trade (`entry.dip_5m_minutes`); signals against a 2%+ BTC move over the 12 h before are skipped (`filters.btc_against_pct`). Demo and live rules: max 5 open, max 2 a coin, opposite signals skipped, a coin's first position always allowed, A 3% / B 2%, 12% budget. Tier A (`quality` in settings.yaml) also on a 4h chart-pattern breakout in the trade's direction (setups/chart_patterns.py, ported from the research and checked against it) or a 2%+ BTC move the trade's way over 12 h. Not used: the 1h/1d candle-pattern factor (it failed on 13 coins). Research: 4 years +1,089% (DD 60%) vs +807%; 13-coin XRP/SOL/ETH +120% vs +57%; TradingView since June +219% vs +211%, lower drawdown in all three (research/notes/2026-10-24-patterns-per-coin-plan.md). The go-live gate counts from `goal.count_from` 2026-08-01: v4 replayed on the agent's own TradingView data and imported (`tradeagent import-replay`, variant replay-v0-d1d9b2): 122 trades, +0.342R, PF 1.81; the live preview now takes every trade of the baseline's rules, one per signal. The demo balance continued at $219.06. Shadow: news_filters, no_dip, no_btc_skip. |
| 2026-10-04 | **Phase 5 learning loop built.** Claude's proposals live in the journal (`experiments`); `config/setups.yaml` stays the human file. A proposal changes one allowed rule, must beat the baseline on the history (overall and not worse in either half), then forward (100 trades each, +0.05R, PF not lower, drawdown ≤ 25% worse), then again on 50 fresh trades; then it becomes the demo baseline automatically. Live trading always needs the user's approval. Max 15 challengers. Five weak manual challengers were retired, and the first research run's five proposals were all rejected on the history. |
| 2026-10-04 | **Strategy v3.1:** the v2 rules on **XRP, SOL and ETH** (the user wants at least 3 coins). Of BTC, ETH, BNB, DOGE, AVAX, ADA, SUI and LINK only ETH stayed positive in both halves (+0.20R); XRP+SOL+ETH: +0.237R over 209 trades, positive in all quarters, about 3.6 trades a day, $150 → $382 with every signal. ETH took LINK's TradingView layout. The user's idea "5m signals only with the 15m trend" (trend15) was the steadiest (+0.276R) and runs as the main challenger. |
| 2026-10-04 | **Strategy v3:** the v2 rules traded on **XRP and SOL only** (`paper_account.symbols` / `live_account.symbols`). In the replay LINK (−0.09R), ADA (−0.12R) and SUI (−0.06R) lost money while XRP (+0.29R) and SOL (+0.20R) were positive in every quarter; XRP+SOL: +0.248R over 159 trades, $150 → $312 with every signal. LINK stays in the shadow book. The demo/live budget is $150–200. Details: research/2026-10-04-v3-coins.md. |
| 2026-10-04 | **Venue decided: Binance USDT-M** with the user's own account (Pakistani KYC), on a Windows VPS with a Pakistani IP (Binance refuses US IPs). Reasons: the live budget is at most $200; Coinbase US contracts ($600–750) do not fit it; Kraken Derivatives US has no trading API (confirmed by Kraken support); Binance.US has no futures; NinjaTrader/Tradovate has no perpetuals. The strategy was built and tested on Binance, so it carries over unchanged. |
| 2026-10-04 | The user's VPS is in the USA and the live accounts will be opened with US KYC on Coinbase or Kraken (whichever is cheaper and available). Phase 4.5 added trading venues: signals stay on the TradingView Binance charts, while demo fills, contract sizes, fees and (Phase 6) orders use the chosen venue. Findings: Coinbase US has XRP/SOL/LINK with an API but large contracts (≈ $600–740); Kraken US has small contracts but no public trading API yet. |
| 2026-10-03 | The dashboard runs the agent: starting the dashboard starts the agent (which opens TradingView in debug mode), it restarts after a crash, and the Overview has Start / Stop / Restart (Resume also starts it). Only one agent can run. Times follow one time zone setting ("same as this computer" by default) on the AGENT charts and in the dashboard; stored times stay UTC and the agent keeps using Binance's server clock, so a VPS in another zone or with a wrong clock reads the same candles. |
| 2026-10-29 | **Dashboard phase A: smooth clicks, layout unchanged** (the user: clicks felt broken). Measured with a separate headless Edge: a menu click took 0.7-5 s, Learning up to 10 s, because TradingView uses about 2 of the VPS's 3 CPUs and the dashboard did slow work on the event loop. Changes: the clicked menu item lights up at once and a thin bar runs until the page is there; refresh timers rebuild a section only when its data changed (no more re-created buttons, reset breakdown tabs or re-sent tables); the gate, variant report and Settings live preview are built in their own process at below-normal priority (python -m tradeagent.dashboard.slow_reports), the first two only after a trade closed; long documents, the shadow book and the System tabs are built when opened; strategy and breakdowns cached 60 s. After: 0.3-1.5 s per click, Learning 883 instead of 3,175 elements, idle traffic 0-9 KB per 20 s instead of 16-69 KB. Phase B (simpler pages) waits for the user. |
| 2026-11-08 | **Market flow recorded on every trade, for a forward check (approved by the user; no decision uses it).** The research of 2026-11-08 (research/notes/2026-11-08-new-info-plan.md) tested Binance's derivatives data, market-state plays, an ML grade and 19 indicators on 4 years: nothing beat v4. Q-Trend was the best trigger, the ML grade failed the walk-forward (AUC 0.50 / 0.53), and only small effects held in both halves: taker buying with the trade was better, crowded funding and top traders positioned with the trade were worse, and trades at a 24 h efficiency ratio of 0.2 or more made +0.185R against +0.031R. So the agent now syncs Binance's 5m taker buy/sell ratio and top-trader and global long/short ratios (table `market_flow`, migration 17; market/candles.py sync_market_flow, two days of history on the first sync) and stores on each trade, from data known at the decision, `market_flow`: er_24h, taker_1h, taker_4h, top_account(_4h), top_position(_4h), global_account(_4h) and funding. A few months of forward trades will show whether those effects are real. |
| 2026-11-10 | **CRT recorded on every trade, for a forward check (approved by the user; no decision uses it).** The user's reels (research/notes/2026-11-10-videos-crt-mtf-liquidity.md) and the SMC [LuxAlgo] tests (research/notes/2026-11-10-smc-crt-plan.md: an exact Python port, all eight setups and v4 changes failed the fixed rule) left one idea that was better in 2024-10..now: 3% risk after a 4h Candle Range Theory the trade's way (+0.068R against +0.022R), worse in 2022-24. So each trade's `context_json.crt` stores, from the 15m candles known at the decision, the CRT of the newest closed 4h and 1h candle against the one before (-1 bearish sweep of the high and close back inside, +1 bullish, 0 none), the same one 4h candle earlier (4h_prev), and the ranges. Months of forward trades will show whether the tier holds. |
| 2026-11-13 | **The pattern brain (approved by the user: "pattern brain bhi banado").** The agent gets its own chart reading, apart from trading: brain/ computes, from the agent's Binance 15m candles (1h/4h/1d built from them), the SMC [LuxAlgo] values with the user's settings (a copy of the research port that equals TradingView on 17,917 of 17,917 values), about 60 candle formations, chart patterns at pivot sizes 3/5/8 (about 60/100/160 candles), swing failure, Quasimodo, OTE, RSI divergence, oscillators, the volume profile, Renko, Elliott waves (the video's rules), harmonics and the moon. Every setup (a trigger on 15m/1h/4h at a place on 4h/1h/1d, stop rule (a) 0.3% or (b) 1.5%, long or short; about 8,300) is recorded as a paper trade with v4's fill rule, costs, 1.5R and a time limit, in its own data/brain.db; a backfill gives each setup its history from 2022-10 with the chance copies (mirror, time-shifted); the dashboard's Brain page shows the chart notes, the setups seen and the scoreboard. **This is an exception to the 2026-10-02 rule "exchange data never calculates indicators", for reading and recording only:** the brain places no demo or live trade, v4's signals still come only from TradingView, and a setup reaches the shadow records or the demo only by a fixed pre-registered rule and the user's yes. Why only a record: in the 11-13 research no setup beat its chance copies in a way that held on unseen coins, and trading last year's best setups lost in the walk-forward (research/notes/2026-11-13-smc-patterns-plan.md). The agent starts `tradeagent brain step` after each cycle, at idle priority, in its own process (setting `brain.enabled`). |
| 2026-11-13 | **The 15m RSI divergence recorded on every trade, for a forward check (approved by the user; no decision uses it).** The video-list research (research/notes/2026-11-13-list-methods-plan.md) found one condition that split v4's 4-year trades in both halves and beat all 5 label shuffles: a regular RSI(14) divergence on 15m (pivots of 5 candles, 8-100 candles apart) confirmed in the last 12 candles, the trade's way (+0.085 / +0.113R against +0.034 / +0.031R). As a 3% tier it failed only the drawdown rule (63% against 58%). So each trade's `context_json.rsi_div` stores, from the 600 15m candles closed by the decision: regular_with / regular_against and hidden_with / hidden_against (with how many candles ago) and the RSI. The brain's copy of the detector (brain/methods.py) computes it. Months of forward trades will show whether the split holds. |
| 2026-11-18 | **The market-flow recorder (approved by the user: "B and C start krdo full"; recorded only, no decision uses it).** The user wants the agent to read whales, the order book and liquidations like a professional. No free history exists for Binance's liquidations or large trades, so the agent now keeps a recorder running (`tradeagent flow run`, flow/, its own data/streams.db, below-normal priority, restarted after each cycle when it is gone, exits when the agent's heartbeat is 15 minutes old): Binance's liquidation orders and aggregated trades from the futures WebSocket (the /market path; the old /stream URL connects but sends nothing), summed per minute by the taker's side with large trades of $50k / $250k / $1M apart; the REST order book (1000 levels) of the coins every minute; and Coinalyze's 1-minute liquidation history every hour (COINALYZE_API_KEY in .env), kept for good. Each trade's `context_json.flow` stores, from data before the decision: the taker imbalance over 15m/1h/4h, the $250k+ trades over 1h/4h, the liquidated longs and shorts over 1h/4h/12h (our stream and Coinalyze), and the order book's imbalance within 0.5%/1% and its largest levels. The pre-registered research on the history that does exist (quarter-hour order flow, bookDepth, a liquidation map from open interest, macro; research/notes/2026-11-18-new-data-plan.md) decides, with the user, whether any of it ever enters a decision. |
| 2026-11-18 | **The signal card (approved by the user: "jab B and C complete hojaen ... tou A bhi last mai start krdena"; display and record only, no decision uses it).** The user asked how often the indicator's signals were right and what the chances of a signal are. Each baseline signal now carries a card (setups/card.py; `context_json.card`, in the demo trade's phone message with `alerts.signal_card`, and on the trade's detail in the dashboard): how often v4's trades like it won (net R > 0), their average net R and their count, over 4 years (the Python replay, research/signal_card_history.json from research/tools/signal_card_history.py) and since 1 Aug (the agent's own trades, rebuilt from the journal once a day), one property at a time: coin and side, tier, the stop's distance, BTC's 12 h move, and the two flags that passed the new-data tests and are on forward trial (B4b: the trade goes against the S&P 500's last daily move; B3a2: the last 24 h of liquidations in the top third of 90 days). For these flags the recorder also reads the S&P 500's daily closes (Yahoo) and Coinalyze's 12 h liquidation bars every hour. The Performance page shows the whole record, from the bare Q-Trend arrow (42% won over 4 years, a coin flip after costs) to v4's trades (43% over 4 years, 54% since 1 Aug). The card does not add the groups into one probability: in the tests no mix of them predicted a single trade better than the overall rate (AUC 0.50/0.51). |
| 2026-11-21 | **A TradingView that comes up without charts is started again (approved by the user: "iska pakka ilaaj bhi krdo").** After the 14:10 UTC memory restart, TradingView started without any window or chart tab. Its debug port answered, so the watchdog only logged "not ready", and the agent read nothing for almost 5 hours (on 2026-11-02 the same lasted 30 min). Now, right after a cycle, the watchdog ends every TradingView process and starts it again once the AGENT tabs have been missing with no chart ready for `tradingview.stuck_restart_cycles` (2) cycles in a row, at most every `tradingview.stuck_restart_gap_min` (30), and the phone gets a notice. The launcher waits 90 s for the debug port instead of 45 s. No trading rule changed. |
