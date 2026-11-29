# 5-minute packages (VALIDATION)

Generated 2026-11-29. 618 sessions (2024-07-09 to 2026-11-27), split 2025-12-18. Sources: ES DATABENTO (+ Yahoo for the latest days), NQ DATABENTO (+ Yahoo for the latest days), YM DATABENTO (+ Yahoo for the latest days), GC DATABENTO (+ Yahoo for the latest days), CL DATABENTO (+ Yahoo for the latest days), NG DATABENTO (+ Yahoo for the latest days).

Gate (fixed in advance): training t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive, >= 40% of the grid with t > 1; and at least 250 sessions of data.

| Package | Configs | Grid breadth | Best training config | Train avg R (t, n) | Holdout avg R (t, n) | Markets + | Gate |
|---|---|---|---|---|---|---|---|
| RSI divergence at std-dev pivot / VWAP band | 12 | 0.0 | `{'pivot': 'daily', 'k': 1.5, 'tp': 1.5}` | -0.088 (-1.47, 422) | -0.136 (-1.92, 292) | 1/6 | fail |
| Multi-TF sigma spike + opposing volume -> MA | 48 | 0.0 | `{'k': 2.0, 'tfs': 2, 'flow_n': 6, 'tp': 'ema20', 'hv': 0.6}` | -0.197 (-0.59, 30) | -0.193 (-0.8, 34) | 1/6 | fail |
| Fibonacci pullback + moving-average confluence | 24 | 0.33 | `{'imp': 0.5, 'level': 0.5, 'ma': 'ema20_15', 'tp': 'ext0'}` | 0.347 (1.93, 31) | 0.022 (0.11, 26) | 5/6 | fail |
| Micro false breakout + RSI(7) extreme | 36 | 0.0 | `{'level': 'daily', 'ob': 80, 'tp_r': 1.5, 'entry': 'market'}` | 0.044 (0.25, 53) | 0.009 (0.04, 36) | 3/6 | fail |
| Intraday momentum, first -> last 30 minutes (Gao et al. 2018) | 6 | 0.0 | `{'thr': 0.5, 'use12': True}` | -0.005 (-0.5, 479) | -0.031 (-2.91, 354) | 2/6 | fail |
| VWAP / 20 EMA pullback on trend days | 16 | 0.0 | `{'ma': 'ema20', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 2.0}` | 0.034 (0.55, 540) | -0.018 (-0.27, 404) | 3/6 | fail |