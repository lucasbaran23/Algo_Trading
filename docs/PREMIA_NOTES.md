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
