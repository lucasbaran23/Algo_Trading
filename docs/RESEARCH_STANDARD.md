# Research and product standard

Every new strategy, and every trade signal shown in the terminal, follows this standard. It is the method that produced
CHAMELEON and WIZARD (`docs/DAYTRADE_LAB.md`).

## 1. Hypothesis first
- State the idea, its source (paper or well-known practitioner rule) and the market behaviour it exploits.
- Write it as an exact rule with few parameters (entry, stop, target, time exit, filters). Stops and targets are parameters.
- Use only information available at the decision time (no future bars, no smoothed / two-sided estimates).

## 2. Data and fills
- Markets: ES NQ YM GC CL NG (micros for sizing). Regular session, flat every day unless the strategy is explicitly swing.
- Bars: hourly (2+ years, Yahoo) or 1-5 minute (Databento backfill). Never validate on less than ~250 sessions.
- Fill model: intrabar OHLC path rule (calibrated on 5-minute data: right 79.5%); stress test with stop-first.
  Limit orders fill only if price trades through by one tick; targets are limits; stops and market orders pay 1 tick.
- Costs: $4.50 per round turn per full contract, $1.50 per micro, plus slippage as above. FOMC days skipped for intraday.

## 3. Train / holdout discipline
- Training = sessions before the split date; holdout = after. Parameters are chosen on training only.
- Gates are written down before the holdout is looked at:
  - single strategy: training t >= 2.5, profit factor >= 1.15, positive in most markets of its group;
  - weaker families combined as an ensemble: pooled t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive, >= 40% of the grid working.
- Prefer one parameter set for all markets (fewer parameters, more data); per-market tuning needs a reason.
- Holdout is evaluated once. Every result is reported, including failures. Anything chosen after seeing the holdout is said so.

## 4. Prop-firm evaluation
- Size each trade as a % of the firm's maximum drawdown (micros when a full contract is too big), capped by the contract limit.
- Replay the firm's rules (trailing EOD / intraday drawdown, daily loss limit, consistency, minimum days) in exit-time order.
- Start a new evaluation on every holdout day (60 trading days each): pass %, fail %, still open %, days to pass.
- Choose the risk level on training to maximise the pass rate; report the holdout at every risk level and a no-edge baseline.
- Report P&L, max drawdown, worst day, worst month, profit factor, and the daily correlation with existing strategies.

## 5. Product layout (CHAMELEON / WIZARD pattern)
- A validated strategy becomes a signal with: OCO or single orders (entry, stop, target, expiry), suggested risk per firm,
  and the hypothetical holdout backtest (per firm frontier, monthly P&L, per market), plus the CFTC 4.41-style disclaimer.
- Proprietary signals show orders and performance only: no method words in the signal text or the API payload, Premium
  gating on the API, websocket and signal stats. Internal research stays in `docs/` and `backend/data/`.
- Strategies that fail the holdout are not shown as signals; they stay in the research reports.

## 6. Re-running
`cd backend && python -m app.lab.study` (hourly lab), `python -m app.chameleon.core`, `python -m app.wizard.product`.
