# 5-minute packages (SCREEN ONLY (too few sessions))

Generated 2026-11-29. 42 sessions (2026-09-29 to 2026-11-25), split 2026-11-03. Sources: ES YAHOO (delayed), NQ YAHOO (delayed), YM YAHOO (delayed), GC YAHOO (delayed), CL YAHOO (delayed), NG YAHOO (delayed).

Gate (fixed in advance): training t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive, >= 40% of the grid with t > 1; and at least 250 sessions of data.

| Package | Configs | Grid breadth | Best training config | Train avg R (t, n) | Holdout avg R (t, n) | Markets + | Gate |
|---|---|---|---|---|---|---|---|
| RSI divergence at std-dev pivot / VWAP band | 12 | 0.0 | `{'pivot': 'vwap', 'k': 1.0, 'tp': 2.0}` | -0.084 (-0.57, 90) | -0.231 (-1.51, 72) | 2/6 | fail |
| Multi-TF sigma spike + opposing volume -> MA | 48 | 0.08 | `None` | None (None, None) | None (None, None) | None/6 | fail |
| Fibonacci pullback + moving-average confluence | 24 | 0.0 | `None` | None (None, None) | None (None, None) | None/6 | fail |
| Micro false breakout + RSI(7) extreme | 36 | 0.08 | `{'level': 'round', 'ob': 70, 'tp_r': 1.5, 'entry': 'market'}` | 0.156 (0.75, 39) | 0.262 (1.31, 40) | 5/6 | fail |
| Intraday momentum, first -> last 30 minutes (Gao et al. 2018) | 6 | 0.0 | `{'thr': 0.5, 'use12': True}` | -0.014 (-0.61, 33) | -0.036 (-1.11, 27) | 2/6 | fail |
| VWAP / 20 EMA pullback on trend days | 16 | 0.0 | `{'ma': 'vwap', 'ext': 0.5, 'stop_atr': 2.0, 'tp': 2.0}` | -0.374 (-1.8, 37) | -0.09 (-0.36, 32) | 1/6 | fail |