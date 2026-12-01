# From a trading journal to a tested rule (2026-11-30 session)

The trader sent one day of fills from two evaluation accounts (24 fills, mostly copies of each other) and the chart
setup they trade from. The goal: find what the entries and exits had in common, write it as exact rules, and test
the rules on the real 1-minute history. Code: `backend/app/lab/exhaustion.py`; results:
`backend/data/lab/exhaustion_results.csv`; test: `backend/tests/test_exhaustion.py`. Fills and account numbers stay
out of the repository.

## The day
- 24 fills: NG (9), MNG (8), MGC (3), MNQ (3), MHG (1). 71% winners, average win $151, average loss $121, profit factor
  3.0, net +$1,724 after costs. Full-size NG made +$1,238 of it.
- Times are Eastern: 38 of 44 fills sit inside the real 1-minute bar at ET (none at ET +/- 1 h). The rest are MNG fills
  1-2 ticks worse than the NG bar (micro contracts trade a thinner book) and the 15:52 MNQ trade (after the data end).
- Real costs per contract and round trip: NG $4.22, MNG / MGC / MHG $1.92, MNQ $1.22.
- Chart (recovered from the TradingView export): EMA 200, EMA 50, SMA 100, RSI 14, volume MA 14, daily and weekly
  floor pivots, a buy/sell signal indicator and an ATR-type plot.

## What the entries had in common
- The best trades faded exhausted moves: NG long at 08:59-09:00 into the open after a 31-37 tick drop in 15 minutes,
  RSI 21-28, 40-50 ticks under VWAP, the flush bar on about 4x normal volume (fill 3.376-3.378, exits +19/+39 ticks);
  MNQ short at 13:20 at the day's high, about 200 points above VWAP, RSI 67, after a 100-point hour on 2.2x volume
  (+70.75 points).
- Two losers looked stretched too but had no volume climax: MNG long 11:33 (RSI 27, volume 0.7x, -14/-21 ticks) and
  MGC long 08:52 (volume 0.84x, RSI 49, -18.3 points on 2 contracts).
- Exits scaled out of two contracts: about 3.3 ATR (1-minute ATR 14) for the first and 6.4 ATR for the second; winners
  sat through up to about 4.4 ATR of heat. The MGC 09:47 long came before gold's 09:51-09:58 burst (no volume spike at
  09:45), and the NG 10:22 long was a pullback to the SMA 100: different setups, not part of the rule below.

## The rule (pre-registered before the history was seen) and the result
Long when RSI 14 <= 35, close >= 5 ATR under the Globex VWAP, down >= 4 ATR in 60 minutes and the bar's volume
>= 1.5x its 14-bar average; short mirrored (RSI >= 65). Decided on closed 1-minute bars from 15 minutes before the open
to 30 minutes before the close; market entry at the next minute; TP1 3.3 ATR / TP2 6.4 ATR on half each, stop 4.5 ATR,
out after 120 minutes; the trader's real costs plus 1 tick of slippage. On 2026-11-30 it fired NG long at 08:58-09:01
and NQ short at 13:19, the trader's best entries, and stayed out of both losers above.

Jul 2019 - Nov 2026:

| Traded as | Trades | Avg R after costs | Before costs | t | Later 30% |
|---|---|---|---|---|---|
| NG | 4,984 | -0.110 | -0.019 | -8.5 | -0.090 |
| MNG | 4,984 | -0.177 | -0.019 | -13.6 | -0.153 |
| MGC | 4,211 | -0.075 | +0.003 | -5.5 | -0.061 |
| MNQ | 4,695 | -0.062 | -0.034 | -4.8 | -0.022 |
| MES (never traded by the trader) | 4,578 | -0.108 | -0.029 | -8.0 | -0.077 |
| MYM (never traded) | 5,033 | -0.077 | -0.011 | -6.0 | -0.044 |
| MCL (never traded) | 4,629 | -0.129 | -0.022 | -9.6 | -0.127 |

- **Verdict: none** on every market. Before costs it is about zero or slightly negative everywhere.
- Every variant (no volume condition, RSI 30/70, 4 ATR from VWAP, break-even after TP1, one target at 3.3 ATR) also
  loses on every market (-0.05R to -0.19R). The volume condition improves the average by under 0.01R.
- Near the open (15 minutes before to 15 minutes after) it still loses: -0.085R (t -4.5); NG near the open -0.097R.
- On 2026-11-30 the rule made money on NG too, but differently: its 4.5 ATR stop was hit in the dip after the 09:00
  entry that the trader sat through; it re-entered at 09:11 and won.

## What it means
The indicator conditions the trader looks at do not carry an edge as a mechanical rule. If the trader has an edge it
is in what the rule does not capture: which flushes to take, how much heat to allow, when to re-enter. One day (24
fills) cannot tell skill from luck. The way to find out is a journal of a few hundred trades, each tagged like the
table above, and then two questions: do the trader's picks beat the mechanical rule on the same days, and which
conditions separate their winners from their losers.

## Second test: the trader's top-down method (2026-12-01)
The trader pointed out that the first rule was not their method: they read RSI and moving averages as support and
resistance on several timeframes, respect the longer timeframe's moving average, and use RSI divergences, top down.
Rebuilt on D / 4h / 1h / 15m / 5m / 1m (bars from the 18:00 session start, only what was visible at the entry), every
NG entry had the same picture: daily up (above EMA 50 / SMA 100 / EMA 200, EMA 50 rising), 4h pulling back (below its
EMA 50, above its EMA 200, RSI about 31), 1h-1m below their averages. The 09:00 longs came with 1h RSI 25-27, 15m
27-30, 5m 30-34; the MNQ short was the mirror (daily down, 4h bouncing between its EMA 50 and EMA 200, 15m/5m RSI
64-67). The 11:11 MNG short sat on the 5m SMA 100 / 15m EMA 50; the MGC 08:52 loser was bought against a daily
downtrend. TradingView's daily pivots could not be reproduced exactly from the 1-minute data, so pivots were left out.

Rule (`backend/app/lab/topdown.py`, pre-registered before the history was seen): daily bias from the daily EMA 50 /
EMA 200 and the EMA 50 slope; 4h pulled back against it (between its EMA 50 and EMA 200); 15m and 5m RSI 14 <= 36
(>= 64 for shorts), decided at 5-minute closes; the same exits and costs as the first test. On 2026-11-30 it went long
NG at 09:00 and short NQ at 13:00-13:10.

| Traded as | Trades (per month) | Avg R after costs | Before costs | t after costs | Later 30% |
|---|---|---|---|---|---|
| NG | 383 (4.3) | -0.047 | +0.034 | -1.0 | -0.047 |
| MNG | 383 (4.3) | -0.109 | +0.034 | -2.4 | -0.105 |
| MGC | 353 (4.0) | -0.031 | +0.027 | -0.7 | +0.006 |
| MNQ | 490 (5.5) | -0.063 | -0.044 | -1.6 | -0.178 |
| MES (not traded) | 485 (5.4) | -0.195 | -0.139 | -4.9 | -0.229 |
| MYM (not traded) | 545 (6.1) | -0.006 | +0.045 | -0.2 | +0.094 |
| MCL (not traded) | 404 (4.5) | -0.054 | +0.050 | -1.2 | +0.001 |

- **Verdict: none on every market after costs**, but far closer than the 1-minute rule: before costs it is slightly
  positive on NG, MGC, MYM and MCL (t <= 1.2, so not distinguishable from zero).
- The top-down filter does carry information: without the 4-hour condition the same trigger loses about twice as much
  (NG -0.091R, MES -0.120R, MYM -0.107R).
- Variants: a confirmed RSI-divergence trigger (-0.02R to -0.13R after costs; about 0 to +0.05R before), higher-timeframe
  moving averages as support (NG +0.057R before costs, t 1.7; -0.031R after), RSI 30/70, a 7 ATR stop: none passes.
- Costs decide most of it: the same NG signals lose -0.047R as NG and -0.109R as MNG, because $1.92 plus a tick or
  two is a large part of a 30-tick micro stop.
- Not yet encoded: the trader's own horizontal support / resistance lines, divergences read before TradingView confirms
  them (5 bars later), and their stop placement. Those need the trader's exact definitions or a longer journal.

## Third test: daily / 4h / 1h moving averages and divergences acted on early (2026-12-01)
The trader clarified: daily, 4h and 1h moving averages for support / resistance, and divergences acted on before
they are confirmed; results judged before costs (they pass with their real costs included). With a strict forming
divergence (the bar in progress makes the new extreme beyond the last confirmed RSI pivot while RSI holds), the
trader's two best entries had one: NG 08:59 on the 5m and 1h charts (3.372 under the 07:40 swing 3.398, RSI 30 vs 19)
and MNQ 13:20 on the 1h chart (new high over the 01:00 swing, RSI 63 vs 66). A 5m bearish divergence was forming on NG
10:50-11:10, the time of the MNG 11:11 short.

Rule (`backend/app/lab/topdown_early.py`, pre-registered): daily bias as before, 4h and 1h pulled back against it, and
a forming 1h RSI divergence in the bias direction (the 1h bar in progress, checked at every 5-minute close). On
2026-11-30 it went long NG at 09:00 and short NQ at 12:55, 13:00 and 13:20.

Before costs, Jul 2019 - Nov 2026:

| Market | Trades (per month) | Avg R | t | Earlier 70% | Later 30% |
|---|---|---|---|---|---|
| NG | 107 (1.2) | +0.038 | 0.4 | -0.008 | +0.148 |
| GC | 92 (1.0) | +0.072 | 0.8 | +0.195 | -0.226 |
| NQ | 139 (1.6) | +0.042 | 0.6 | +0.058 | +0.002 |
| ES | 130 (1.5) | +0.067 | 0.9 | +0.033 | +0.165 |
| YM | 141 (1.6) | +0.015 | 0.2 | -0.015 | +0.064 |
| CL | 120 (1.3) | +0.050 | 0.6 | +0.101 | -0.074 |
| All six | 729 (8.2) | +0.046 | about 1.4 | +0.056 | +0.023 |

- Positive on all six markets before costs, the first of the three rules to be. But it is rare (about one trade a month
  per market) and no market, nor the six together, is distinguishable from zero yet (t 0.2-0.9; about 1.4 pooled,
  less in truth because ES / NQ / YM move together). Verdict: weak at best.
- Acting early matters: waiting for TradingView's confirmation on the 1h chart turns it negative (299 trades, -0.064R).
- A forming 5m divergence instead: 2,434 trades at +0.002R (nothing). Both 5m and 1h, a moving average within one 1h
  ATR, or a stop beyond the divergence extreme: too few trades or mixed results; dropping the 4h / 1h conditions gives
  a similar +0.03R on twice the trades.
- After costs (in the results file) it is about flat (-0.05R to +0.02R).
- Many rules and variants have now been tried on this history for this trader, so a single good-looking line is
  expected by chance. The way to settle it is forward: log every setup as it forms from now on.
