# Project notes for Claude

Commodities and futures terminal for prop traders: FastAPI backend (`backend/app`), vanilla JS frontend (`frontend/`).
MVP markets: ES NQ YM GC CL NG (+ micros). Tests: `cd backend && python -m pytest -q`.

## Standards (keep for all new work)
- **Strategies and trade signals follow `docs/RESEARCH_STANDARD.md`**: exact rules, calibrated fills, costs, train/holdout
  with gates fixed in advance, prop-firm replay (pass/fail per risk level), honest reporting of failures.
- **Fills (2026-11-29)**: never skip ambiguous bars (resolve same-bar OCO triggers); a gate must pass under both the OHLC
  model and the strict worst case, otherwise validate on bars ~5x finer (1-minute) before shipping; products send live
  orders only while `status.live` (`app.chameleon.core.product_status`) is true. CHAMELEON and WIZARD are paused.
- **Research code** lives in `backend/app/lab/` (hourly engine, strategy library, study) and `backend/app/research/`.
  Add new strategies to `app/lab/strategies.py` (+ grid) and run them through `app/lab/study.py`; parameter optimisation
  goes through `app/lab/search.py` (pre-registered grid, walk-forward, SPA/PBO/deflated Sharpe on decidable variants).
- **Validated strategies ship in the CHAMELEON / WIZARD layout** (`backend/app/chameleon/`, `backend/app/wizard/product.py`,
  `frontend/chameleon.js`): orders + suggested size + hypothetical holdout backtest, method hidden, Premium-gated
  (`PREMIUM_SETUPS` in `backend/app/main.py`, `FEATURE_PATHS` / `VIEW_TIERS` in `backend/app/accounts/tiers.py`).
- **Dashboard layout**: dark terminal style; each screen is a `VIEWS.X` function with `.box` / `.sec` cards, `tile()` rows,
  `.tbl` tables and inline SVG charts; cards must not overflow on phones (checked at 390 px).
- Never ask users to paste API keys into chat: keys go in `.env` (local) or the environment's secrets.
- Proprietary research docs (`docs/CHAMELEON_INTERNAL.md`, `docs/PROP_BACKTEST.md`, `docs/DAYTRADE_LAB.md`) must not be published.
