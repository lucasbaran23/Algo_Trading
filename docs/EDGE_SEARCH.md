# Edge search: CHAMELEON / WIZARD variants with data-snooping control (internal)

Generated 2026-11-29. 13,440 variants (every one counts as a trial), hourly bars 2024-09-03 to 2026-11-25, six markets, one trade per market per day, FOMC days skipped, lab costs and fills. Protocol and gates were fixed before the run (module docstring of `app/lab/search.py`).

## Result: NO EDGE FOUND

| Gate | Required | Result | Pass |
|---|---|---|---|
| G1 walk-forward out-of-sample | n >= 150, t >= 2.0, PF >= 1.15 | n 188, avg 0.0137R, t 0.31, PF 1.059 | False |
| G2 same trades, worst-case fills | avg R > 0 | -0.0196R (t -0.44) | False |
| G3 Hansen SPA over all trials | p <= 0.05 | p = 0.018 (reality check 0.018) | True |
| G4 probability of backtest overfitting | < 0.5 | 0.044 | True |
| G5 walk-forward periods positive | >= 60% | 67% | True |

Note: G3 and G4 pass only when every variant is included. On the variants whose result does not depend on the order of prices inside an hourly bar, SPA gives p = 0.562: the passes come from the hourly fill bias, not from the market (see Diagnostics).

## Walk-forward (selection on past data only, then traded on the next period)

| Out-of-sample period | Variant chosen on the past | Past: n, avg R, t, worst-case avg R | Out-of-sample avg R (t, n) | Worst case |
|---|---|---|---|---|
| 2025-07-08 to 2025-10-02 | `on/stop/all/stop=atr2/tp=r1/filter=calm [Commodities]` | 150, 0.1942, 2.99, 0.0598 | 0.0135 (0.16, 82) | -0.0629 |
| 2025-10-03 to 2026-01-07 | `on/close/early/stop=half/tp=r1/filter=calm [Commodities]` | 164, 0.1762, 3.71, 0.1762 | -0.0135 (-0.09, 25) | -0.0135 |
| 2026-01-08 to 2026-04-13 | `on/close/early/stop=struct/tp=proj/filter=calm [Commodities]` | 189, 0.1014, 3.9, 0.1014 | 0.1281 (1.42, 14) | 0.1281 |
| 2026-04-14 to 2026-07-13 | `on/close/early/stop=struct/tp=proj/filter=calm [Commodities]` | 203, 0.1032, 4.13, 0.1032 | -0.0602 (-1.15, 31) | -0.0602 |
| 2026-07-14 to 2026-10-08 | `on/close/early/stop=struct/tp=proj/filter=calm [Commodities]` | 234, 0.0816, 3.55, 0.0816 | 0.0126 (0.18, 23) | 0.0126 |
| 2026-10-09 to 2026-11-25 | `on/close/early/stop=struct/tp=proj/filter=calm [Commodities]` | 257, 0.0754, 3.45, 0.0754 | 0.1223 (1.02, 13) | 0.1223 |

Re-simulated walk-forward trades (consistency check): {'n': 188, 'avg_r': 0.0137, 't': 0.31, 'pf': 1.059, 'win_pct': 51.6}

## Full-sample best variant (in-sample: chosen with hindsight over all trials)

`or1/stop/all/stop=half/tp=r1/filter=narrow [All six]`: {'n': 1475, 'avg_r': 0.1501, 't': 5.86, 'pf': 1.358, 'win_pct': 59.9}; worst case {'n': 1475, 'avg_r': -0.5567, 't': -24.55, 'pf': 0.297, 'win_pct': 25.1}.
Deflated Sharpe ratio 0.8531 (annualised Sharpe 3.6; the best of 13,438 pure-noise trials would be expected to reach a daily Sharpe of 0.1815). A DSR below 0.95 means the result is consistent with luck.

## Top in-sample variants (hindsight; for idea generation only)

| Variant | Daily Sharpe | Trades (n, avg R, t, PF) | Worst case avg R |
|---|---|---|---|
| `or1/stop/all/stop=half/tp=r1/filter=narrow [All six]` | 0.2269 | 1475, 0.1501, 5.86, 1.358 | -0.5567 |
| `or1/stop/early/stop=half/tp=r1/filter=narrow [All six]` | 0.226 | 1470, 0.1502, 5.85, 1.358 | -0.5577 |
| `or1/stop/early/stop=half/tp=r1/filter=trend [All six]` | 0.2 | 1961, 0.1145, 5.2, 1.268 | -0.5268 |
| `or1/stop/all/stop=half/tp=r1/filter=trend [All six]` | 0.1948 | 2076, 0.1069, 5.03, 1.252 | -0.521 |
| `or1/stop/early/stop=half/tp=r3/filter=narrow [All six]` | 0.187 | 1470, 0.2278, 5.07, 1.357 | -0.4666 |
| `or1/stop/all/stop=half/tp=r3/filter=narrow [All six]` | 0.186 | 1475, 0.226, 5.05, 1.355 | -0.4661 |
| `or1/stop/all/stop=half/tp=r2/filter=narrow [All six]` | 0.1851 | 1475, 0.1852, 4.94, 1.314 | -0.4869 |
| `or1/stop/all/stop=half/tp=proj/filter=narrow [All six]` | 0.1851 | 1475, 0.1852, 4.94, 1.314 | -0.4869 |
| `or1/stop/early/stop=half/tp=r2/filter=narrow [All six]` | 0.1833 | 1470, 0.184, 4.9, 1.311 | -0.4883 |
| `or1/stop/early/stop=half/tp=proj/filter=narrow [All six]` | 0.1833 | 1470, 0.184, 4.9, 1.311 | -0.4883 |
| `or1/stop/all/stop=half/tp=r1/filter=narrow [Commodities]` | 0.179 | 764, 0.146, 4.08, 1.345 | -0.5932 |
| `or1/stop/early/stop=half/tp=r1/filter=narrow [Commodities]` | 0.1783 | 762, 0.1456, 4.06, 1.343 | -0.5956 |
| `or1/stop/early/stop=half/tp=r1/filter=none [All six]` | 0.1778 | 3069, 0.0852, 4.82, 1.193 | -0.4457 |
| `or1/stop/all/stop=half/tp=r1/filter=none [All six]` | 0.1769 | 3105, 0.0841, 4.79, 1.191 | -0.4428 |
| `or1/stop/early/stop=half/tp=none/filter=narrow [All six]` | 0.1752 | 1470, 0.2783, 4.69, 1.42 | -0.4574 |

## Prop replay of the walk-forward trades (a new evaluation every out-of-sample day, 60 days each)

**Topstep 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.0 |
| 7.5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.8 |
| 10% | 0.0 | 0.0 | 100.0 | — | 0.0 | 2.9 |
| 12.5% | 0.0 | 5.6 | 94.4 | — | 0.1 | 5.0 |
| 15% | 0.0 | 0.0 | 100.0 | — | 0.3 | 7.8 |
| 20% | 0.0 | 6.8 | 93.2 | — | 1.1 | 10.2 |

**Apex Trader Funding 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.0 |
| 7.5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.0 |
| 10% | 0.0 | 0.0 | 100.0 | — | 0.1 | 4.7 |
| 12.5% | 0.0 | 0.0 | 100.0 | — | 0.4 | 7.9 |
| 15% | 0.0 | 6.8 | 93.2 | — | 0.9 | 9.1 |
| 20% | 0.0 | 11.8 | 88.2 | — | 1.6 | 14.9 |

**Take Profit Trader 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.0 |
| 7.5% | 0.0 | 0.0 | 100.0 | — | 0.0 | 0.8 |
| 10% | 0.0 | 0.0 | 100.0 | — | 0.0 | 2.9 |
| 12.5% | 0.0 | 5.6 | 94.4 | — | 0.1 | 5.0 |
| 15% | 0.0 | 0.0 | 100.0 | — | 0.3 | 7.8 |
| 20% | 0.0 | 6.8 | 93.2 | — | 1.1 | 11.2 |

## Diagnostics added after the first run (the gates are unchanged)

In the first run the SPA test passed. The top variants all had stops inside one hourly bar and lost heavily under the worst-case fill model, which suggests the 'significance' came from the hourly fill bias, not from the market. Checks:

- SPA on worst-case fills, all variants: p = 0.597
- SPA on the 9,358 decidable variants (OHLC minus worst case <= 0.02R/trade): p = 0.562; PBO 0.307

Paired 5-minute check (same orders on hourly and on 5-minute bars, last ~2 months only):

| Variant | Pairs | Hourly avg R | 5-minute avg R (t) | Hourly bias R (t) |
|---|---|---|---|---|
| `or1/stop/all/stop=half/tp=r1/filter=narrow [All six]` | 117 | 0.263 | 0.0743 (0.8) | 0.1888 (3.43) |
| `or1/stop/early/stop=half/tp=r1/filter=narrow [All six]` | 117 | 0.263 | 0.0743 (0.8) | 0.1888 (3.43) |
| `or1/stop/early/stop=half/tp=r1/filter=trend [All six]` | 141 | 0.2787 | 0.1798 (2.22) | 0.0989 (2.71) |
| `on/stop/all/stop=atr2/tp=r1/filter=calm [Commodities]` | 28 | -0.1647 | -0.2123 (-1.39) | 0.0476 (1.44) |
| `on/close/early/stop=half/tp=r1/filter=calm [Commodities]` | 13 | 0.1324 | 0.1324 (0.74) | 0.0 (0.0) |
| `on/close/early/stop=struct/tp=proj/filter=calm [Commodities]` | 13 | 0.1223 | 0.1223 (1.02) | 0.0 (0.0) |

## Snooping statistics

- SPA: {'T': 4.558, 'variants': 13438, 'days': 533, 'bootstrap': 1000, 'p_spa_c': 0.018, 'p_reality_check': 0.018}
- PBO: {'pbo': 0.044, 'median_logit': 4.82, 'splits': 12870, 'blocks': 16}
