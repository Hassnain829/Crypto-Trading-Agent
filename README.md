# Crypt-AI-Trading

A self-improving crypto trading agent. It reads signals from TradingView indicators, practices on shadow (paper) trades, learns from the results one change at a time, and trades live on Binance with small capital.

> **Status (2026-11-27):** Phases 0–5 run 24/7 on the Websouls VPS in Pakistan.
>
> **Phase 6 (live trading on Binance) is built.** It has traded on Binance Demo since 2026-11-26 16:23 UTC, and the Binance Demo check passed 10/10. The user approved going live on 2026-11-26. They switch to real money themselves on the dashboard's Live page ([phase 6](docs/phases/phase-6-live-trading.md), and [Going live](#going-live) below).
>
> Strategy v4 (since 2026-10-24) on XRP, SOL and ETH:
> - the 15m Q-Trend flip confirmed by Klinger and the candle
> - a 5m dip entry with a limit order at the entry minute's open. Live completes the order at market when that minute traded through the limit but Binance did not fill it (2026-11-27).
> - a 10-candle swing stop of at least 1.5%, a 1.5R target and a 72-hour time limit
> - quality-A trades risk 3%, the others 2%, within a 12% open-risk budget
>
> **The demo** started on 2026-10-04 at $150 and stood at $432.62 on 2026-11-27: +188%, 101 closed trades, 61% won, +0.48R a trade, profit factor 2.4, max drawdown 9.1%.
> - It peaked at $471.49 on 11-26.
> - Four stops followed. Three of them came in the market-wide drop of 11-27, 14:25–15:05 UTC, when BTC fell 4.3%.
> - The 4-year test of the same rules once fell about 60% from a peak.

## Quick start (Windows, PowerShell)

```powershell
# 1. Python environment (first time only)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -e .

# 2. Secrets (only needed from Phase 6)
Copy-Item .env.example .env

# 3. Check that everything is installed and connected
.venv\Scripts\python -m tradeagent doctor

# 4. Start everything: the dashboard (http://127.0.0.1:8080) starts the agent, and the agent opens
#    TradingView Desktop in debug mode. The dashboard restarts the agent after a crash; Home > Agent
#    has Start / Stop / Restart. (`tradeagent agent` alone runs the agent without the dashboard.)
.venv\Scripts\python -m tradeagent dashboard

# 5. Optional: start the dashboard (and so the agent) at every logon
powershell -ExecutionPolicy Bypass -File scripts\install_startup_tasks.ps1

# 6. Trading venues: who may use them, fees, and the strategy replayed on another venue's prices
.venv\Scripts\python -m tradeagent venues
.venv\Scripts\python -m tradeagent venue-replay coinbase-us --balance 1000

# 7. Results in the terminal
.venv\Scripts\python -m tradeagent shadow-report   # every variant in the exploration book
.venv\Scripts\python -m tradeagent paper-report    # paper account and the go-live gate

# Tests (add -m network to include the Binance test)
.venv\Scripts\python -m pytest
```

## Going live

1. On Binance:
   - open the USDⓈ-M futures account
   - move $200–250 USDT into the futures wallet
   - set Position Mode to One-way
2. Make an API key:
   - HMAC, with Reading and Futures only (no withdrawals, no transfers)
   - restricted to the VPS's IP ([VPS setup](docs/VPS-SETUP.md))
3. In the dashboard, open **Settings > Exchanges > Binance (live, real money)**. Paste the key and the secret, then Test.
4. Open **Live > Binance Live · real money** and open the checklist. When every item is green, type LIVE.

Only the dashboard switches to real money. `tradeagent live mode` switches only between off and Binance Demo.

Other commands:

- Reader: `reader`, `snapshot`, `tv-status`, `show`, `verify-candles`, `coverage`, `repaint-audit`. See [Phase 1](docs/phases/phase-1-tradingview-reader.md#commands).
- Shadow engine: `market-sync`, `backfill-snapshots --bars 10000`, `shadow-run`, `shadow-report --halves`, `trades`, `verify-trades`, `shadow-reset`. See [Phase 2](docs/phases/phase-2-shadow-engine.md#commands).
- Paper account: `paper-report`, `kill-switch`, `paper-reset`. See [Phase 3](docs/phases/phase-3-paper-account-and-risk.md#commands).
- Learning loop: `research-pack`, `experiment list | propose | try | screen | evaluate | stop | lesson | promote`, and `/research` in Claude Code. See [Phase 5](docs/phases/phase-5-learning-loop.md#as-built-2026-10-04).
- Pattern brain and market-flow recorder: `brain step | backfill | scores | notes`, `flow run | status` (the agent runs them).
- Live trading (Phase 6): `live status`, `live check` (every order type on Binance Demo Trading), `live compare --env demo|live` (read-only), `live mode off|demo` (Binance Live is switched on only in the dashboard's Live page), `live approve-gate`. See [Phase 6](docs/phases/phase-6-live-trading.md).

## How it works

1. TradingView Desktop shows five indicators on Binance perpetual charts: Q-Trend, Klinger, Zero Lag, Squeeze Momentum, and ATP MACD (5m) or Dynamic Trendline Breakout (15m).
2. The agent reads every **closed** candle over the Chrome DevTools Protocol (CDP).
3. Python turns those readings into setups and simulates shadow trades with real Binance prices, fees included.
4. A paper account (the demo) follows the baseline's trades under the live rules ($150 start, 2% / 3% risk, a 12% open-risk budget, max 5 positions).
5. Claude (Pro plan) reads a daily research pack and proposes one rule change at a time.
6. A proposal must beat the baseline on the history, then on forward trades, then again on fresh trades; only then does it become the demo's new baseline.
7. Live trading (Phase 6) takes exactly the demo's entries with real orders on Binance, in Binance Demo or Binance Live.
   - The entry is a limit at the entry minute's open.
   - When that minute traded through the limit but Binance did not fill it, the rest goes at market (`live.chase`). The stop and target stay the same, and the risk stays the planned risk.
   - The stop and the target sit on the exchange.
   - Live starts only with your approval and your switch in the dashboard.
8. Phone notifications come through the ntfy app; write `status` there to get the open positions.
9. The dashboard has six pages:
   - **Home:** the account, every open trade with its SL, TP and P/L, and the agent
   - **Live:** Binance Demo and Binance Live as tabs
   - **Trades**
   - **Results**
   - **Research:** learning and the pattern brain
   - **Settings:** with the system logs

## Key facts

| Item | Decision |
|---|---|
| Exchange | Binance USDT-M perpetual futures |
| Coins | XRP, SOL, ETH (since 2026-10-04; LINK was dropped) |
| Timeframes | 15m signals with a 5m dip entry (v4); 1h and 4h for context |
| Signals | TradingView Essential, read over CDP (no webhook alerts) |
| Indicators in Python | None for decisions. Python only reads TradingView; research copies and the pattern brain only read and record. |
| Shadow trading | Unlimited exploration + a live-like paper account |
| Live (Phase 6) | $200–250 on Binance USDT-M (the main futures account, cross margin, one-way mode); the demo's risk (2%, 3% on quality A) and limits; a 10% daily loss stop; a 72 h time limit; Binance Demo first |
| Host | Websouls Windows VPS in Pakistan (Binance refuses US IPs) |
| Dashboard | Python (NiceGUI), English UI, http://127.0.0.1:8080; six pages: Home, Live, Trades, Results, Research, Settings |

## Documents

| Document | What it covers |
|---|---|
| [docs/ROADMAP.md](docs/ROADMAP.md) | All phases, their order, dependencies and timeline |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Every agreed decision, what is out of scope, decision log |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, processes on the VPS, tech stack |
| [docs/GOALS-AND-METRICS.md](docs/GOALS-AND-METRICS.md) | The three books, metrics, fee math, go-live gate |
| [docs/TRADINGVIEW-SETUP.md](docs/TRADINGVIEW-SETUP.md) | Verified layouts, templates and indicator settings (signal versions 1–6) |
| [docs/VPS-SETUP.md](docs/VPS-SETUP.md) | The Windows VPS: TradingView, startup tasks, auto-logon, backups |
| [docs/phases/](docs/phases/) | One file per phase: tasks, deliverables, exit criteria, risks |
| [research/](research/) | Research notes, lessons and tools (`research/notes/`, `research/lessons.md`) |
