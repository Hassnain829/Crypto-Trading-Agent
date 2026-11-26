# 2026-11-10: the 1.5% minimum stop — what it does, and three ways to miss fewer trades

The user, after five days without a trade in a falling market: what is the 1.5% minimum stop, what happens if we raise
or lower it, do sudden 1–2 candle crashes get blocked by it, and how can we make it better so good trades are not missed?
Test it since August and on past years.

## Part 1: answered (research/tools/min_stop_sweep.py, data/research/min_stop_sweep.txt)

**The rule.** The stop goes at the highest high (short) or lowest low (long) of the last 10 15m candles, the confirming
one included. If that is less than 1.5% from the order price, the signal is skipped.

**Raised and lowered on v4.** All accounts use the user's rules at a flat 2% and start at $150.

| min stop | 4 years: R a trade | 4 years: account (DD) | since Aug: trades | since Aug: R a trade | since Aug: account (DD) |
|---|---|---|---|---|---|
| none | -0.028 | $9 (97%) | 445 | -0.021 | $181 (49%) |
| 0.75% | -0.008 | $83 (84%) | 333 | +0.056 | $217 (39%) |
| 1.0% | +0.014 | $482 (75%) | 263 | +0.139 | $256 (33%) |
| 1.25% | +0.015 | $494 (60%) | 185 | +0.191 | $279 (18%) |
| **1.5%** | **+0.042** | **$1,248 (58%)** | **138** | **+0.344** | **$346 (10%)** |
| 1.75% | +0.034 | $741 (60%) | 97 | +0.318 | $266 (12%) |
| 2.0% | +0.038 | $649 (50%) | 72 | +0.322 | $221 (17%) |
| 3.0% | +0.013 | $271 (56%) | 30 | -0.094 | $143 (13%) |

- 1.5% is the peak in both periods.
- Every stop band under 1.5% loses since Aug, at -0.18R to -0.34R a trade. The 1.0–1.25% band is about 0.
- The profit is in the 1.5–3% stops.
- With TradingView's flags, fastbt reproduces the agent's 138 trades since Aug (+0.344R vs +0.343R).

**Sudden moves are not blocked.** A 1.5%+ move in the confirming candle and the one before widens the 10-candle swing by
itself. Every such signal had a stop of 1.5% or more: 470 of 470 over 4 years, and 17 of 17 since Aug. The rule blocks
only slow markets with small candles, like 11-05 to 11-10.

**The swing over fewer candles** (asked before part 2; research/tools/lookback_sweep.py, data/research/lookback_sweep.txt).
Accounts at a 1.5% minimum, $150 start:

| candles | median stop | signals passing 1.5% | 4 years | since Aug | trades since 11-05 |
|---|---|---|---|---|---|
| 3 | 0.70% | 17% | $102 | $168 | 0 |
| 5 | 0.96% | 27% | $42 | $221 | 1 |
| 7 | 1.18% | 37% | $1,065 | $250 | 2 |
| 8 | 1.28% | 41% | $1,912 | $313 | 2 |
| **10** | **1.47%** | **48%** | **$1,299** | **$360** | **2** |
| 12 | 1.60% | 54% | $559 | $264 | 2 |

- A shorter swing puts the stop closer, so the minimum blocks more signals.
- Lowering the minimum as well is worse in every combination. Over 4 years, every 3/5/7-candle combination with a 0–1.25%
  minimum ends between $0 and $357.
- 8 candles is better over 4 years, but weaker in 2024-now (+0.039R vs +0.043R) and since Aug. It fails.

**Tested before and failed** (not proposed again):
- widening tight stops to 1.5% (the stop floor): 920 extra trades that lose
- a volatility-scaled minimum (10-19)
- a smaller target for tight stops (they lose at every target from 0.5R to 2.5R)

## Part 2: plan, fixed before any result (waits for the user's yes)

Each candidate takes some of the signals that fail only the minimum stop. Everything else stays v4.

| | Exception | Which tight-stop signals it takes |
|---|---|---|
| E1 | Trend | Stop 0.75–1.5%, when the coin's 15m close is at least 5% beyond its close 72 h earlier, the trade's way (the slow staircase of 11-05..11-10). |
| E2 | BTC | Stop 0.75–1.5%, when BTC moved 2% or more the trade's way over 12 h (the tier-A BTC measure). |
| E3 | Structural stop | Instead of skipping, look back up to 40 15m candles (10 h) for the nearest swing at least 1.5% away. Take the trade if that swing is at most 3% away, with the stop there and the target 1.5 × that distance. |

**Data.**
- 4 years: Python flags; the halves are 2022-10..2024-09 and 2024-10..now.
- Since 1 Aug: the agent's TradingView flags.

**Pass rule.** All three must hold:
1. The trades the exception adds make R > 0 a trade in both 4-year halves.
2. The 4-year account is above v4's $1,248, with the drawdown at most 5 points deeper.
3. The since-Aug account is not below v4's $346.

**Decision.**
- A candidate that passes becomes a shadow challenger first (a forward test). It is not a switch.
- If none passes, the minimum stop stays as it is.
- Three candidates are tested, so one could pass by chance. The halves and the since-Aug check guard against that.
- This week's signals under each exception are shown for the user, but they are not part of the rule.

**Later.** The user's own ideas and indicators get combined with the minimum stop in the same framework.
