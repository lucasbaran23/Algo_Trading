# Strategy validation

Generated 2026-11-29T03:05:59+00:00 (data mode `live`). Re-run with `cd backend && python -m app.tools.validate`.

## Rule

```
(the same rule for every strategy, after commissions and slippage):
  parameters are chosen on the first 60% of sessions only; the last 40% is out-of-sample (OOS)
  VALIDATED     OOS trades >= 30, OOS average > 0, OOS t-stat >= 2.0, OOS profit factor >= 1.1
                (and, where a rolling walk-forward exists, its t-stat >= 1.5)
  PROMISING     OOS trades >= 15, OOS average > 0, OOS t-stat >= 1.0
  INSUFFICIENT  fewer than 15 OOS trades
  EXPERIMENTAL  everything else (no demonstrated edge, keep it labelled as such in the product)
```

## Summary

**VALIDATED** 0 · **PROMISING** 6 · **EXPERIMENTAL** 24 · **INSUFFICIENT DATA** 27

## ES

Data: YAHOO (delayed), 42 sessions (2026-10-01 to 2026-11-27), 81% 1-minute bars.

> **Too little history to validate anything** (42 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill ES --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| PROMISING | Noise-area intraday momentum | Published intraday | 18 | 930.42 | 33.3 | 2.84 | 1.23 | — |
| EXPERIMENTAL | Opening range breakout | Published intraday | 16 | 897.34 | 31.2 | 2.25 | 0.86 | — |
| EXPERIMENTAL | VWAP trend following | Published intraday | 117 | 160.49 | 21.4 | 1.38 | 0.77 | — |
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 16 | -51.88 | 31.2 | 0.89 | -0.16 | — |
| EXPERIMENTAL | RSI(2) intraday reversion (control) | Published intraday | 36 | -148.06 | 55.6 | 0.71 | -0.73 | — |
| INSUFFICIENT DATA | σ-extreme fade (swing, daily) | Sigma fade | 8 | 4851.22 | 62.5 | 6.75 | 1.71 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 9 | 520.22 | 44.4 | 2.04 | 0.73 | — |
| INSUFFICIENT DATA | Options key-level playbook (combined) | Options levels | 10 | -8.57 | 50.0 | 0.99 | -0.01 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 13 | -119.31 | 7.7 | 0.78 | -0.25 | — |
| INSUFFICIENT DATA | Pre-FOMC drift | Published intraday | 0 | None | None | None | None | — |

## NQ

Data: YAHOO (delayed), 42 sessions (2026-10-01 to 2026-11-27), 81% 1-minute bars.

> **Too little history to validate anything** (42 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill NQ --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| PROMISING | RSI(2) intraday reversion (control) | Published intraday | 128 | 193.09 | 65.6 | 1.48 | 1.51 | — |
| EXPERIMENTAL | Noise-area intraday momentum | Published intraday | 16 | 954.69 | 37.5 | 1.68 | 0.65 | — |
| EXPERIMENTAL | VWAP trend following | Published intraday | 78 | -276.41 | 19.2 | 0.83 | -0.47 | — |
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 16 | -701.56 | 25.0 | 0.36 | -1.71 | — |
| INSUFFICIENT DATA | σ-extreme fade (swing, daily) | Sigma fade | 9 | 6507.02 | 55.6 | 4.36 | 1.52 | — |
| INSUFFICIENT DATA | Opening range breakout | Published intraday | 14 | 2570.71 | 57.1 | 2.83 | 1.33 | — |
| INSUFFICIENT DATA | Options key-level playbook (combined) | Options levels | 13 | 192.0 | 46.2 | 1.08 | 0.12 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 13 | -325.96 | 15.4 | 0.79 | -0.28 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 5 | -790.39 | 20.0 | 0.34 | -0.99 | — |
| INSUFFICIENT DATA | Pre-FOMC drift | Published intraday | 0 | None | None | None | None | — |

## YM

Data: YAHOO (delayed), 42 sessions (2026-10-01 to 2026-11-27), 81% 1-minute bars.

> **Too little history to validate anything** (42 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill YM --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| PROMISING | VWAP trend following | Published intraday | 43 | 706.16 | 48.8 | 3.5 | 2.24 | — |
| PROMISING | Noise-area intraday momentum | Published intraday | 18 | 851.39 | 50.0 | 4.38 | 1.54 | — |
| PROMISING | Opening range breakout | Published intraday | 16 | 900.62 | 43.8 | 3.01 | 1.39 | — |
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 16 | -38.75 | 37.5 | 0.81 | -0.34 | — |
| EXPERIMENTAL | RSI(2) intraday reversion (control) | Published intraday | 32 | -294.06 | 56.2 | 0.43 | -1.61 | — |
| INSUFFICIENT DATA | σ-extreme fade (swing, daily) | Sigma fade | 10 | 2258.73 | 60.0 | 4.43 | 1.49 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 9 | -4.15 | 44.4 | 0.99 | -0.01 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 8 | -315.52 | 25.0 | 0.47 | -0.87 | — |
| INSUFFICIENT DATA | Pre-FOMC drift | Published intraday | 0 | None | None | None | None | — |

## GC

Data: YAHOO (delayed), 42 sessions (2026-10-01 to 2026-11-27), 81% 1-minute bars.

> **Too little history to validate anything** (42 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill GC --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| EXPERIMENTAL | VWAP trend following | Published intraday | 70 | 186.85 | 38.6 | 1.41 | 0.93 | — |
| EXPERIMENTAL | σ-extreme fade (swing, daily) | Sigma fade | 39 | 940.07 | 51.3 | 1.46 | 0.86 | — |
| EXPERIMENTAL | RSI(2) intraday reversion (control) | Published intraday | 40 | 157.0 | 67.5 | 1.4 | 0.79 | — |
| EXPERIMENTAL | Opening range breakout | Published intraday | 16 | -451.87 | 37.5 | 0.68 | -0.61 | — |
| EXPERIMENTAL | Noise-area intraday momentum | Published intraday | 33 | -167.42 | 30.3 | 0.71 | -0.69 | — |
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 17 | -152.06 | 35.3 | 0.6 | -0.71 | — |
| INSUFFICIENT DATA | Options key-level playbook (combined) | Options levels | 3 | 1720.76 | 33.3 | 3.06 | 0.57 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 12 | -321.41 | 33.3 | 0.68 | -0.55 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 13 | -466.55 | 15.4 | 0.41 | -1.38 | — |

## CL

Data: YAHOO (delayed), 42 sessions (2026-10-01 to 2026-11-27), 81% 1-minute bars.

> **Too little history to validate anything** (42 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill CL --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| PROMISING | Noise-area intraday momentum | Published intraday | 22 | 215.0 | 45.5 | 2.63 | 1.1 | — |
| EXPERIMENTAL | VWAP trend following | Published intraday | 137 | 32.3 | 21.9 | 1.23 | 0.66 | — |
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 16 | 48.75 | 56.2 | 1.24 | 0.34 | — |
| EXPERIMENTAL | Opening range breakout | Published intraday | 16 | -10.62 | 18.8 | 0.96 | -0.06 | — |
| EXPERIMENTAL | RSI(2) intraday reversion (control) | Published intraday | 117 | -38.16 | 62.4 | 0.7 | -1.25 | — |
| INSUFFICIENT DATA | σ-extreme fade (swing, daily) | Sigma fade | 6 | 1120.93 | 50.0 | 3.12 | 1.03 | — |
| INSUFFICIENT DATA | Options key-level playbook (combined) | Options levels | 5 | 254.51 | 40.0 | 1.49 | 0.35 | — |
| INSUFFICIENT DATA | EIA-day half-hour momentum (energy) | Published intraday | 4 | 27.5 | 50.0 | 1.13 | 0.09 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 6 | -91.41 | 33.3 | 0.82 | -0.21 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 5 | -355.37 | 40.0 | 0.21 | -1.22 | — |

## NG

Data: YAHOO (delayed), 45 sessions (2026-09-28 to 2026-11-27), 83% 1-minute bars.

> **Too little history to validate anything** (45 sessions; aim for 500+). Load years of 1-minute bars with `python -m app.tools.backfill NG --years 3` (Databento key) and re-run. PROMISING here means "worth testing", not proven.

| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |
|---|---|---|---|---|---|---|---|---|
| EXPERIMENTAL | Market intraday momentum (last-half-hour) | Published intraday | 18 | 34.44 | 50.0 | 1.63 | 0.72 | — |
| EXPERIMENTAL | Opening range breakout | Published intraday | 17 | 40.88 | 41.2 | 1.16 | 0.25 | — |
| EXPERIMENTAL | Noise-area intraday momentum | Published intraday | 29 | 7.76 | 37.9 | 1.08 | 0.15 | — |
| EXPERIMENTAL | VWAP trend following | Published intraday | 72 | -3.61 | 29.2 | 0.97 | -0.07 | — |
| EXPERIMENTAL | RSI(2) intraday reversion (control) | Published intraday | 35 | -67.0 | 51.4 | 0.51 | -1.45 | — |
| INSUFFICIENT DATA | Vol push at key level with RSI divergence | Vol + level + RSI divergence | 8 | 81.46 | 50.0 | 1.63 | 0.51 | — |
| INSUFFICIENT DATA | Options key-level playbook (combined) | Options levels | 2 | -51.1 | 50.0 | 0.7 | -0.18 | — |
| INSUFFICIENT DATA | σ-extreme fade (swing, daily) | Sigma fade | 5 | -1649.36 | 20.0 | 0.17 | -1.26 | — |
| INSUFFICIENT DATA | σ-extreme fade (intraday) | Sigma fade | 4 | -212.4 | 25.0 | 0.14 | -1.62 | — |
