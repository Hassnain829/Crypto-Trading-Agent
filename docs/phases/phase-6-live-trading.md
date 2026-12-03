# Phase 6 — Live Trading

**Goal:** trade the baseline (strategy v4) on Binance USDT-M with real money: exactly the entries the demo trades, with the stop-loss and take-profit sitting on Binance and every safety rule active.

**Status (2026-11-26):** approved by the user and being built. The user said: "meri taraf se approve hai ... mujhe binance pr ab live trading start krni hai or real paisa profit banana hai ab is agent se".

## 1. The user's decisions (2026-11-26)

| Topic | Decision |
|---|---|
| Go-live gate | Approved by the user. 9 of 10 checks were met. The 10th, snapshot coverage, was 96.4% of 99% because TradingView was stuck for 5 hours on 11-21 (since fixed with `restart_if_stuck`). The user waived it, and it passes by itself around 11-28 once that outage leaves the 7-day window. The dashboard shows the real number with "waived by you"; no number is changed. |
| Two modes | **Binance Demo**: Binance's Demo Trading (fake money, the real Binance order system, `demo-fapi.binance.com`). **Binance Live**: real money. Testing during the build happens on Binance Demo. Once it works there, **the user switches to Binance Live from the dashboard himself**. One mode at a time takes new trades. |
| Capital | $200–250 USDT in the user's own USDT-M futures wallet |
| Risk | The same as the demo: 2% of the balance per trade, 3% on quality-A trades, the 12% open-risk budget (scale, not skip) |
| Limits | The same as the demo: max 5 open, max 2 a coin (same side), an opposite signal is skipped, a coin's first position is always allowed, leverage cap 10x |
| Daily loss stop | 10% of the day's starting balance, open losses included. The user adjusts it in the dashboard. |
| Coins | XRP, SOL and ETH |
| Margin mode (2026-11-27) | **Cross.** The user: "liquidation jiski door ayegi wohi use karenge". With cross margin the whole futures wallet backs each position, so liquidation is far beyond the stop. The wallet is shared with the user's own trades in the same account, while isolated would ring-fence each agent position. It is the setting `live.margin_mode`, and isolated can be chosen in the dashboard. |
| Time limit (2026-11-27) | 72 hours, the demo's limit, adjustable in the dashboard (`live.max_hold_hours`; empty = no limit). Since 1 Aug 12% of v4's 180 trades reached 72 h, at +0.24R on average. Held longer, those 21 trades made +6.3R at 96 h against +5.0R at 72 h, and +4.1R at 120 h, +1.1R at 7 days, +2.3R with no limit. The demo keeps 72 h. |
| Manual trades (2026-11-27) | **No sub-account** (the user: "isko nhi rakhte hum phir apne project mai"). The agent trades in the user's main futures account. Binance nets one position per coin there, so the agent never trades a coin that has a manual position: it skips that coin's signals until the manual position is closed and never touches it. The phone gets one notice; the Live page shows it. Do not open a manual trade on a coin while the agent has a trade on it. |

## 2. Your tasks (Binance)

1. **Open the USDT-M Futures account** (the quiz) **before** creating the API key. Binance cannot add the futures permission to a key made before the futures account existed.
2. **Secure the account:** 2FA with an authenticator app, an anti-phishing code and the withdrawal whitelist. Keep only the trading capital on Binance (the lesson of the 2026-10-29 hack).
3. **Binance Demo Trading key** (for testing): switch the Binance website to Demo Trading, then profile > Demo Trading API > create a key. Paste it in the dashboard: Settings > Exchanges > Binance Demo Trading.
4. **One-way position mode:** Binance Futures > Preferences > Position Mode. The agent sets it itself when no position is open; in hedge mode with open positions the live switch refuses.
5. **The real key** (for live, only when switching):
   - "Enable Reading" and "Enable Futures" on.
   - Withdrawals, Universal Transfer and Spot & Margin off.
   - Restricted to the VPS IP `185.228.92.43`. Binance gives an HMAC key without an IP restriction only the read permission.
   - Paste it on the VPS (Settings > Exchanges > Binance), never in a chat. It is saved to `.env`, which git ignores.
6. **Ask Websouls whether the IP is static.** The network card gets it by DHCP. If it changes, the key stops working: open trades stay protected by their orders on Binance, but the agent can no longer manage them.
7. **Fund the futures wallet** with $200–250 USDT when switching to live.
8. **Manual trades on XRP, SOL or ETH:**
   - The agent skips a coin's signals while a manual position is open on it.
   - Do not open one while the agent has a trade on that coin: Binance would net the two into one position.
   - Other coins are fine.
   - **Closing or changing an agent trade in the Binance app (2026-12-03):**
     - A position closed in the app (or by a liquidation) is closed in the records with Binance's own fills, reason "manual" ("Closed on Binance (you)"). The trader first counts its own stop and take-profit, then takes the newest fills of other orders. The coin trades again after that.
     - A take-profit moved in the app (the same order, a new price), or replaced by the user's own, is kept: the agent records the user's price (context `user_tp`), does not put its own back and does not close at its own target. A take-profit cancelled in the app with nothing instead stays cancelled. The stop is always put back.
     - Why: on 12-03 the user closed the ETH short in the app. The trader then tried a market close every ~5 s and placed and cancelled a stop every minute for 40 minutes, and the kill switch reported "1 closed" for a close that failed. Now Binance's "nothing to close" (-2022) first looks for those fills, then waits 60 s before trying again. No stop is placed while Binance holds nothing, and the kill switch counts only real closes.
   - **Closing or changing an agent trade from the dashboard (2026-12-03, the user's ask):** each open trade on the Live page has SL, TP and Close buttons.
     - The page only writes a request (table `live_commands`, migration 19); the trader does it at its next tick (about half a second) and writes the result back. A request it did not see within 5 minutes (the agent was off) is not done.
     - SL: the new price must be on the loss side of the price now (checked by the page and again against Binance's price). The new stop goes on Binance first, then the old one is cancelled, so the position is never without a stop. The agent keeps the user's stop (context `user_sl`) for any stop it places again; `live_trades.stop` stays the plan, so R and the shadow check keep the planned risk.
     - TP: the new price must be on the profit side of the price now. The old take-profit is cancelled (what it filled meanwhile is counted), a new one goes at the user's price (context `user_tp`, by dashboard), and a take-profit the user had put in the Binance app is cancelled too. If Binance refuses the new one, the old one goes back.
     - Close: at market, reduce-only, after cancelling a working entry and the trade's stops and take-profits; reason "dashboard" ("Closed by you (dashboard)").
9. Recommended: a free healthchecks.io check (`HEALTHCHECK_URL` in `.env`), so an outage of the whole VPS reaches the phone from outside.

## 3. How a live trade happens

The live trader runs in its own thread in the agent process, with its own journal connection and its own Binance clients. The TradingView reads and the shadow book are not changed.

1. **Confirmation (a 15m close, for example 10:00).** TradingView's 15m snapshot confirms a Q-Trend setup, exactly as for the demo. The shadow engine records this trade only later, because it waits for closed candles. So the live trader replays the engine's setup logic in memory on the snapshots the engine has not handled yet (`live/planner.py`), and plans the trade with the engine's own code (`SetupEngine._plan`). The plan holds the stop, the planned target, the filters and the quality tier.
2. **The dip wait (up to 60 min).** At every 5m close, about 1.5 s after it, the trader syncs that coin's newest 1m and 5m candles and asks the engine's `_dip_entry`. Did this 5m candle close against the trade, or did the 60 minutes end?
3. **Entry (for example 10:20:01.5).** Before ordering, the trader runs the engine's checks: did the price reach the stop or the target while waiting, or leave the planned range? Then come the account rules and sizing (`check_entry`, `size_position`, the same functions as the demo, with `live_account`) and the safety rails. The entry is a **limit order (GTC) at the open of the minute that just started**: the simulator's entry price, read from Binance's current 1m candle. It is cancelled at the end of that minute if it is not filled (the simulator's `limit_minutes`). A partial fill keeps what filled.
   - **Completion at market (2026-11-27, `live.chase`).** The simulator fills the limit when its minute trades strictly through it, but the order reaches Binance seconds after the minute opens (6-8 s on 11-27). On 11-27 the demo filled the SOL short of 15:00 (the minute's high 70.90 was above the limit 70.88), while Binance Demo did not: the order arrived at +6.2 s, after the price had traded through. Now, once Binance's 1m candle shows that the minute traded through the limit and the order has not filled, the trader cancels it and sends the rest at market. The stop and the target stay the planned prices. The size is cut so the risk stays the planned one, never above the planned quantity.
   - There is no completion when the price ran more than `live.chase_max_r` (0.25R) past the limit, or is beyond the stop or the target. The limit then keeps working to the end of its minute.
   - `always` also completes at the end of a minute that never traded through the limit. The demo misses those: over 4 years they made +0.02R a trade (342 trades), and since 1 Aug -3.9R on 17. `off` never completes.
4. **Protection, right after every fill:**
   - **Stop-loss:** a STOP_MARKET reduce-only order through Binance's Algo Order API, on the last price (`workingType=CONTRACT_PRICE`).
   - **Take-profit:** a reduce-only LIMIT order (GTC) at the planned target. This is a maker exit, as in the simulator.
   - If the stop cannot be placed, the position is closed at market at once and the phone gets an urgent alert. This includes the case where the price is already beyond the stop (Binance's -2021).
5. **While open:** every 5 s the trader reads its orders on Binance.
   - When the take-profit fills, it cancels the stop, and the other way round.
   - After `live.max_hold_hours` (72 h, the simulator's limit; adjustable, empty = none) it closes at market.
6. **Closed:**
   - The fills, the fees (Binance's commissions) and the funding (Binance's income history) give the net PnL, the R (net PnL ÷ the planned risk of the filled quantity) and the balance.
   - The phone gets the result.
   - The trade is compared with the demo trade of the same signal: fill, slippage and result.

The live exits are only the ones v4 uses: the fixed stop and target, plus the 72-hour time limit. If an approved strategy ever needs another exit (hybrid, break-even, opposite signal, a time stop in candles), the trader takes no new entries and says so.

## 4. Orders on Binance

| Order | Type | Details |
|---|---|---|
| Entry | LIMIT GTC (MARKET if the strategy enters at market) | price = the entry minute's open; cancelled at the end of the minute |
| Entry completion | MARKET | what a limit did not fill once its minute traded through it (`live.chase`); the size keeps the planned risk |
| Stop-loss | Algo `CONDITIONAL` STOP_MARKET, reduce-only | `triggerPrice` = the stop, rounded toward the entry to the tick; `priceProtect=false` |
| Take-profit | LIMIT GTC, reduce-only | the planned target, rounded toward the entry to the tick |
| Exit | MARKET, reduce-only | the time limit, the kill switch and a position whose stop failed |

- **Client order ids** are `CAI-<D|L>-<trade id>-<role><n>`, for example `CAI-L-42-S1`. A retry after a network error first asks Binance for that id, so it never doubles an order. Orders with this prefix that belong to no open trade are cancelled by the reconciliation.
- **Account settings, set by the trader:** one-way position mode, cross margin (`live.margin_mode`, since 2026-11-27; isolated before) and 10x leverage per coin. Cross margin puts liquidation far beyond the stop: a $250 wallet with $1,500 of positions is liquidated only after a move of about 16% against all of them, while their stops sit 1.5-5% away. The Live page shows each position's liquidation price. The margin mode changes only while a coin has no position.
- **Two trades on one coin** share Binance's one net position. Each trade keeps its own stop and take-profit orders, sized to its own quantity. The reconciliation checks that the position equals the trades' total.
- **Why not post-only (GTX):** a post-only order is rejected when the price has already moved through it, but the simulator counts exactly those minutes as filled. A GTC order at the same price fills there too (a taker fill at a better price), so live takes the trades the demo takes.

## 5. Safety rails (all must hold before a new entry)

1. The mode is this environment, and the kill switch is off.
2. The key works. For live, Binance's API restrictions must say futures on, withdrawals off and IP-restricted, otherwise there is no live mode at all.
3. The current baseline is the strategy version the user approved for live (its params hash). A newly promoted baseline waits for "Approve for live" (Live page > Binance Live, or Research > Learning).
4. The daily loss stop is not reached (open losses included).
5. TradingView data is current: the last cycle read its charts, and the agent's heartbeat is less than 6 minutes old.
6. Binance is healthy:
   - The last call worked and the clock is within 1 s.
   - For 30 minutes after a rejection that is not ours to fix (reduce-only mode, maintenance, an unknown error) there are no new entries, and the phone is told.
7. The coin reconciles: no unknown position and no mismatch.
8. It is not late: at most 20 s into the entry minute. On 11-27 the orders went at +6 to +8 s, after several Binance calls, and the order message says how many seconds in. A limit the minute traded through before the order arrived is completed at market (§3).
   - When Binance has not yet given the open of the entry minute, the trader asks again every 2 s until those 20 s are over. Only then is the entry missed, with that reason. Before 2026-12-02, one empty read was enough to miss two dip entries (XRP 11-30 23:20, ETH 12-01 16:50).
9. The order meets Binance's minimums (step, minimum quantity, minimum notional).

**Kill switch** (one switch for the demo and live):
- `pause` stops new live entries.
- `close_all` cancels every agent order on Binance and closes the agent's positions at market, then pauses.
- The trader reacts within seconds and reads the request from the audit log, so the demo account's own reset to `pause` cannot hide it.

## 6. Reconciliation (at start, every 60 s and before each entry)

- **Position:** Binance's position per coin is compared with the open trades' remaining quantity.
  - Position 0 while trades are open: they closed while the agent did not look, for example the VPS was offline. Their orders' fills close the records.
  - Position 0 seen twice while the trades' own orders did not close them: closed on Binance, not by the agent. The newest fills of other orders on the closing side close the records (see §2 item 8).
  - Any other difference blocks the coin and alerts the phone. Nothing is closed by guesswork.
- **Missing protection:** every open trade must have its stop on Binance, or the stop is placed again. If the price is already beyond it, the position is closed.
- **Orphan orders:** orders with the `CAI-` prefix that belong to no open trade are cancelled.
- **Shadow check:** every live decision is compared with the shadow trade of the same signal (status, entry time, entry price, stop, target). The reverse is checked too: a taken baseline signal with no live decision. A difference is logged and sent to the phone. An unfilled limit on one side only is a fill difference, not an error.

## 7. Modes, ledgers and approvals

- `live_mode` (journal setting, audited): `off`, `demo` or `live`. It decides where **new** trades go.
- Open trades of either environment are managed until they close, so switching never abandons a position. "Close all" is the kill switch.
- Separate ledgers: `env` = `demo` / `live` in the live tables. Binance Demo results never mix with real ones or with the paper demo.
- `live_approval`: the strategy version approved for live (variant id and params hash), set when the user switches on and on "Approve for live trading".
- `gate_approval`: the user's go-live approval with the waived checks (2026-11-26: the snapshot coverage).
- **Switching to Binance Live in the dashboard needs:**
  - the gate met or approved by the user
  - the real key with the right permissions
  - a passed Binance Demo check from the last 7 days (`tradeagent live check`)
  - at least 50 USDT in the futures wallet
  - the user typing LIVE after reading the checklist: risk, limits, daily stop, coins, strategy version
- The command line can switch only between off and demo, never to live.

## 8. Dashboard, phone and commands

**Dashboard:**
- **Live page** (laid out again 2026-11-27, the user: "binance-demo or binance-live ko tab mai krdo"):
  - at the top, the mode switch (Off / Binance Demo / Binance Live; Binance Live opens the checklist)
  - two tabs, Binance Demo (fake money) and Binance Live (real money), each with: wallet, equity, open and closed trades, today; the open trades with size, entry, stop-loss and take-profit (✓ = the order sits on Binance), the price now (Binance's mark price at the last check), P/L in $ and R, and the liquidation price; the closed trades with exit, result, P/L, fees and the demo trade of the same signal; the skipped signals; any problem of the last reconciliation
  - the Binance Demo tab has the Binance Demo check; the Binance Live tab has what switching needs and the button to the checklist
- **Home:** every open trade of the demo account, Binance Demo and Binance Live in one table with its stop-loss, take-profit and P/L.
- **Header pill:** DEMO, BINANCE DEMO or LIVE.
- **Settings > Exchanges:** a second Binance entry for the Demo Trading key.
- **Results > Go-live gate:** the approval.
- **Research > Learning:** "Approve for live trading".

**Phone (ntfy):**
- **One message per trade event, in the demo's layout** (live/messages.py, since 2026-12-02). Binance Demo messages are marked BINANCE DEMO.
  - **Opened:** entry, SL (% away), TP (in R), risk (USDT and % of the balance), quality and why A, the size, the SL and TP on Binance, how the entry filled when it was completed at market, then the signal card.
  - **Closed:** the result in R and USDT, entry and exit, the time held, fees and funding, the balance, and the running total so far.
  - **Skipped:** the reason and the signal card.
  - **Not filled:** the reason.
  - The order itself and its completion at market go to the log only.
- Urgent alerts (high priority): a position closed because its stop failed, a reconciliation difference, an unknown position, repeated rejections, Binance unreachable with open trades, a key problem, the daily loss stop.
- `status` also lists the live positions, in the demo's layout: hours open, entry, SL and TP (on Binance), Binance's mark price with the open P/L, and the liquidation price.

**Commands:**
- `tradeagent live status`
- `tradeagent live check` (Binance Demo only)
- `tradeagent live compare --env demo|live` (read-only)
- `tradeagent live approve-gate`
- `tradeagent live mode off|demo`

## 9. Data model (migration 18)

| Table | Holds |
|---|---|
| `live_trades` | One row per live decision: environment, variant and params hash, signal times, entry minute, status (entering, open, closed, not_filled, rejected, missed, error), reason, quality, entry price, stop, target, planned and filled quantity, fill, risk, balance before and after, exit, PnL, fees, funding, R, the shadow trade it matches and the check result |
| `live_orders` | Every order sent: role (entry, stop, target, exit, test), client id, Binance id, order or algo, side, type, quantity, price, trigger, status, filled quantity, average price, fee, error |
| `live_state` | Per environment: wallet, equity, the day's starting balance, the last poll, reconciliation and key check |
| `live_checks` | Every `live check` run, step by step |

## 10. Steps

| Step | What | Status |
|---|---|---|
| 1 | Preparation: docs, the gate approval record, the live settings (risk = demo), the two key slots | built 2026-11-26; the approval is recorded (`gate_approval`) |
| 2 | The live trader (`live/`): the planner (the engine's setup logic in memory plus the refactored `SetupEngine.plan` / `dip_check`), the Binance client (orders, algo stops, positions, fills, income), the order lifecycle, reconciliation, the shadow check | built 2026-11-26 |
| 3 | The safety rails and the kill switch for live | built 2026-11-26 |
| 4 | Dashboard (Live page, the switch with its checklist, the Binance Demo key, the mode pill, the gate approval, the Learning page approval), phone messages, commands | built 2026-11-26 |
| 5 | Binance Demo: the scripted check, then a few days of real signals on Binance Demo; then the user switches to live | deployed 11-26 16:16 UTC; the check passed 10/10 at 16:24 (run by the user from the dashboard); Binance Demo mode on since 16:23 |

**As built (2026-11-26):**
- **Same plan:** the refactor of the setup engine was checked to change nothing. The engine at git HEAD and the new one replayed the same 20 days of the agent's own snapshots: 5 variants, 426 trades, identical.
- **Tests:** the planner equals the engine, also on random trigger and confirmation sequences. `tests/test_live.py` covers on a fake Binance (`tests/live_fake.py`):
  - the order lifecycle and protection after every fill; target and stop exits with Binance's fees; partial fills
  - -2021 and a stop Binance never takes, which close at market
  - a vanished stop placed again; the time limit; `close_all`
  - a restart during a trade
  - two trades on one coin sharing the net position
  - unknown positions and orphan orders
  - the safety rails (kill switch, stale data, strategy approval, key permissions, incidents, the daily loss stop); a late trader
  - the shadow check, the Binance Demo check, the gate approval and the live switch checklist
- **Rounding:** prices go to the tick toward the entry, with float noise absorbed. 100.1 + 1.5 × 1.1 is 101.75, not 101.7499.
- **The trader idles** at one look every 2 s while the mode is off and no live trade is open.

## 11. Binance Demo test checklist

- [x] `live check` passes (2026-11-26 16:24 UTC, 10/10; demo wallet 5000 USDT): connect, the account settings, a limit order placed and cancelled, a market entry, the stop (algo) and take-profit placed and seen, -2021 handled, a reconciliation, the orders cancelled, a reduce-only close, the fills and fees read back
- [x] Real signals: every filled entry got its stop and take-profit within seconds (2026-11-27: ETH long 02:40, XRP long 02:45; shadow check ok)
- [x] Found and changed on 2026-11-27: the SOL short of 15:00 was a fill difference. The demo filled it, Binance Demo did not, because the order went 6.2 s into the minute, after the price had traded through 70.88. A limit like that is now completed at market (`live.chase`, §3).
- [x] Found and fixed on 2026-11-27: a dip entry at the first 5m candle after the signal was missed (SOL long 02:20). At a 5m close the journal's 1m candles end about 5 minutes back, because the agent syncs after its read, and the planner took the not-yet-synced entry candle for a missing one. It now waits like the engine, and a live miss of a trade the shadow book took is a MISMATCH alert.
- [ ] A take-profit fill cancelled the stop, and a stop fill cancelled the take-profit
- [ ] An agent restart during an open trade: the trade was picked up again and reconciled
- [ ] With the agent stopped, Binance closed a trade at its stop or target by itself; the next start recorded it
- [ ] The kill switch (`close_all`) closed everything on Binance Demo
- [ ] No position without a stop, no double order, no reconciliation difference

## 12. Exit criteria (first 2 weeks live)

- [ ] 2 weeks live with no operational errors
- [ ] Every live trade reconciled with Binance
- [ ] Average live slippage at most 2 × the paper assumption
- [ ] Live results within the expected range of the demo account
- [ ] Then, and only then, more capital or risk (Phase 7, by a fixed rule)

## 13. Risks

| Risk | Mitigation |
|---|---|
| The VPS or its internet goes down with open positions (it happened on 11-18 and 11-19) | The stop and take-profit already sit on Binance; the next start reconciles; healthchecks.io alerts from outside |
| The VPS IP changes | Confirm a static IP with Websouls; the open trades stay protected by their orders |
| A Binance API change (for example the algo orders of 2025-12-09) | The Binance Demo check before live; the reconciliation detects differences; ccxt updates |
| A live trade differs from the demo's | The shadow check on every decision; an alert on any difference |
| Losses larger than the demo's | The daily loss stop, the kill switch and small capital. **The 4-year test of v4 once fell about 60% from a peak.** The demo's 9.1% since 10-04 was a good period. Live also pays real slippage. A limit the minute traded through is completed at market, a little worse than the demo's price. |
| Pakistan's rules change (Binance holds a PVARA NOC, not a licence) | Only the trading capital on Binance |
| Binance is hacked or pauses (2026-10-29) | Withdrawals disabled on the key, the withdrawal whitelist, little money on the exchange, no new entries when Binance rejects orders |

## 14. Binance facts (checked 2026-11-26)

- Since 2025-12-09, USDT-M conditional orders (STOP_MARKET, TAKE_PROFIT_MARKET, STOP, TAKE_PROFIT, TRAILING_STOP_MARKET) go through `POST /fapi/v1/algoOrder` with `algoType=CONDITIONAL` (`clientAlgoId`, `triggerPrice`).
  - The old order endpoint answers -4120.
  - They have their own query, list and cancel calls (`/fapi/v1/algoOrder`, `/fapi/v1/openAlgoOrders`), which normal order queries do not show.
  - When one triggers, `actualOrderId` names the market order it became.
- ccxt 4.5.85 (in the venv) sends conditional orders there and has `enable_demo_trading` (`demo-fapi.binance.com`).
- An HMAC key without an IP restriction can only read.
- Minimums on 2026-11-26:
  - XRP: tick 0.0001, step 0.1, 5 USDT
  - SOL: tick 0.01, step 0.01, 5 USDT
  - ETH: tick 0.01, step 0.001, 20 USDT
- Fees at VIP 0: 0.02% maker, 0.05% taker (`costs` in settings.yaml). Paying fees in BNB is optional (10% less); leaving it off keeps the fees in USDT, as the demo assumes.
