# MVP plan: launch and first subscriptions

**MVP markets:** ES, NQ, YM (equity indices), GC (gold), CL (crude oil), NG (natural gas), plus their micros
(MES, MNQ, MYM, MGC, MCL, MNG).
**Goal:** a hosted product with Free / Pro / Premium plans, real data, and the first paying subscribers.
**Target timeline:** about 8–10 weeks. Owner: **You** (accounts, money, legal, marketing) or **Claude** (code, data, docs).

Legend: ✅ done · ⬜ to do

---

## Phase 0: run and verify (week 1)
| # | Task | Owner | Done when |
|---|---|---|---|
| 0.1 | ✅ Live data for NG; Index Desk for YM/ES/NQ; accounts, plans, Stripe code; Prop Copilot | Claude | in the repo |
| 0.2 | ⬜ `git pull`, `.env` with `DATA_MODE=live`, run locally (see README) | You | dashboard opens on real data |
| 0.3 | ⬜ Register free keys: EIA (https://www.eia.gov/opendata/register.php), Databento (https://databento.com/signup), Anthropic (https://console.anthropic.com) and add to `.env` | You | DATA SOURCES panel shows them LIVE |
| 0.4 | ⬜ First real Copilot conversation; send screenshots | You | Copilot answers with tool numbers |
| 0.5 | ⬜ Verify prop-firm templates (`backend/data/firms.json`) and the Dow member list (`backend/data/dow30.json`) against official sites | You | `verified: true` with dates |

## Phase 1: finish the product for the 6 markets (weeks 1–4)
| # | Task | Owner | Done when |
|---|---|---|---|
| 1.1 | ✅ **Focus mode**: MVP universe = ES, NQ, YM, GC, CL, NG + micros by default; other markets hidden or marked beta | Claude | monitor, tabs and signals show only the 6 |
| 1.2 | ✅ **Crude Oil Desk (CL)**: EIA weekly petroleum (crude, Cushing, gasoline, distillates, refinery runs, exports), API/EIA report calendar, real futures curve and spreads, crack spread, OPEC+ dates, seasonality | Claude | desk on real data, like the NG desk |
| 1.3 | ✅ **Gold Desk (GC)**: real yields (U.S. Treasury), dollar index, futures curve, COT, ETF flows proxy, seasonality, Fed calendar | Claude | desk on real data |
| 1.4 | ✅ **ES/NQ internals**: mega-cap contributions (NVDA, MSFT, AAPL, AMZN, META, GOOGL, AVGO, TSLA) like the Dow desk; breadth | Claude | "who's moving ES/NQ" panel |
| 1.5 | ✅ **Economic calendar** with real dates (CPI, NFP, FOMC, PCE, ISM, EIA, API, storage) feeding the Insider, signals and Copilot | Claude | events show on the right days |
| 1.6 | 🟡 **Validate signals on real history**: harness done (`python -m app.tools.validate`, report in `docs/VALIDATION.md`, `/api/validation`); baseline on 42–45 Yahoo sessions = 0 validated. **Needs your Databento key** to backfill 2–3 years per market, then re-run | Claude + You (Databento credit) | published stats per strategy |
| 1.7 | 🟡 **Copilot evaluation set**: 30 questions with expected tools in `backend/data/copilot_eval.json`, runner `python -m app.tools.copilot_eval --effort low,medium` (pass rate, cost per question, p50/p90 latency); Copilot now reports summed usage and $ cost per answer. **Needs your Anthropic key** to run (≈ a few dollars per effort level) | Claude + You (API key) | eval passes; cost per question measured |
| 1.8 | ✅ **Robustness**: error states, empty states, slow-source handling, mobile/tablet layout, page speed | Claude | clean on desktop and mobile |

## Phase 2: hosting, accounts and legal (weeks 3–6)
| # | Task | Owner | Done when |
|---|---|---|---|
| 2.1 | ⬜ **Password reset + email verification + transactional email** (Resend/Postmark) | Claude (You: email account) | reset works end to end |
| 2.2 | ⬜ Per-user notifications (Discord/Telegram/webhook per account) | Claude | each user sets their own channel |
| 2.3 | ⬜ Domain, VPS, deploy with `docker compose` (docs/DEPLOY.md), backups, uptime monitor, error tracking | You + Claude | https://yourdomain live |
| 2.4 | ⬜ Stripe: account, products (Pro, Premium), test then live keys, customer portal | You | test card subscribes and upgrades the plan |
| 2.5 | ⬜ **Data licensing decision** before charging: bring-your-own-data (users connect their broker/prop API) vs licensed redistribution (Databento/dxFeed); Open-Meteo commercial plan | You (Claude researches options) | written decision + contracts |
| 2.6 | ⬜ Legal: company (e.g. LLC), terms, privacy policy, risk disclaimer; futures-regulation (CTA) review of signals and Copilot wording | You (lawyer) | documents live on the site |
| 2.7 | ⬜ Product analytics (PostHog/Plausible) and a simple admin view (signups, plan mix, churn) | Claude | funnel visible |

## Phase 3: launch preparation (weeks 5–8)
| # | Task | Owner | Done when |
|---|---|---|---|
| 3.1 | ⬜ **Landing page**: value proposition for prop traders, screenshots, 60-second demo video, pricing, FAQ | Claude (page) + You (video) | page live |
| 3.2 | ⬜ **Onboarding**: pick your markets and your prop firm on first login; guided tour of the 3 key screens | Claude | new user reaches a risk plan in < 2 minutes |
| 3.3 | ⬜ **Launch pricing**: Free; Pro and Premium with a founding-member discount for the first 100 (e.g. 40% off for life) and a 7-day trial | You | prices in Stripe |
| 3.4 | ⬜ **Private beta**: 20–50 traders from Discord, Reddit (r/FuturesTrading, r/Daytrading), X; weekly feedback calls | You | 20 active beta users |
| 3.5 | ⬜ Community: Discord server with alert channels and a daily pre-market post | You | daily posts running |
| 3.6 | ⬜ Content engine: daily "who's moving the Dow", weekly storage/EIA breakdowns, prop-rule explainers (X, YouTube Shorts, TikTok) | You (Claude drafts) | 3–5 posts/week |

## Phase 4: launch and first subscriptions (weeks 8–10+)
| # | Task | Owner | Done when |
|---|---|---|---|
| 4.1 | ⬜ Public launch (Product Hunt, Reddit, X, Discord communities, trading forums) | You | launch day done |
| 4.2 | ⬜ Affiliate program (20–30% recurring) for trading creators | You | 3–5 affiliates signed |
| 4.3 | ⬜ Prop-firm partnership outreach (tool bundle or discount for their traders) | You | 2 conversations started |
| 4.4 | ⬜ Weekly metrics review and fixes | You + Claude | weekly |

### Targets for the first 60 days after launch
| Metric | Target |
|---|---|
| Free sign-ups | 500 |
| Free → paid conversion | 3–5% |
| Paying subscribers | 15–25 |
| Monthly churn | < 12% |
| Copilot cost per Premium user | < 25% of the Premium price |
