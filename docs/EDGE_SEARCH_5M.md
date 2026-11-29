# Edge search on 5-minute bars, micro-contract costs (internal)

Generated 2026-11-29. 20,160 variants (every one counts as a trial), 5-minute bars (from Databento 1-minute) 2024-07-09 to 2026-11-27, six markets, one trade per market per day, FOMC days skipped, lab costs and fills. Protocol and gates were fixed before the run (module docstring of `app/lab/search5.py`).

## Result: NO EDGE FOUND

| Gate | Required | Result | Pass |
|---|---|---|---|
| G1 walk-forward out-of-sample | n >= 150, t >= 2.0, PF >= 1.15 | n 474, avg -0.0259R, t -0.49, PF 0.953 | False |
| G2 same trades, worst-case fills | avg R > 0 | -0.0351R (t -0.67) | False |
| G3 Hansen SPA over all trials | p <= 0.05 | p = 0.739 (reality check 0.789) | False |
| G4 probability of backtest overfitting | < 0.5 | 0.314 | True |
| G5 walk-forward periods positive | >= 60% | 43% | False |

## Walk-forward (selection on past data only, then traded on the next period)

| Out-of-sample period | Variant chosen on the past | Past: n, avg R, t, worst-case avg R | Out-of-sample avg R (t, n) | Worst case |
|---|---|---|---|---|
| 2025-04-28 to 2025-07-22 | `or60/stop/all/stop=d20/tp=proj/filter=calm [All six]` | 368, 0.2266, 3.19, 0.2108 | -0.0483 (-0.49, 139) | -0.0665 |
| 2025-07-23 to 2025-10-16 | `or5/stop/all/stop=d20/tp=proj/filter=wide [Indices]` | 316, 0.1732, 2.8, 0.1248 | -0.0107 (-0.1, 109) | -0.0276 |
| 2025-10-17 to 2026-01-14 | `pd/stop/early/stop=half/tp=r1/filter=wide [All six]` | 131, 0.1675, 2.55, 0.1369 | -0.1504 (-1.0, 30) | -0.1504 |
| 2026-01-15 to 2026-04-13 | `or5/stop/early/stop=d20/tp=proj/filter=wide [Indices]` | 512, 0.1369, 2.79, 0.0714 | 0.1488 (0.99, 67) | 0.1488 |
| 2026-04-14 to 2026-07-08 | `or5/stop/early/stop=d20/tp=proj/filter=wide [Indices]` | 579, 0.1383, 2.96, 0.0804 | -0.2141 (-2.03, 96) | -0.2141 |
| 2026-07-09 to 2026-10-02 | `on/fade/early/stop=struct/tp=r2/filter=wide [Indices]` | 123, 0.3888, 2.85, 0.364 | 0.4806 (1.26, 16) | 0.4806 |
| 2026-10-05 to 2026-11-27 | `on/fade/early/stop=struct/tp=r2/filter=wide [Indices]` | 139, 0.3994, 3.12, 0.3774 | 0.1786 (0.49, 17) | 0.1786 |

Re-simulated walk-forward trades (consistency check): {'n': 474, 'avg_r': -0.0259, 't': -0.49, 'pf': 0.953, 'win_pct': 44.7}

## Full-sample best variant (in-sample: chosen with hindsight over all trials)

`on/fade/early/stop=struct/tp=r2/filter=wide [Indices]`: {'n': 156, 'avg_r': 0.3753, 't': 3.12, 'pf': 1.676, 'win_pct': 50.0}; worst case {'n': 156, 'avg_r': 0.3557, 't': 2.95, 'pf': 1.632, 'win_pct': 49.4}.
Deflated Sharpe ratio 0.0027 (annualised Sharpe 1.86; the best of 20,158 pure-noise trials would be expected to reach a daily Sharpe of 0.2183). A DSR below 0.95 means the result is consistent with luck.

## Top in-sample variants (hindsight; for idea generation only)

| Variant | Daily Sharpe | Trades (n, avg R, t, PF) | Worst case avg R |
|---|---|---|---|
| `on/fade/early/stop=struct/tp=r2/filter=wide [Indices]` | 0.1171 | 156, 0.3753, 3.12, 1.676 | 0.3557 |
| `on/fade/early/stop=d10/tp=r2/filter=wide [Indices]` | 0.1016 | 156, 0.3261, 2.7, 1.569 | 0.3261 |
| `pd/stop/early/stop=d10/tp=r2/filter=turb [Commodities]` | 0.0987 | 196, 0.2548, 2.38, 1.425 | -0.1334 |
| `or30/stop/all/stop=d10/tp=proj/filter=counter [Indices]` | 0.0943 | 1152, 0.1691, 2.87, 1.232 | -0.2111 |
| `pd/retest/early/stop=half/tp=r1/filter=wide [All six]` | 0.0935 | 176, 0.1423, 2.56, 1.56 | 0.1423 |
| `or30/stop/early/stop=d10/tp=r1/filter=wide [Indices]` | 0.093 | 719, 0.1004, 2.71, 1.224 | -0.2731 |
| `pd/stop/all/stop=d10/tp=r2/filter=turb [Commodities]` | 0.0923 | 300, 0.1871, 2.22, 1.309 | -0.1678 |
| `or30/stop/all/stop=d10/tp=r1/filter=wide [Indices]` | 0.092 | 788, 0.0938, 2.65, 1.208 | -0.2675 |
| `on/fade/early/stop=d10/tp=r2/filter=wide [All six]` | 0.0902 | 345, 0.1879, 2.33, 1.298 | 0.179 |
| `pd/stop/early/stop=d20/tp=r1/filter=turb [Commodities]` | 0.0897 | 196, 0.1451, 2.19, 1.383 | 0.0728 |
| `pd/retest/early/stop=half/tp=r1/filter=wide [Commodities]` | 0.0897 | 86, 0.1826, 2.31, 1.77 | 0.1826 |
| `or5/stop/all/stop=d10/tp=proj/filter=wide [Indices]` | 0.0894 | 818, 0.1524, 2.58, 1.224 | -0.2633 |
| `or5/stop/early/stop=d10/tp=proj/filter=wide [Indices]` | 0.0888 | 815, 0.1516, 2.56, 1.222 | -0.2655 |
| `or30/stop/early/stop=d10/tp=proj/filter=counter [Indices]` | 0.0873 | 905, 0.1784, 2.64, 1.243 | -0.2322 |
| `pd/close/early/stop=half/tp=r3/filter=counter [Commodities]` | 0.0872 | 149, 0.1775, 2.17, 1.586 | 0.1775 |

## Prop replay of the walk-forward trades (a new evaluation every out-of-sample day, 60 days each)

**Topstep 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 2.4 |
| 7.5% | 0.0 | 7.5 | 92.5 | — | 0.0 | 12.1 |
| 10% | 0.3 | 30.3 | 69.4 | 7.0 | 0.3 | 28.1 |
| 12.5% | 9.8 | 39.1 | 51.2 | 39.5 | 3.4 | 44.4 |
| 15% | 12.1 | 44.7 | 43.2 | 36.0 | 7.0 | 53.3 |
| 20% | 28.3 | 53.5 | 18.3 | 38.5 | 13.1 | 66.3 |

**Apex Trader Funding 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 7.1 |
| 7.5% | 0.0 | 22.6 | 77.4 | — | 0.2 | 22.5 |
| 10% | 9.8 | 33.7 | 56.6 | 39.5 | 3.5 | 44.1 |
| 12.5% | 20.6 | 41.4 | 38.0 | 40.5 | 8.9 | 58.0 |
| 15% | 33.4 | 50.6 | 15.9 | 34.5 | 13.5 | 67.7 |
| 20% | 43.4 | 52.2 | 4.4 | 26.0 | 20.6 | 70.7 |

**Take Profit Trader 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 2.4 |
| 7.5% | 0.0 | 7.5 | 92.5 | — | 0.0 | 12.1 |
| 10% | 0.3 | 30.3 | 69.4 | 7.0 | 0.3 | 28.9 |
| 12.5% | 9.8 | 39.1 | 51.2 | 39.5 | 3.5 | 45.0 |
| 15% | 15.2 | 44.7 | 40.1 | 39.0 | 7.7 | 53.7 |
| 20% | 28.3 | 53.2 | 18.5 | 39.0 | 13.4 | 66.8 |

## Diagnostics (the gates are unchanged)

Robustness checks of the snooping tests:

- SPA on worst-case fills, all variants: p = 0.944
- SPA on the 15,756 decidable variants (OHLC minus worst case <= 0.02R/trade): p = 0.869; PBO 0.416


## Snooping statistics

- SPA: {'T': 3.153, 'variants': 20158, 'days': 599, 'bootstrap': 1000, 'p_spa_c': 0.739, 'p_reality_check': 0.789}
- PBO: {'pbo': 0.314, 'median_logit': 0.604, 'splits': 12870, 'blocks': 16}

## 1-minute re-check (same orders simulated on 1-minute bars)

Walk-forward out-of-sample trades on 1-minute bars: {'n': 474, 'avg_r': -0.0312, 't': -0.59, 'pf': 0.943, 'win_pct': 44.5}

| Variant | Pairs | 5-minute avg R (t) | 1-minute avg R (t) | 5-minute bias R (t) |
|---|---|---|---|---|
| `on/fade/early/stop=struct/tp=r2/filter=wide [Indices]` | 156 | 0.3753 (3.12) | 0.3753 (3.12) | 0.0 (0.0) |
| `on/fade/early/stop=d10/tp=r2/filter=wide [Indices]` | 156 | 0.3261 (2.7) | 0.3261 (2.7) | 0.0 (0.0) |
| `pd/stop/early/stop=d10/tp=r2/filter=turb [Commodities]` | 196 | 0.2548 (2.38) | 0.2542 (2.38) | 0.0006 (1.44) |
| `or60/stop/all/stop=d20/tp=proj/filter=calm [All six]` | 1452 | 0.0279 (0.82) | 0.026 (0.77) | 0.0019 (1.11) |
| `or5/stop/all/stop=d20/tp=proj/filter=wide [Indices]` | 818 | 0.0488 (1.26) | 0.0488 (1.26) | 0.0 (1.58) |
| `pd/stop/early/stop=half/tp=r1/filter=wide [All six]` | 265 | 0.086 (1.85) | 0.086 (1.85) | 0.0 (0.0) |
| `or5/stop/early/stop=d20/tp=proj/filter=wide [Indices]` | 815 | 0.049 (1.26) | 0.049 (1.26) | 0.0 (1.58) |
