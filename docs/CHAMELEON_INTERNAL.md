# CHAMELEON - internal research record (do not publish)

Generated 2026-11-29. Holdout 2025-12-18 to 2026-11-25.

## Production engine

Per-asset first-hour breakout on compressed days (app.research.propsim.CONFIGS), no FOMC-day trades, per-asset decay guard (walk-forward shrunk record > 0). Sizing = risk % of max drawdown chosen on 2025.

- 2025 (selection period): {'n': 709, 'avg_r': 0.22, 't': 5.36, 'pf': 1.6, 'win_pct': 55.4}
- Holdout: {'n': 705, 'avg_r': 0.115, 't': 2.96, 'pf': 1.3, 'win_pct': 52.8}
- Decay guard now: {'ES': {'active': True, 'asof': '2026-11-25'}, 'NQ': {'active': True, 'asof': '2026-11-25'}, 'YM': {'active': True, 'asof': '2026-11-25'}, 'GC': {'active': True, 'asof': '2026-11-25'}, 'CL': {'active': True, 'asof': '2026-11-25'}, 'NG': {'active': True, 'asof': '2026-11-25'}}

## Prop results (holdout)

### Topstep 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 25.3 | 0.0 | 74.7 | 45.5 |
| 10% | 43.4 | 10.9 | 45.7 | 49.0 |
| 12.5% | 45.2 | 39.8 | 14.9 | 29.5 |
| 15% | 62.0 | 33.9 | 4.1 | 23.0 |
| 20% | 56.6 | 42.5 | 0.9 | 17.0 |
| 25% | 50.7 | 49.3 | 0.0 | 15.5 |

At the recommended risk: net $16,699, max DD $3,443, worst day $-1,231, worst month $-2,353, PF 1.28, Sharpe 2.6

### Apex Trader Funding 50K - recommended 12.5% ($312) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 50.2 | 11.3 | 38.5 | 43.0 |
| 10% | 45.7 | 39.4 | 14.9 | 28.0 |
| 12.5% | 66.5 | 32.6 | 0.9 | 21.0 |
| 15% | 70.6 | 29.4 | 0.0 | 16.0 |
| 20% | 49.8 | 50.2 | 0.0 | 11.0 |
| 25% | 45.7 | 54.3 | 0.0 | 7.0 |

At the recommended risk: net $18,268, max DD $3,691, worst day $-1,231, worst month $-2,739, PF 1.28, Sharpe 2.62

### Take Profit Trader 50K - recommended 15% ($300) per trade

| Risk | Pass % | Fail % | Open % | Days to pass |
|---|---|---|---|---|
| 7.5% | 25.3 | 0.0 | 74.7 | 45.5 |
| 10% | 43.0 | 10.4 | 46.6 | 47.0 |
| 12.5% | 45.2 | 39.8 | 14.9 | 29.0 |
| 15% | 63.3 | 33.5 | 3.2 | 22.0 |
| 20% | 56.6 | 42.1 | 1.4 | 16.0 |
| 25% | 52.0 | 48.0 | 0.0 | 15.0 |

At the recommended risk: net $17,044, max DD $3,406, worst day $-1,231, worst month $-2,397, PF 1.28, Sharpe 2.62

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