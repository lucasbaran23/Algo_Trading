# CHAMELEON - internal research record (do not publish)

Generated 2026-11-29. Holdout 2025-12-18 to 2026-11-25.

## Production engine

First-hour breakout on compressed days, one parameter set for all six markets (app.research.propsim.CONFIGS), no FOMC-day trades, per-asset decay guard (walk-forward shrunk record > 0). Sizing = risk % of max drawdown chosen on 2025.

- 2025 (selection period): {'n': 712, 'avg_r': -0.015, 't': -0.4, 'pf': 0.97, 'win_pct': 47.9}
- Holdout: {'n': 518, 'avg_r': -0.066, 't': -1.7, 'pf': 0.85, 'win_pct': 47.3}
- Decay guard now: {'ES': {'active': False, 'asof': '2026-11-25'}, 'NQ': {'active': True, 'asof': '2026-11-25'}, 'YM': {'active': False, 'asof': '2026-11-25'}, 'GC': {'active': False, 'asof': '2026-11-25'}, 'CL': {'active': False, 'asof': '2026-11-25'}, 'NG': {'active': True, 'asof': '2026-11-25'}}
- **Product status: PAUSED** - signals paused: the out-of-sample backtest no longer shows an edge (t -1.7, profit factor 0.85; the gate is t >= 2.0 and profit factor >= 1.15). The page shows the corrected results.

Revalidation 2026-11-29: the engine used to skip days on which both sides of the first-hour range broke inside the same hour. Those are whipsaw days (mostly full losses), so skipping them used hindsight. Counted with the bar-path rule, the edge disappears (unguarded holdout about -0.04R/trade). On the 2 months with 5-minute bars, the corrected hourly engine matches 5-minute truth within 0.003R/trade.

## Prop results (holdout)

### Topstep 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 0.0 | 4.1 | 95.9 | — |
| 10% | 0.0 | 20.8 | 79.2 | — |
| 12.5% | 0.0 | 76.9 | 23.1 | — |
| 15% | 0.0 | 89.1 | 10.9 | — |
| 20% | 1.8 | 96.4 | 1.8 | 28.5 |
| 25% | 6.8 | 92.3 | 0.9 | 22.0 |

At the recommended risk: net $-9,236, max DD $10,851, worst day $-992, worst month $-2,458, PF 0.79, Sharpe -2.08

### Apex Trader Funding 50K - recommended 15% ($375) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 0.0 | 0.0 | 100.0 | — |
| 10% | 0.0 | 56.6 | 43.4 | — |
| 12.5% | 0.0 | 79.6 | 20.4 | — |
| 15% | 0.0 | 95.0 | 5.0 | — |
| 20% | 7.2 | 91.9 | 0.9 | 21.5 |
| 25% | 7.2 | 91.9 | 0.9 | 8.0 |

At the recommended risk: net $-11,488, max DD $13,911, worst day $-1,290, worst month $-2,316, PF 0.82, Sharpe -1.77

### Take Profit Trader 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 0.0 | 4.1 | 95.9 | — |
| 10% | 0.0 | 20.8 | 79.2 | — |
| 12.5% | 0.0 | 76.9 | 23.1 | — |
| 15% | 0.0 | 89.1 | 10.9 | — |
| 20% | 1.8 | 96.4 | 1.8 | 28.5 |
| 25% | 6.8 | 92.3 | 0.9 | 22.0 |

At the recommended risk: net $-9,357, max DD $10,972, worst day $-992, worst month $-2,458, PF 0.79, Sharpe -2.1

## Tested and not adopted: adaptive meta-selection

Six components (2 breakout variants, wide-range fade, intraday momentum, gap fade, noise-area momentum) x regime cells, monthly walk-forward selection with shrinkage. Every meta-setting was positive on the holdout, but none beat the production engine on prop pass/fail at equal risk (it trades more often with a smaller edge per trade; the wide-range fade loses everywhere).

| Meta-setting | 2025 avg R (t, n) | Holdout avg R (t, n) |
|---|---|---|
| `{'gran': 'comp', 'k': 30, 'theta': 0.1, 'hl': None}` | 0.041 (0.7, 422) | -0.083 (-0.91, 61) |
| `{'gran': 'comp+or+vol', 'k': 30, 'theta': 0.1, 'hl': None}` | 0.035 (0.57, 359) | -0.08 (-1.57, 373) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.05, 'hl': None}` | 0.019 (0.52, 874) | -0.026 (-0.65, 420) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.0, 'hl': 120}` | 0.016 (0.52, 1133) | -0.002 (-0.05, 698) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.05, 'hl': 120}` | 0.019 (0.51, 827) | -0.002 (-0.05, 297) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.05, 'hl': 120}` | 0.02 (0.51, 790) | 0.01 (0.18, 211) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.15, 'hl': None}` | 0.089 (0.51, 92) | None (None, 0) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.0, 'hl': 120}` | 0.015 (0.49, 1133) | -0.002 (-0.05, 698) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.1, 'hl': None}` | 0.027 (0.49, 491) | 0.032 (0.47, 128) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.05, 'hl': None}` | 0.015 (0.42, 848) | -0.012 (-0.3, 393) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.15, 'hl': None}` | 0.046 (0.36, 151) | -0.35 (-2.23, 9) |
| `{'gran': 'comp+or+vol', 'k': 30, 'theta': 0.05, 'hl': None}` | 0.015 (0.36, 656) | -0.017 (-0.48, 725) |