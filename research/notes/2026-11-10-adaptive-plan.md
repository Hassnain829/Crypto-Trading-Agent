# 2026-11-10: adaptive selection, "use what works now and remember the rest" (plan, fixed before any result)

The user: the market of 2021-23 behaved differently from the last two years. Use the strategy that works now, but keep
the old ones in memory in case their regime returns.

The question for the test: if the agent re-chooses its playbook every quarter by recent results, does it beat staying
on v4?

## Playbooks (all on v4's signals in fastbt; the user's account rules; flat 2% unless said)

| | Playbook | Source |
|---|---|---|
| P0 | v4 as it is | |
| P1 | v4 with the candle-only confirmation (no Klinger) | confirm_tournament C1 |
| P2 | v4 with MFI 14 against 50 in Klinger's place | confirm_tournament C7, the best 4-year account |
| P3 | v4 with 3% risk after a 4h CRT the trade's way, else 2% | smc_tests B2 |
| P4 | v4 with a 1.25% minimum stop | min_stop_sweep |
| P5 | v4 entering at once, without the 5m dip | the no_dip challenger |

## The selection

- At the start of every calendar quarter, score each playbook on the trades it closed in the trailing window, using
  only data before the quarter. The score is the sum of R weighted by risk: 1.5 for a 3% trade, 1 for a 2% trade.
- Trade the best playbook's signals during the quarter. Positions opened earlier run to their exits.
- Two lookbacks:
  - S12: 12 months, evaluated from 2023-10-01
  - S24: 24 months, evaluated from 2024-10-01
- The rest of the playbooks are never deleted. Each quarter they compete again: the "memory".

## Data

- The choices and the accounts use the Python flags.
- The since-Aug check replays the quarters' choices on the agent's own TradingView flags.

## Pass rule (for each of S12 and S24, against P0 over the same evaluation period)

1. The account (the user's rules, $150 at the evaluation start) is higher, with the drawdown at most 5 points deeper.
2. It is also higher in each half of the evaluation period:
   - S12: 2023-10..2025-03 and 2025-04..now
   - S24: 2024-10..2025-09 and 2025-10..now
3. Since Aug (TradingView flags) it is not lower.

**Then:**
- If either passes, the agent gets a playbook selector. It would be built later, and only with the user's yes.
- If neither passes, the agent stays on fixed v4, and the challengers keep running in the shadow book (the forward
  version of the same idea).

## Results (2026-11-10 20:20 UTC; research/tools/adaptive_select.py, data/research/adaptive_select.txt)

**The playbooks each quarter:**
- S12 (picked on the last 12 months):
  - 2023-10: P1
  - 2024-01 to 2024-10: P5
  - 2025-01 and 2025-04: P3
  - 2025-07: P1
  - 2025-10 to 2026-07: P2
  - 2026-10: P3
- S24 (picked on the last 24 months):
  - 2024-10 and 2025-01: P5
  - 2025-04: P3
  - 2025-07 onwards: P2

**Accounts ($150 at the evaluation start; the user's rules):**

| | Whole period | Half 1 | Half 2 | Since Aug (TradingView flags) | Verdict |
|---|---|---|---|---|---|
| S12 | $1,280 (DD 45%) vs v4 $798 (42%) | $277 vs $272 | $689 vs $436 | $408 vs $360 | **PASSES** |
| S24 | $567 (48%) vs $492 (42%) | $117 vs $140 | $728 vs $527 | $366 vs $360 | fails |

S12's half 1 is a near tie ($277 vs $272).

**Each playbook alone** (from 2023-10 / from 2024-10 / since Aug on TradingView flags):

| Playbook | From 2023-10 | From 2024-10 | Since Aug |
|---|---|---|---|
| P0 v4 | $798 | $492 | $360 |
| P1 candle only | $913 | $790 | $342 |
| **P2 MFI** | **$1,535** | **$1,224** | **$366** |
| P3 CRT tier | $972 (DD 56%) | $572 | $467 |
| P4 1.25% | $420 | $323 | $290 |
| P5 no dip | $889 | $425 | $360 |

**Reading:**
- Choosing by the last 12 months beat staying on v4, but most of the gain is P2: MFI in Klinger's place from 2025-10 on.
  P2 alone beats the selector.
- With the exact TradingView flags, MFI is not worse than Klinger since Aug ($366 vs $360). In the 11-08 tournament it
  failed on R a trade in 2022-24 (+0.037R vs +0.042R).
- Two lookbacks were tried and one passed, narrowly. That is moderate evidence, not proof.
- Next step, needs the user's yes:
  - MFI on the AGENT 15m charts (in Squeeze's slot, which affects nothing) with an MFI challenger in the shadow book
  - the selector built later, if the forward data agrees
