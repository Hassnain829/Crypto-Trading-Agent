# Phase 7 — Scale and Improve (ongoing)

Ideas for after live trading is stable. Each one goes through the same path: shadow → paper → your approval.

| Idea | Notes |
|---|---|
| More coins | UNI, ADA and others. Check liquidity and TradingView tab/connection limits first. |
| More setups | For example VWAP band reversion, or range breakout-and-return |
| Smith VWAP | Needs its Pine source; may replace the standard VWAP |
| Market regime detection | Trend vs range, so setups can be chosen per regime |
| Setup selection by regime | A contextual bandit that learns which setup works in which regime |
| Notifications | Done early (2026-10-19, ntfy app): trades, errors and notices. Still open: a daily summary |
| Dashboard login | Needed only if the dashboard is opened to the internet |
| Claude API | For fully unattended research if Pro limits get in the way |
| Capital scaling | Raise risk or capital only after N profitable weeks, by a fixed rule (Phase 6 exit criteria first) |
| Daily trend engine | The user wants Claude's daily Donchian long-only system beside the 15m strategy (research 2026-10-21: +1,256% over 6 years, DD 30%), in its own tagged book that never skips or blocks a 15m trade; the budget choice (12% + 6% separate, or one 12%) waits for the user (research/notes/2026-11-14-trend-engine-design.md) |
| Forward-trial flags | B4b (trades against the S&P 500's last move) and B3a2 (busy 24 h of liquidations) are judged on forward trades (flow_forward.py) before any rule change |
