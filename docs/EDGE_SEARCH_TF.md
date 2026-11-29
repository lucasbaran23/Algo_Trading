# Your packages on every chart timeframe (1-30 minutes), micro costs (internal)

Generated 2026-11-29. 816 variants (every one counts as a trial), 1/2/3/5/15/30-minute bars (from Databento 1-minute) 2024-07-09 to 2026-11-27, six markets, one trade per market per day, FOMC days skipped, lab costs and fills. Protocol and gates were fixed before the run (module docstring of `app/lab/search_tf.py`).

## Result: NO EDGE FOUND

| Gate | Required | Result | Pass |
|---|---|---|---|
| G1 walk-forward out-of-sample | n >= 150, t >= 2.0, PF >= 1.15 | n 298, avg -0.3842R, t -6.39, PF 0.444 | False |
| G2 same trades, worst-case fills | avg R > 0 | -0.3842R (t -6.39) | False |
| G3 Hansen SPA over all trials | p <= 0.05 | p = 0.941 (reality check 0.997) | False |
| G4 probability of backtest overfitting | < 0.5 | 0.04 | True |
| G5 walk-forward periods positive | >= 60% | 0% | False |

## Walk-forward (selection on past data only, then traded on the next period)

| Out-of-sample period | Variant chosen on the past | Past: n, avg R, t, worst-case avg R | Out-of-sample avg R (t, n) | Worst case |
|---|---|---|---|---|
| 2025-04-17 to 2025-07-10 | `5m ma_pullback5 {'ma': 'vwap', 'ext': 1.0, 'stop_atr': 2.0, 'tp': 'high'}` | 141, 0.1546, 1.05, 0.1546 | -0.6304 (-3.65, 40) | -0.6304 |
| 2025-07-11 to 2025-10-02 | `15m ma_pullback5 {'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 2.0}` | 245, 0.0746, 1.1, 0.0746 | -0.3452 (-2.69, 55) | -0.3452 |
| 2025-10-03 to 2025-12-26 | `30m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'vwap', 'tp': 'ext1272'}` | 254, 0.0595, 0.69, 0.0595 | -0.4865 (-3.61, 50) | -0.4865 |
| 2025-12-29 to 2026-03-23 | `15m ma_pullback5 {'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 'high'}` | 256, 0.0362, 0.46, 0.0362 | -0.1265 (-0.93, 59) | -0.1265 |
| 2026-03-24 to 2026-06-16 | `30m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'vwap', 'tp': 'ext0'}` | 152, 0.0885, 0.85, 0.0675 | -0.3557 (-1.68, 20) | -0.3557 |
| 2026-06-17 to 2026-09-08 | `30m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'vwap', 'tp': 'ext0'}` | 172, 0.0368, 0.39, 0.0183 | -0.4364 (-1.8, 14) | -0.4364 |
| 2026-09-09 to 2026-11-27 | `5m ma_pullback5 {'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 'high'}` | 700, 0.0332, 0.57, 0.0263 | -0.4216 (-2.79, 60) | -0.4216 |

Re-simulated walk-forward trades (consistency check): {'n': 298, 'avg_r': -0.3842, 't': -6.39, 'pf': 0.444, 'win_pct': 27.9}

## Full-sample best variant (in-sample: chosen with hindsight over all trials)

`1m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema20_15', 'tp': 'ext1272'}`: {'n': 83, 'avg_r': 0.1974, 't': 1.5, 'pf': 1.465, 'win_pct': 49.4}; worst case {'n': 83, 'avg_r': 0.1974, 't': 1.5, 'pf': 1.465, 'win_pct': 49.4}.
Deflated Sharpe ratio 0.0 (annualised Sharpe 0.97; the best of 498 pure-noise trials would be expected to reach a daily Sharpe of 0.5449). A DSR below 0.95 means the result is consistent with luck.

## Top in-sample variants (hindsight; for idea generation only)

| Variant | Daily Sharpe | Trades (n, avg R, t, PF) | Worst case avg R |
|---|---|---|---|
| `1m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema20_15', 'tp': 'ext1272'}` | 0.0614 | 83, 0.1974, 1.5, 1.465 | 0.1974 |
| `15m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0608 | 78, 0.2263, 1.52, 1.475 | 0.2263 |
| `15m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.0545 | 119, 0.1646, 1.35, 1.327 | 0.1646 |
| `15m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema50', 'tp': 'ext0'}` | 0.048 | 87, 0.1147, 1.13, 1.307 | 0.1147 |
| `30m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0444 | 92, 0.1009, 1.08, 1.299 | 0.1009 |
| `3m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0405 | 62, 0.1985, 1.06, 1.338 | 0.1985 |
| `30m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.0405 | 111, 0.0785, 0.96, 1.237 | 0.0785 |
| `5m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0296 | 68, 0.0907, 0.74, 1.211 | 0.0907 |
| `5m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.0267 | 66, 0.1058, 0.64, 1.192 | 0.1058 |
| `15m fib_ma {'imp': 0.5, 'level': 0.5, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.0244 | 115, 0.0528, 0.6, 1.13 | 0.0528 |
| `30m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0193 | 78, 0.0644, 0.46, 1.126 | 0.0644 |
| `30m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.0096 | 112, 0.0247, 0.23, 1.052 | 0.0247 |
| `5m fib_ma {'imp': 0.5, 'level': 0.618, 'ma': 'ema50', 'tp': 'ext0'}` | 0.0037 | 76, 0.0136, 0.09, 1.022 | 0.0136 |
| `2m spike_flow {'k': 2.0, 'tfs': 2, 'flow_n': 3, 'tp': 'ema20', 'hv': 0.6}` | 0.0036 | 238, 0.0129, 0.1, 1.017 | 0.0016 |
| `2m spike_flow {'k': 2.0, 'tfs': 3, 'flow_n': 3, 'tp': 'ema20', 'hv': 0.6}` | 0.0036 | 238, 0.0129, 0.1, 1.017 | 0.0016 |

## Prop replay of the walk-forward trades (a new evaluation every out-of-sample day, 60 days each)

**Topstep 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 1.7 | 98.3 | — | 0.0 | 0.0 |
| 7.5% | 0.0 | 53.9 | 46.1 | — | 0.0 | 6.2 |
| 10% | 0.0 | 69.6 | 30.4 | — | 0.6 | 20.1 |
| 12.5% | 0.0 | 73.8 | 26.2 | — | 2.7 | 30.5 |
| 15% | 0.0 | 81.6 | 18.4 | — | 4.1 | 38.9 |
| 20% | 0.0 | 92.2 | 7.8 | — | 5.9 | 51.0 |

**Apex Trader Funding 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 10.5 | 89.5 | — | 0.0 | 0.2 |
| 7.5% | 0.0 | 55.9 | 44.1 | — | 0.1 | 12.9 |
| 10% | 0.0 | 72.3 | 27.7 | — | 3.2 | 29.0 |
| 12.5% | 0.0 | 85.0 | 15.0 | — | 4.8 | 46.0 |
| 15% | 0.0 | 90.4 | 9.6 | — | 7.5 | 57.9 |
| 20% | 0.7 | 93.6 | 5.6 | 35.0 | 16.4 | 64.8 |

**Take Profit Trader 50K**

| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |
|---|---|---|---|---|---|---|
| 5% | 0.0 | 1.7 | 98.3 | — | 0.0 | 0.0 |
| 7.5% | 0.0 | 53.9 | 46.1 | — | 0.0 | 6.1 |
| 10% | 0.0 | 69.6 | 30.4 | — | 0.7 | 20.1 |
| 12.5% | 0.0 | 73.8 | 26.2 | — | 3.2 | 30.9 |
| 15% | 0.0 | 81.6 | 18.4 | — | 4.6 | 40.4 |
| 20% | 0.0 | 91.2 | 8.8 | — | 7.6 | 52.8 |

## Diagnostics (the gates are unchanged)

Robustness checks of the snooping tests:

- SPA on worst-case fills, all variants: p = 0.92
- SPA on the 266 decidable variants (OHLC minus worst case <= 0.02R/trade): p = 0.915; PBO 0.107


## Snooping statistics

- SPA: {'T': 1.683, 'variants': 498, 'days': 618, 'bootstrap': 1000, 'p_spa_c': 0.941, 'p_reality_check': 0.997}
- PBO: {'pbo': 0.04, 'median_logit': 2.182, 'splits': 12870, 'blocks': 16}

## Which timeframe suits which idea (best training configuration per package and timeframe; reading aid only)

| Package | Timeframe | Best training config | Training n, avg R, t | After 2025-12-18 n, avg R, t | Worst case after |
|---|---|---|---|---|---|
| fib_ma | 1m | `{'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext1272'}` | 61, 0.1155, 0.56 | 27, -0.2741, -1.06 | -0.2741 |
| fib_ma | 2m | `{'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext1272'}` | 87, 0.1103, 0.65 | 61, -0.341, -2.3 | -0.341 |
| fib_ma | 3m | `{'imp': 0.5, 'level': 0.618, 'ma': 'ema50', 'tp': 'ext1272'}` | 162, -0.0138, -0.11 | 101, -0.0946, -0.73 | -0.0946 |
| fib_ma | 5m | `{'imp': 1.0, 'level': 0.5, 'ma': 'vwap', 'tp': 'ext1272'}` | 69, 0.0421, 0.33 | 48, -0.117, -1.07 | -0.117 |
| fib_ma | 15m | `{'imp': 0.5, 'level': 0.618, 'ma': 'ema20_15', 'tp': 'ext0'}` | 72, 0.3054, 1.8 | 47, -0.051, -0.31 | -0.051 |
| fib_ma | 30m | `{'imp': 1.0, 'level': 0.5, 'ma': 'vwap', 'tp': 'ext1272'}` | 86, 0.0455, 0.5 | 51, -0.111, -1.25 | -0.111 |
| ma_pullback5 | 1m | `{'ma': 'vwap', 'ext': 0.5, 'stop_atr': 1.0, 'tp': 2.0}` | 87, -0.0965, -0.62 | 58, -0.4008, -2.21 | -0.4555 |
| ma_pullback5 | 2m | `{'ma': 'ema20', 'ext': 1.0, 'stop_atr': 2.0, 'tp': 'high'}` | 322, -0.2624, -2.71 | 214, -0.3097, -2.88 | -0.3097 |
| ma_pullback5 | 3m | `{'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 'high'}` | 477, -0.0805, -1.1 | 299, -0.2031, -2.43 | -0.2127 |
| ma_pullback5 | 5m | `{'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 2.0}` | 540, -0.0063, -0.1 | 404, -0.0476, -0.7 | -0.0476 |
| ma_pullback5 | 15m | `{'ma': 'vwap', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 2.0}` | 453, 0.0275, 0.52 | 318, -0.1502, -2.78 | -0.1502 |
| ma_pullback5 | 30m | `None` | 0, None, None | 0, None, None | None |
| micro_fakeout | 1m | `{'level': 'daily', 'ob': 80, 'tp_r': 1.5, 'entry': 'market'}` | 99, -0.233, -1.74 | 74, -0.5269, -3.65 | -0.5269 |
| micro_fakeout | 2m | `{'level': 'daily', 'ob': 80, 'tp_r': 2.5, 'entry': 'market'}` | 84, -0.3928, -2.2 | 69, -0.5223, -2.92 | -0.5223 |
| micro_fakeout | 3m | `{'level': 'daily', 'ob': 80, 'tp_r': 2.5, 'entry': 'market'}` | 85, -0.2694, -1.48 | 59, -0.111, -0.5 | -0.111 |
| micro_fakeout | 5m | `{'level': 'round', 'ob': 80, 'tp_r': 2.5, 'entry': 'market'}` | 208, -0.1895, -1.65 | 139, -0.3583, -2.77 | -0.3583 |
| micro_fakeout | 15m | `{'level': 'hour', 'ob': 80, 'tp_r': 2.5, 'entry': 'market'}` | 130, -0.0098, -0.07 | 104, -0.3196, -2.14 | -0.3546 |
| micro_fakeout | 30m | `None` | 0, None, None | 0, None, None | None |
| rsi_pivot | 1m | `{'pivot': 'daily', 'k': 1.5, 'tp': 'vwap'}` | 491, -0.4328, -4.23 | 344, -0.05, -0.34 | -0.0605 |
| rsi_pivot | 2m | `{'pivot': 'daily', 'k': 1.5, 'tp': 'vwap'}` | 479, -0.3448, -3.86 | 332, -0.3408, -3.59 | -0.3408 |
| rsi_pivot | 3m | `{'pivot': 'daily', 'k': 1.0, 'tp': 'vwap'}` | 948, -0.2741, -4.01 | 634, -0.0937, -1.31 | -0.1001 |
| rsi_pivot | 5m | `{'pivot': 'daily', 'k': 1.5, 'tp': 1.5}` | 422, -0.1449, -2.41 | 292, -0.1847, -2.59 | -0.2755 |
| rsi_pivot | 15m | `{'pivot': 'daily', 'k': 1.5, 'tp': 2.0}` | 295, -0.167, -2.24 | 191, -0.144, -1.59 | -0.144 |
| rsi_pivot | 30m | `{'pivot': 'vwap', 'k': 1.0, 'tp': 1.5}` | 322, -0.0911, -1.62 | 151, -0.1023, -1.29 | -0.1023 |
| spike_flow | 1m | `{'k': 2.5, 'tfs': 2, 'flow_n': 6, 'tp': 'vwap', 'hv': None}` | 84, -0.0333, -0.09 | 81, -0.4631, -2.0 | -0.4631 |
| spike_flow | 2m | `{'k': 2.0, 'tfs': 2, 'flow_n': 6, 'tp': 'ema20', 'hv': 0.6}` | 94, -0.0983, -0.7 | 63, -0.4353, -2.81 | -0.4561 |
| spike_flow | 3m | `{'k': 2.0, 'tfs': 2, 'flow_n': 6, 'tp': 'vwap', 'hv': 0.6}` | 97, 0.028, 0.08 | 77, -0.4536, -2.58 | -0.4536 |
| spike_flow | 5m | `{'k': 2.0, 'tfs': 2, 'flow_n': 6, 'tp': 'ema20', 'hv': None}` | 82, -0.1868, -1.06 | 59, -0.2782, -1.27 | -0.3508 |
| spike_flow | 15m | `None` | 0, None, None | 0, None, None | None |
| spike_flow | 30m | `None` | 0, None, None | 0, None, None | None |
