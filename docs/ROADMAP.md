# Roadmap

## Phase overview

| Phase | Name | Goal | Depends on | Estimated calendar time |
|---|---|---|---|---|
| 0 | [Foundation](phases/phase-0-foundation.md) | VPS, TradingView, repo and config ready | — | 1–2 days |
| 1 | [TradingView signal reader](phases/phase-1-tradingview-reader.md) | Read every closed candle of all 5 indicators reliably | 0 | 3–5 days (incl. 48h test) |
| 2 | [Market data + shadow engine](phases/phase-2-shadow-engine.md) | Unlimited shadow trades with real prices and fees | 1 | ~1 week (incl. 7-day run) |
| 3 | [Paper account + risk engine](phases/phase-3-paper-account-and-risk.md) | Live-like account with every live rule | 2 | 3–5 days |
| 4 | [Dashboard v1](phases/phase-4-dashboard.md) | See and control everything from a browser | 2 (can run beside 3) | ~1 week |
| 4.5 | [Exchange adapter](phases/phase-4b-exchange-adapter.md) | Simulate on any of several exchanges; signals stay on TradingView (the venue is Binance USDT-M) | 2–4 | a few days |
| 5 | [Learning loop](phases/phase-5-learning-loop.md) | Claude research, experiments, lessons | 2, 3, 4 | 2–3 weeks incl. data collection |
| 6 | [Live trading](phases/phase-6-live-trading.md) | Real money on Binance USDT-M: the demo's entries with the stop and target on Binance; tested first on Binance Demo Trading | Go-live gate (or your approval) + your switch in the dashboard | 2–4 weeks of monitored trading |
| 7 | [Scale and improve](phases/phase-7-scale-and-improve.md) | More coins, setups and features | 6 | Ongoing |

**Status (2026-11-26):** Phases 0–5 and 4.5 are built and run 24/7 on the Websouls VPS in Pakistan (since 2026-10-14). **Phase 6 is being built** (approved by the user on 2026-11-26, see [phase 6](phases/phase-6-live-trading.md)).
- **Strategy v4** (baseline `v0-d1d9b2`, since 2026-10-24) on XRP, SOL and ETH. Its rules:
  - the 15m Q-Trend flip, confirmed by Klinger and the candle within 3 candles
  - the entry waits up to 60 min for a 5m dip, then a limit order
  - a 10-candle swing stop of at least 1.5% and a 1.5R target
  - signals against a 2% BTC move over 12 h are skipped
  - quality A risks 3%, B 2%, within a 12% open-risk budget
- **The demo:** $150 on 2026-10-04, $471.49 on 2026-11-26 (+214%, 97 trades, max drawdown 9.1%).
- **The go-live gate:** 9 of 10 checks met. Snapshot coverage was 96.4% after the 11-21 TradingView outage, and the user waived it.
- **Added since Phase 5:**
  - phone alerts (ntfy)
  - the pattern brain (2026-11-13)
  - the market-flow recorder and the signal card (2026-11-18)
  - the watchdog's restart of a TradingView that comes up without charts (2026-11-21)

  The research history is in `research/notes/` and `research/lessons.md`.

Times are estimates. Building is fast; collecting enough shadow trades is the real clock. The earliest realistic live start is about 6–8 weeks after Phase 0, and only if the go-live gate is met.

## Week-by-week view (estimate)

| Week | Work | Data collected |
|---|---|---|
| 1 | Phase 0 + Phase 1 | Indicator snapshots start |
| 2 | Phase 2 | Shadow trades start (exploration book) |
| 3 | Phase 3 + Phase 4 | Paper account starts |
| 4–6 | Phase 5 | Experiments run; paper account builds its sample |
| 6–8+ | Go-live gate check → Phase 6 | Live trading (only if the gate is met) |

## Critical path

Buy TradingView Essential → Phase 0 → **Phase 1 (riskiest: reading closed candles from TradingView)** → Phase 2 (data collection starts) → Phases 3 + 4 → Phase 5 → go-live gate → Phase 6

## Why this order

- **Phase 1 comes first** because everything depends on reading TradingView reliably. If it fails, we change the plan before building anything else.
- **Shadow data collection starts early (Phase 2)** because learning needs hundreds of trades.
- **The dashboard comes once there is data to show.**
- **Live trading is last and gated.**

## Decision points

| When | Question | Options |
|---|---|---|
| End of Phase 1 | Is CDP reading reliable enough? | Continue / Pine "combiner" table / backup alerts |
| End of Phase 2 | Does the baseline produce enough trades? | Adjust triggers / add timeframes |
| During Phase 5 | Is the paper account moving toward the gate? | Keep researching / change setups |
| Gate met | Start live trading? | Your approval in the dashboard |
| 2026-11-26 | Go live now, at 9 of 10 gate checks (coverage waived)? | Approved by the user; Binance Demo first, then the user switches to live |

## Related documents

- [REQUIREMENTS.md](REQUIREMENTS.md): what we agreed
- [ARCHITECTURE.md](ARCHITECTURE.md): how the parts fit together
- [GOALS-AND-METRICS.md](GOALS-AND-METRICS.md): how success is measured
