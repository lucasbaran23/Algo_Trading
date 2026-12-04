# PREMIA-2: a second batch of documented strategies

Generated 2026-12-04 04:41 UTC by `python -m app.lab.premia2` (`backend/app/lab/premia2.py`). The rules, data, costs, gates and prop replay were written in the module docstring and committed ("Pre-register PREMIA-2") before the first run. Nothing was tuned after it, and every result is shown.

Units: **R** = net P&L of one contract (after $1.50 per micro, $4.50 per NG contract, and 1 tick of slippage on every entry and exit) divided by that market's typical daily move in dollars (the standard deviation of the last 20 daily changes, known before the session). t is computed on the daily P&L summed over the strategy's markets. Training: 2019-07-08 to 2023-12-29. Holdout: 2024-01-02 to 2026-12-01.

## Verdict

**No strategy passed every gate.** None of these rules is shown as a trade.

Failed training (failed for good, whatever the holdout shows): T1 FOMC-cycle even weeks, T2 Daily index reversal, T3 Noise-area momentum, commodities.

Gates: training t >= 2.5, PF >= 1.15, positive in most of the strategy's markets; holdout t >= 2.0, PF >= 1.15, 100+ trades.

### Reading the results

- **FOMC-cycle weeks (T1).** The pattern of 1994-2016 did not show up in 2019-2023 (training t -0.07): NQ made
  14.9 R, YM lost 19.5 R. The holdout was positive but far from significant (t 0.47).
- **Daily index reversal (T2).** No edge in either period (training t -0.54, holdout t 0.01). The markets disagree:
  NQ made 27.1 R in training, YM lost 52.9 R.
- **Noise-area momentum on gold, crude and gas (T3).** It lost in both periods (training t -1.62, holdout t -1.31) and
  in every market except NG in the holdout (+0.8 R). The rule that came closest on the indices (S3) does not carry over
  to the commodities.
- **All twelve trials together.** Hansen's SPA test over the twelve training series gives p = 0.11. Even the best of
  them, S3 on the indices, is what luck alone produces about one time in nine when twelve rules are tried.

## Training (2019-07 to 2023)

| | Strategy | Markets | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate |
|---|---|---|---|---|---|---|---|---|---|---|
| T1 | FOMC-cycle even weeks | ES NQ YM | 1663 | -0.07 | 0.99 | -1.2 | -0.03 | 1 of 3 | -59.3 | fail (t>=2.5, PF>=1.15, positive in >= 2 of 3) |
| T2 | Daily index reversal | ES NQ YM | 2964 | -0.54 | 0.95 | -10.6 | -0.26 | 1 of 3 | -83.0 | fail (t>=2.5, PF>=1.15, positive in >= 2 of 3) |
| T3 | Noise-area momentum, commodities | GC CL NG | 2586 | -1.62 | 0.86 | -8.0 | -0.77 | 0 of 3 | -45.2 | fail (t>=2.5, PF>=1.15, positive in >= 2 of 3) |

## Holdout (2024 to 2026-12-01)

| | Strategy | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate | Profitable |
|---|---|---|---|---|---|---|---|---|---|---|
| T1 | FOMC-cycle even weeks | 1117 | 0.47 | 1.07 | 9.3 | 0.28 | 3 of 3 | -34.5 | fail (t>=2.0, PF>=1.15) | no |
| T2 | Daily index reversal | 1908 | 0.01 | 1.00 | 0.2 | 0.00 | 2 of 3 | -54.9 | fail (t>=2.0, PF>=1.15) | no |
| T3 | Noise-area momentum, commodities | 1714 | -1.31 | 0.86 | -7.8 | -0.77 | 1 of 3 | -25.9 | fail (t>=2.0, PF>=1.15) | no |

## R by year

| | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|
| T1 | -16.3 | -22.4 | -7.0 | -9.0 | 49.6 | 1.7 | 8.6 | 16.8 |
| T2 | -43.6 | 33.7 | -27.9 | -4.5 | -4.8 | -53.3 | 20.6 | 33.3 |
| T3 | -6.3 | -2.0 | -28.5 | 5.5 | -3.9 | -11.3 | -5.0 | -6.4 |

2019 starts in July; 2026 ends on December 1.

## R by market (training / holdout)

| | ES | NQ | YM | GC | CL | NG |
|---|---|---|---|---|---|---|
| T1 | -0.6 / 7.1 | 14.9 / 18.4 | -19.5 / 1.6 |  |  |  |
| T2 | -21.1 / -13.2 | 27.1 / 0.2 | -52.9 / 13.6 |  |  |  |
| T3 |  |  |  | -4.1 / -7.0 | -22.6 / -16.5 | -8.5 / 0.8 |

## Data snooping (training)

Hansen's SPA test over the 12 training series (1160 days, 2000 bootstrap draws): p = 0.1095 (White's reality check p = 0.12). A p-value under 0.05 means the best of them beats zero after allowing for the number tried.

| | Annual Sharpe | Deflated Sharpe (probability the true Sharpe > 0 after the trials) |
|---|---|---|
| T1 | -0.03 | 0.009 |
| T2 | -0.25 | 0.002 |
| T3 | -0.75 | 0.000 |

## Correlation of daily R (training)

| | T1 | T2 | T3 |
|---|---|---|---|
| T1 | 1.00 | 0.07 | 0.03 |
| T2 | 0.07 | 1.00 | 0.01 |
| T3 | 0.03 | 0.01 | 1.00 |

## Sessions left out (data audit)

| | Roll lag | Source gap | Thin day |
|---|---|---|---|
| ES | 37 | 1 | 2 |
| NQ | 46 | 3 | 3 |
| YM | 43 | 5 | 4 |
| GC | 70 | 37 | 17 |
| CL | 125 | 13 | 3 |
| NG | 92 | 6 | 3 |

See docs/DATA_AUDIT.md. A session can be in more than one column.

## Sources

- T1: Cieslak, Morse & Vissing-Jorgensen (2019), *Stock Returns over the FOMC Cycle*, Journal of Finance 74(5), 2201-2248 ([SSRN](https://papers.ssrn.com/abstract=2687614)).
- T2: Baltussen, van Bekkum & Da (2019), *Indexing and Stock Market Serial Dependence Around the World*, Journal of Financial Economics 132(1), 26-48 ([paper](https://www3.nd.edu/~zda/Indexing.pdf)).
- T3: Zarattini, Aziz & Barbon (2024), *Beat the Market: An Effective Intraday Momentum Strategy for the S&P500 ETF (SPY)* ([summary](https://concretumgroup.com/beat-the-market-an-effective-intraday-momentum-strategy-for-sp500-etf-spy/)), applied unchanged to gold, crude oil and natural gas.
- Not tested: the pre-FOMC drift (Lucca & Moench 2015), reported gone after 2015 by Kurov, Wolfe & Gilbert (2021) ([paper](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf)) and too rare for the 100-trade holdout gate; the 5-minute opening-range breakout (Zarattini & Aziz 2023), whose variants already failed in the Signal Lab and whose independent replication nets to zero after costs ([MQL5](https://www.mql5.com/en/blogs/post/776235)).
