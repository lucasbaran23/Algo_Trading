# Scheduled-event study (1-minute bars, micro costs)

Generated 2026-11-29. 2024-07-08 to 2026-11-27. Events: EIA crude inventories (CL) 125, EIA natural gas storage (NG) 125, CPI (indices + gold) 28, Payrolls (indices + gold) 27, FOMC statement (indices + gold) 19.
Protocol and gates fixed before the run (module docstring of `app/lab/events.py`). Unit: R at micro costs, with 1 extra tick of slippage on every entry and stop exit.

## Result: NO EDGE FOUND

Family-wide Hansen SPA over all 91 variants (event-level R): p = 0.994 (needed <= 0.05). Variants passing every per-variant gate: 0.

Schedule check: share of releases whose release minute traded >= 3x a normal day's volume at that minute, and the median volume jump from the minute before (a jump at exactly T confirms the dates and the minute alignment): eia_crude 48.4% of 122 (jump x3.9), eia_gas 93.4% of 122 (jump x9.2), cpi 100.0% of 27 (jump x11.3), nfp 92.6% of 27 (jump x10.3), fomc 42.1% of 19 (jump x6.0)

Data note: on 3-5% of days per market (mostly holidays, plus a few roll days) Databento's most-traded-contract series is thin; they are included.

## Every variant (sorted by event-level t)

| Variant | Events | Trades | Avg R | Event t | PF | Win % | Worst-case avg R | Before cut (avg, t) | After cut (avg, t) | Pass |
|---|---|---|---|---|---|---|---|---|---|---|
| FOMC statement (indices + gold): cont, react 5m, hold 60m | 19 | 74 | 0.459 | 0.78 | 1.497 | 24.3 | 0.459 | 0.3406, 0.54 | 0.5214, 0.53 | — |
| FOMC statement (indices + gold): cont, react 1m, hold 120m | 19 | 75 | 0.5328 | 0.65 | 1.569 | 21.3 | 0.5328 | 0.8732, 0.74 | -0.1119, -0.16 | — |
| FOMC statement (indices + gold): cont, react 5m, hold 120m | 19 | 74 | 0.4786 | 0.6 | 1.491 | 23.0 | 0.4786 | 0.14, 0.17 | 0.9174, 0.66 | — |
| Payrolls (indices + gold): fade, react 15m, hold 60m | 27 | 107 | 0.1479 | 0.53 | 1.231 | 43.0 | 0.1479 | 0.3081, 0.68 | -0.0871, -0.51 | — |
| EIA crude inventories (CL): cont, react 15m, hold 120m | 119 | 119 | 0.6718 | 0.52 | 1.584 | 22.7 | 0.6718 | -0.6031, -2.46 | 2.6249, 0.8 | — |
| FOMC statement (indices + gold): cont, react 15m, hold 120m | 19 | 75 | 0.4268 | 0.42 | 1.464 | 25.3 | 0.4268 | -0.5149, -1.39 | 1.9669, 0.79 | — |
| Payrolls (indices + gold): fade, react 15m, hold 30m | 27 | 107 | 0.0736 | 0.35 | 1.124 | 45.8 | 0.0736 | 0.1862, 0.56 | -0.0904, -0.51 | — |
| EIA crude inventories (CL): cont, react 15m, hold 60m | 119 | 119 | 0.2774 | 0.3 | 1.252 | 26.1 | 0.2774 | -0.5661, -2.74 | 1.5697, 0.68 | — |
| CPI (indices + gold): fade, react 5m, hold 120m | 28 | 111 | 0.0551 | 0.15 | 1.081 | 45.9 | 0.0551 | 0.0637, 0.19 | 0.0054, 0.01 | — |
| FOMC statement (indices + gold): cont, react 15m, hold 60m | 19 | 75 | 0.1082 | 0.15 | 1.125 | 28.0 | 0.1082 | -0.3594, -0.96 | 0.847, 0.62 | — |
| CPI (indices + gold): fade, react 5m, hold 60m | 28 | 111 | 0.0508 | 0.14 | 1.08 | 48.6 | 0.0508 | 0.0571, 0.18 | 0.0041, 0.01 | — |
| FOMC statement (indices + gold): cont, react 1m, hold 60m | 19 | 75 | 0.0778 | 0.12 | 1.085 | 22.7 | 0.0778 | 0.3063, 0.41 | -0.3589, -0.67 | — |
| Payrolls (indices + gold): fade, react 15m, hold 120m | 27 | 107 | -0.0328 | -0.16 | 0.953 | 42.1 | -0.0328 | 0.0183, 0.06 | -0.1049, -0.58 | — |
| CPI (indices + gold): fade, react 15m, hold 120m | 28 | 112 | -0.0687 | -0.26 | 0.895 | 43.8 | -0.0687 | 0.0505, 0.12 | -0.2278, -0.91 | — |
| Payrolls (indices + gold): cont, react 5m, hold 120m | 27 | 107 | -0.0645 | -0.29 | 0.918 | 29.0 | -0.0645 | 0.2055, 0.47 | -0.5025, -2.02 | — |
| CPI (indices + gold): fade, react 5m, hold 30m | 28 | 111 | -0.0558 | -0.31 | 0.909 | 47.7 | -0.0558 | 0.0325, 0.1 | -0.2097, -0.65 | — |
| EIA crude inventories (CL): cont, react 15m, hold 30m | 119 | 119 | -0.1572 | -0.33 | 0.847 | 30.3 | -0.1572 | -0.5136, -2.65 | 0.3887, 0.33 | — |
| FOMC statement (indices + gold): cont, react 5m, hold 30m | 19 | 74 | -0.088 | -0.46 | 0.89 | 29.7 | -0.088 | -0.1515, -0.42 | -0.0805, -0.19 | — |
| Payrolls (indices + gold): cont, react 5m, hold 60m | 27 | 107 | -0.0715 | -0.48 | 0.888 | 39.3 | -0.0715 | 0.0706, 0.3 | -0.3232, -1.05 | — |
| Payrolls (indices + gold): cont, react 5m, hold 30m | 27 | 107 | -0.0802 | -0.54 | 0.85 | 39.3 | -0.0802 | -0.083, -0.36 | -0.1211, -0.4 | — |
| CPI (indices + gold): cont, react 1m, hold 120m | 28 | 112 | -0.2091 | -0.55 | 0.739 | 21.4 | -0.2091 | -0.0264, -0.04 | -0.4528, -1.59 | — |
| Pre-FOMC drift (indices): drift | 19 | 57 | -0.0538 | -0.57 | 0.76 | 42.1 | -0.0538 | 0.1149, 1.13 | -0.3432, -2.51 | — |
| Payrolls (indices + gold): fade, react 5m, hold 60m | 27 | 107 | -0.2369 | -0.59 | 0.743 | 27.1 | -0.2475 | 0.2762, 0.41 | -1.0128, -5.86 | — |
| CPI (indices + gold): fade, react 1m, hold 120m | 28 | 112 | -0.1791 | -0.6 | 0.796 | 33.9 | -0.1791 | -0.3617, -1.21 | 0.0643, 0.11 | — |
| Payrolls (indices + gold): cont, react 1m, hold 30m | 27 | 105 | -0.0935 | -0.64 | 0.841 | 41.9 | -0.0935 | -0.1805, -0.76 | -0.0448, -0.13 | — |
| Payrolls (indices + gold): fade, react 5m, hold 30m | 27 | 107 | -0.287 | -0.71 | 0.686 | 26.2 | -0.2976 | 0.275, 0.4 | -1.1327, -9.42 | — |
| Payrolls (indices + gold): fade, react 5m, hold 120m | 27 | 107 | -0.3108 | -0.78 | 0.673 | 24.3 | -0.3214 | 0.1694, 0.25 | -1.037, -5.94 | — |
| FOMC statement (indices + gold): fade, react 15m, hold 30m | 19 | 74 | -0.1838 | -0.79 | 0.712 | 44.6 | -0.1838 | -0.1213, -0.39 | -0.244, -0.94 | — |
| FOMC statement (indices + gold): fade, react 15m, hold 60m | 19 | 74 | -0.1908 | -0.83 | 0.711 | 44.6 | -0.1908 | -0.1151, -0.37 | -0.2732, -1.16 | — |
| CPI (indices + gold): fade, react 1m, hold 60m | 28 | 112 | -0.2301 | -0.84 | 0.732 | 36.6 | -0.2301 | -0.3894, -1.45 | -0.0176, -0.03 | — |
| CPI (indices + gold): fade, react 15m, hold 60m | 28 | 112 | -0.158 | -0.86 | 0.744 | 46.4 | -0.158 | -0.0722, -0.26 | -0.2724, -1.17 | — |
| FOMC statement (indices + gold): fade, react 15m, hold 120m | 19 | 74 | -0.2048 | -0.89 | 0.696 | 44.6 | -0.2048 | -0.1151, -0.37 | -0.3103, -1.3 | — |
| FOMC statement (indices + gold): cont, react 15m, hold 30m | 19 | 75 | -0.282 | -0.94 | 0.642 | 30.7 | -0.282 | -0.4287, -1.37 | -0.0795, -0.11 | — |
| CPI (indices + gold): fade, react 1m, hold 30m | 28 | 112 | -0.2652 | -1.0 | 0.683 | 37.5 | -0.2652 | -0.3694, -1.34 | -0.1262, -0.25 | — |
| FOMC statement (indices + gold): cont, react 1m, hold 30m | 19 | 75 | -0.286 | -1.12 | 0.625 | 32.0 | -0.286 | -0.2263, -0.59 | -0.4205, -1.28 | — |
| CPI (indices + gold): fade, react 15m, hold 30m | 28 | 112 | -0.1983 | -1.16 | 0.634 | 45.5 | -0.1983 | -0.0859, -0.33 | -0.3481, -1.79 | — |
| EIA natural gas storage (NG): cont, react 15m, hold 60m | 121 | 121 | -0.2193 | -1.28 | 0.713 | 33.9 | -0.2193 | -0.0721, -0.28 | -0.4432, -2.34 | — |
| Payrolls (indices + gold): cont, react 1m, hold 60m | 27 | 105 | -0.2173 | -1.35 | 0.679 | 31.4 | -0.2173 | -0.1964, -0.83 | -0.317, -1.05 | — |
| FOMC statement (indices + gold): fade, react 1m, hold 60m | 19 | 73 | -0.3537 | -1.41 | 0.568 | 41.1 | -0.4181 | -0.311, -1.02 | -0.3687, -0.92 | — |
| FOMC statement (indices + gold): fade, react 1m, hold 120m | 19 | 73 | -0.3537 | -1.41 | 0.568 | 41.1 | -0.4181 | -0.311, -1.02 | -0.3687, -0.92 | — |
| EIA natural gas storage (NG): cont, react 15m, hold 30m | 121 | 121 | -0.2466 | -1.47 | 0.65 | 36.4 | -0.2466 | -0.1069, -0.41 | -0.4592, -2.98 | — |
| FOMC statement (indices + gold): fade, react 1m, hold 30m | 19 | 73 | -0.3512 | -1.48 | 0.563 | 42.5 | -0.4157 | -0.3387, -1.18 | -0.3147, -0.82 | — |
| CPI (indices + gold): cont, react 1m, hold 30m | 28 | 112 | -0.2691 | -1.53 | 0.542 | 31.2 | -0.2691 | -0.2858, -1.18 | -0.2467, -0.93 | — |
| Payrolls (indices + gold): cont, react 1m, hold 120m | 27 | 105 | -0.3181 | -1.87 | 0.603 | 26.7 | -0.3181 | -0.2, -0.74 | -0.5523, -2.52 | — |
| FOMC statement (indices + gold): fade, react 5m, hold 30m | 19 | 74 | -0.5496 | -2.02 | 0.403 | 35.1 | -0.5496 | -0.4646, -1.25 | -0.6966, -1.74 | — |
| EIA natural gas storage (NG): cont, react 15m, hold 120m | 121 | 121 | -0.3405 | -2.03 | 0.607 | 33.1 | -0.3405 | -0.287, -1.19 | -0.4219, -1.98 | — |
| FOMC statement (indices + gold): fade, react 5m, hold 60m | 19 | 74 | -0.5688 | -2.13 | 0.392 | 33.8 | -0.5688 | -0.4646, -1.25 | -0.7473, -2.02 | — |
| FOMC statement (indices + gold): fade, react 5m, hold 120m | 19 | 74 | -0.5688 | -2.13 | 0.392 | 33.8 | -0.5688 | -0.4646, -1.25 | -0.7473, -2.02 | — |
| CPI (indices + gold): cont, react 5m, hold 30m | 28 | 111 | -0.2811 | -2.19 | 0.445 | 34.2 | -0.2811 | -0.3823, -2.55 | -0.1637, -0.69 | — |
| EIA crude inventories (CL): cont, react 1m, hold 60m | 116 | 116 | -0.6461 | -2.2 | 0.54 | 12.1 | -0.6461 | -0.5612, -1.39 | -0.7852, -1.94 | — |
| CPI (indices + gold): cont, react 1m, hold 60m | 28 | 112 | -0.3635 | -2.23 | 0.439 | 26.8 | -0.3635 | -0.386, -1.81 | -0.3333, -1.27 | — |
| Payrolls (indices + gold): cont, react 15m, hold 120m | 27 | 107 | -0.3504 | -2.4 | 0.552 | 27.1 | -0.3504 | -0.1997, -0.9 | -0.6021, -3.57 | — |
| CPI (indices + gold): cont, react 5m, hold 120m | 28 | 111 | -0.4677 | -2.57 | 0.405 | 26.1 | -0.4677 | -0.4185, -1.68 | -0.5405, -1.92 | — |
| CPI (indices + gold): cont, react 5m, hold 60m | 28 | 111 | -0.4192 | -2.64 | 0.376 | 28.8 | -0.4192 | -0.3227, -1.49 | -0.5624, -2.28 | — |
| Payrolls (indices + gold): cont, react 15m, hold 60m | 27 | 107 | -0.2841 | -2.68 | 0.546 | 37.4 | -0.2841 | -0.1743, -1.23 | -0.4778, -2.8 | — |
| Payrolls (indices + gold): fade, react 1m, hold 60m | 27 | 103 | -0.4717 | -2.69 | 0.446 | 34.0 | -0.4969 | -0.4801, -2.04 | -0.4286, -1.69 | — |
| EIA natural gas storage (NG): fade, react 5m, hold 120m | 120 | 120 | -0.3865 | -2.72 | 0.55 | 39.2 | -0.3984 | -0.3109, -1.77 | -0.5081, -2.11 | — |
| Payrolls (indices + gold): fade, react 1m, hold 120m | 27 | 103 | -0.5006 | -2.79 | 0.43 | 32.0 | -0.5258 | -0.5182, -2.17 | -0.441, -1.66 | — |
| Payrolls (indices + gold): fade, react 1m, hold 30m | 27 | 103 | -0.506 | -2.91 | 0.403 | 32.0 | -0.5313 | -0.4971, -2.11 | -0.4844, -1.95 | — |
| EIA natural gas storage (NG): fade, react 5m, hold 60m | 120 | 120 | -0.4112 | -2.95 | 0.519 | 38.3 | -0.4231 | -0.3669, -2.15 | -0.4824, -2.01 | — |
| EIA crude inventories (CL): cont, react 1m, hold 120m | 116 | 116 | -0.8471 | -2.99 | 0.421 | 10.3 | -0.8471 | -0.6538, -1.54 | -1.1634, -4.33 | — |
| EIA crude inventories (CL): cont, react 5m, hold 60m | 121 | 121 | -0.6454 | -3.1 | 0.493 | 15.7 | -0.6454 | -0.416, -1.42 | -0.9942, -3.62 | — |
| EIA crude inventories (CL): cont, react 5m, hold 120m | 121 | 121 | -0.7312 | -3.19 | 0.445 | 14.0 | -0.7312 | -0.5186, -1.73 | -1.0546, -2.98 | — |
| Payrolls (indices + gold): cont, react 15m, hold 30m | 27 | 107 | -0.3245 | -3.24 | 0.392 | 41.1 | -0.3245 | -0.2598, -2.15 | -0.4518, -2.39 | — |
| EIA crude inventories (CL): fade, react 5m, hold 30m | 121 | 121 | -0.5021 | -3.43 | 0.42 | 39.7 | -0.5202 | -0.597, -2.9 | -0.3577, -1.82 | — |
| EIA natural gas storage (NG): fade, react 5m, hold 30m | 120 | 120 | -0.455 | -3.43 | 0.461 | 37.5 | -0.4669 | -0.4049, -2.52 | -0.5355, -2.3 | — |
| EIA crude inventories (CL): fade, react 1m, hold 60m | 116 | 116 | -0.5244 | -3.5 | 0.444 | 40.5 | -0.6511 | -0.468, -2.3 | -0.6168, -2.87 | — |
| EIA crude inventories (CL): fade, react 1m, hold 120m | 116 | 116 | -0.5244 | -3.5 | 0.444 | 40.5 | -0.6511 | -0.468, -2.3 | -0.6168, -2.87 | — |
| CPI (indices + gold): cont, react 15m, hold 30m | 28 | 112 | -0.4041 | -3.54 | 0.257 | 24.1 | -0.4041 | -0.4657, -2.58 | -0.3219, -2.7 | — |
| EIA crude inventories (CL): fade, react 1m, hold 30m | 116 | 116 | -0.5342 | -3.57 | 0.437 | 39.7 | -0.6609 | -0.4837, -2.38 | -0.6168, -2.87 | — |
| EIA crude inventories (CL): fade, react 5m, hold 60m | 121 | 121 | -0.5386 | -3.7 | 0.391 | 39.7 | -0.5567 | -0.6575, -3.24 | -0.3577, -1.82 | — |
| EIA crude inventories (CL): fade, react 5m, hold 120m | 121 | 121 | -0.5386 | -3.7 | 0.391 | 39.7 | -0.5567 | -0.6575, -3.24 | -0.3577, -1.82 | — |
| EIA natural gas storage (NG): fade, react 15m, hold 120m | 121 | 121 | -0.6254 | -3.81 | 0.382 | 35.5 | -0.6399 | -0.4326, -1.81 | -0.9187, -4.79 | — |
| EIA crude inventories (CL): fade, react 15m, hold 30m | 119 | 119 | -0.5472 | -4.03 | 0.399 | 39.5 | -0.5472 | -0.4376, -2.42 | -0.715, -3.51 | — |
| EIA natural gas storage (NG): fade, react 1m, hold 60m | 119 | 119 | -0.6064 | -4.03 | 0.402 | 34.5 | -0.637 | -0.629, -3.46 | -0.5717, -2.18 | — |
| CPI (indices + gold): cont, react 15m, hold 120m | 28 | 112 | -0.6231 | -4.03 | 0.273 | 23.2 | -0.6231 | -0.6162, -2.62 | -0.6324, -3.34 | — |
| EIA crude inventories (CL): cont, react 5m, hold 30m | 121 | 121 | -0.7174 | -4.05 | 0.408 | 19.0 | -0.7174 | -0.4885, -1.88 | -1.0656, -5.25 | — |
| EIA crude inventories (CL): fade, react 15m, hold 60m | 119 | 119 | -0.5505 | -4.05 | 0.397 | 39.5 | -0.5505 | -0.4431, -2.44 | -0.715, -3.51 | — |
| EIA crude inventories (CL): fade, react 15m, hold 120m | 119 | 119 | -0.5505 | -4.05 | 0.397 | 39.5 | -0.5505 | -0.4431, -2.44 | -0.715, -3.51 | — |
| EIA natural gas storage (NG): fade, react 15m, hold 30m | 121 | 121 | -0.6429 | -4.08 | 0.341 | 32.2 | -0.6574 | -0.4027, -1.7 | -1.0083, -6.53 | — |
| EIA natural gas storage (NG): fade, react 15m, hold 60m | 121 | 121 | -0.6546 | -4.1 | 0.351 | 33.1 | -0.6691 | -0.4601, -1.93 | -0.9505, -5.68 | — |
| EIA crude inventories (CL): cont, react 1m, hold 30m | 116 | 116 | -0.832 | -4.14 | 0.37 | 18.1 | -0.832 | -0.7148, -2.54 | -1.0238, -3.91 | — |
| EIA natural gas storage (NG): fade, react 1m, hold 120m | 119 | 119 | -0.6307 | -4.21 | 0.387 | 34.5 | -0.6614 | -0.6089, -3.32 | -0.664, -2.58 | — |
| EIA natural gas storage (NG): cont, react 5m, hold 120m | 120 | 120 | -0.6276 | -4.23 | 0.396 | 28.3 | -0.6276 | -0.6982, -3.98 | -0.514, -1.93 | — |
| EIA natural gas storage (NG): fade, react 1m, hold 30m | 119 | 119 | -0.6432 | -4.61 | 0.362 | 34.5 | -0.6739 | -0.6359, -3.57 | -0.6543, -2.89 | — |
| EIA natural gas storage (NG): cont, react 1m, hold 120m | 119 | 119 | -0.7675 | -5.55 | 0.306 | 21.0 | -0.7675 | -0.9295, -5.59 | -0.5194, -2.18 | — |
| CPI (indices + gold): cont, react 15m, hold 60m | 28 | 112 | -0.6277 | -5.61 | 0.213 | 18.8 | -0.6277 | -0.6284, -3.71 | -0.6266, -4.48 | — |
| EIA natural gas storage (NG): cont, react 1m, hold 60m | 119 | 119 | -0.7391 | -5.69 | 0.303 | 23.5 | -0.7391 | -0.9042, -5.66 | -0.4862, -2.25 | — |
| EIA natural gas storage (NG): cont, react 5m, hold 30m | 120 | 120 | -0.6778 | -5.84 | 0.259 | 30.0 | -0.6778 | -0.7118, -4.69 | -0.6232, -3.46 | — |
| EIA natural gas storage (NG): cont, react 5m, hold 60m | 120 | 120 | -0.6749 | -5.86 | 0.301 | 30.8 | -0.6749 | -0.7091, -4.97 | -0.6198, -3.17 | — |
| EIA natural gas storage (NG): cont, react 1m, hold 30m | 119 | 119 | -0.7275 | -6.65 | 0.258 | 24.4 | -0.7275 | -0.9118, -7.32 | -0.4452, -2.28 | — |

## What the market does after each release (descriptive, no costs)

| Event (market) | Reaction window | Events | First move continued 60 min later | Median first move (x daily range) |
|---|---|---|---|---|
| eia_crude (CL) | first 1m | 120 | 48.3% | 0.044 |
| eia_crude (CL) | first 5m | 123 | 52.0% | 0.054 |
| eia_crude (CL) | first 15m | 122 | 49.2% | 0.075 |
| eia_gas (NG) | first 1m | 125 | 48.0% | 0.11 |
| eia_gas (NG) | first 5m | 124 | 55.6% | 0.131 |
| eia_gas (NG) | first 15m | 122 | 48.4% | 0.161 |
| cpi (ES) | first 1m | 28 | 39.3% | 0.234 |
| cpi (ES) | first 5m | 28 | 39.3% | 0.192 |
| cpi (ES) | first 15m | 28 | 28.6% | 0.25 |
| nfp (ES) | first 1m | 27 | 44.4% | 0.132 |
| nfp (ES) | first 5m | 27 | 48.1% | 0.163 |
| nfp (ES) | first 15m | 27 | 55.6% | 0.189 |
| fomc (ES) | first 1m | 19 | 36.8% | 0.102 |
| fomc (ES) | first 5m | 19 | 52.6% | 0.118 |
| fomc (ES) | first 15m | 19 | 63.2% | 0.139 |

SPA detail: {'T': 0.804, 'variants': 91, 'days': 266, 'bootstrap': 2000, 'p_spa_c': 0.994, 'p_reality_check': 1.0}
