# 2026-11-13: the SMC/pattern candidates on coins never seen (plan, fixed before any result)

## What the user asked

On 11-13 the user said "1,2 shuru krdo". Step 1 is the hard test of OTE-15m from the earlier reply: the rules are written
first, then the test runs on coins the research never looked at. If it holds there too, it goes to the shadow records.
The three candidates from the SMC + pattern study (research/notes/2026-11-13-smc-patterns-plan.md) get the same test.

This is research only: no agent or TradingView change.

## The coins

None of them was used in the 11-13 SMC mining or in the SMC + pattern study.

| Group | Coins | Period | Source |
|---|---|---|---|
| U4 (4 years) | BTC, AVAX | 2022-10-01 .. 2026-10-20 | data/research/long4/journal.db |
| U1 (1.5 years) | ADA, BNB, DOGE, LINK, LTC, NEAR, SUI, ZEC | 2025-06-01 .. 2026-10-20 | data/research/long/journal.db |

- U1's candles start on 2025-04-08. The first 54 days warm up the SMC structure (swing length 50) and the daily candles.
- U4 has two halves, 2022-10..2024-09 and 2024-10..2026-10, as in the earlier studies.

## The candidates (frozen: the code of 11-13, unchanged)

| | Setup | Code | Where it came from |
|---|---|---|---|
| A | OTE on a 15m leg, long and short | smc_mining.ote_orders + resting_limit (T12): a new 15m internal pivot in the internal trend's direction; a limit at the 0.705 retracement of the leg, the stop at the leg's start, cancelled if the price passes the leg's end first; 24 candles; the 1.5% minimum stop | smc_mining: +0.061R a trade, mirror negative |
| B | Bearish 15m internal CHoCH at a 4h key level, stop >= 1.5% | smc_patterns `4h>15m / S3 CHoCH / Z6 / rule b / short` | robust; every year positive |
| C | Bearish 4h swing failure, k5 and k8, stop >= 1.5% | smc_patterns `1d>4h / S2 SFP k5, k8 / L0 / rule b / short` | robust at k5 and k8 |
| D | Bearish 15m head and shoulders, k5, stop >= 1.5% | smc_patterns `4h>15m / C2 head & shoulders k5 / L0 / rule b / short` | robust; every year positive |
| E | A 4h liquidity sweep (in the last 3 4h candles) as the place for the 15m triggers | smc_patterns location Z4 on `4h>15m`, all 33 triggers, rule a | improved 14 of 33 triggers in both halves (chance 4 / 4) |

D was not named in the reply of 11-13, but it is the fourth "robust, every year positive" setup of that study, so it is
tested with the others.

Fills, exits and costs as before: the 1m open after the trigger candle with v4's limit rule (A: the resting limit),
1.5R, a 72 h hold on 15m and 96 h on 4h, v4's fees and slippage. One position at a time per coin and side.

## Chance checks (as on 11-13)

- **Mirror:** the reflected trade (the same entry; the stop and the target at the same distances on the other side).
- **Time-shifted:** the same side and stop distance (%) at a random moment 1-30 days away (seeded per trade).

## Pass rules (fixed now)

**A to D, each:**
1. All unseen coins together: n >= 100, R a trade >= +0.05 and PF >= 1.1.
2. Above both chance checks on the same coins: R(real) > R(mirror) and R(real) > R(shifted).
3. Not one coin's luck: R > 0 on at least 60% of the coins with 10 or more trades.
4. Not one period's luck: R > 0 in both U4 halves and in U1.

C passes when k5 or k8 passes; both are reported.

**E (the location):**
- For each of the 33 15m triggers with >= 30 trades both with and without the sweep: the change of R a trade (with the
  sweep minus without), in U4 and in U1.
- It passes when the mean change is > 0 in both U4 and U1, and the number of triggers better in both is above the
  mirror's and the shifted trades' counts.

**OTE (A) in an account, descriptive only:** v4 + OTE against v4 + the same OTE trades with R = 0 (slots only), on BTC
and AVAX, flat 2%, the user's rules. This shows how much of a gain comes from slot interplay. It is not part of the
pass rule.

## Then

- **A passes:** OTE-15m goes to the shadow records (counterfactual trades on XRP/SOL/ETH, no money), and to the demo
  only with the user's yes.
- **B, C or D passes:** it is recorded forward in the pattern brain's setup library with a "passed unseen coins" mark.
- **E passes:** the 4h sweep becomes a context note in the pattern brain's chart reading.
- **Whatever fails** stays in the library and is still recorded forward (the user, 11-13: the market's mood changes).

## Results (2026-11-13; research/tools/unseen_test.py, data/research/unseen_test.txt)

The run took 2,440 s. Note: until this run every research tool ran at Normal priority, because the ctypes call that
should have set Idle failed silently (a 64-bit handle problem); it is fixed in all tools, and the run was set to Idle by
hand after 10 minutes. One 15m read of the agent took 32 s in that time; all others stayed at 4-11 s.

**Everything fails on the unseen coins.**

| | n | R a trade (U4 H1 / U4 H2 / U1) | All | Mirror / shifted | Coins positive | Verdict |
|---|---|---|---|---|---|---|
| A OTE 15m, both sides | 752 | -0.110 / -0.011 / +0.061 | +0.025, PF 1.04 | -0.086 / -0.040 | 50% | fails |
| A OTE long | 361 | +0.066 / -0.049 / -0.090 | -0.064 | -0.005 / -0.013 | 29% | fails |
| A OTE short | 391 | -0.241 / +0.017 / +0.212 | +0.106, PF 1.19 | -0.160 / -0.064 | 56% | fails (periods, coins) |
| B bearish 15m CHoCH at a 4h key level | 373 | +0.067 / -0.113 / +0.094 | +0.056, PF 1.10 | -0.094 / +0.085 | 50% | fails |
| C bearish 4h SFP k5 | 388 | +0.032 / -0.054 / +0.052 | +0.030 | -0.030 / -0.140 | 78% | fails |
| C bearish 4h SFP k8 | 316 | -0.021 / -0.068 / +0.016 | -0.005 | -0.008 / -0.029 | 56% | fails |
| D bearish 15m H&S k5 | 584 | -0.127 / +0.009 / +0.009 | -0.010 | -0.072 / -0.018 | 40% | fails |

- **E, the 4h sweep as the place for 15m triggers:** the mean change is +0.006R (BTC/AVAX) and -0.009R (the 1.5-year
  coins); 7 of 33 triggers are better in both groups, against 14 for the mirror and 4 for the shifted trades. It fails.
- The OTE short side did well on the 1.5-year coins (+0.212R, the 2025-26 fall) and badly on BTC/AVAX in 2022-24
  (-0.241R): the market's mood, not an edge that holds.
- **v4 itself on BTC and AVAX:** 1,920 trades, -0.017R a trade, $150 to $63. v4 is tuned to XRP/SOL/ETH (known since
  10-24: its tier-A factors work only on the big caps that follow BTC).
- OTE in an account on BTC/AVAX (descriptive): v4 + OTE $60 against v4 + the same trades at R = 0 $82 and v4 + mirrored
  OTE $79. The 11-13 gain with v4 on XRP/SOL/ETH ($4,576) does not repeat.

**Verdict by the plan:** nothing passes. OTE-15m does not go to the shadow records. All five stay in the pattern
brain's library as recorded setups (the user: the market's mood changes), with the mark "unseen coins 11-13: fails".

## The same candidates on XRP, SOL and ETH (11-13; research/tools/per_coin_1113.py)

n and R a trade per coin, 2022-10..2024-09 | 2024-10..now, from the pattern brain's history (it reproduces the research:
the CHoCH setup's 137 H1 trades pooled give +0.152R, as in smc_patterns.json).

| Setup | XRP | SOL | ETH |
|---|---|---|---|
| OTE 15m (1.5% stop) | 61 +0.112 / 99 +0.053 | 136 +0.088 / 63 +0.051 | 17 -0.687 / 39 +0.248 |
| bearish 15m CHoCH at a 4h key level | 46 +0.253 / 31 -0.005 | 63 +0.007 / 52 +0.271 | 28 +0.313 / 33 +0.162 |
| bearish 4h SFP k5 | 42 +0.163 / 33 +0.148 | 43 +0.252 / 62 -0.027 | 25 -0.083 / 40 +0.371 |
| bearish 4h SFP k8 | 31 +0.193 / 20 +0.194 | 39 +0.253 / 33 -0.186 | 16 -0.147 / 27 +0.583 |
| bearish 15m H&S k5 | 45 +0.027 / 59 +0.348 | 96 +0.187 / 57 +0.282 | 32 +0.095 / 42 +0.181 |

- 4h sweep as the place for 15m triggers: SOL +0.082 / +0.076 (17 triggers better in both halves), XRP +0.021 / -0.018
  (5), ETH -0.039 / +0.025 (5).
- **On the coins they were found on they look good, most of all the head and shoulders (positive on all three coins in
  both halves). On ten new coins they fail.** That is what a search of thousands of setups produces: the best of them
  fit the coins it searched.
