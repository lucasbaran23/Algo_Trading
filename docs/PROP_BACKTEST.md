# Prop-firm backtest: researched intraday strategies (INTERNAL - describes the CHAMELEON core; do not publish)

Real 60-minute futures bars (Yahoo, Jul 2024 - Nov 2026, ~580 sessions per market). Configs were locked on the first 60% of sessions; **all numbers below are out-of-sample** (from 2025-12-18) unless marked IS. Costs: $4.50 per round turn per full contract ($1.50 micro) + 1 tick slippage per entry/stop/time exit. Firm rules are the templates in `backend/data/firms.json` (not verified). Re-run: `cd backend && python -m app.research.propsim`.

## Summary: best risk per trade for each firm (out-of-sample)

| Portfolio | Firm | Best risk/trade | Eval pass % | Fail % | No-edge pass % | Median days to pass | Net P&L | Max drawdown | Worst day | Worst month |
|---|---|---|---|---|---|---|---|---|---|---|
| All six | Topstep 50K | 15% ($300) | **63.4** | 33.8 | 13.0 | 22.0 | $16,842 | $4,013 | $-1,231 | $-2,353 |
| All six | Apex Trader Funding 50K | 15% ($375) | **66.2** | 33.8 | 16.9 | 15.0 | $24,979 | $4,979 | $-1,317 | $-2,992 |
| All six | Take Profit Trader 50K | 15% ($300) | **63.8** | 33.8 | 13.1 | 22.0 | $17,186 | $3,977 | $-1,231 | $-2,397 |
| Commodities (GC CL NG) | Topstep 50K | 20% ($400) | **75.6** | 24.4 | 13.1 | 21.0 | $19,132 | $3,855 | $-1,126 | $-1,548 |
| Commodities (GC CL NG) | Apex Trader Funding 50K | 15% ($375) | **83.4** | 16.6 | 18.7 | 24.0 | $18,107 | $3,689 | $-1,098 | $-1,667 |
| Commodities (GC CL NG) | Take Profit Trader 50K | 20% ($400) | **75.6** | 24.4 | 13.1 | 21.0 | $19,670 | $3,718 | $-1,126 | $-1,528 |
| Indices (ES NQ YM) | Topstep 50K | 25% ($500) | **43.8** | 55.0 | 9.5 | 17.0 | $8,894 | $5,521 | $-1,411 | $-2,636 |
| Indices (ES NQ YM) | Apex Trader Funding 50K | 15% ($375) | **53.1** | 30.0 | 15.6 | 24.0 | $7,463 | $3,532 | $-899 | $-1,341 |
| Indices (ES NQ YM) | Take Profit Trader 50K | 25% ($500) | **43.8** | 55.0 | 9.5 | 17.0 | $8,894 | $5,521 | $-1,411 | $-2,636 |

**Read this before trading it**

- Out-of-sample is ~11 months and the evaluation windows overlap, so pass rates are estimates with wide error bars (think +/-15 points).
- Hourly bars: entries/exits inside an hour are modelled conservatively (stop assumed before target in the same bar). 1-minute data (Databento backfill) would give exact fills; re-run after loading it.
- The per-trade edge is modest (profit factor ~1.2-1.4). Most of the prop advantage comes from sizing: 10-20% of the drawdown per trade is the sweet spot; below that the target is rarely reached in 60 days, above it the fail rate climbs fast.
- The 'best risk' column is picked from these same out-of-sample results, so treat it as a guide; 15% of the drawdown per trade is best or close to best in most rows and is the sensible default.
- NQ and CL were the weakest markets out-of-sample; they stay in because removing them after seeing the results would be hindsight.
- Firm rules are templates (backend/data/firms.json); check your firm's current rules, news restrictions and contract limits.
- Past results do not guarantee future results. This is research, not investment advice.

## The strategy

**Opening-range breakout with a narrow-range filter** (Crabel 1990; Zarattini & Aziz 2023). Range = first session hour (ES/NQ/YM 9-10 ET, CL/NG 9-10, GC 8-9). Trade only when today's range is narrower than most of the last 20 days. Enter on the first break of the range high (long) or low (short); stop at the opposite side; target 1x the range (indices) or 2x (commodities); otherwise exit at the last session hour. One trade per market per day, flat every day.

## Strategies tested (one config per asset group, chosen in-sample; R = P&L / risk)

| Strategy | Group | Chosen config | IS avg R (t) | OOS avg R (t) | OOS PF | Grid configs OOS-positive | Verdict |
|---|---|---|---|---|---|---|---|
| Intraday momentum (first hour -> last hours) | Indices | `{'thr': 1.0, 'sl': None, 'hold': 2, 'trend': True}` | 0.116 (1.59) | 0.012 (0.15) | 1.04 | 75% | reject |
| Intraday momentum (first hour -> last hours) | Commodities | `{'thr': 1.0, 'sl': None, 'hold': 2, 'trend': False}` | 0.016 (0.33) | -0.073 (-1.32) | 0.79 | 4% | reject |
| Opening-range breakout (first hour) | Indices | `{'stop_frac': 1.0, 'tp_mult': 1.0, 'filt': 'narrow'}` | 0.217 (4.47) | 0.073 (1.49) | 1.21 | 50% | **KEEP** |
| Opening-range breakout (first hour) | Commodities | `{'stop_frac': 1.0, 'tp_mult': 2.0, 'filt': 'narrow'}` | 0.305 (5.27) | 0.173 (2.51) | 1.4 | 50% | **KEEP** |
| Noise-area momentum | Indices | `{'mult': 1.0, 'exit_mode': 'band', 'trend': False}` | 0.001 (0.02) | -0.073 (-1.03) | 0.85 | 25% | reject |
| Noise-area momentum | Commodities | `{'mult': 2.0, 'exit_mode': 'close', 'trend': False}` | 0.084 (0.51) | -0.076 (-0.38) | 0.91 | 8% | reject |
| Overnight gap fade | Indices | `{'z': 1.0, 'sl_mult': 2.0, 'tp_mode': 'fill'}` | 0.062 (2.15) | 0.007 (0.24) | 1.04 | 89% | reject |
| Overnight gap fade | Commodities | `{'z': 2.0, 'sl_mult': 1.0, 'tp_mode': 'fill'}` | -0.028 (-0.43) | -0.08 (-1.44) | 0.59 | 22% | reject |

Sources: Intraday momentum (first hour -> last hours): Gao, Han, Li & Zhou (2018) J. Financial Economics; Baltussen, Da, Lammers & Martens (2021) J. Financial Economics; Noise-area momentum: Zarattini, Aziz & Barbon (2024) SSRN 4824172; Opening-range breakout (first hour): Crabel (1990); Zarattini & Aziz (2023) SSRN 4416622; Overnight gap fade: Berkman, Koch, Tuttle & Zhang (2012) JFQA; Lou, Polk & Skouras (2019) J. Financial Economics

## Per market (1 contract, out-of-sample)

| Market | Trades | Net P&L | Avg/trade | Win % | PF | t | Max DD | Avg risk/contract | IS avg/trade (t) |
|---|---|---|---|---|---|---|---|---|---|
| ES | 103 | $16,112 | $156 | 56.3 | 1.38 | 1.44 | $6,926 | $1,176 | $214 (2.42) |
| NQ | 99 | $-3,196 | $-32 | 51.5 | 0.97 | -0.12 | $27,537 | $3,138 | $465 (2.72) |
| YM | 111 | $10,210 | $92 | 55.0 | 1.25 | 1.04 | $6,170 | $1,134 | $86 (1.33) |
| GC | 133 | $39,932 | $300 | 48.1 | 1.3 | 1.25 | $20,422 | $2,265 | $400 (3.82) |
| CL | 150 | $4,635 | $31 | 47.3 | 1.07 | 0.33 | $7,652 | $1,011 | $65 (1.67) |
| NG | 147 | $8,909 | $61 | 56.5 | 1.42 | 1.67 | $1,848 | $441 | $87 (2.26) |

## Portfolio: All six

### Topstep 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit none, max 5 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.16 | **0.0** | 0.0 | 100.0 | — | $1,919 | $762 | $-205 | 1.19 | 1.4 |
| 10% ($200) | 0.23 | **54.5** | 11.7 | 33.8 | 47.5 | $10,429 | $2,643 | $-587 | 1.31 | 2.65 |
| 15% ($300) | 0.31 | **63.4** | 33.8 | 2.8 | 22.0 | $16,842 | $4,013 | $-1,231 | 1.27 | 2.65 |
| 20% ($400) | 0.37 | **58.7** | 39.0 | 2.3 | 17.0 | $23,928 | $5,441 | $-1,668 | 1.27 | 2.59 |
| 25% ($500) | 0.43 | **54.9** | 45.1 | 0.0 | 14.0 | $27,123 | $7,582 | $-2,274 | 1.24 | 2.38 |

No-edge baseline (same trades, random signs) at 15% risk: **13.0%** pass.

### Apex Trader Funding 50K (target $3,000, max drawdown $2,500 trailing intraday, daily loss limit none, max 10 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($125) | 0.17 | **0.5** | 0.0 | 99.5 | 54.0 | $4,393 | $1,061 | $-428 | 1.28 | 2.16 |
| 10% ($250) | 0.28 | **50.2** | 39.9 | 9.9 | 28.0 | $12,493 | $3,219 | $-1,043 | 1.26 | 2.39 |
| 15% ($375) | 0.39 | **66.2** | 33.8 | 0.0 | 15.0 | $24,979 | $4,979 | $-1,317 | 1.29 | 2.8 |
| 20% ($500) | 0.51 | **52.1** | 47.9 | 0.0 | 10.0 | $30,976 | $7,557 | $-2,274 | 1.26 | 2.55 |
| 25% ($625) | 0.63 | **46.0** | 54.0 | 0.0 | 6.0 | $40,569 | $9,939 | $-2,752 | 1.27 | 2.63 |

No-edge baseline (same trades, random signs) at 15% risk: **16.9%** pass.

### Take Profit Trader 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit $1,100, max 6 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.16 | **0.0** | 0.0 | 100.0 | — | $1,919 | $762 | $-205 | 1.19 | 1.4 |
| 10% ($200) | 0.23 | **54.0** | 11.7 | 34.3 | 47.0 | $10,804 | $2,615 | $-587 | 1.32 | 2.7 |
| 15% ($300) | 0.32 | **63.8** | 33.8 | 2.3 | 22.0 | $17,186 | $3,977 | $-1,231 | 1.27 | 2.67 |
| 20% ($400) | 0.39 | **59.2** | 38.0 | 2.8 | 16.0 | $25,233 | $5,252 | $-1,668 | 1.28 | 2.68 |
| 25% ($500) | 0.46 | **59.6** | 39.9 | 0.5 | 14.0 | $29,928 | $7,427 | $-2,274 | 1.26 | 2.55 |

No-edge baseline (same trades, random signs) at 15% risk: **13.1%** pass.


## Portfolio: Commodities (GC CL NG)

### Topstep 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit none, max 5 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.18 | **0.0** | 0.0 | 100.0 | — | $2,794 | $509 | $-205 | 1.4 | 2.17 |
| 10% ($200) | 0.3 | **27.3** | 0.0 | 72.7 | 42.0 | $8,731 | $1,906 | $-568 | 1.39 | 2.61 |
| 15% ($300) | 0.4 | **51.7** | 34.1 | 14.1 | 26.0 | $12,961 | $2,806 | $-763 | 1.31 | 2.5 |
| 20% ($400) | 0.52 | **75.6** | 24.4 | 0.0 | 21.0 | $19,132 | $3,855 | $-1,126 | 1.33 | 2.64 |
| 25% ($500) | 0.65 | **55.6** | 44.4 | 0.0 | 18.0 | $22,082 | $5,289 | $-1,404 | 1.3 | 2.5 |

No-edge baseline (same trades, random signs) at 15% risk: **13.1%** pass.

### Apex Trader Funding 50K (target $3,000, max drawdown $2,500 trailing intraday, daily loss limit none, max 10 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($125) | 0.21 | **0.0** | 0.0 | 100.0 | — | $3,193 | $862 | $-234 | 1.31 | 1.89 |
| 10% ($250) | 0.35 | **33.7** | 20.0 | 46.3 | 31.0 | $8,256 | $2,366 | $-615 | 1.26 | 2.02 |
| 15% ($375) | 0.49 | **83.4** | 16.6 | 0.0 | 24.0 | $18,107 | $3,689 | $-1,098 | 1.33 | 2.64 |
| 20% ($500) | 0.67 | **46.8** | 53.2 | 0.0 | 12.5 | $23,685 | $5,151 | $-1,479 | 1.31 | 2.56 |
| 25% ($625) | 0.85 | **43.4** | 56.6 | 0.0 | 8.0 | $30,575 | $6,160 | $-1,962 | 1.32 | 2.58 |

No-edge baseline (same trades, random signs) at 15% risk: **18.7%** pass.

### Take Profit Trader 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit $1,100, max 6 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.18 | **0.0** | 0.0 | 100.0 | — | $2,794 | $509 | $-205 | 1.4 | 2.17 |
| 10% ($200) | 0.3 | **27.3** | 0.0 | 72.7 | 42.0 | $8,731 | $1,906 | $-568 | 1.39 | 2.61 |
| 15% ($300) | 0.4 | **51.7** | 34.1 | 14.1 | 26.0 | $13,016 | $2,806 | $-763 | 1.31 | 2.5 |
| 20% ($400) | 0.53 | **75.6** | 24.4 | 0.0 | 21.0 | $19,670 | $3,718 | $-1,126 | 1.34 | 2.68 |
| 25% ($500) | 0.66 | **55.6** | 44.4 | 0.0 | 18.0 | $22,438 | $5,327 | $-1,479 | 1.3 | 2.5 |

No-edge baseline (same trades, random signs) at 15% risk: **13.1%** pass.


## Portfolio: Indices (ES NQ YM)

### Topstep 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit none, max 5 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.1 | **0.0** | 0.0 | 100.0 | — | $-875 | $875 | $-188 | 0.69 | -1.68 |
| 10% ($200) | 0.13 | **0.0** | 0.0 | 100.0 | — | $2,242 | $1,571 | $-376 | 1.19 | 1.31 |
| 15% ($300) | 0.21 | **38.1** | 28.1 | 33.8 | 29.0 | $4,994 | $2,582 | $-864 | 1.22 | 1.55 |
| 20% ($400) | 0.26 | **41.9** | 54.4 | 3.8 | 21.0 | $6,675 | $4,471 | $-1,116 | 1.19 | 1.4 |
| 25% ($500) | 0.32 | **43.8** | 55.0 | 1.2 | 17.0 | $8,894 | $5,521 | $-1,411 | 1.19 | 1.42 |

No-edge baseline (same trades, random signs) at 15% risk: **9.5%** pass.

### Apex Trader Funding 50K (target $3,000, max drawdown $2,500 trailing intraday, daily loss limit none, max 10 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($125) | 0.1 | **0.0** | 0.0 | 100.0 | — | $1,200 | $1,009 | $-239 | 1.23 | 1.3 |
| 10% ($250) | 0.17 | **28.1** | 14.4 | 57.5 | 45.0 | $4,237 | $2,288 | $-669 | 1.26 | 1.69 |
| 15% ($375) | 0.24 | **53.1** | 30.0 | 16.9 | 24.0 | $7,463 | $3,532 | $-899 | 1.24 | 1.69 |
| 20% ($500) | 0.32 | **44.4** | 54.4 | 1.2 | 17.0 | $8,894 | $5,521 | $-1,411 | 1.19 | 1.42 |
| 25% ($625) | 0.41 | **42.5** | 56.2 | 1.2 | 12.0 | $11,981 | $7,398 | $-1,727 | 1.2 | 1.51 |

No-edge baseline (same trades, random signs) at 15% risk: **15.6%** pass.

### Take Profit Trader 50K (target $3,000, max drawdown $2,000 trailing eod, daily loss limit $1,100, max 6 contracts)

| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| 5% ($100) | 0.1 | **0.0** | 0.0 | 100.0 | — | $-875 | $875 | $-188 | 0.69 | -1.68 |
| 10% ($200) | 0.13 | **0.0** | 0.0 | 100.0 | — | $2,242 | $1,571 | $-376 | 1.19 | 1.31 |
| 15% ($300) | 0.21 | **38.1** | 28.1 | 33.8 | 29.0 | $4,994 | $2,582 | $-864 | 1.22 | 1.55 |
| 20% ($400) | 0.26 | **41.9** | 54.4 | 3.8 | 21.0 | $6,675 | $4,471 | $-1,116 | 1.19 | 1.4 |
| 25% ($500) | 0.32 | **43.8** | 55.0 | 1.2 | 17.0 | $8,894 | $5,521 | $-1,411 | 1.19 | 1.42 |

No-edge baseline (same trades, random signs) at 15% risk: **9.5%** pass.
