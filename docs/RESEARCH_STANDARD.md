# Research and product standard

Every new strategy, and every trade signal shown in the terminal, follows this standard (results: `docs/DAYTRADE_LAB.md`).
Revised 2026-11-29 after a revalidation found that two simulator faults had inflated CHAMELEON and WIZARD. Both products
are now paused (section 5); the rules marked **(2026-11-29)** exist to stop that from happening again.

## 1. Hypothesis first
- State the idea, its source (paper or well-known practitioner rule) and the market behaviour it exploits.
- Write it as an exact rule with few parameters (entry, stop, target, time exit, filters). Stops and targets are parameters.
- Use only information available at the decision time (no future bars, no smoothed / two-sided estimates).

## 2. Data and fills
- Markets: ES NQ YM GC CL NG (micros for sizing). Regular session, flat every day unless the strategy is explicitly swing.
- Bars: hourly (2+ years, Yahoo) or 1-5 minute (Databento backfill). Never validate on less than ~250 sessions.
- Fill model: intrabar OHLC path rule (calibrated on 5-minute data: right 79.5%); stress test with the strict worst case
  (stop assumed whenever it lies inside the fill bar). Limit orders fill only if price trades through by one tick; targets
  are limits; stops and market orders pay 1 tick. A bar that opens beyond a resting stop fills it at the open, and beyond a
  resting target fills it at the target.
- **(2026-11-29) Never skip a day because the bar data is ambiguous.** When both legs of an OCO pair trigger inside one bar,
  resolve it: bar-path rule in the primary model, the worse leg in the worst case. Skipping these days removes whipsaws
  (mostly full losses) with hindsight. That alone turned a ~0R opening-range breakout into +0.15R/trade.
- **(2026-11-29) Bar size must fit the stop.** A gate has to pass under both the OHLC model and the strict worst case. If it
  passes only under the OHLC model, the stop sits inside one bar and the bar data cannot decide it. Validate it on bars at
  least ~5x finer (1-minute for stops inside an hourly bar), over 250+ sessions, before it is locked or published.
- **(2026-11-29) Measure the bias before publishing hourly numbers.** Run the same orders on hourly and 5-minute bars (paired by
  day) and report the paired difference. Publish only figures whose paired bias is not significant, or bias-corrected figures
  labelled as such.
- Costs: $4.50 per round turn per full contract, $1.50 per micro, plus slippage as above. FOMC days skipped for intraday.

## 3. Train / holdout discipline
- Training = sessions before the split date; holdout = after. Parameters are chosen on training only.
- Gates are written down before the holdout is looked at:
  - single strategy: training t >= 2.5, profit factor >= 1.15, positive in most markets of its group;
  - weaker families combined as an ensemble: pooled t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive, >= 40% of the grid working.
- Prefer one parameter set for all markets (fewer parameters, more data); per-market tuning needs a reason.
- Holdout is evaluated once. Every result is reported, including failures. Anything chosen after seeing the holdout is said so.
- **(2026-11-29) Optimising = searching many variants: test the procedure, not the winner.** Use `app/lab/search.py`:
  pre-register the variant grid and the gates in the module docstring, count every variant as a trial, run a walk-forward
  of the selection procedure (choose on past data only, trade the next period), and run Hansen's SPA test, the
  probability of backtest overfitting (CSCV) and the deflated Sharpe ratio over all trials.
- **(2026-11-29) Snooping tests only count on decidable variants.** Run SPA / PBO on worst-case fills or on variants whose
  OHLC and worst-case results agree. A stable fill bias looks exactly like a persistent edge to these tests: in the first
  search, SPA gave p = 0.018 on all variants, but p = 0.56 on the decidable ones.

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
- **(2026-11-29) Product gate.** Each product's public study carries `status.live`. Live orders are sent only while the
  corrected holdout has t >= 2.0, profit factor >= 1.15 and 100+ trades, and no open validation is pending
  (`app.chameleon.core.product_status`). Otherwise the page stays up with a PAUSED banner and the corrected figures.
  Re-run the product studies after any simulator change.

## 5b. Where the research ended (2026-11-30)
About 50,000 rule variants (hourly, 1-30 minute charts, per market, scheduled releases) and an adaptive machine-learning
model on 7.4 years of Databento 1-minute data found no rule that beats micro costs reliably (docs/EDGE_SEARCH*.md,
docs/MARKET_STRATEGIES.md, docs/EVENT_STUDY.md, docs/ML_STUDY.md). CHAMELEON and WIZARD were therefore rebuilt as risk
tools that use what the research did measure (daily regime, noise, release behaviour, sizing math). The best lead is
logged forward in `app/lab/shadow.py`; it may only become a signal if its pre-registered verdict is CONFIRMED and it then
passes this standard's gates.

2026-12-04: after a full data audit (docs/DATA_AUDIT.md), twelve documented, prop-compatible strategies from the
literature were pre-registered and run once:
- overnight drift, with and without the closing-selling filter;
- noise-area intraday momentum, on the indices and on the commodities;
- last-half-hour momentum;
- the gold overnight and day sessions;
- time-series momentum;
- turn of the month;
- FOMC-cycle weeks;
- daily index reversal;
- a no-selection portfolio of all of them.

None passed (docs/PREMIA.md, docs/PREMIA2.md); Hansen's SPA over the twelve gives p = 0.11. Costs (about 0.015-0.02
R per round trip) and the daily flat rule remove what the published effects still earn. Do not re-test these rules
with new parameters on the same data: a variant needs a forward record.

## 6. Re-running
`cd backend && python -m app.lab.study` (hourly lab), `python -m app.lab.study5` (5-minute lab; needs 250+ sessions of 1-minute
history), `python -m app.lab.search5`, `python -m app.lab.search_tf`, `python -m app.lab.search_mkt`, `python -m app.lab.events`,
`python -m app.lab.ml`, `python -m app.lab.shadow` (forward log), `python -m app.data.audit` (data audit),
`python -m app.lab.premia` and `python -m app.lab.premia2` (documented premia; `--report` rewrites the docs only), and for the retired signals `python -m app.chameleon.core`,
`python -m app.wizard.product`.
