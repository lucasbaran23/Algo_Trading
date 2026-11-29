# THE WIZARD: Markov regime-switching research

Generated 2026-11-29. Same hourly data, costs, fill model and holdout (from 2025-12-18) as CHAMELEON. Re-run: `cd backend && python -m app.wizard.study`.

## Verdict

The hidden Markov model finds real, persistent regimes (slow model: ~0.97 probability of staying in a regime day to day), but **knowing the regime does not improve the intraday playbook out-of-sample**: which strategy works in which regime flips between 2025 and the holdout, momentum does not do better in trend regimes, and fading loses in every regime on hourly bars. THE WIZARD is therefore not used for live signals. Revisit with 1-minute data (the fade playbook is the most penalised by hourly fills).

## Model

- Observations per session: efficiency ratio (directional vs choppy), autocorrelation of hourly returns (continuation vs reversal), range vs normal (volatility). 'fast' = the session itself; 'slow' = 20-session averages.
- Gaussian HMM per asset (3 states fast, 2 slow), refit monthly on earlier sessions only; states labelled TREND / NEUTRAL / MEAN-REVERSION from their means.
- Forecast for each session = yesterday's filtered state probabilities x transition matrix (no smoothing, no look-ahead).
- Playbooks: TREND -> breakouts and momentum; MEAN-REVERSION -> fades; NEUTRAL -> the validated CHAMELEON core.

## Variants (average R per trade after costs)

| Variant | 2025 avg R (t, n) | Holdout avg R (t, n) |
|---|---|---|
| CHAMELEON (flat) | 0.22 (5.36, 709) | 0.115 (2.96, 705) |
| A-priori switching (fast) | 0.014 (0.42, 868) | -0.012 (-0.38, 962) |
| Learned switching (fast) | 0.117 (3.21, 779) | 0.056 (1.91, 912) |
| A-priori switching (slow) | -0.15 (-4.98, 939) | -0.111 (-4.41, 1257) |
| Learned switching (slow) | 0.091 (2.1, 521) | 0.08 (2.59, 921) |
| Regime sizing tilt (slow) | 0.152 (3.33, 533) | 0.115 (2.96, 705) |

## Topstep 50K: evaluation pass / fail % on the holdout

| Variant | 10% | 12.5% | 15% | 20% |
|---|---|---|---|---|
| CHAMELEON (flat) | 43 / 11 | 45 / 40 | 62 / 34 | 57 / 42 |
| A-priori switching (fast) | 0 / 78 | 11 / 87 | 9 / 90 | 9 / 91 |
| Learned switching (fast) | 3 / 22 | 7 / 58 | 18 / 61 | 34 / 52 |
| A-priori switching (slow) | 0 / 95 | 0 / 98 | 1 / 98 | 3 / 97 |
| Learned switching (slow) | 31 / 6 | 44 / 28 | 34 / 50 | 42 / 55 |
| Regime sizing tilt (slow) | 18 / 16 | 30 / 48 | 54 / 32 | 58 / 39 |

## Apex Trader Funding 50K: evaluation pass / fail % on the holdout

| Variant | 10% | 12.5% | 15% | 20% |
|---|---|---|---|---|
| CHAMELEON (flat) | 46 / 39 | 66 / 33 | 71 / 29 | 50 / 50 |
| A-priori switching (fast) | 10 / 86 | 7 / 92 | 14 / 86 | 16 / 84 |
| Learned switching (fast) | 12 / 57 | 28 / 56 | 36 / 52 | 45 / 55 |
| A-priori switching (slow) | 0 / 98 | 2 / 97 | 3 / 96 | 5 / 95 |
| Learned switching (slow) | 45 / 28 | 43 / 45 | 53 / 47 | 38 / 62 |
| Regime sizing tilt (slow) | 36 / 37 | 68 / 31 | 70 / 30 | 46 / 54 |

## Take Profit Trader 50K: evaluation pass / fail % on the holdout

| Variant | 10% | 12.5% | 15% | 20% |
|---|---|---|---|---|
| CHAMELEON (flat) | 43 / 10 | 45 / 40 | 63 / 34 | 57 / 42 |
| A-priori switching (fast) | 0 / 78 | 10 / 87 | 8 / 91 | 10 / 90 |
| Learned switching (fast) | 4 / 22 | 10 / 58 | 18 / 61 | 33 / 53 |
| A-priori switching (slow) | 0 / 95 | 0 / 98 | 1 / 98 | 3 / 97 |
| Learned switching (slow) | 31 / 6 | 44 / 28 | 34 / 51 | 42 / 54 |
| Regime sizing tilt (slow) | 20 / 16 | 31 / 48 | 54 / 32 | 57 / 39 |

## Diagnostic (fast regimes, 3 states, persistence 0.65): avg R by forecast regime

| Component | Period | TREND | NEUTRAL | MEAN-REVERSION |
|---|---|---|---|---|
| Breakout 1x | 2025 | 0.051 (n 491) | 0.167 (n 368) | 0.138 (n 238) |
| Breakout 2x | 2025 | 0.087 (n 491) | 0.213 (n 368) | 0.137 (n 238) |
| Range-edge fade | 2025 | -0.207 (n 488) | -0.361 (n 367) | -0.393 (n 237) |
| Intraday momentum | 2025 | 0.006 (n 328) | -0.006 (n 230) | -0.089 (n 132) |
| Gap fade | 2025 | -0.055 (n 164) | 0.134 (n 109) | -0.076 (n 69) |
| Noise-area momentum | 2025 | -0.057 (n 311) | 0.009 (n 220) | -0.095 (n 130) |
| Breakout 1x | holdout | 0.08 (n 420) | 0.078 (n 491) | 0.167 (n 258) |
| Breakout 2x | holdout | 0.063 (n 420) | 0.052 (n 491) | 0.18 (n 258) |
| Range-edge fade | holdout | -0.262 (n 419) | -0.253 (n 493) | -0.286 (n 257) |
| Intraday momentum | holdout | -0.033 (n 306) | -0.018 (n 327) | -0.1 (n 176) |
| Gap fade | holdout | 0.094 (n 162) | -0.045 (n 176) | -0.026 (n 90) |
| Noise-area momentum | holdout | 0.045 (n 244) | -0.139 (n 285) | -0.068 (n 161) |

## Diagnostic (slow regimes, 2 states, persistence 0.97): avg R by forecast regime

| Component | Period | TREND | NEUTRAL | MEAN-REVERSION |
|---|---|---|---|---|
| Breakout 1x | 2025 | 0.06 (n 367) | — (n 0) | 0.101 (n 527) |
| Breakout 2x | 2025 | 0.118 (n 367) | — (n 0) | 0.095 (n 527) |
| Range-edge fade | 2025 | -0.192 (n 365) | — (n 0) | -0.318 (n 525) |
| Intraday momentum | 2025 | -0.086 (n 240) | — (n 0) | -0.007 (n 322) |
| Gap fade | 2025 | -0.031 (n 123) | — (n 0) | 0.016 (n 159) |
| Noise-area momentum | 2025 | 0.019 (n 221) | — (n 0) | -0.103 (n 323) |
| Breakout 1x | holdout | 0.069 (n 411) | — (n 0) | 0.114 (n 758) |
| Breakout 2x | holdout | 0.032 (n 411) | — (n 0) | 0.113 (n 758) |
| Range-edge fade | holdout | -0.236 (n 411) | — (n 0) | -0.278 (n 758) |
| Intraday momentum | holdout | -0.083 (n 296) | — (n 0) | -0.018 (n 513) |
| Gap fade | holdout | 0.021 (n 164) | — (n 0) | 0.006 (n 264) |
| Noise-area momentum | holdout | -0.227 (n 231) | — (n 0) | 0.028 (n 459) |

## Regime now (slow model, all data)

| Market | Next session | Expected duration (days) |
|---|---|---|
| ES | TREND 97%, MEAN-REVERSION 3% | TREND 32.0, MEAN-REVERSION 25.2 |
| NQ | TREND 97%, MEAN-REVERSION 3% | TREND 36.4, MEAN-REVERSION 51.8 |
| YM | TREND 97%, MEAN-REVERSION 3% | TREND 33.0, MEAN-REVERSION 47.2 |
| GC | TREND 90%, MEAN-REVERSION 10% | TREND 24.1, MEAN-REVERSION 25.7 |
| CL | TREND 97%, MEAN-REVERSION 3% | TREND 36.8, MEAN-REVERSION 41.4 |
| NG | TREND 92%, MEAN-REVERSION 8% | TREND 29.3, MEAN-REVERSION 32.7 |