# In-N-Out: the trader's 1-minute RSI + standard-deviation strategy

The trader's TradingView script (Pine v4 "Custom Strategy"): RSI 14 of the close, population standard deviation 14 of
the close and its 14-bar average; BUY when the standard deviation is above its average and RSI <= 30, SELL when it is
above its average and RSI >= 70; a signal in the other direction closes the trade and reverses (always in the market,
no stop, no target); fills at the next bar's open; 1 contract; no commission. The trader's idea: catch 1-minute moves
of extreme volatility ("3 sigma or more") and fade them (overbought = sell, oversold = buy).

Code: `backend/app/lab/innout.py` (engine, pre-registered grid, walk-forward, panel); results in
`backend/data/lab/innout_results.json`, `innout_followup.json`, `innout_three_sigma.json`; tests in
`backend/tests/test_innout.py`. In the terminal: SIGNAL LAB > IN-N-OUT.

## 1. Replication
On CL 1-minute bars, 2026-11-08 to 2026-12-01 (Databento, with the trader's TradingView export for the last day; the two
agree on every one of the 888 overlapping minutes):

| | Trades | Net | Winners | Profit factor | Largest win / loss |
|---|---|---|---|---|---|
| TradingView report | 172 | +$5,190 | 65.1% | 1.142 | $1,300 / -$2,380 |
| This engine | 171 (+1 open) | +$6,010 | 64.3% | 1.159 | $1,300 / -$2,380 |

The small difference is the late-November contract roll, which TradingView's CL1! and Databento's continuous series
make on different days.

## 2. The script on 7 years (before costs, 1 contract, Jul 2019 - Dec 2026)
Gaps larger than 0.6% across the daily break or a weekend are left out of the P&L (contract rolls hide there).

| Market | Trades (per day) | Net | Avg trade | t |
|---|---|---|---|---|
| CL | 17,801 (9.3) | +$48,760 | +$2.74 = 0.27 tick | 0.6 |
| NG | 15,497 (8.1) | +$64,340 | +$4.15 = 0.42 tick | 0.9 |
| GC | 17,088 (8.9) | +$103,160 | +$6.04 = 0.60 tick | 0.7 |
| ES | 17,218 (9.0) | -$181,325 | -$10.53 | -1.6 |
| NQ | 17,567 (9.2) | -$419,630 | -$23.89 | -2.0 |
| YM | 17,154 (9.0) | -$41,155 | -$2.40 | -0.5 |

On CL the 7-year average trade is about a quarter of a tick (t 0.6). The +$5,190 of November 2026 was a good stretch.

## 3. Optimisation without hindsight (pre-registered, 504 settings)
RSI length 7 / 14 / 21 x levels 30-70 / 25-75 / 20-80 x volatility filter (standard deviation at least 1 / 1.5 / 2 / 3
times its average, or the price at least 2 / 2.5 / 3 standard deviations from its average) x exit (stop-and-reverse,
or flat at RSI 50) x hours (all, or regular session only). Every half-year from 2021 is traded with the setting that was
best on the earlier data only.

| Market | Walk-forward net | t | Half-years up | PBO | SPA p | Best in hindsight (avg trade) |
|---|---|---|---|---|---|---|
| CL | -$9,240 | -0.1 | 8 / 12 | 0.55 | 0.75 | RSI 7 25/75, out at RSI 50 (0.15 tick) |
| NG | +$278,810 | 6.0 | 12 / 12 | 0.00 | 0.00 | RSI 7 30/70, out at RSI 50 (0.44 tick, 40 a day) |
| GC | +$301,800 | 3.2 | 10 / 12 | 0.04 | 0.00 | RSI 7 30/70, 2 sigma, out at RSI 50 (0.44 tick, 48 a day) |
| ES | +$201,412 | 3.1 | 12 / 12 | 0.05 | 0.00 | RSI 7 30/70, 2 sigma, out at RSI 50 (0.26 tick, 49 a day) |
| NQ | +$117,540 | 0.6 | 5 / 12 | 0.05 | 0.58 | RSI 21 20/80, 3x volatility, reverse (332 ticks, 0.1 a day) |
| YM | +$51,310 | 0.9 | 6 / 12 | 0.43 | 0.25 | RSI 7 30/70, out at RSI 50 (0.32 tick, 53 a day) |

**Why NG, GC and ES look strong and are not tradeable:** the winning settings trade 40-50 times a day for a third to
a half of one tick per trade. Buying at the offer and selling at the bid costs about one tick per round trip before any
commission, so the effect cannot be captured with market orders. Filling one minute later (a check that removes
bid-ask bounce): GC falls from 0.44 to 0.18 tick (t 1.7, mostly bounce); NG keeps 0.27 tick (t 4.7), ES 0.29 tick
(t 5.0), YM 0.31 tick: a real 1-minute mean reversion, but smaller than the tick.

## 4. The "3 sigma" settings only (144 per market, walk-forward inside that family)

| Market | Walk-forward net | t | Half-years up | PBO | SPA p | Best in hindsight |
|---|---|---|---|---|---|---|
| CL | -$4,200 | -0.1 | 7 / 12 | 0.75 | 0.77 | RSI 21 20/80, 3x volatility, reverse: 221 trades, +$672 each, t 1.7 |
| NG | +$173,850 | 2.7 | 8 / 12 | 0.03 | 0.016 | RSI 7 20/80, 3 sigma, out at RSI 50: 12,953 trades, +$8.16 = 0.82 tick, t 3.7 |
| GC | +$30,800 | 0.8 | 8 / 12 | 0.11 | 0.18 | RSI 14 20/80, 3 sigma, out at RSI 50: 777 trades, +9 ticks, t 2.9 |
| ES | +$12,700 | 0.3 | 5 / 12 | 0.71 | 0.85 | - |
| NQ | +$168,280 | 0.9 | 9 / 12 | 0.09 | 0.37 | RSI 21 20/80, 3x volatility, reverse: 272 trades, +$1,661 each, t 2.1 |
| YM | -$38,365 | -0.6 | 5 / 12 | 0.73 | 0.51 | - |

The 3-sigma settings trade rarely and make more per trade, and they survive the one-minute-later fill, but on CL,
ES and YM there is nothing, and on GC and NQ the best setting is what the search would find by luck (SPA p 0.18-0.37).
NG is the one market where the 3-sigma family holds up out of sample (t 2.7, PBO 0.03, SPA p 0.016), at 0.8 tick per
trade: still under a tick, so it needs passive (limit) entries to be worth anything, which this data cannot test.

## Verdict
None of the settings has a tradeable edge on CL, the market the script was built on. The only statistically real
effect is a 1-minute mean reversion in NG, ES and YM (and NG's 3-sigma family) worth well under one tick per trade.

## 5. Deeper: entry in ticks, two contracts, break-even and a runner, higher-timeframe EMAs (2026-12-02)
`backend/app/lab/innout2.py`, pre-registered before the results; `backend/data/lab/innout2_results.json`. Four signal
sets (the script; RSI 14 30/70 with a 3-sigma move; with a 3x standard-deviation spike; RSI 7 20/80 with a 3-sigma
move) x entry (market at the next open; a limit 1 / 3 / 6 / 10 ticks better, live 10 minutes; a limit at the nearest
15m / 1h / 4h / daily EMA 50 or 200 within 30 ticks, live 30 minutes; limits fill only on a trade-through) x stop
10 / 20 / 40 ticks x contract 1 out at 5 / 10 / 20 / 40 ticks (trade-through) x contract 2 after break-even until RSI
reaches the opposite extreme (the trader's rule) or crosses 50 x higher-timeframe filter (none; an EMA within 20 ticks
behind the entry; with the 1-hour EMA 200 trend). 1,728 settings per market, 2 contracts, out after 240 minutes, stop
first when stop and target share a minute, one position at a time, before costs.

What each choice does (median over the other choices, CL; the same order on every market):

| Choice | Best | Worst |
|---|---|---|
| Entry | market at the next open (t +0.11) | any limit 1-10 ticks better (t -3.0 to -4.0): it fills mainly when price keeps going |
| Contract 1 target | 40 ticks (t -1.5) | 5 ticks (t -4.6) |
| Stop | 40 ticks by t, 10 ticks in the best settings | - |
| Runner | RSI to the opposite extreme (the trader's rule) beats RSI 50 on 5 of 6 markets | - |
| Higher-timeframe EMA | an EMA 50 / 200 within 20 ticks behind the entry: better average trade on all 6 markets (+0.1 to +0.6 tick) | no filter |

| Market | Settings positive | Walk-forward net (2 contracts) | t | Half-years up | Best in hindsight | PBO | SPA p |
|---|---|---|---|---|---|---|---|
| CL | 11% | +$119,070 | 2.1 | 9 / 12 | script, market, stop 10, TP1 40, runner to RSI 50: 34,533 trades, +0.42 tick per contract, 22% winners | 0.01 | 0.13 |
| NG | 18% | +$53,750 | 1.3 | 9 / 12 | 3-sigma move, EMA support filter, market, stop 10, TP1 40: 3,007 trades, +1.43 ticks, 30% winners | 0.01 | 0.02 |
| GC | 5% | -$36,060 | -1.4 | 5 / 12 | - | 0.03 | 1.00 |
| ES | 4% | -$37,650 | -1.3 | 5 / 12 | - | 0.05 | 1.00 |
| NQ | 1% | +$18,455 | 0.3 | 6 / 12 | - | 0.03 | 0.98 |
| YM | 5% | -$24,920 | -0.9 | 5 / 12 | 3x spike, stop 10, TP1 40: 1,122 trades, +2.03 ticks | 0.07 | 0.81 |

- Most combinations of the trade plan lose before costs (only 1-18% of settings are positive); a quick first target
  (5-10 ticks) is the main reason. The settings that work have the opposite shape: a tight stop and a far first
  target, 20-30% winners.
- CL: the best walk-forward result of all the In-N-Out tests (t 2.1), but +0.42 tick per contract, less than the
  one-tick spread a market entry and a stop exit cross, and not significant after the 1,728-setting search (SPA p 0.13).
- NG: the best setting is significant after the search (SPA p 0.02, PBO 0.01) at +1.43 ticks per contract, but the
  walk-forward could not find it in time (t 1.3; the last two half-years lost).
- The deflated Sharpe is 0 everywhere: with 1,728 settings, most of them losing, the bar for "best of the search" is
  far above any of them.

## 6. Prop-firm replay with modifications (2026-12-02)
`backend/app/lab/innout_prop.py`, pre-registered; `backend/data/lab/innout_prop_results.json`. An evaluation starts on
every trading day of 2021-2026 and follows the real trade sequence for up to 60 trading days under the 50K rule
templates (Topstep, Apex, Take Profit Trader, MyFundedFutures; not verified against the firms' current pages). The
modification (size 1 / 2 / 3 / 5 micros per leg or full size; daily loss stop; daily profit cap at 40% of the target;
at most 5 trades a day) is chosen on evaluations started 2021-2023 and reported on those started 2024-2026. Before costs;
the "1 tick" column takes one tick per contract leg off every trade. The coin flip keeps the same trades and sizes with a
random sign.

| Stream (Topstep 50K) | Chosen on 2021-23 | Pass 2024-26 | Fail | Median days | With 1 tick per leg | Coin flip |
|---|---|---|---|---|---|---|
| NG walk-forward | full size (1+1 NG), cap $1,200/day, 5 trades/day | 44.4% | 55.6% | 12.5 | 29.3% | 23.5% |
| NG best (hindsight) | full size, cap $1,200/day | 42.6% | 54.1% | 24 | 29.6% | 25.4% |
| CL walk-forward | 5+5 MCL, loss stop $1,000, cap $1,200 | 28.2% | 71.8% | 8 | 9.7% | 22.2% |
| CL best (hindsight) | 2+2 MCL, loss stop $500, cap $1,200 | 27.8% | 46.4% | 32 | 5.6% | 0.4% |

Apex, Take Profit Trader and MyFundedFutures give the same picture (NG walk-forward 42.9-44.4% passes, CL 23.6-28.2%).

- Size is the only modification that matters: 1 micro per leg cannot reach the target in 60 days; larger sizes raise
  the pass and the fail rate together. The daily loss stop, the profit cap and the trade limit each move the pass
  rate by 1-2 points.
- NG passes about twice as often as a coin flip at the same size before costs, and about 1.2 times with one tick per
  leg; more than half the evaluations still fail.
- CL is close to a coin flip before costs and below it with one tick per leg.

## 7. The NG prop plan as a preset, its forward record and WIZARD (2026-12-02)
`backend/app/lab/ngplan.py`; in the terminal: SIGNAL LAB > NG PROP PLAN, and WIZARD > LOAD THE IN-N-OUT NG PLAN.
- **Frozen plan**: NG 1-minute; RSI 14 <= 30 / >= 70 with the close 3 standard deviations (20 bars) from its average;
  a 15m / 1h / 4h / daily EMA 50 or 200 within 20 ticks behind the entry; market entry; two legs; stop 10 ticks; leg 1
  out at +40 ticks; stop to the entry; leg 2 out when RSI crosses 50; 240 minutes at most; 1+1 NG (or 5+5 MNG); stop for
  the day at +$1,200 or after 5 trades.
- **History with the day rules** (Jul 2019 - Dec 2026, before costs): 2,968 trades (1.5 a day), +1.40 ticks per leg
  (t 3.8), 30% winners, both legs stopped on 67%, +$83,350 on 1+1 NG; every year positive except 2025 (-$6,800).
- **Live state**: RSI, distance from the average, nearest higher-timeframe EMA, a setup on the last bar, and the plan's
  latest trade (entry, stop, first target, status), on the delayed data. Paper information only.
- **Forward paper record** (`backend/data/innout/ng_plan_log.json`, pre-registered): every plan trade of completed
  trading days from 2026-12-03, logged by the evening update and never rewritten. After 250 trades: CONFIRMED if the
  average per leg is above 0 with t >= 2.5 (before costs); TRADEABLE if that still holds after one tick per leg;
  REJECTED if at or below 0; otherwise INCONCLUSIVE. Changing the plan restarts the record.
- **WIZARD preset**: fills the simulator with the plan's own numbers (27.7% winners, average win 3.03 R with 1 R = both
  legs stopped, about 1 trade a day, costs 0) and replays random trading days of the plan's real 2021-2026 trades with its
  day rules under the chosen firm for the chosen number of days, per size (Topstep 50K, 60 days, 1+1 NG: about 40% pass,
  56% fail).
