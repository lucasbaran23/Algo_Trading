# CHAMELEON - internal research record (do not publish)

Generated 2026-11-29. Holdout 2025-12-18 to 2026-11-25.

## Production engine

First-hour breakout on compressed days, one parameter set for all six markets (app.research.propsim.CONFIGS), no FOMC-day trades, per-asset decay guard (walk-forward shrunk record > 0). Sizing = risk % of max drawdown chosen on 2025.

- 2025 (selection period): {'n': 807, 'avg_r': 0.17, 't': 4.91, 'pf': 1.48, 'win_pct': 56.9}
- Holdout: {'n': 821, 'avg_r': 0.119, 't': 3.7, 'pf': 1.34, 'win_pct': 55.9}
- Decay guard now: {'ES': {'active': True, 'asof': '2026-11-25'}, 'NQ': {'active': True, 'asof': '2026-11-25'}, 'YM': {'active': True, 'asof': '2026-11-25'}, 'GC': {'active': True, 'asof': '2026-11-25'}, 'CL': {'active': True, 'asof': '2026-11-25'}, 'NG': {'active': True, 'asof': '2026-11-25'}}

## Prop results (holdout)

### Topstep 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 21.7 | 0.0 | 78.3 | 47.0 |
| 10% | 48.9 | 0.0 | 51.1 | 47.0 |
| 12.5% | 47.1 | 18.6 | 34.4 | 37.0 |
| 15% | 71.5 | 16.7 | 11.8 | 31.0 |
| 20% | 80.5 | 19.5 | 0.0 | 18.0 |
| 25% | 57.5 | 42.5 | 0.0 | 14.0 |

At the recommended risk: net $18,434, max DD $3,158, worst day $-1,231, worst month $-604, PF 1.29, Sharpe 3.01

### Apex Trader Funding 50K - recommended 10% ($250) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 53.8 | 0.0 | 46.2 | 43.0 |
| 10% | 74.7 | 0.0 | 25.3 | 40.0 |
| 12.5% | 77.8 | 11.8 | 10.4 | 29.5 |
| 15% | 69.2 | 30.3 | 0.5 | 17.0 |
| 20% | 60.2 | 39.8 | 0.0 | 10.0 |
| 25% | 44.3 | 55.7 | 0.0 | 7.0 |

At the recommended risk: net $14,195, max DD $2,839, worst day $-1,043, worst month $-793, PF 1.29, Sharpe 2.85

### Take Profit Trader 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 21.7 | 0.0 | 78.3 | 47.0 |
| 10% | 55.2 | 0.0 | 44.8 | 46.0 |
| 12.5% | 53.8 | 19.0 | 27.1 | 37.0 |
| 15% | 71.5 | 16.7 | 11.8 | 30.0 |
| 20% | 77.4 | 22.6 | 0.0 | 18.0 |
| 25% | 53.4 | 46.6 | 0.0 | 13.0 |

At the recommended risk: net $18,746, max DD $3,245, worst day $-1,231, worst month $-635, PF 1.3, Sharpe 3.03

## Tested and not adopted: adaptive meta-selection

Six components (2 breakout variants, wide-range fade, intraday momentum, gap fade, noise-area momentum) x regime cells, monthly walk-forward selection with shrinkage. Every meta-setting was positive on the holdout, but none beat the production engine on prop pass/fail at equal risk (it trades more often with a smaller edge per trade; the wide-range fade loses everywhere).

| Meta-setting | 2025 avg R (t, n) | Holdout avg R (t, n) |
|---|---|---|
| `{'gran': 'comp', 'k': 30, 'theta': 0.1, 'hl': 120}` | 0.15 (4.52, 967) | 0.102 (2.8, 620) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.0, 'hl': None}` | 0.119 (4.26, 1275) | 0.076 (2.89, 1251) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.0, 'hl': None}` | 0.118 (4.25, 1275) | 0.076 (2.89, 1251) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.15, 'hl': None}` | 0.145 (4.21, 916) | 0.087 (1.98, 449) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.0, 'hl': 120}` | 0.115 (4.16, 1268) | 0.089 (3.43, 1234) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.1, 'hl': 120}` | 0.133 (4.15, 1030) | 0.119 (3.55, 711) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.0, 'hl': 120}` | 0.115 (4.14, 1268) | 0.089 (3.43, 1234) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.05, 'hl': None}` | 0.119 (4.12, 1216) | 0.075 (2.77, 1210) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.05, 'hl': 120}` | 0.119 (4.04, 1187) | 0.099 (3.36, 953) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.05, 'hl': None}` | 0.119 (4.02, 1160) | 0.074 (2.75, 1209) |
| `{'gran': 'comp', 'k': 10, 'theta': 0.15, 'hl': None}` | 0.134 (4.01, 963) | 0.095 (2.33, 506) |
| `{'gran': 'comp', 'k': 30, 'theta': 0.05, 'hl': 120}` | 0.119 (3.99, 1165) | 0.109 (3.61, 909) |