# Day-trading lab: research-backed intraday strategies for prop evaluations

Generated 2026-11-29. Markets ES NQ YM GC CL NG, real 60-minute bars (Jul 2024 - Nov 2026). Training 2024-09-01 to 2025-12-18, holdout after. Costs $4.50/round turn (+$1.50 micro) and 1 tick slippage per market/stop fill. FOMC days skipped. Re-run: `cd backend && python -m app.lab.study`.

## Verdict (revalidation 2026-11-29)

- **Nothing passes on the corrected hourly engine.** Two simulator faults inflated every breakout result before this date: (1) days on which both sides of an OCO breakout triggered inside the same hour were skipped. Those are whipsaw days, mostly full losses, so skipping them used hindsight. They are now resolved by the bar-path rule (worst case: the worse side). (2) a bar that opened beyond a resting target or stop never filled it. With both fixed, the hourly engine matches 5-minute truth for the opening-range breakout to within 0.003R/trade on the 2 months that have 5-minute bars.
- **CHAMELEON (opening-range breakout) has no edge** once whipsaw days count: about 0R/trade in training and holdout. **WIZARD (overnight high/low breakout)** passes under the OHLC model only. Its stop sits inside one hourly bar, the strict worst case loses heavily, and the 2-month 5-minute check shows about 0R/trade (OHLC bias +0.08R/trade). Both products are **paused** (no live orders) and their pages show the corrected numbers.
- **Round-number breaks (Osler 2003)** looked very strong on hourly bars (t > 9) for the same reason: the stop is inside the bar. On 5-minute bars the result is slightly negative. Round-number reversals and false breaks, the VWAP/EMA pullback, the high-volatility filter (Nagel 2012) and volatility-managed sizing (Moreira and Muir 2017) did not help on hourly data either.
- Closest to the gates with wide stops (hourly data is reliable for these): Fibonacci 61.8% pullback on the indices (training t about 1.9), std-dev pivot bands on the indices (t about 1.8), market-profile 80% rule pooled (t about 1.9, worst case 1.0). None is adoptable. These are the first candidates for the 1-minute study.
- **Next step: 1-minute history (Databento backfill, about 2 years) and the 5-minute lab** (`python -m app.lab.study5`). That is the only data that can decide the tight-stop ideas (overnight break, round numbers, false breakouts, spike fades with order flow).

## Fill model (calibrated)

On 16,450 cases where an hourly bar touched both a stop and a target, 5-minute data shows the stop really came first 50% of the time (so 'stop first' is a coin flip), while the OHLC path rule (up bar: low then high; down bar: high then low) was right 79.5% of the time. Primary model: OHLC rule; stress model: strict worst case. The 79.5% is about the order of two levels inside one bar. It does not make results with stops inside one hourly bar reliable: measured on the same orders, those are overstated (overnight break +0.08R/trade, round-number break +0.35R/trade versus 5-minute bars). Limit orders fill only if price trades through by one tick.

## Every strategy family (best config chosen on training; holdout shown for transparency)

| Family | Type | Scope | Best training config | Train avg R (t, n) | Train worst case (t) | Markets + | Grid breadth | Gate | Holdout avg R (t, n) |
|---|---|---|---|---|---|---|---|---|---|
| RSI divergence | REV | All six | `{'lb': 8, 'tp_r': 1.5, 'confirm': False}` | -0.028 (-0.22, 81) | -0.156 (-1.25) | 3/6 | 0.0 | fail | -0.085 (-0.57, 57) |
| Std-dev spike fade | REV | Indices | `{'k': 1.0, 'confirm': True, 'tp': 'open', 'hv': None}` | 0.058 (0.52, 114) | 0.058 (0.52) | 2/3 | 0.0 | — | 0.009 (0.06, 73) |
| Std-dev spike fade | REV | Commodities | `{'k': 1.0, 'confirm': False, 'tp': 'open', 'hv': None}` | -0.369 (-2.51, 156) | -0.369 (-2.51) | 1/3 | 0.0 | — | -0.081 (-0.34, 104) |
| Std-dev spike fade | REV | All six | `{'k': 1.0, 'confirm': True, 'tp': 'open', 'hv': None}` | 0.005 (0.05, 170) | 0.005 (0.05) | 3/6 | 0.0 | fail | 0.094 (0.77, 114) |
| Std-dev pivot bands | REV | Indices | `{'k': 1.5, 'stop_ext': 1.0, 'tp': 'pivot'}` | 0.125 (1.76, 181) | 0.143 (2.01) | 3/3 | 0.33 | — | 0.028 (0.33, 169) |
| Std-dev pivot bands | REV | Commodities | `{'k': 1.5, 'stop_ext': 0.5, 'tp': 'half'}` | 0.088 (0.47, 129) | -0.016 (-0.09) | 2/3 | 0.0 | — | -0.007 (-0.07, 116) |
| Std-dev pivot bands | REV | All six | `{'k': 2.0, 'stop_ext': 1.0, 'tp': 'pivot'}` | 0.145 (1.25, 187) | 0.133 (1.15) | 4/6 | 0.08 | fail | -0.184 (-1.74, 184) |
| Liquidity sweep (PDH/PDL, overnight) | REV | Indices | `{'pools': 'on', 'tp_r': 2.0, 'entry': 'market', 'hv': 0.6}` | 0.135 (1.5, 172) | 0.117 (1.31) | 3/3 | 0.11 | — | 0.061 (0.81, 224) |
| Liquidity sweep (PDH/PDL, overnight) | REV | Commodities | `{'pools': 'pd', 'tp_r': 2.0, 'entry': 'market', 'hv': None}` | 0.03 (0.58, 446) | 0.023 (0.44) | 2/3 | 0.0 | — | 0.039 (0.62, 285) |
| Liquidity sweep (PDH/PDL, overnight) | REV | All six | `{'pools': 'on', 'tp_r': 2.0, 'entry': 'retest', 'hv': 0.6}` | 0.024 (0.23, 146) | -0.164 (-1.91) | 3/6 | 0.0 | fail | -0.051 (-0.54, 173) |
| Opening-range false breakout | REV | Indices | `{'tp': 2.0, 'wide_only': True, 'hv': 0.6}` | 0.198 (1.27, 65) | 0.198 (1.27) | 3/3 | 0.06 | — | 0.062 (0.48, 85) |
| Opening-range false breakout | REV | Commodities | `{'tp': 1.0, 'wide_only': False, 'hv': 0.6}` | 0.1 (1.46, 169) | 0.03 (0.43) | 3/3 | 0.12 | — | -0.105 (-1.46, 157) |
| Opening-range false breakout | REV | All six | `{'tp': 2.0, 'wide_only': True, 'hv': 0.6}` | 0.128 (1.33, 153) | 0.108 (1.13) | 5/6 | 0.19 | fail | -0.004 (-0.05, 173) |
| Round-number reversal (Osler: take-profit clusters) | REV | Indices | `{'k': 0.25, 'stop_atr': 0.25, 'tp_r': 1.0, 'hv': 0.6}` | 0.246 (0.78, 147) | -0.615 (-5.64) | 2/3 | 0.0 | — | 0.015 (0.14, 210) |
| Round-number reversal (Osler: take-profit clusters) | REV | Commodities | `{'k': 0.25, 'stop_atr': 0.25, 'tp_r': 1.0, 'hv': 0.6}` | 0.194 (1.02, 258) | -0.533 (-8.05) | 3/3 | 0.06 | — | 0.253 (1.75, 216) |
| Round-number reversal (Osler: take-profit clusters) | REV | All six | `{'k': 0.25, 'stop_atr': 0.25, 'tp_r': 1.0, 'hv': 0.6}` | 0.213 (1.28, 405) | -0.565 (-9.63) | 5/6 | 0.12 | fail | 0.135 (1.5, 426) |
| Round-number break (Osler: stop cascades) | MOM | Indices | `{'k': 0.5, 'buf_ticks': 1, 'tp': 1.5, 'stop_atr': 0.25}` | 0.356 (9.25, 823) | -0.949 (-65.39) | 3/3 | 1.0 | needs 1-min | 0.26 (5.98, 631) |
| Round-number break (Osler: stop cascades) | MOM | Commodities | `{'k': 0.5, 'buf_ticks': 4, 'tp': 1.5, 'stop_atr': 0.25}` | 0.175 (4.48, 840) | -0.998 (-56.98) | 3/3 | 0.75 | needs 1-min | 0.212 (4.67, 617) |
| Round-number break (Osler: stop cascades) | MOM | All six | `{'k': 0.5, 'buf_ticks': 4, 'tp': 1.5, 'stop_atr': 0.25}` | 0.257 (9.34, 1657) | -0.983 (-89.44) | 6/6 | 1.0 | — | 0.23 (7.3, 1245) |
| Round-number liquidity grab (false break) | REV | Indices | `{'k': 0.5, 'max_poke': 0.5, 'tp_r': 1.0, 'hv': None}` | 0.066 (1.65, 564) | -0.078 (-1.94) | 3/3 | 0.44 | — | -0.016 (-0.36, 462) |
| Round-number liquidity grab (false break) | REV | Commodities | `{'k': 0.5, 'max_poke': 0.5, 'tp_r': 2.0, 'hv': 0.6}` | -0.061 (-0.74, 222) | -0.143 (-1.79) | 1/3 | 0.0 | — | -0.052 (-0.62, 217) |
| Round-number liquidity grab (false break) | REV | All six | `{'k': 0.5, 'max_poke': 0.25, 'tp_r': 2.0, 'hv': 0.6}` | 0.021 (0.28, 291) | -0.064 (-0.88) | 4/6 | 0.0 | fail | 0.002 (0.02, 332) |
| VWAP / 20 EMA pullback on trend days | MOM | Indices | `{'ma': 'ema20', 'ext': 0.5, 'stop_atr': 1.0, 'tp': 2.0}` | 0.103 (1.04, 159) | 0.077 (0.82) | 2/3 | 0.06 | fail | 0.106 (0.87, 96) |
| VWAP / 20 EMA pullback on trend days | MOM | Commodities | `{'ma': 'vwap', 'ext': 1.0, 'stop_atr': 1.0, 'tp': 2.0}` | -0.016 (-0.13, 82) | -0.002 (-0.02) | 1/3 | 0.0 | fail | -0.087 (-0.66, 43) |
| VWAP / 20 EMA pullback on trend days | MOM | All six | `{'ma': 'ema20', 'ext': 0.5, 'stop_atr': 1.0, 'tp': 2.0}` | 0.029 (0.38, 283) | 0.008 (0.11) | 3/6 | 0.0 | — | 0.081 (0.93, 165) |
| Market-profile 80% rule | REV | Indices | `{'confirm': 1, 'tp': 'opposite', 'stop_mode': 'edge'}` | 0.127 (1.57, 257) | 0.091 (1.12) | 3/3 | 0.38 | — | -0.02 (-0.26, 171) |
| Market-profile 80% rule | REV | Commodities | `{'confirm': 1, 'tp': 'poc', 'stop_mode': 'extreme'}` | 0.109 (1.77, 162) | 0.077 (1.23) | 3/3 | 0.5 | — | 0.019 (0.37, 103) |
| Market-profile 80% rule | REV | All six | `{'confirm': 1, 'tp': 'poc', 'stop_mode': 'extreme'}` | 0.07 (1.95, 351) | 0.038 (1.04) | 5/6 | 0.5 | fail | -0.011 (-0.3, 216) |
| Fair value gap retrace (SMC) | MOM | Indices | `{'disp': 1.5, 'entry': 'top', 'tp_r': 1.5, 'bos': False}` | -0.102 (-2.13, 279) | -0.132 (-2.82) | 0/3 | 0.0 | fail | 0.074 (1.41, 226) |
| Fair value gap retrace (SMC) | MOM | Commodities | `{'disp': 1.0, 'entry': 'mid', 'tp_r': 1.5, 'bos': True}` | 0.037 (0.44, 104) | 0.003 (0.04) | 2/3 | 0.0 | fail | 0.031 (0.32, 81) |
| Fair value gap retrace (SMC) | MOM | All six | `{'disp': 1.5, 'entry': 'top', 'tp_r': 3.0, 'bos': True}` | -0.064 (-1.6, 407) | -0.069 (-1.73) | 1/6 | 0.0 | — | 0.084 (1.74, 297) |
| Order block retest (SMC) | MOM | Indices | `{'nbos': 10, 'entry': 'mid', 'tp_r': 3.0}` | 0.042 (0.29, 120) | -0.011 (-0.09) | 1/3 | 0.25 | fail | -0.049 (-0.31, 58) |
| Order block retest (SMC) | MOM | Commodities | `{'nbos': 10, 'entry': 'mid', 'tp_r': 3.0}` | 0.131 (0.96, 109) | -0.012 (-0.1) | 2/3 | 0.08 | fail | 0.227 (1.08, 45) |
| Order block retest (SMC) | MOM | All six | `{'nbos': 10, 'entry': 'mid', 'tp_r': 2.0}` | 0.118 (0.91, 105) | -0.174 (-2.07) | 5/6 | 0.17 | — | -0.002 (-0.02, 67) |
| Fibonacci 50/61.8 pullback | MOM | Indices | `{'imp': 0.5, 'level': 0.618, 'stop_lvl': 0.786, 'tp': 'ext1272'}` | 0.307 (1.94, 173) | 0.326 (2.07) | 3/3 | 0.25 | fail | -0.197 (-1.55, 147) |
| Fibonacci 50/61.8 pullback | MOM | Commodities | `{'imp': 0.5, 'level': 0.5, 'stop_lvl': 1.0, 'tp': 'ext0'}` | 0.04 (0.46, 117) | -0.005 (-0.08) | 2/3 | 0.06 | fail | 0.095 (1.14, 70) |
| Fibonacci 50/61.8 pullback | MOM | All six | `{'imp': 0.5, 'level': 0.618, 'stop_lvl': 1.0, 'tp': 'ext1272'}` | 0.095 (1.47, 313) | 0.095 (1.48) | 4/6 | 0.25 | — | -0.044 (-0.68, 220) |
| Opening-range breakout, compressed days | MOM | Indices | `{'tp_r': None, 'nr': 0.5}` | 0.081 (1.27, 472) | 0.081 (1.27) | 3/3 | 0.11 | fail | -0.092 (-1.71, 363) |
| Opening-range breakout, compressed days | MOM | Commodities | `{'tp_r': None, 'nr': 0.7}` | 0.007 (0.15, 683) | 0.007 (0.15) | 2/3 | 0.0 | fail | -0.045 (-0.8, 493) |
| Opening-range breakout, compressed days | MOM | All six | `{'tp_r': None, 'nr': 0.5}` | 0.04 (0.93, 972) | 0.04 (0.93) | 4/6 | 0.0 | — | -0.052 (-1.15, 725) |
| Overnight high/low breakout | MOM | Indices | `{'tp_r': 1.0, 'stop_frac': 0.25}` | 0.18 (4.33, 527) | -0.752 (-25.09) | 3/3 | 0.5 | needs 1-min | 0.157 (3.25, 399) |
| Overnight high/low breakout | MOM | Commodities | `{'tp_r': 2.0, 'stop_frac': 0.25}` | 0.159 (2.72, 522) | -0.586 (-13.38) | 3/3 | 0.67 | needs 1-min | -0.062 (-1.02, 384) |
| Overnight high/low breakout | MOM | All six | `{'tp_r': 1.0, 'stop_frac': 0.25}` | 0.147 (4.96, 1049) | -0.691 (-29.81) | 6/6 | 0.5 | — | 0.085 (2.49, 783) |

Gate: PASS needs the gate under both the OHLC model and the strict worst case; 'needs 1-min' = passes under OHLC only (stop inside one hourly bar, undecidable on hourly data).

## Locked candidates, product revalidation and prop outcomes (risk per trade and daily stop chosen on training)

### REVALIDATION CHAMELEON: opening-range breakout, fixed config

Training -0.011R/trade (t -0.42, n 1258); holdout -0.015R/trade (t -0.52, n 953); holdout by market: ES -0.002, NQ -0.039, YM -0.003, GC 0.039, CL -0.08, NG -0.002

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 15% | none | 38 / 60 | **8 / 88 / 4** | 21.0 | $-4,759 | $8,429 | $-1,346 | $-2,714 | 0.95 |
| Apex Trader Funding 50K | 12.5% | 2.0 | 31 / 67 | **10 / 87 / 3** | 20.0 | $-4,768 | $9,451 | $-935 | $-3,490 | 0.95 |
| Take Profit Trader 50K | 15% | none | 38 / 60 | **9 / 87 / 4** | 20.0 | $-5,175 | $8,803 | $-1,346 | $-2,804 | 0.94 |

### REVALIDATION WIZARD: overnight-liquidity breakout, fixed config (hourly OHLC; tight stop, see stress test)

Training 0.15R/trade (t 5.0, n 1010); holdout 0.072R/trade (t 2.08, n 759); holdout by market: ES 0.123, NQ 0.094, YM 0.194, GC 0.054, CL -0.056, NG 0.013

| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |
|---|---|---|---|---|---|---|---|---|---|---|
| Topstep 50K | 10% | none | 69 / 6 | **36 / 35 / 28** | 28.0 | $5,871 | $4,404 | $-896 | $-3,268 | 1.12 |
| Apex Trader Funding 50K | 7.5% | 2.0 | 74 / 0 | **35 / 26 / 39** | 29.0 | $6,005 | $3,563 | $-553 | $-2,184 | 1.14 |
| Take Profit Trader 50K | 10% | 2.0 | 71 / 10 | **36 / 35 / 28** | 28.5 | $6,534 | $3,666 | $-565 | $-2,461 | 1.14 |

## Stress test: strict worst case (stop assumed whenever it lies inside the fill bar; worse side of a same-hour OCO)

| Strategy | Train avg R (t) | Holdout avg R (t) |
|---|---|---|
| Opening-range breakout, compressed days (All six) | -0.015 (-0.61) | -0.025 (-0.88) |
| Overnight high/low breakout (All six) | -0.688 (-29.11) | -0.628 (-22.11) |

## Take-profit / stop sensitivity: Opening-range breakout, compressed days (avg R per trade, train / holdout)

**Indices** - rows: tp_r, columns: nr = [0.5, 0.7, 1.0]

| tp_r | 0.5 | 0.7 | 1.0 |
|---|---|---|---|
| 1.0 | 0.001 / -0.045 | -0.002 / -0.015 | -0.007 / 0.003 |
| 2.0 | 0.025 / -0.089 | 0.007 / -0.05 | 0.007 / -0.031 |
| None | 0.081 / -0.092 | 0.051 / -0.075 | 0.037 / -0.048 |

**Commodities** - rows: tp_r, columns: nr = [0.5, 0.7, 1.0]

| tp_r | 0.5 | 0.7 | 1.0 |
|---|---|---|---|
| 1.0 | -0.037 / 0.007 | -0.033 / -0.014 | -0.046 / -0.02 |
| 2.0 | 0.007 / -0.015 | 0.006 / -0.035 | -0.02 / -0.042 |
| None | 0.001 / -0.012 | 0.007 / -0.045 | -0.019 / -0.051 |


## Take-profit / stop sensitivity: Overnight high/low breakout (avg R per trade, train / holdout)

**Indices** - rows: tp_r, columns: stop_frac = [0.25, 0.5]

| tp_r | 0.25 | 0.5 |
|---|---|---|
| 1.0 | 0.18 / 0.157 | -0.0 / 0.005 |
| 2.0 | 0.164 / 0.131 | 0.013 / -0.043 |
| None | 0.159 / -0.006 | 0.012 / -0.063 |

**Commodities** - rows: tp_r, columns: stop_frac = [0.25, 0.5]

| tp_r | 0.25 | 0.5 |
|---|---|---|
| 1.0 | 0.113 / 0.01 | 0.039 / -0.051 |
| 2.0 | 0.159 / -0.062 | 0.024 / -0.048 |
| None | 0.12 / -0.102 | 0.023 / -0.067 |
