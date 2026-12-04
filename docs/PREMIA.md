# PREMIA: documented strategies on the audited history

Generated 2026-12-04 04:30 UTC by `python -m app.lab.premia` (`backend/app/lab/premia.py`). The rules, data, costs, gates and prop replay were written in the module docstring and committed ("Pre-register PREMIA") before the first run. Nothing was tuned after it, and every result is shown.

Units: **R** = net P&L of one contract (after $1.50 per micro, $4.50 per NG contract, and 1 tick of slippage on every entry and exit) divided by that market's typical daily move in dollars (the standard deviation of the last 20 daily changes, known before the session). t is computed on the daily P&L summed over the strategy's markets. Training: 2019-07-08 to 2023-12-29. Holdout: 2024-01-02 to 2026-12-01.

## Verdict

**No strategy passed every gate.** None of these rules is shown as a trade.

Failed training (failed for good, whatever the holdout shows): S1 Overnight drift, S2 Overnight drift after closing selling, S3 Noise-area intraday momentum, S4 Last-half-hour momentum, S5 Gold overnight, S6 Gold day-session short, S7 Time-series momentum, S8 Turn of the month, P7 All-premia portfolio (no selection).

Gates: training t >= 2.5, PF >= 1.15, positive in most of the strategy's markets; holdout t >= 2.0, PF >= 1.15, 100+ trades.

### Reading the results

- **Costs decide most of these strategies.** One round trip costs 2 ticks of slippage plus the commission. In R that
  is about 0.015-0.02 per trade (1.5-2% of a typical daily move):
  - NQ: 0.007;
  - ES and YM: about 0.02;
  - CL and NG: about 0.025.

  A rule that trades every session pays about 2 R (NQ) to 6 R (CL, NG) a year per market before it earns anything.
- **The prop rule (flat by 16:00) hurts the slow premia most.** Time-series momentum (S7) has to be bought back every
  evening. Before commissions it made -1.5 R a year in training and -11.6 in the holdout, and the daily round trips
  cost another 6-7 R a year in commissions alone.
- **Last-half-hour momentum (S4) mostly loses its costs.** Before slippage and commissions:
  - training: slightly positive;
  - holdout: slightly negative (ES lost about 1.5 points a trade).

  After about 0.02 R of costs per trade it loses in both periods. The mirror rule, fading the day's move into the
  close, loses after costs too:
  - training: -32.8 R a year, t -5.75;
  - holdout: -8.1 R a year.

  So there is no hidden opposite strategy here. This correction replaces the wording of commit a5735e9, which called
  the S4 result a reversal into the close.
- **The overnight drift (S1, S2) is a 2024-2026 effect on this data.** It was flat in 2019-2023 (S1 training t -0.03)
  and positive in the holdout (t 1.24). That fits the NY Fed's 2026 finding that the drift faded after 2020. One good
  stretch is not a passing result.
- **Noise-area momentum (S3) came closest.**
  - training: t 1.99, PF 1.24, 15.5 R a year;
  - holdout: t 0.53, 5.5 R a year.

  It was positive in both periods but significant in neither, and weaker in the recent one.
- **Gold overnight (S5)** made money only in the 2024-2026 gold rally (holdout t 1.90) and lost in 2019-2023.

## Training (2019-07 to 2023)

| | Strategy | Markets | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Overnight drift | ES NQ YM | 3245 | -0.03 | 1.00 | -0.4 | -0.01 | 1 of 3 | -87.1 | fail (t>=2.5, PF>=1.15, positive in >= 2 of 3) |
| S2 | Overnight drift after closing selling | ES NQ YM | 1622 | 0.52 | 1.06 | 4.7 | 0.25 | 2 of 3 | -39.1 | fail (t>=2.5, PF>=1.15) |
| S3 | Noise-area intraday momentum | ES NQ YM | 2766 | 1.99 | 1.24 | 15.5 | 0.95 | 2 of 3 | -21.7 | fail (t>=2.5) |
| S4 | Last-half-hour momentum | ES NQ YM GC CL NG | 5857 | -3.87 | 0.72 | -22.5 | -1.84 | 0 of 6 | -105.9 | fail (t>=2.5, PF>=1.15, positive in >= 4 of 6) |
| S5 | Gold overnight | GC | 1057 | -1.39 | 0.89 | -6.8 | -0.66 | 0 of 1 | -43.5 | fail (t>=2.5, PF>=1.15, positive in >= 1 of 1) |
| S6 | Gold day-session short | GC | 1059 | -0.73 | 0.94 | -4.2 | -0.35 | 0 of 1 | -29.0 | fail (t>=2.5, PF>=1.15, positive in >= 1 of 1) |
| S7 | Time-series momentum | ES NQ YM GC CL NG | 4993 | -0.44 | 0.96 | -9.8 | -0.24 | 3 of 6 | -101.4 | fail (t>=2.5, PF>=1.15, positive in >= 4 of 6) |
| S8 | Turn of the month | ES NQ YM | 601 | -0.05 | 0.99 | -0.6 | -0.03 | 1 of 3 | -49.8 | fail (t>=2.5, PF>=1.15, positive in >= 2 of 3) |
| P7 | All-premia portfolio (no selection) | ES NQ YM GC CL NG | 19578 | -0.87 | 0.93 | -26.6 | -0.42 | 2 of 6 | -245.6 | fail (t>=2.5, PF>=1.15, positive in >= 4 of 6) |

## Holdout (2024 to 2026-12-01)

| | Strategy | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate | Profitable |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Overnight drift | 2115 | 1.24 | 1.14 | 20.2 | 0.73 | 3 of 3 | -35.4 | fail (t>=2.0, PF>=1.15) | no |
| S2 | Overnight drift after closing selling | 1008 | 1.55 | 1.24 | 15.4 | 0.91 | 3 of 3 | -25.1 | fail (t>=2.0) | no |
| S3 | Noise-area intraday momentum | 1790 | 0.53 | 1.08 | 5.5 | 0.31 | 2 of 3 | -19.5 | fail (t>=2.0, PF>=1.15) | no |
| S4 | Last-half-hour momentum | 3907 | -6.48 | 0.50 | -36.8 | -3.80 | 0 of 6 | -107.2 | fail (t>=2.0, PF>=1.15) | no |
| S5 | Gold overnight | 693 | 1.90 | 1.22 | 12.4 | 1.11 | 1 of 1 | -8.8 | fail (t>=2.0) | no |
| S6 | Gold day-session short | 695 | 0.46 | 1.05 | 3.0 | 0.27 | 1 of 1 | -22.0 | fail (t>=2.0, PF>=1.15) | no |
| S7 | Time-series momentum | 4197 | -0.72 | 0.93 | -18.4 | -0.42 | 2 of 6 | -79.0 | fail (t>=2.0, PF>=1.15) | no |
| S8 | Turn of the month | 396 | 0.23 | 1.05 | 3.1 | 0.14 | 3 of 3 | -35.3 | fail (t>=2.0, PF>=1.15) | no |
| P7 | All-premia portfolio (no selection) | 13793 | -0.26 | 0.97 | -11.0 | -0.15 | 2 of 6 | -102.8 | fail (t>=2.0, PF>=1.15) | no |

## R by year

| | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|
| S1 | 17.5 | 29.3 | 14.8 | -41.7 | -21.6 | 23.8 | 7.1 | 27.9 |
| S2 | 0.5 | 38.9 | 2.1 | -14.5 | -6.2 | 18.4 | 6.5 | 19.9 |
| S3 | 1.7 | 18.1 | 12.8 | 14.0 | 21.9 | 7.1 | 7.4 | 1.5 |
| S4 | -10.7 | -18.5 | -43.3 | 4.0 | -30.8 | -29.8 | -32.2 | -45.1 |
| S5 | -0.1 | 3.7 | -12.3 | -21.4 | 0.2 | 8.6 | 24.5 | 3.0 |
| S6 | -3.1 | -8.7 | -2.0 | -8.7 | 4.0 | 0.7 | -6.9 | 14.8 |
| S7 | - | -11.8 | 1.4 | -37.6 | 14.2 | -42.8 | 6.9 | -17.8 |
| S8 | -44.4 | 41.4 | -10.9 | -6.0 | 17.1 | -22.7 | -10.6 | 42.3 |
| P7 | -38.9 | 53.5 | -39.6 | -97.4 | 5.0 | -55.1 | -3.8 | 26.7 |

2019 starts in July; 2026 ends on December 1.

## R by market (training / holdout)

| | ES | NQ | YM | GC | CL | NG |
|---|---|---|---|---|---|---|
| S1 | -3.4 / 21.1 | 10.2 / 29.1 | -8.6 / 8.5 |  |  |  |
| S2 | 0.2 / 17.7 | 24.4 / 18.8 | -3.8 / 8.4 |  |  |  |
| S3 | 36.1 / 0.5 | 34.1 / 18.8 | -1.7 / -3.2 |  |  |  |
| S4 | -9.0 / -27.1 | -0.4 / -16.0 | -20.7 / -18.2 | -25.3 / -6.5 | -18.8 / -18.8 | -25.0 / -20.5 |
| S5 |  |  |  | -29.9 / 36.1 |  |  |
| S6 |  |  |  | -18.4 / 8.6 |  |  |
| S7 | -4.2 / -5.5 | 8.7 / 0.3 | -15.0 / -12.5 | -29.0 / 33.8 | 3.2 / -32.1 | 2.4 / -37.6 |
| S8 | -2.8 / 1.4 | 1.1 / 2.1 | -1.1 / 5.5 |  |  |  |
| P7 | 16.7 / -9.7 | 53.7 / 34.4 | -47.1 / -19.9 | -102.6 / 72.1 | -15.6 / -50.9 | -22.6 / -58.1 |

## Data snooping (training)

Hansen's SPA test over the 9 training series (1160 days, 2000 bootstrap draws): p = 0.087 (White's reality check p = 0.0975). A p-value under 0.05 means the best of them beats zero after allowing for the number tried.

| | Annual Sharpe | Deflated Sharpe (probability the true Sharpe > 0 after the trials) |
|---|---|---|
| S1 | -0.01 | 0.008 |
| S2 | 0.24 | 0.030 |
| S3 | 0.93 | 0.332 |
| S4 | -1.80 | 0.000 |
| S5 | -0.65 | 0.000 |
| S6 | -0.34 | 0.001 |
| S7 | -0.20 | 0.002 |
| S8 | -0.02 | 0.007 |
| P7 | -0.41 | 0.001 |

## Correlation of daily R (training)

| | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | P7 |
|---|---|---|---|---|---|---|---|---|---|
| S1 | 1.00 | 0.74 | 0.02 | 0.06 | 0.01 | 0.00 | 0.14 | 0.25 | 0.63 |
| S2 | 0.74 | 1.00 | 0.02 | 0.06 | 0.05 | 0.01 | 0.12 | 0.18 | 0.48 |
| S3 | 0.02 | 0.02 | 1.00 | 0.08 | -0.01 | -0.04 | -0.07 | -0.17 | 0.16 |
| S4 | 0.06 | 0.06 | 0.08 | 1.00 | 0.01 | -0.08 | -0.01 | 0.07 | 0.24 |
| S5 | 0.01 | 0.05 | -0.01 | 0.01 | 1.00 | -0.05 | 0.09 | -0.04 | 0.19 |
| S6 | 0.00 | 0.01 | -0.04 | -0.08 | -0.05 | 1.00 | -0.10 | 0.06 | 0.12 |
| S7 | 0.14 | 0.12 | -0.07 | -0.01 | 0.09 | -0.10 | 1.00 | 0.12 | 0.66 |
| S8 | 0.25 | 0.18 | -0.17 | 0.07 | -0.04 | 0.06 | 0.12 | 1.00 | 0.54 |
| P7 | 0.63 | 0.48 | 0.16 | 0.24 | 0.19 | 0.12 | 0.66 | 0.54 | 1.00 |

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

- S1, S2: Boyarchenko, Larsen & Whelan (2023), *The Overnight Drift*, Review of Financial Studies ([NY Fed staff report 917](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf)); the NY Fed's 2026 note that the drift has faded ([Liberty Street Economics](https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/)).
- S3: Zarattini, Aziz & Barbon (2024), *Beat the Market: An Effective Intraday Momentum Strategy for the S&P500 ETF (SPY)* ([summary](https://concretumgroup.com/beat-the-market-an-effective-intraday-momentum-strategy-for-sp500-etf-spy/)).
- S4: Baltussen, Da, Lammers & Martens (2021), *Hedging demand and market intraday momentum*, Journal of Financial Economics 142(1) ([paper](https://www3.nd.edu/~zda/intramom.pdf)).
- S5, S6: Blose, Gondhalekar & Kort (2018), Journal of Economics and Finance 42(3) ([IDEAS](https://ideas.repec.org/a/spr/jecfin/v42y2018i3d10.1007_s12197-017-9403-0.html)).
- S7: Moskowitz, Ooi & Pedersen (2012), *Time series momentum*, JFE; Hurst, Ooi & Pedersen (2017), *A Century of Evidence on Trend-Following Investing*.
- S8: Lakonishok & Smidt (1988), RFS; McConnell & Xu (2008), *Equity Returns at the Turn of the Month*, FAJ.
