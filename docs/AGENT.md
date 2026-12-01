# Agentic Trader

The AGENTIC TRADER tab (Premium) is an adaptive agent over the Signal Lab strategies (8 templates with default
settings on ES NQ YM GC CL NG = 48 strategies). Before each session it reads every market's state, predicts each
strategy's result after costs with models it keeps updating, arms only the strategies whose prediction clears its
uncertainty, and otherwise stands aside. **It is paper only: it never sends orders.**

Code: `backend/app/agent/core.py` (the agent, pre-registered rules), `backend/app/agent/service.py` (today's decisions,
what it learned, records, forward log), `frontend/agent.js`, API `GET /api/agent`, Copilot tool `get_agentic_trader`.

## How it decides (pre-registered 2026-11-30, before any result was seen)
- **State at the open, per market**: volatility percentile, daily trend, opening gap, yesterday's move, distance to the
  20-day average, a data release before the open (releases later in the session are not used: in the history they are
  detected from that minute's volume), a scheduled weekly report for that market (EIA petroleum for CL, EIA storage for
  NG, from the calendar rules), the earnings-season window, and each strategy's recent form (average R of its last 20
  and 60 trades).
- **Model**: one ridge regression per strategy of its trade result (R after micro costs; NG full size) on the state,
  with exponential forgetting (half-life 250 of that strategy's trades) and lambda 10. It is updated after every session
  with every strategy's result, so each decision uses only earlier sessions (tested in `tests/test_agent.py`).
- **Decision**: a strategy is armed when it has at least 100 earlier trades and its prediction minus 1 standard error is
  above 0. On each market the first armed strategy to fill is the day's trade (one per market per day). No armed
  strategy = stand aside.
- **Explanations** on the screen are the model's own numbers: each strategy's prediction and standard error, and the
  effect of each part of today's state (coefficient x today's value).

## Walk-forward result (2021-01-04 to 2026-11-27, out of sample)

| | Trades | Avg R after costs | Before costs | t | Most recent 30% |
|---|---|---|---|---|---|
| The agent | 874 | -0.017 | +0.026 | -0.5 | -0.047 |
| No market state (recent form only) | 555 | -0.024 | +0.001 | -0.5 | -0.013 |
| Arm every strategy (first fill per market) | 8,948 | -0.082 | -0.036 | -9.2 | -0.064 |

- **Verdict: none.** The agent loses slightly after costs out of sample, positive before costs. By year:
  2021 +0.058, 2022 -0.129, 2023 +0.010, 2024 -0.121, 2025 +0.065, 2026 -0.074.
- What adapting bought: it traded about 41% of market-days instead of every day and cut the average loss from -0.082R
  to -0.017R, mostly by learning to avoid the worst strategies. The market state added little (-0.017R vs -0.024R
  without it).
- It traded mostly opening-range breakouts (NQ 193, YM 107, ES 105, NG 59) and gap fills.
- **Robustness** (16 other settings, never used to choose): every variant that arms on z <= 1 is negative
  (-0.006R to -0.060R). The strictest (z = 2) take 35-194 trades, most in 2021, and are positive on average but with
  t <= 1.5 and almost no trades after 2022.
- Prop replay (Topstep 50K, best risk level): 15% pass. A fair coin flip with no costs, trading on the same share of
  days, passes about 33%: the agent's pass rate is below chance.

## Forward paper record
Starts with the session of 2026-12-01. After every session (the evening Databento update) the agent's armed strategies
and paper trade per market are logged once in `backend/data/agent/log.json` and never rewritten. Verdict after at
least 250 forward trades: **CONFIRMED** only if the average R after costs is above 0 with t >= 2.5, **REJECTED** if it
is at or below 0, otherwise **INCONCLUSIVE**; until then **COLLECTING**. A change of rules restarts the record.
The agent may only ever be considered for live orders after a CONFIRMED verdict, through the signal layout and
`status.live` (see CLAUDE.md), and the decision stays the trader's.
