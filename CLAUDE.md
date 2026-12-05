# Project notes for Claude

Commodities and futures terminal for prop traders: FastAPI backend (`backend/app`), vanilla JS frontend (`frontend/`).
MVP markets: ES NQ YM GC CL NG (+ micros). Tests: `cd backend && python -m pytest -q`.

## Standards (keep for all new work)
- **Strategies and trade signals follow `docs/RESEARCH_STANDARD.md`**: exact rules, calibrated fills, costs, train/holdout
  with gates fixed in advance, prop-firm replay (pass/fail per risk level), honest reporting of failures.
- **Fills (2026-11-29)**: never skip ambiguous bars (resolve same-bar OCO triggers); a gate must pass under both the OHLC
  model and the strict worst case, otherwise validate on bars ~5x finer (1-minute) before shipping; products send live
  orders only while `status.live` (`app.chameleon.core.product_status`) is true. Compare prices on the tick grid in 64-bit
  (never float32: a touch exactly at the stop must count; see docs/INNOUT.md section 8). Market-store files are written
  atomically (`app.data.intraday.save_csv`), never with a plain `to_csv` over the live file. Research on continuous
  futures uses roll-adjusted prices (`app.lab.rolls.adjusted_m1`: Databento's `.v.0` switches contract at 00:00 UTC,
  mid-session; docs/INNOUT.md section 12), and on Databento's days only Databento bars are kept
  (`intraday.databento_only_on_its_days`). The old CHAMELEON / WIZARD signals failed revalidation and stay paused.
- **Data audit (2026-12-04)**: every bar consumer goes through `intraday.clean` (whole bars only, no prints inside the
  17:00-18:00 halt, prices on the tick grid). Research leaves out the sessions `audit.excluded_sessions` flags:
  - Databento's roll lag: the expiring contract stays in `.v.0` 1-3 sessions after the volume moved;
  - source gaps over 30 minutes;
  - thin days.

  Re-run `python -m app.data.audit` after any data change (docs/DATA_AUDIT.md). The liquid-roll splice
  (`rolls.fetch_next` / `rolls.liquid`) replaces the roll-lag exclusion once the owner approves its data purchase
  (about $7); never spend Databento credit without that approval.
- **CHAMELEON and WIZARD today are risk tools, not signals** (`backend/app/risk/`, `frontend/chameleon.js`):
  CHAMELEON = adaptive market playbook (daily regime, noise-based minimum stop, release lockouts, micro sizing);
  WIZARD = prop pass planner (Monte Carlo of the trader's own stats under the firm's rules). The ES/NQ research lead
  is only logged forward in `app/lab/shadow.py` (pre-registered verdict after 250 trades); never show it as a trade.
- **Signal Lab** (`backend/app/strategylab/`, `frontend/lab.js`, docs/SIGNAL_LAB.md): editable templates backtested on the
  real 1-minute history only (refuse simulated data), fills on 1-minute bars, probabilities with 95% ranges, the
  none/weak/promising/strong verdict (never call a setting proven without t >= 3 and a profitable held-out part),
  walk-forward ML, prop replay of real trades, exit optimiser on the earlier part only, portfolio of strategies with members chosen each year from earlier trades only, and the IN-N-OUT panel (the trader's TradingView 1-minute RSI + stdev script; docs/INNOUT.md: no tradeable edge, sub-tick effects) with the NG PROP PLAN preset (`backend/app/lab/ngplan.py`: frozen plan, forward paper record in `backend/data/innout/ng_plan_log.json` with a pre-registered verdict after 250 trades, WIZARD preset; paper only, never present it as a trade; changing the plan restarts the record). New templates go in
  `strategylab/templates.py` and must pass the no-look-ahead test in tests/test_strategylab.py.
- **Agentic Trader** (`backend/app/agent/`, `frontend/agent.js`, docs/AGENT.md): adaptive agent over the 48 Signal Lab
  strategies (pre-registered online ridge with forgetting, arms only when prediction - 1 SE > 0, otherwise stands aside);
  paper only, forward record in `backend/data/agent/log.json` with a pre-registered verdict after 250 trades; never
  present its decisions as trades. Changing its rules restarts the forward record.
- **Bracket planner** (`backend/app/risk/bracket.py`, `POST /api/prop/bracket`, `frontend/ticket.js`,
  docs/BRACKET_PLANNER.md): the PROP ticket's automatic stop, target and size for the trader's own limit or market order.
  - The picks: the stop is CHAMELEON's noise stop; the target is 2R, shorter late in the session; the size follows the
    account's rules.
  - The odds: the same order replayed at the same time of day on about a year of sessions, with distances scaled to
    each day's noise. Fills are on 1-minute bars in whole ticks, worst case inside a bar.
  - It is decision support: never present a target length as an edge.
  - Live adapters send entries only, so live orders with a bracket are refused.
- **Research code** lives in `backend/app/lab/` (hourly engine, strategy library, study) and `backend/app/research/`.
  Add new strategies to `app/lab/strategies.py` (+ grid) and run them through `app/lab/study.py`; parameter optimisation
  goes through `app/lab/search.py` (pre-registered grid, walk-forward, SPA/PBO/deflated Sharpe on decidable variants).
- **Documented premia (2026-12-04)**: PREMIA and PREMIA-2 (`app/lab/premia.py`, `app/lab/premia2.py`,
  docs/PREMIA.md, docs/PREMIA2.md) ran twelve literature strategies, pre-registered and committed before their runs,
  on the audited data. None passed. Never show them as trades, and never re-tune them on the same data. New
  documented rules go in a new pre-registered batch whose snooping statistics count every earlier trial.
- **A strategy that one day passes every gate ships in the signal layout** (`backend/app/chameleon/`, `backend/app/wizard/product.py`,
  `frontend/chameleon.js`): orders + suggested size + hypothetical holdout backtest, method hidden, Premium-gated
  (`PREMIUM_SETUPS` in `backend/app/main.py`, `FEATURE_PATHS` / `VIEW_TIERS` in `backend/app/accounts/tiers.py`).
- **Dashboard layout**: dark terminal style; each screen is a `VIEWS.X` function with `.box` / `.sec` cards, `tile()` rows,
  `.tbl` tables and inline SVG charts; cards must not overflow on phones (checked at 390 px).
- Never ask users to paste API keys into chat: keys go in `.env` (local) or the environment's secrets.
- Proprietary research docs (`docs/CHAMELEON_INTERNAL.md`, `docs/PROP_BACKTEST.md`, `docs/DAYTRADE_LAB.md`) must not be published.
