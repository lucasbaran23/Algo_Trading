# One strategy per market (internal)

Generated 2026-11-29. Databento history, July 2024 - November 2026. Micro contracts for ES NQ YM GC CL, whole contracts for NG. Protocol and gates fixed before the run (module docstring of `app/lab/search_mkt.py`).

**Index product:** none passes - 
**Commodity product:** none passes - 

| Market | Trials | Walk-forward OOS (n, avg R, t, PF) | Worst case | SPA p (needed <= 0.0083) | PBO | Periods + | Edge |
|---|---|---|---|---|---|---|---|
| ES | 7,614 | 191, -0.1688, -1.98, 0.729 | -0.1688 | 0.917 | 0.557 | 28% | no |
| NQ | 7,614 | 226, -0.0534, -0.69, 0.907 | -0.083 | 0.841 | 0.822 | 28% | no |
| YM | 7,614 | 117, 0.0605, 0.44, 1.094 | 0.0605 | 0.629 | 0.596 | 43% | no |
| GC | 7,614 | 165, -0.1053, -0.93, 0.839 | -0.1053 | 0.519 | 0.534 | 43% | no |
| CL | 7,614 | 164, -0.1911, -2.3, 0.658 | -0.2157 | 0.87 | 0.392 | 14% | no |
| NG | 7,614 | 214, -0.0918, -0.94, 0.843 | -0.1111 | 1.0 | 0.726 | 56% | no |

## ES

Rule the procedure would trade now: `[5m levels] or30/close/all/stop=d10/tp=r3/filter=counter`
Deflated Sharpe of the in-sample best: 0.0149 (best of 6,578 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-05-06 to 2025-08-06 | `[5m levels] or60/stop/all/stop=d20/tp=proj/filter=narrow` | 93, 0.2995, 2.77 | -0.2428 (-1.29, 29) |
| 2025-08-07 to 2025-10-31 | `[5m levels] or5/stop/early/stop=d20/tp=proj/filter=wide` | 113, 0.2236, 2.36 | -0.1028 (-0.58, 29) |
| 2025-11-03 to 2026-02-05 | `[5m levels] or60/stop/early/stop=d20/tp=proj/filter=counter` | 125, 0.2761, 2.15 | -0.2429 (-0.9, 28) |
| 2026-02-06 to 2026-05-05 | `[5m levels] or5/stop/early/stop=d20/tp=proj/filter=wide` | 179, 0.188, 2.49 | 0.2984 (1.07, 16) |
| 2026-05-06 to 2026-08-05 | `[5m levels] or5/stop/early/stop=d20/tp=proj/filter=wide` | 195, 0.1971, 2.71 | -0.0719 (-0.45, 38) |
| 2026-08-06 to 2026-10-30 | `[5m levels] or15/stop/all/stop=d20/tp=r3/filter=trend` | 381, 0.1901, 2.43 | -0.4737 (-2.63, 42) |
| 2026-11-02 to 2026-11-25 | `[5m levels] or30/close/all/stop=d10/tp=r3/filter=counter` | 344, 0.2121, 2.14 | 0.2705 (0.4, 9) |

Top in-sample (hindsight):

- `[5m levels] or60/stop/all/stop=d10/tp=r2/filter=turb`: {'n': 284, 'avg_r': 0.1986, 't': 2.28, 'pf': 1.33, 'win_pct': 43.7}
- `[5m levels] or30/close/all/stop=d10/tp=r2/filter=counter`: {'n': 353, 'avg_r': 0.1755, 't': 2.22, 'pf': 1.28, 'win_pct': 43.1}
- `[5m levels] or30/close/all/stop=d10/tp=r3/filter=counter`: {'n': 353, 'avg_r': 0.2136, 't': 2.18, 'pf': 1.302, 'win_pct': 35.1}
- `[5m levels] or15/stop/all/stop=d20/tp=r3/filter=trend`: {'n': 434, 'avg_r': 0.1596, 't': 2.17, 'pf': 1.276, 'win_pct': 41.0}
- `[5m levels] or15/close/early/stop=half/tp=r3/filter=narrow`: {'n': 258, 'avg_r': 0.2388, 't': 2.1, 'pf': 1.347, 'win_pct': 35.3}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 11.4 (no edge 0.0 / 1.2); 10% risk: pass 0.0 / fail 29.3 (no edge 0.7 / 9.9); 12.5% risk: pass 0.0 / fail 34.8 (no edge 2.4 / 25.5); 15% risk: pass 0.0 / fail 51.4 (no edge 3.8 / 33.9); 20% risk: pass 0.8 / fail 70.1 (no edge 12.0 / 53.8)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 13.3 (no edge 0.4 / 6.8); 10% risk: pass 0.0 / fail 31.0 (no edge 2.2 / 20.8); 12.5% risk: pass 0.0 / fail 37.0 (no edge 5.8 / 39.0); 15% risk: pass 0.0 / fail 62.5 (no edge 10.1 / 50.9); 20% risk: pass 4.6 / fail 78.8 (no edge 18.6 / 68.0)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 11.4 (no edge 0.0 / 1.2); 10% risk: pass 0.0 / fail 29.3 (no edge 0.7 / 9.9); 12.5% risk: pass 0.0 / fail 34.8 (no edge 2.4 / 25.5); 15% risk: pass 0.0 / fail 51.4 (no edge 3.8 / 33.9); 20% risk: pass 0.8 / fail 70.1 (no edge 12.0 / 53.8)

## NQ

Rule the procedure would trade now: `[5m levels] or60/stop/early/stop=d20/tp=r3/filter=wide`
Deflated Sharpe of the in-sample best: 0.1181 (best of 6,455 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-05-06 to 2025-08-06 | `[5m levels] or15/stop/early/stop=struct/tp=r3/filter=none` | 194, 0.3154, 2.78 | -0.0971 (-0.64, 57) |
| 2025-08-07 to 2025-10-31 | `[5m levels] or60/close/all/stop=d10/tp=r2/filter=trend` | 126, 0.3268, 2.54 | 0.0216 (0.09, 32) |
| 2025-11-03 to 2026-02-05 | `[5m levels] or15/close/all/stop=d10/tp=r1/filter=trend` | 209, 0.1897, 2.81 | -0.0262 (-0.14, 30) |
| 2026-02-06 to 2026-05-05 | `[5m levels] or5/retest/early/stop=struct/tp=r2/filter=counter` | 206, 0.2885, 2.85 | -0.1035 (-0.46, 31) |
| 2026-05-06 to 2026-08-05 | `[5m levels] or5/retest/all/stop=d10/tp=r1/filter=none` | 287, 0.1749, 3.01 | -0.0436 (-0.25, 35) |
| 2026-08-06 to 2026-10-30 | `[5m levels] or5/retest/all/stop=d10/tp=r1/filter=none` | 322, 0.1512, 2.74 | -0.1849 (-1.11, 36) |
| 2026-11-02 to 2026-11-25 | `[5m levels] or60/stop/early/stop=d20/tp=r3/filter=wide` | 177, 0.2709, 2.28 | 0.9903 (1.11, 5) |

Top in-sample (hindsight):

- `[5m levels] or5/stop/all/stop=d10/tp=r2/filter=wide`: {'n': 275, 'avg_r': 0.2317, 't': 2.59, 'pf': 1.388, 'win_pct': 42.2}
- `[5m levels] or5/stop/early/stop=d10/tp=r2/filter=wide`: {'n': 275, 'avg_r': 0.2317, 't': 2.59, 'pf': 1.388, 'win_pct': 42.2}
- `[5m levels] or60/stop/early/stop=d20/tp=r2/filter=wide`: {'n': 182, 'avg_r': 0.2545, 't': 2.48, 'pf': 1.487, 'win_pct': 46.2}
- `[5m levels] or60/stop/early/stop=d20/tp=r3/filter=wide`: {'n': 182, 'avg_r': 0.2907, 't': 2.46, 'pf': 1.527, 'win_pct': 42.3}
- `[5m levels] or5/stop/early/stop=d10/tp=proj/filter=wide`: {'n': 275, 'avg_r': 0.2367, 't': 2.4, 'pf': 1.376, 'win_pct': 38.9}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.8); 10% risk: pass 0.0 / fail 2.2 (no edge 0.0 / 9.2); 12.5% risk: pass 0.0 / fail 10.6 (no edge 2.0 / 17.6); 15% risk: pass 0.0 / fail 34.5 (no edge 4.6 / 29.3); 20% risk: pass 4.6 / fail 71.7 (no edge 15.2 / 46.8)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 5.4); 10% risk: pass 0.0 / fail 4.1 (no edge 2.0 / 15.7); 12.5% risk: pass 0.5 / fail 34.0 (no edge 6.2 / 26.2); 15% risk: pass 2.4 / fail 46.7 (no edge 12.1 / 42.9); 20% risk: pass 15.2 / fail 69.6 (no edge 19.4 / 59.6)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.8); 10% risk: pass 0.0 / fail 2.2 (no edge 0.0 / 9.2); 12.5% risk: pass 0.0 / fail 10.6 (no edge 2.0 / 17.6); 15% risk: pass 0.0 / fail 34.5 (no edge 4.6 / 29.3); 20% risk: pass 4.6 / fail 71.7 (no edge 15.2 / 46.8)

## YM

Rule the procedure would trade now: `[5m levels] on/fade/all/stop=half/tp=r2/filter=counter`
Deflated Sharpe of the in-sample best: 0.0496 (best of 6,469 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-05-06 to 2025-08-06 | `[5m levels] or15/retest/all/stop=d10/tp=proj/filter=trend` | 108, 0.3726, 1.9 | -0.0825 (-0.32, 33) |
| 2025-08-07 to 2025-10-31 | `[5m levels] or15/retest/early/stop=d10/tp=r3/filter=trend` | 96, 0.4142, 2.1 | -0.0833 (-0.21, 20) |
| 2025-11-03 to 2026-02-05 | `[5m levels] or15/close/early/stop=d20/tp=r2/filter=calm` | 119, 0.2817, 2.13 | 0.3707 (1.33, 25) |
| 2026-02-06 to 2026-05-05 | `[5m levels] or15/close/early/stop=d20/tp=r2/filter=calm` | 144, 0.2972, 2.5 | -1.0316 (-2885.58, 3) |
| 2026-05-06 to 2026-08-05 | `[5m levels] or15/close/early/stop=d20/tp=r2/filter=calm` | 147, 0.2701, 2.3 | 0.1404 (0.43, 20) |
| 2026-08-06 to 2026-10-30 | `[5m levels] on/fade/all/stop=half/tp=r2/filter=counter` | 103, 0.3278, 2.44 | 0.1273 (0.33, 14) |
| 2026-11-02 to 2026-11-25 | `[5m levels] on/fade/all/stop=half/tp=r2/filter=counter` | 117, 0.3038, 2.4 | None (None, 2) |

Top in-sample (hindsight):

- `[5m levels] or30/stop/early/stop=d10/tp=proj/filter=wide`: {'n': 223, 'avg_r': 0.4903, 't': 2.9, 'pf': 1.659, 'win_pct': 30.9}
- `[5m levels] or30/stop/early/stop=d10/tp=r3/filter=wide`: {'n': 223, 'avg_r': 0.3548, 't': 2.77, 'pf': 1.517, 'win_pct': 36.3}
- `[5m levels] or30/stop/early/stop=d10/tp=r2/filter=wide`: {'n': 223, 'avg_r': 0.2515, 't': 2.51, 'pf': 1.418, 'win_pct': 44.4}
- `[5m levels] or30/stop/all/stop=d10/tp=proj/filter=wide`: {'n': 266, 'avg_r': 0.3646, 't': 2.45, 'pf': 1.483, 'win_pct': 29.3}
- `[5m levels] on/fade/all/stop=half/tp=r2/filter=counter`: {'n': 119, 'avg_r': 0.3046, 't': 2.42, 'pf': 1.626, 'win_pct': 48.7}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 3.8); 10% risk: pass 0.0 / fail 9.0 (no edge 1.1 / 12.3); 12.5% risk: pass 1.6 / fail 14.9 (no edge 5.1 / 23.6); 15% risk: pass 4.1 / fail 18.8 (no edge 10.3 / 35.1); 20% risk: pass 13.3 / fail 27.2 (no edge 16.1 / 46.9)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.6); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.5 / 8.2); 10% risk: pass 1.6 / fail 10.3 (no edge 5.1 / 22.1); 12.5% risk: pass 6.5 / fail 16.8 (no edge 11.9 / 35.7); 15% risk: pass 11.1 / fail 20.9 (no edge 14.0 / 51.5); 20% risk: pass 22.0 / fail 54.3 (no edge 18.5 / 60.6)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 3.8); 10% risk: pass 0.0 / fail 9.0 (no edge 1.1 / 12.3); 12.5% risk: pass 1.6 / fail 14.9 (no edge 5.1 / 23.6); 15% risk: pass 4.1 / fail 18.8 (no edge 10.3 / 35.1); 20% risk: pass 13.3 / fail 27.2 (no edge 16.0 / 47.0)

## GC

Rule the procedure would trade now: `[5m levels] on/fade/all/stop=d10/tp=r1/filter=wide`
Deflated Sharpe of the in-sample best: 0.0689 (best of 6,586 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-04-22 to 2025-07-14 | `[5m levels] or30/close/early/stop=half/tp=r2/filter=narrow` | 83, 0.3384, 2.1 | -0.2691 (-1.2, 35) |
| 2025-07-15 to 2025-10-06 | `[5m levels] or15/close/early/stop=d10/tp=r1/filter=calm` | 91, 0.2437, 2.42 | -0.1545 (-0.87, 33) |
| 2025-10-07 to 2025-12-30 | `[5m levels] or30/stop/early/stop=d20/tp=r2/filter=trend` | 179, 0.2564, 2.64 | -0.2831 (-1.5, 38) |
| 2025-12-31 to 2026-03-25 | `[5m levels] or5/close/all/stop=d10/tp=none/filter=wide` | 179, 0.7322, 2.69 | 0.2211 (0.47, 28) |
| 2026-03-26 to 2026-06-18 | `[5m levels] on/fade/all/stop=d10/tp=r1/filter=wide` | 88, 0.2872, 2.87 | 0.0884 (0.34, 14) |
| 2026-06-19 to 2026-09-10 | `[5m levels] on/fade/all/stop=d10/tp=r1/filter=wide` | 102, 0.2599, 2.79 | 0.0819 (0.23, 9) |
| 2026-09-11 to 2026-11-27 | `[5m levels] on/fade/all/stop=d10/tp=r1/filter=wide` | 111, 0.2455, 2.73 | -0.0337 (-0.09, 8) |

Top in-sample (hindsight):

- `[5m levels] or5/stop/all/stop=half/tp=r3/filter=trend`: {'n': 537, 'avg_r': 0.2142, 't': 2.59, 'pf': 1.281, 'win_pct': 34.3}
- `[5m levels] on/fade/all/stop=d10/tp=r1/filter=wide`: {'n': 119, 'avg_r': 0.2267, 't': 2.59, 'pf': 1.613, 'win_pct': 63.9}
- `[5m levels] or5/close/early/stop=d20/tp=proj/filter=wide`: {'n': 290, 'avg_r': 0.1049, 't': 2.53, 'pf': 1.381, 'win_pct': 73.1}
- `[5m levels] or30/close/early/stop=half/tp=r1/filter=trend`: {'n': 300, 'avg_r': 0.1369, 't': 2.41, 'pf': 1.323, 'win_pct': 59.3}
- `[5m levels] or5/close/all/stop=d20/tp=proj/filter=wide`: {'n': 297, 'avg_r': 0.0983, 't': 2.39, 'pf': 1.353, 'win_pct': 72.4}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 1.5); 10% risk: pass 0.0 / fail 6.7 (no edge 0.1 / 12.2); 12.5% risk: pass 0.0 / fail 15.0 (no edge 0.6 / 26.6); 15% risk: pass 0.0 / fail 31.3 (no edge 2.2 / 34.3); 20% risk: pass 0.0 / fail 45.1 (no edge 6.4 / 41.9)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.7 (no edge 0.0 / 14.2); 10% risk: pass 0.0 / fail 7.4 (no edge 1.4 / 26.2); 12.5% risk: pass 0.0 / fail 26.6 (no edge 5.4 / 37.8); 15% risk: pass 0.7 / fail 49.8 (no edge 8.7 / 43.6); 20% risk: pass 6.2 / fail 50.7 (no edge 12.5 / 49.8)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 1.5); 10% risk: pass 0.0 / fail 6.7 (no edge 0.1 / 12.2); 12.5% risk: pass 0.0 / fail 15.0 (no edge 0.6 / 26.6); 15% risk: pass 0.0 / fail 31.3 (no edge 2.2 / 34.3); 20% risk: pass 0.0 / fail 45.1 (no edge 6.4 / 41.9)

## CL

Rule the procedure would trade now: `[5m levels] pd/close/all/stop=half/tp=r1/filter=none`
Deflated Sharpe of the in-sample best: 0.0018 (best of 6,262 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-04-17 to 2025-07-14 | `[5m levels] on/stop/all/stop=d20/tp=r1/filter=none` | 97, 0.2126, 2.29 | -0.0524 (-0.29, 27) |
| 2025-07-15 to 2025-10-06 | `[5m levels] or15/fade/all/stop=d10/tp=proj/filter=narrow` | 113, 0.2279, 2.6 | -0.6404 (-2.95, 17) |
| 2025-10-07 to 2025-12-30 | `[5m levels] pd/close/all/stop=struct/tp=r2/filter=none` | 93, 0.0975, 2.1 | 0.0532 (0.47, 15) |
| 2025-12-31 to 2026-03-25 | `[5m levels] or60/fade/all/stop=half/tp=r3/filter=turb` | 170, 0.271, 2.23 | -0.1789 (-0.9, 42) |
| 2026-03-26 to 2026-06-18 | `[5m levels] pd/close/all/stop=half/tp=none/filter=none` | 122, 0.1384, 1.91 | -0.0341 (-0.2, 13) |
| 2026-06-23 to 2026-09-16 | `[5m levels] or60/fade/early/stop=half/tp=r3/filter=turb` | 217, 0.2077, 1.96 | -0.2738 (-1.27, 36) |
| 2026-09-17 to 2026-11-27 | `[5m levels] pd/close/all/stop=half/tp=r1/filter=none` | 149, 0.118, 2.18 | -0.1443 (-0.62, 14) |

Top in-sample (hindsight):

- `[5m levels] pd/close/early/stop=half/tp=r1/filter=none`: {'n': 83, 'avg_r': 0.1814, 't': 2.24, 'pf': 1.744, 'win_pct': 62.7}
- `[5m levels] pd/stop/all/stop=d10/tp=r2/filter=turb`: {'n': 116, 'avg_r': 0.2909, 't': 2.12, 'pf': 1.509, 'win_pct': 48.3}
- `[5m levels] pd/stop/early/stop=d10/tp=r2/filter=turb`: {'n': 70, 'avg_r': 0.3793, 't': 2.09, 'pf': 1.682, 'win_pct': 50.0}
- `[5m levels] pd/close/early/stop=d20/tp=r2/filter=none`: {'n': 83, 'avg_r': 0.2744, 't': 2.03, 'pf': 1.633, 'win_pct': 55.4}
- `[5m levels] pd/close/early/stop=d20/tp=r3/filter=none`: {'n': 83, 'avg_r': 0.2977, 't': 2.03, 'pf': 1.681, 'win_pct': 54.2}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 1.1); 10% risk: pass 0.0 / fail 13.9 (no edge 0.0 / 7.9); 12.5% risk: pass 0.0 / fail 36.8 (no edge 1.1 / 15.1); 15% risk: pass 0.0 / fail 43.3 (no edge 2.4 / 21.6); 20% risk: pass 0.0 / fail 60.2 (no edge 6.2 / 31.6)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 11.2 (no edge 0.0 / 4.3); 10% risk: pass 0.0 / fail 25.1 (no edge 1.1 / 13.5); 12.5% risk: pass 0.0 / fail 43.0 (no edge 2.7 / 20.9); 15% risk: pass 0.0 / fail 52.2 (no edge 5.7 / 29.8); 20% risk: pass 3.2 / fail 69.9 (no edge 10.9 / 44.1)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 1.1); 10% risk: pass 0.0 / fail 13.9 (no edge 0.0 / 7.9); 12.5% risk: pass 0.0 / fail 36.8 (no edge 1.1 / 15.1); 15% risk: pass 0.0 / fail 43.3 (no edge 2.4 / 21.6); 20% risk: pass 0.0 / fail 60.2 (no edge 6.2 / 31.6)

## NG

Rule the procedure would trade now: `[noise-area momentum] {'mult': 1.5, 'every': 30, 'stop': 'band', 'exit': 'checkpoint', 'reentry': False}`
Deflated Sharpe of the in-sample best: 0.0008 (best of 6,530 trials).

| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |
|---|---|---|---|
| 2025-04-17 to 2025-07-14 | `[5m levels] or5/retest/early/stop=d20/tp=r3/filter=none` | 175, 0.2616, 2.26 | 0.0044 (0.02, 44) |
| 2025-07-15 to 2025-10-06 | `[5m levels] or15/stop/early/stop=struct/tp=r3/filter=counter` | 167, 0.3306, 2.51 | -0.4091 (-1.96, 33) |
| 2025-10-07 to 2025-12-30 | `[5m levels] or60/stop/early/stop=half/tp=r1/filter=narrow` | 100, 0.1908, 1.93 | 0.1349 (0.7, 28) |
| 2025-12-31 to 2026-03-25 | `[5m levels] or5/close/early/stop=d20/tp=r3/filter=narrow` | 152, 0.2982, 2.21 | -0.3147 (-1.95, 46) |
| 2026-03-26 to 2026-06-18 | `[noise-area momentum] {'mult': 1.5, 'every': 30, 'stop': 'band', 'exit': 'checkpoint', 'reentry': False}` | 155, 0.3259, 1.67 | 0.3707 (0.75, 23) |
| 2026-06-23 to 2026-09-16 | `[noise-area momentum] {'mult': 1.5, 'every': 30, 'stop': 'band', 'exit': 'checkpoint', 'reentry': False}` | 178, 0.3317, 1.83 | -0.2844 (-1.14, 20) |
| 2026-09-17 to 2026-11-27 | `[noise-area momentum] {'mult': 1.5, 'every': 30, 'stop': 'band', 'exit': 'checkpoint', 'reentry': False}` | 198, 0.2694, 1.63 | 0.0757 (0.21, 20) |

Top in-sample (hindsight):

- `[5m levels] or30/fade/early/stop=struct/tp=none/filter=trend`: {'n': 247, 'avg_r': 0.4138, 't': 1.9, 'pf': 1.472, 'win_pct': 26.7}
- `[5m levels] or30/fade/all/stop=struct/tp=none/filter=trend`: {'n': 371, 'avg_r': 0.3025, 't': 1.86, 'pf': 1.349, 'win_pct': 26.7}
- `[5m levels] or15/stop/all/stop=d20/tp=r3/filter=trend`: {'n': 458, 'avg_r': 0.1167, 't': 1.72, 'pf': 1.213, 'win_pct': 42.1}
- `[5m levels] or30/fade/early/stop=d10/tp=none/filter=trend`: {'n': 247, 'avg_r': 0.3084, 't': 1.68, 'pf': 1.378, 'win_pct': 28.3}
- `[5m levels] or60/stop/all/stop=d20/tp=r1/filter=trend`: {'n': 367, 'avg_r': 0.0799, 't': 1.64, 'pf': 1.196, 'win_pct': 56.7}

Prop replay of the walk-forward trades (single market, firm's full contract limit):

**Topstep 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 10% risk: pass 0.0 / fail 2.0 (no edge 0.0 / 2.2); 12.5% risk: pass 0.0 / fail 14.4 (no edge 0.0 / 3.4); 15% risk: pass 0.0 / fail 30.8 (no edge 0.0 / 14.6); 20% risk: pass 0.5 / fail 49.3 (no edge 5.5 / 43.0)
**Apex Trader Funding 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.5 (no edge 0.0 / 1.7); 10% risk: pass 0.0 / fail 11.2 (no edge 0.0 / 3.0); 12.5% risk: pass 0.0 / fail 29.6 (no edge 0.4 / 15.7); 15% risk: pass 15.4 / fail 43.8 (no edge 10.4 / 43.8); 20% risk: pass 18.4 / fail 64.7 (no edge 8.5 / 73.8)
**Take Profit Trader 50K**: 5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 7.5% risk: pass 0.0 / fail 0.0 (no edge 0.0 / 0.0); 10% risk: pass 0.0 / fail 2.0 (no edge 0.0 / 2.2); 12.5% risk: pass 0.0 / fail 14.4 (no edge 0.0 / 3.4); 15% risk: pass 0.0 / fail 30.8 (no edge 0.0 / 14.6); 20% risk: pass 0.5 / fail 49.3 (no edge 5.5 / 43.0)
