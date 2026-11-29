# Project notes for Claude

Commodities and futures terminal for prop traders: FastAPI backend (`backend/app`), vanilla JS frontend (`frontend/`).
MVP markets: ES NQ YM GC CL NG (+ micros). Tests: `cd backend && python -m pytest -q`.

## Standards (keep for all new work)
- **Strategies and trade signals follow `docs/RESEARCH_STANDARD.md`**: exact rules, calibrated fills, costs, train/holdout
  with gates fixed in advance, prop-firm replay (pass/fail per risk level), honest reporting of failures.
- **Research code** lives in `backend/app/lab/` (hourly engine, strategy library, study) and `backend/app/research/`.
  Add new strategies to `app/lab/strategies.py` (+ grid) and run them through `app/lab/study.py`.
- **Validated strategies ship like CHAMELEON / WIZARD** (`backend/app/chameleon/`, `backend/app/wizard/product.py`,
  `frontend/chameleon.js`): orders + suggested size + hypothetical holdout backtest, method hidden, Premium-gated
  (`PREMIUM_SETUPS` in `backend/app/main.py`, `FEATURE_PATHS` / `VIEW_TIERS` in `backend/app/accounts/tiers.py`).
- **Dashboard layout**: dark terminal style; each screen is a `VIEWS.X` function with `.box` / `.sec` cards, `tile()` rows,
  `.tbl` tables and inline SVG charts; cards must not overflow on phones (checked at 390 px).
- Never ask users to paste API keys into chat: keys go in `.env` (local) or the environment's secrets.
- Proprietary research docs (`docs/CHAMELEON_INTERNAL.md`, `docs/PROP_BACKTEST.md`, `docs/DAYTRADE_LAB.md`) must not be published.
