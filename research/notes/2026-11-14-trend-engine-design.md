# 2026-11-14: the daily trend engine beside v4: separate books, tags, no blocking

## The user's question (11-14)

The user wants the daily trend engine built. Their concern: if the trend engine holds a long on a coin and v4 then signals the opposite way, the agent would skip it, because `allow_opposite` is false.

They asked that:
- every trend trade carry a tag
- a trend trade never skip or block a 15m trade

## Design: two books in one demo account

| | 15m book (v4, unchanged) | Trend book (daily, new) |
|---|---|---|
| Signals | TradingView 15m (Q-Trend, Klinger), 5m dip entry | Daily Donchian breakout from Binance daily candles (version from the research test) |
| Sides | long and short | long only (shorts lost in every trend test) |
| Position rules | max 5 open, max 2 a coin, first a coin always, opposite skipped | one position a coin |
| Counts | only 15m positions | only trend positions |
| Risk | A 3% / B 2%, 12% open-risk budget | 2% a trade (the tested size); budget: see below |
| Tag | as today | `book = trend`: a "TREND-D1" badge on the dashboard, "D1" on the chart drawings, "[TREND]" in ntfy messages |

How the two books keep apart:
- **The rules never see the other book.** account/rules.check_entry() gets only the open positions of the signal's own book.
  - A trend long on XRP does not count toward "max 2 a coin" or "max 5 open".
  - It does not trigger "opposite skipped", so a 15m XRP short opens normally beside it.
- **The balance is shared, the results are not.** The dashboard and reports show the P/L, win rate and R of each book separately. The go-live gate keeps judging the 15m baseline.

## Open decision for the user: the open-risk budget

- **(A) Separate budgets:** 15m 12% plus trend 6%, so up to 18% can be at risk together. This is what the 10-29 test used ("never blocking a 15m trade").
  - 4 years: +2,958% vs v4 alone +1,215%, DD 63.7% vs 59.7%.
  - Since 1 Aug: +169% vs +156%.
- **(B) One shared 12% budget:** trend positions use part of it, and 15m trades are made smaller (never skipped) while the budget is full. This stays inside the 8-12% the user accepts. Its numbers come from the research test.

## Live trading (Phase 6, later; the demo has no such limit)

- Binance's one-way mode nets a long and a short on one coin into one position.
- Live needs one of:
  - **Hedge mode:** a long and a short position side by side. Two longs on one coin merge on the exchange, so the agent tracks them as separate positions, each with its own stop and target orders.
  - **A sub-account for the trend book:** the cleanest separation.
- Decide at Phase 6.

## Signal source

- The Donchian channel is a max/min of daily highs and lows from Binance daily candles. Computing it in Python would be a new exception to "signals only from TradingView", as for the brain.
- The alternative is an AGENT-D1 TradingView layout with a Donchian study, which adds a tab to a TradingView that already restarts for memory.
- **Recommended:** Python on Binance daily candles.

## Order of work

1. A pre-registered research test of the improved version:
   - the ensemble of lookbacks and the volatility target (Zarattini et al. 2025)
   - 3 coins vs 10-15 coins with a monthly rotation
   - the residual edge vs holding the coins
   - budgets A and B beside v4
2. The build: the trend book, tags, dashboard and alerts, tests.
3. A restart between cycles.

Data: data/research/outside.db has 1d/4h candles since 2020 for BTC/ETH/SOL/XRP (to 2026-10-29). More coins need a download of daily klines (public API).
