# Day-trading lab: research-backed intraday strategies for prop evaluations

Generated 2026-11-29. Markets ES NQ YM GC CL NG, real 60-minute bars (Jul 2024 - Nov 2026). Training 2024-09-01 to 2025-12-18, holdout after. Costs $4.50/round turn (+$1.50 micro) and 1 tick slippage per market/stop fill. FOMC days skipped. Re-run: `cd backend && python -m app.lab.study`.

## Verdict

- **Only breakout / momentum strategies hold up out-of-sample.** Final products: **CHAMELEON** = first-hour range breakout on compressed days; **WIZARD** = break of the overnight high/low after the first hour (a 'run on liquidity'). Daily correlation between them is low (~0.15), so they are two distinct strategies.
- **No reversal / SMC concept survived on hourly bars**: RSI divergence, std-dev spikes and pivot bands, liquidity sweeps, opening-range fakeouts, fair value gaps, order blocks and Fibonacci pullbacks failed the training gate; the market-profile 80% rule passed training (73% win rate) and then lost on the holdout. These are mostly 1-5 minute concepts and deserve a re-test on 1-minute data (Databento) before being written off.
- **Parameter-selection risk is real**: choosing a separate config per asset group (procedure A) depends on the exact training window and generalised worse (the index breakout flipped to 'no target' and weakened; the overnight breakout's commodity config failed). One config for all six markets (fewer parameters, more data) generalised best for both strategies. This rule was adopted after comparing the procedures on the holdout, so the holdout is no longer perfectly clean for it: a forward paper test is the real confirmation.
- For evaluations, CHAMELEON alone has the best pass rates; running WIZARD alongside gives a smoother equity curve (useful on funded accounts).

## Fill model (calibrated)

On 16,450 cases where an hourly bar touched both a stop and a target, 5-minute data shows the stop really came first 50% of the time (so 'stop first' is a coin flip), while the OHLC path rule (up bar: low then high; down bar: high then low) was right 79.5% of the time. Primary model: OHLC rule; stress model: stop first. Limit orders fill only if price trades through by one tick.

## Every strategy family (best config chosen on training; holdout shown for transparency)

| Family | Type | Scope | Best training config | Train avg R (t, n) | Markets + | Grid breadth | Gate | Holdout avg R (t, n) |
|---|---|---|---|---|---|---|---|---|
| RSI divergence | REV | All six | `{'lb': 8, 'tp_r': 1.5, 'confirm': False}` | -0.028 (-0.22, 81) | 3/6 | 0.0 | fail | -0.085 (-0.57, 57) |
| Std-dev spike fade | REV | Indices | `{'k': 1.0, 'confirm': True, 'tp': 'open'}` | 0.058 (0.52, 114) | 2/3 | 0.0 | — | 0.009 (0.06, 73) |
| Std-dev spike fade | REV | Commodities | `{'k': 1.0, 'confirm': False, 'tp': 'open'}` | -0.369 (-2.51, 156) | 1/3 | 0.0 | — | -0.081 (-0.34, 104) |
| Std-dev spike fade | REV | All six | `{'k': 1.0, 'confirm': True, 'tp': 'open'}` | 0.005 (0.05, 170) | 3/6 | 0.0 | fail | 0.094 (0.77, 114) |
| Std-dev pivot bands | REV | Indices | `{'k': 1.5, 'stop_ext': 1.0, 'tp': 'pivot'}` | 0.123 (1.73, 181) | 3/3 | 0.33 | — | 0.02 (0.23, 169) |
| Std-dev pivot bands | REV | Commodities | `{'k': 1.5, 'stop_ext': 0.5, 'tp': 'half'}` | 0.083 (0.42, 129) | 2/3 | 0.0 | — | -0.022 (-0.21, 116) |
| Std-dev pivot bands | REV | All six | `{'k': 2.0, 'stop_ext': 1.0, 'tp': 'pivot'}` | 0.151 (1.29, 187) | 4/6 | 0.17 | fail | -0.143 (-1.98, 184) |
| Liquidity sweep (PDH/PDL, overnight) | REV | Indices | `{'pools': 'on', 'tp_r': 2.0, 'entry': 'market'}` | 0.068 (1.43, 635) | 2/3 | 0.11 | — | 0.006 (0.12, 481) |
| Liquidity sweep (PDH/PDL, overnight) | REV | Commodities | `{'pools': 'pd', 'tp_r': 2.0, 'entry': 'market'}` | 0.03 (0.58, 446) | 2/3 | 0.0 | — | 0.039 (0.62, 285) |
| Liquidity sweep (PDH/PDL, overnight) | REV | All six | `{'pools': 'on', 'tp_r': 2.0, 'entry': 'market'}` | 0.002 (0.05, 1205) | 2/6 | 0.0 | fail | 0.011 (0.29, 859) |
| Opening-range false breakout | REV | Indices | `{'tp': 2.0, 'wide_only': False}` | 0.002 (0.03, 442) | 2/3 | 0.0 | — | -0.025 (-0.4, 343) |
| Opening-range false breakout | REV | Commodities | `{'tp': 'mid', 'wide_only': True}` | 0.041 (0.37, 173) | 2/3 | 0.0 | — | -0.145 (-1.73, 128) |
| Opening-range false breakout | REV | All six | `{'tp': 'mid', 'wide_only': True}` | 0.012 (0.17, 325) | 4/6 | 0.0 | fail | -0.079 (-1.37, 272) |
| Market-profile 80% rule | REV | Indices | `{'confirm': 1, 'tp': 'opposite', 'stop_mode': 'edge'}` | 0.127 (1.57, 257) | 3/3 | 0.38 | — | -0.02 (-0.26, 171) |
| Market-profile 80% rule | REV | Commodities | `{'confirm': 1, 'tp': 'poc', 'stop_mode': 'extreme'}` | 0.109 (1.77, 162) | 3/3 | 0.5 | — | 0.019 (0.37, 103) |
| Market-profile 80% rule | REV | All six | `{'confirm': 1, 'tp': 'poc', 'stop_mode': 'extreme'}` | 0.07 (1.95, 351) | 5/6 | 0.5 | fail | -0.011 (-0.3, 216) |
| Fair value gap retrace (SMC) | MOM | Indices | `{'disp': 1.5, 'entry': 'top', 'tp_r': 1.5, 'bos': False}` | -0.102 (-2.13, 279) | 0/3 | 0.0 | fail | 0.074 (1.41, 226) |
| Fair value gap retrace (SMC) | MOM | Commodities | `{'disp': 1.0, 'entry': 'mid', 'tp_r': 1.5, 'bos': True}` | 0.037 (0.44, 104) | 2/3 | 0.0 | fail | 0.031 (0.32, 81) |
| Fair value gap retrace (SMC) | MOM | All six | `{'disp': 1.5, 'entry': 'top', 'tp_r': 3.0, 'bos': True}` | -0.064 (-1.6, 407) | 1/6 | 0.0 | — | 0.084 (1.74, 297) |
| Order block retest (SMC) | MOM | Indices | `{'nbos': 10, 'entry': 'mid', 'tp_r': 3.0}` | 0.042 (0.29, 120) | 1/3 | 0.25 | fail | -0.049 (-0.31, 58) |
| Order block retest (SMC) | MOM | Commodities | `{'nbos': 10, 'entry': 'mid', 'tp_r': 3.0}` | 0.131 (0.96, 109) | 2/3 | 0.08 | fail | 0.227 (1.08, 45) |
| Order block retest (SMC) | MOM | All six | `{'nbos': 10, 'entry': 'mid', 'tp_r': 2.0}` | 0.118 (0.91, 105) | 5/6 | 0.17 | — | -0.002 (-0.02, 67) |
| Fibonacci 50/61.8 pullback | MOM | Indices | `{'imp': 0.5, 'level': 0.618, 'stop_lvl': 0.786, 'tp': 'ext1272'}` | 0.307 (1.94, 173) | 3/3 | 0.25 | fail | -0.197 (-1.55, 147) |
| Fibonacci 50/61.8 pullback | MOM | Commodities | `{'imp': 0.5, 'level': 0.5, 'stop_lvl': 1.0, 'tp': 'ext0'}` | 0.04 (0.46, 117) | 2/3 | 0.06 | fail | 0.095 (1.14, 70) |
| Fibonacci 50/61.8 pullback | MOM | All six | `{'imp': 0.5, 'level': 0.618, 'stop_lvl': 1.0, 'tp': 'ext1272'}` | 0.095 (1.47, 313) | 4/6 | 0.25 | — | -0.044 (-0.68, 220) |
| Opening-range breakout, compressed days | MOM | Indices | `{'tp_r': None, 'nr': 0.5}` | 0.271 (3.87, 403) | 3/3 | 1.0 | PASS | 0.052 (0.9, 314) |
| Opening-range breakout, compressed days | MOM | Commodities | `{'tp_r': 2.0, 'nr': 0.7}` | 0.209 (4.62, 572) | 3/3 | 1.0 | PASS | 0.143 (2.66, 416) |
| Opening-range breakout, compressed days | MOM | All six | `{'tp_r': 1.0, 'nr': 0.7}` | 0.149 (5.74, 1128) | 6/6 | 1.0 | — | 0.138 (4.72, 848) |
| Overnight high/low breakout | MOM | Indices | `{'tp_r': 1.0, 'stop_frac': 0.25}` | 0.199 (4.76, 516) | 3/3 | 0.5 | PASS | 0.185 (3.79, 385) |
| Overnight high/low breakout | MOM | Commodities | `{'tp_r': 2.0, 'stop_frac': 0.25}` | 0.169 (2.9, 519) | 3/3 | 0.67 | PASS | -0.059 (-0.97, 383) |
| Overnight high/low breakout | MOM | All six | `{'tp_r': 1.0, 'stop_frac': 0.25}` | 0.157 (5.3, 1035) | 6/6 | 0.83 | — | 0.099 (2.89, 768) |

## Locked candidates and prop outcomes (risk per trade and daily stop chosen on training)

### A. Opening-range breakout (per-group configs)

Training 0.255R/trade (t 6.28, n 924); holdout 0.1R/trade (t 2.48, n 704); holdout by market: ES 0.077, NQ -0.018, YM 0.071, GC 0.193, CL 0.088, NG 0.148

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 12.5% | none | 70 / 18 | **33 / 45 / 23** | 34.0 | $9,460 | $3,271 | $-1,043 | $-1,333 | 1.2 |
| Apex Trader Funding 50K | 10% | none | 72 / 17 | **41 / 46 / 14** | 30.0 | $9,911 | $2,965 | $-1,043 | $-1,406 | 1.21 |
| Take Profit Trader 50K | 12.5% | none | 71 / 19 | **34 / 44 / 22** | 35.0 | $9,578 | $3,158 | $-1,043 | $-1,392 | 1.2 |

### A. Overnight high/low breakout (per-group configs)

Training 0.183R/trade (t 5.01, n 997); holdout 0.048R/trade (t 1.22, n 744); holdout by market: ES 0.141, NQ 0.123, YM 0.235, GC -0.033, CL -0.094, NG -0.079

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 7.5% | none | 79 / 0 | **6 / 30 / 64** | 38.0 | $1,788 | $5,122 | $-574 | $-2,009 | 1.05 |
| Apex Trader Funding 50K | 7.5% | none | 79 / 4 | **28 / 34 / 38** | 34.0 | $3,388 | $5,546 | $-843 | $-3,329 | 1.07 |
| Take Profit Trader 50K | 10% | none | 80 / 4 | **29 / 42 / 28** | 33.0 | $3,689 | $6,117 | $-921 | $-3,781 | 1.07 |

### FINAL CHAMELEON: opening-range breakout, one config

Training 0.159R/trade (t 6.01, n 1076); holdout 0.141R/trade (t 4.74, n 819); holdout by market: ES 0.181, NQ 0.102, YM 0.077, GC 0.283, CL 0.08, NG 0.149

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 12.5% | none | 72 / 21 | **72 / 21 / 7** | 36.0 | $17,487 | $2,727 | $-1,043 | $-320 | 1.39 |
| Apex Trader Funding 50K | 10% | none | 73 / 19 | **89 / 8 / 3** | 37.0 | $17,728 | $2,839 | $-1,043 | $-210 | 1.4 |
| Take Profit Trader 50K | 12.5% | none | 72 / 21 | **77 / 19 / 4** | 37.0 | $17,593 | $2,814 | $-1,043 | $-285 | 1.39 |

### FINAL WIZARD: overnight-liquidity breakout, one config

Training 0.16R/trade (t 5.31, n 997); holdout 0.087R/trade (t 2.48, n 744); holdout by market: ES 0.141, NQ 0.123, YM 0.235, GC 0.054, CL -0.056, NG 0.022

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 10% | none | 70 / 6 | **37 / 33 / 30** | 28.5 | $7,670 | $4,182 | $-896 | $-3,046 | 1.17 |
| Apex Trader Funding 50K | 7.5% | none | 74 / 0 | **37 / 26 / 37** | 30.0 | $7,477 | $3,567 | $-843 | $-2,540 | 1.18 |
| Take Profit Trader 50K | 10% | none | 74 / 6 | **39 / 28 / 34** | 29.0 | $7,942 | $4,075 | $-921 | $-2,992 | 1.17 |

### FINAL CHAMELEON + WIZARD

Training 0.16R/trade (t 7.99, n 2073); holdout 0.115R/trade (t 5.05, n 1563); holdout by market: ES 0.161, NQ 0.112, YM 0.145, GC 0.164, CL 0.018, NG 0.09

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 7.5% | 2.0 | 84 / 0 | **58 / 16 / 26** | 36.0 | $13,357 | $1,867 | $-408 | $-993 | 1.29 |
| Apex Trader Funding 50K | 7.5% | 2.0 | 84 / 7 | **78 / 18 / 4** | 28.0 | $19,982 | $2,849 | $-569 | $-1,696 | 1.3 |
| Take Profit Trader 50K | 7.5% | none | 84 / 0 | **57 / 18 / 25** | 36.0 | $12,006 | $2,432 | $-787 | $-1,446 | 1.24 |

## Stress test: stop-first fill model

| Strategy | Train avg R (t) | Holdout avg R (t) |
|---|---|---|
| Opening-range breakout, compressed days (Indices) | 0.316 (4.34) | 0.045 (0.76) |
| Opening-range breakout, compressed days (Commodities) | 0.213 (4.57) | 0.133 (2.45) |
| Overnight high/low breakout (Indices) | 0.178 (4.15) | 0.166 (3.35) |
| Overnight high/low breakout (Commodities) | 0.156 (2.65) | -0.051 (-0.83) |

## Take-profit / stop sensitivity: Opening-range breakout, compressed days (avg R per trade, train / holdout)

**Indices** - rows: tp_r, columns: nr = [0.5, 0.7, 1.0]

| tp_r | 0.5 | 0.7 | 1.0 |
|---|---|---|---|
| 1.0 | 0.172 / 0.1 | 0.139 / 0.117 | 0.098 / 0.113 |
| 2.0 | 0.206 / 0.055 | 0.152 / 0.082 | 0.116 / 0.078 |
| None | 0.271 / 0.052 | 0.202 / 0.07 | 0.149 / 0.072 |

**Commodities** - rows: tp_r, columns: nr = [0.5, 0.7, 1.0]

| tp_r | 0.5 | 0.7 | 1.0 |
|---|---|---|---|
| 1.0 | 0.183 / 0.22 | 0.16 / 0.161 | 0.103 / 0.109 |
| 2.0 | 0.241 / 0.203 | 0.209 / 0.143 | 0.136 / 0.09 |
| None | 0.234 / 0.217 | 0.211 / 0.138 | 0.137 / 0.085 |


## Take-profit / stop sensitivity: Overnight high/low breakout (avg R per trade, train / holdout)

**Indices** - rows: tp_r, columns: stop_frac = [0.25, 0.5]

| tp_r | 0.25 | 0.5 |
|---|---|---|
| 1.0 | 0.199 / 0.185 | 0.022 / 0.037 |
| 2.0 | 0.191 / 0.166 | 0.036 / -0.005 |
| None | 0.185 / 0.046 | 0.034 / -0.023 |

**Commodities** - rows: tp_r, columns: stop_frac = [0.25, 0.5]

| tp_r | 0.25 | 0.5 |
|---|---|---|
| 1.0 | 0.115 / 0.013 | 0.046 / -0.048 |
| 2.0 | 0.169 / -0.059 | 0.031 / -0.046 |
| None | 0.13 / -0.1 | 0.029 / -0.064 |
