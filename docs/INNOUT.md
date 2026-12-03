# In-N-Out: the trader's 1-minute RSI + standard-deviation strategy

The trader's TradingView script (Pine v4 "Custom Strategy"): RSI 14 of the close, population standard deviation 14 of
the close and its 14-bar average; BUY when the standard deviation is above its average and RSI <= 30, SELL when it is
above its average and RSI >= 70; a signal in the other direction closes the trade and reverses (always in the market,
no stop, no target); fills at the next bar's open; 1 contract; no commission. The trader's idea: catch 1-minute moves
of extreme volatility ("3 sigma or more") and fade them (overbought = sell, oversold = buy).

Code: `backend/app/lab/innout.py` (engine, pre-registered grid, walk-forward, panel); results in
`backend/data/lab/innout_results.json`, `innout_followup.json`, `innout_three_sigma.json`; tests in
`backend/tests/test_innout.py`. In the terminal: SIGNAL LAB > IN-N-OUT. Sections 1-6 use the continuous prices as
recorded; section 7 and later use roll-adjusted prices (section 12). Section 13 is the top-down (multi-timeframe) test.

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

## 5. Deeper: entry in ticks, two contracts, break-even and a runner, higher-timeframe EMAs (2026-12-02, corrected)
> **Corrected the same day.** The first run of this study compared prices in 32-bit floats, so a 1-minute low or high
> exactly at the stop was often not counted as a touch. Tight stops looked much better than they are. The numbers
> below are from the fixed simulator (prices and levels snapped to the tick grid in 64-bit; see section 8).

`backend/app/lab/innout2.py`, pre-registered before the results; `backend/data/lab/innout2_results.json`. Four signal
sets (the script; RSI 14 30/70 with a 3-sigma move; with a 3x standard-deviation spike; RSI 7 20/80 with a 3-sigma
move) x entry (market at the next open; a limit 1 / 3 / 6 / 10 ticks better, live 10 minutes; a limit at the nearest
15m / 1h / 4h / daily EMA 50 or 200 within 30 ticks, live 30 minutes; limits fill only on a trade-through) x stop
10 / 20 / 40 ticks x contract 1 out at 5 / 10 / 20 / 40 ticks (trade-through) x contract 2 after break-even until RSI
reaches the opposite extreme (the trader's rule) or crosses 50 x higher-timeframe filter (none; an EMA within 20 ticks
behind the entry; with the 1-hour EMA 200 trend). 1,728 settings per market, 2 contracts, out after 240 minutes, stop
first when stop and target share a minute, one position at a time, before costs.

What each choice does (median t over the other choices, CL; the same order on every market):

| Choice | Best | Worst |
|---|---|---|
| Entry | market at the next open (t -0.38) | any limit 1-10 ticks better (t -2.4 to -3.3): it fills mainly when price keeps going |
| Contract 1 target | 40 ticks (t -1.2) | 5 ticks (t -3.8) |
| Stop | 40 ticks (t -1.9) | 10 ticks (t -3.0) |
| Runner | RSI to the opposite extreme (the trader's rule) beats RSI 50 on all 6 markets | - |
| Higher-timeframe EMA | an EMA 50 / 200 within 20 ticks behind the entry: better average trade on all 6 markets (+0.1 to +0.6 tick) | no filter |

| Market | Settings positive | Walk-forward net (2 contracts) | t | Half-years up | Best in hindsight | PBO | SPA p |
|---|---|---|---|---|---|---|---|
| CL | 9% | -$11,970 | -1.0 | 6 / 12 | 3-sigma move, EMA filter, market, stop 20, TP1 5: 2,653 trades, +0.52 tick per contract, 79% winners | 0.11 | 0.85 |
| NG | 16% | -$25,420 | -0.8 | 7 / 12 | RSI 7 3-sigma, EMA filter, market, stop 40, TP1 5: 3,809 trades, +0.58 tick, 85% winners | 0.12 | 0.70 |
| GC | 7% | -$23,140 | -0.9 | 6 / 12 | - | 0.03 | 0.95 |
| ES | 5% | -$42,238 | -1.6 | 4 / 12 | - | 0.06 | 0.99 |
| NQ | 1% | +$18,455 | 0.3 | 6 / 12 | - | 0.02 | 0.98 |
| YM | 6% | -$24,920 | -0.9 | 5 / 12 | 3x spike, stop 10, TP1 40: 1,122 trades, +2.03 ticks | 0.08 | 0.83 |

- Most combinations of the trade plan lose before costs (only 1-16% of settings are positive); a quick first target
  (5-10 ticks) and a tight stop are the main reasons.
- No walk-forward is significantly positive; only NQ is above zero (t 0.3). No best setting survives the 1,728-setting
  search (SPA p 0.70-0.99), and the deflated Sharpe is 0 everywhere.
- The best settings in hindsight on CL and NG are now the opposite shape of the first run: a wide stop and a 5-tick
  first target, 79-85% winners, about half a tick per contract, less than the one-tick spread a market entry and a stop
  exit cross.

## 6. Prop-firm replay with modifications (2026-12-02, corrected)
`backend/app/lab/innout_prop.py`, pre-registered; `backend/data/lab/innout_prop_results.json`. An evaluation starts on
every trading day of 2021-2026 and follows the real trade sequence for up to 60 trading days under the 50K rule
templates (Topstep, Apex, Take Profit Trader, MyFundedFutures; not verified against the firms' current pages). The
modification (size 1 / 2 / 3 / 5 micros per leg or full size; daily loss stop; daily profit cap at 40% of the target;
at most 5 trades a day) is chosen on evaluations started 2021-2023 and reported on those started 2024-2026. Before costs;
the "1 tick" column takes one tick per contract leg off every trade. The coin flip keeps the same trades and sizes with a
random sign under the same day rules, averaged over 50 random draws (section 8). Re-run with the corrected trades of
section 5 (the first run reported NG walk-forward 44% passes).

| Stream (Topstep 50K) | Chosen on 2021-23 | Pass 2024-26 | Fail | Median days | With 1 tick per leg | Coin flip |
|---|---|---|---|---|---|---|
| NG walk-forward | full size (1+1 NG), cap $1,200/day | 25.8% | 67.8% | 11 | 15.1% | 24.2% |
| NG best (hindsight) | full size, loss stop $500, cap $1,200 | 29.6% | 65.8% | 26 | 14.1% | 25.1% |
| CL walk-forward | full size (1+1 CL) | 12.8% | 61.5% | 32.5 | 5.8% | 18.0% |
| CL best (hindsight) | 5+5 MCL, loss stop $500, cap $1,200 | 22.1% | 77.9% | 11 | 8.0% | 24.8% |

Apex, Take Profit Trader and MyFundedFutures give the same picture (NG walk-forward 25.8-27.9% passes, CL 12.8-14.7%).

- Size is the only modification that matters: 1 micro per leg cannot reach the target in 60 days; larger sizes raise
  the pass and the fail rate together.
- NG passes about as often as a coin flip before costs (26% vs 24%; single random draws range 15-39%) and below it
  with one tick per leg (15%);
  about two thirds of the evaluations fail.
- CL is below a coin flip.

## 7. The NG prop plan as a preset, its forward record and WIZARD (2026-12-02, corrected)
`backend/app/lab/ngplan.py`; in the terminal: SIGNAL LAB > NG PROP PLAN, and WIZARD > LOAD THE IN-N-OUT NG PLAN.
- **Frozen plan** (unchanged by the correction; its forward record still starts 2026-12-03): NG 1-minute; RSI 14 <= 30
  / >= 70 with the close 3 standard deviations (20 bars) from its average; a 15m / 1h / 4h / daily EMA 50 or 200 within
  20 ticks behind the entry; market entry; two legs; stop 10 ticks; leg 1 out at +40 ticks; stop to the entry; leg 2
  out when RSI crosses 50; 240 minutes at most; 1+1 NG (or 5+5 MNG); stop for the day at +$1,200 or after 5 trades.
- **History with the day rules** (Jul 2019 - Dec 2026, before costs, roll-adjusted prices, section 12): 3,031 trades
  (1.6 a day), +0.95 ticks per leg (t 2.7), 28.5% winners, both legs stopped on 68.5%, +$57,460 on 1+1 NG; 2023
  (-$760) and 2025 (-$5,600) lost. Split in time (section 9): +1.45 ticks per leg in 2019-2023 (t 3.1), **+0.24 in
  2024-2026 (t 0.46, not significant)**. Before the roll correction: +0.80 overall, +1.05 / +0.43; the first run
  (before the float32 correction) reported +1.40 ticks (t 3.8) and +$83,350.
- **Prop replay of the plan's own trades** (evaluations started 2024-2026, 1+1 NG with the day rules): Topstep 50K
  24.4% pass, 74.9% fail; 17.0% with one tick per leg; **a coin flip with the same trades and sizes passes 25.4% on
  average (single random draws 13-37%)**. Apex 26.4% (coin flip 28.7%). Under these rules the plan passes no more
  often than random direction at the same size (before the roll correction: 28.1% against 25.4%).
- **Live state**: RSI, distance from the average, nearest higher-timeframe EMA, a setup on the last bar, and the plan's
  latest trade (entry, stop, first target, status), on the delayed data. Paper information only.
- **Forward paper record** (`backend/data/innout/ng_plan_log.json`, pre-registered): every plan trade of completed
  trading days from 2026-12-03, logged by the evening update and never rewritten. After 250 trades: CONFIRMED if the
  average per leg is above 0 with t >= 2.5 (before costs); TRADEABLE if that still holds after one tick per leg;
  REJECTED if at or below 0; otherwise INCONCLUSIVE. Changing the plan restarts the record.
- **WIZARD preset**: fills the simulator with the plan's own numbers (26.8% winners, average win 3.01 R with 1 R = both
  legs stopped, about 1 trade a day, costs 0) and replays random trading days of the plan's real 2021-2026 trades with its
  day rules under the chosen firm for the chosen number of days, per size (Topstep 50K, 60 days, 1+1 NG: 33% pass,
  63% fail). The card and WIZARD now read the cost and coin-flip figures from the results files instead of fixed text.

## 8. Correction: exact prices on the tick grid (2026-12-02)
- **The bug**: `innout2.Book` stored the 1-minute prices as 32-bit floats while stop and target levels were 64-bit, so
  a low or high exactly at the stop could compare as just beyond it and the stop was skipped. This favoured tight
  stops: once fixed, the NG plan's both-legs-stopped rate went from 66.5% to 68.7% and its average from +1.43 to +0.81
  ticks per leg (before the day rules).
- **The fix**: prices, entry levels, stops, targets and the trade-through thresholds are all rounded to the tick grid
  in 64-bit before any comparison. A regression test (`test_plan_stop_touched_exactly_is_hit`) checks a stop touched
  exactly. Sections 5-7 were re-run; section 4 and earlier used the separate `innout.py` engine and are unaffected.
- **Coin-flip baseline (changed 2026-12-03)**: it was one random draw; two nearly identical trade lists then gave 52%
  and 30% passes, so one draw is far too noisy. It is now the average of 50 draws, with the 5-95% range of single
  draws (`innout_prop.coin_flip`), and sections 6-10 were re-run with it.
- **A separate fix found on the way**: the market data files were rewritten in place while the plan card read them,
  which made it fail now and then with "No real intraday history". All store writes now go to a temporary file in the
  same folder and replace the old file in one step (`app/data/intraday.save_csv`; test `test_store_writes_are_atomic`).

## 9. Volume: should the runner stay longer when the reversal comes with volume? (2026-12-02)
`backend/app/lab/ngvolume.py`, pre-registered before any result; `backend/data/lab/ngvolume_results.json`. The NG plan's
entries; 1-minute volume only (no bid / ask data). RATIO = a window's volume relative to the 20 minutes before the
signal; SHARE = the part of a window's volume on bars that closed in the trade's direction (an aggression proxy).
Thresholds chosen on 2019-2023, judged on 2024-2026. Numbers on roll-adjusted prices (section 12).

**Part A, description (2019-2023, 1,808 trades, quintiles):**

| Measure | Low quintile | High quintile | Reading |
|---|---|---|---|
| Signal bar volume ratio (climax) | P(first target) 13.5%, +0.97 tick/leg | 14.4%, +1.23 | no relation to reaching the first target |
| Volume of the first 10 minutes after entry | 20.4%, +5.79 | 8.8%, -3.26 | heavy volume right after a fade = the move keeps going against it |
| Share of that volume in the trade's direction | 3.6%, -5.18 | 23.5%, +7.77 | strong, but mostly the price move itself |
| Runner after the first target | about +39 to +45 ticks in every quintile of every measure | | volume does not tell how far the runner goes |

**Part B, exit rules (average ticks per leg before costs):**

| Rule | 2019-2023 (choice) | t | 2024-2026 (held out) | t |
|---|---|---|---|---|
| B0 the plan (runner to RSI 50) | +1.45 | 3.09 | **+0.24** | 0.46 |
| B1 hold the runner to RSI 70/30 when the last 10 minutes have share >= 0.6 and ratio >= 1.5 (chosen) | +1.51 | 3.15 | +0.33 | 0.61 |
| B1 at the other thresholds (share 0.55-0.65, ratio 1.0-1.5) | +1.41 to +1.50 | 2.9-3.1 | +0.27 to +0.34 | 0.5-0.6 |
| B2 decide at the first target: runner on with volume, both out without | +1.30 to +1.41 | 2.8-2.9 | +0.18 to +0.32 | 0.3-0.6 |
| B3 volume stop: out after 10 minutes if volume pushes against the trade | +0.95 to +1.06 | 2.3-2.5 | +0.01 to +0.06 | 0.0-0.1 |
| B4 B1 + B3 | +1.05 | 2.55 | +0.03 | 0.06 |
| B5 both legs out at the first target | +1.25 | 2.78 | +0.12 | 0.23 |
| B6 runner always to RSI 70/30 | +1.43 | 2.94 | +0.26 | 0.48 |

Prop replay, evaluations started 2024-2026, Topstep 50K: B0 24.4% pass (one tick per leg 17.0%, coin flip 25.4%);
B1 24.1% (17.0%, coin flip 24.9%). Apex: B0 26.4%, B1 27.5% (coin flips 28.7% and 28.0%).

- **No volume rule improves the plan in a way that matters.** The rule chosen on 2019-2023 (B1) is +0.09 ticks per leg
  better on 2024-2026, far inside the noise (t 0.61 against 0.46), and passes no more evaluations. (Before the roll
  correction it was slightly worse than the plan.)
- **Selling both contracts at the first target (B5) is worse** on both periods: the runner is where the plan's money is.
- **Holding the runner to the opposite RSI extreme (B6) is about the same** as the RSI 50 exit.
- **Rising volume right after the signal is a warning, not a reason to hold**: in the first 10 minutes it means the
  move the trade fades is continuing. But cutting the trade on it (the volume stop B3) is worse on both periods.
- Volume on the signal bar itself (the "climax") says nothing about the outcome.

## 10. Confirmation entry and a candle-based stop (2026-12-03)
`backend/app/lab/ngconfirm.py`, pre-registered before any result; `backend/data/lab/ngconfirm_results.json`; tests in
`backend/tests/test_innout.py`. The trader's idea on the NG plan's setups: instead of entering at the next open after
the signal, buy at the close of the first green 1-minute candle (sell at the first red one for a short), within 10
minutes of the signal; stop at 2x or 3x the biggest candle against the trade from 19 bars before the signal to the
confirming candle (measured high-low or open-close). First target 40 ticks (the plan) or 1R; the rest as the plan.
The order at the close fills at the next minute's open. Chosen on 2019-2023 by t of daily P&L in R, judged on 2024-2026.
Numbers on roll-adjusted prices (section 12); the rule chosen changed with the correction (it was 3x the candle range
with a 40-tick target).

- The confirming candle almost always comes (98% of setups): 1 minute after the signal in 44% of cases, 2 minutes in
  23%. The entry is on average 0.4 tick worse than the plan's (worse in 60% of setups).

| Rule (average per leg before costs) | 2019-2023 | t (R) | 2024-2026 (held out) | t (R) | Median stop | Winners 2024-26 |
|---|---|---|---|---|---|---|
| P0 the plan: next open, stop 10, target 40 | +1.45 ticks (+0.145 R) | 3.09 | **+0.24 (+0.024 R)** | 0.46 | 10 ticks ($200 at 1+1 NG) | 27% |
| E1 confirmation entry, stop 10, target 40 | +0.96 (+0.096 R) | 2.04 | +0.09 (+0.009 R) | 0.16 | 10 | 26% |
| 2x biggest candle (high-low), target 40 | +2.17 (+0.072 R) | 1.91 | +0.51 (+0.040 R) | 0.91 | 18 ticks | 38% |
| 3x biggest candle (high-low), target 40 | +2.71 (+0.066 R) | 2.30 | +0.14 (+0.026 R) | 0.74 | 27 ticks | 44% |
| 2x biggest candle (high-low), target 1R | +2.23 (+0.057 R) | 2.43 | +0.43 (+0.040 R) | 1.33 | 18 ticks | 51% |
| **3x biggest candle (high-low), target 1R (chosen)** | +2.78 (+0.066 R) | 3.04 | +0.27 (+0.037 R) | 1.36 | 27 ticks ($540) | 51% |
| 2x / 3x biggest candle body (open-close), target 40 | +1.54 / +2.27 | 1.9 / 2.2 | +0.43 / +0.03 | 0.77 / 0.46 | 14 / 21 | 34% / 40% |
| 2x / 3x biggest candle body, target 1R | +1.24 / +2.26 | 1.6 / 2.5 | +0.17 / +0.35 | 0.72 / 1.25 | 14 / 21 | 50% / 51% |

- **Waiting for the green candle alone makes the plan worse** (E1): the bounce has started, so the entry is higher and
  the 40-tick target further away.
- **Wider candle stops win more often (38-51% instead of 26-30%) but not more per unit of risk**: in R the early years
  are at best equal to the plan (t 3.04 against 3.09), and on 2024-2026 every candle-stop version makes +0.02 to
  +0.04 R per trade, about the plan's +0.024 R. With a 1R target, half the trades win and the average is close to zero.
- **The stop size varies a lot**: for the chosen rule the median is 27 ticks ($540 for 1+1 NG); one trade in ten needs
  57 ticks or more in 2024-2026 and 84 or more in 2019-2023 ($1,140-1,680 at 1+1 NG, over half of a 50K account's
  $2,000 drawdown); the largest was 510 ticks. The quarter of trades with the widest stops (42+ ticks) made about
  nothing (+0.014 R).
- Filling at the confirming candle's close instead of the next open is worse (2024-2026 +0.07 ticks per leg instead
  of +0.27).
- **One point in its favour, costs**: a wider stop makes one tick of cost smaller relative to the trade.

Prop replay, evaluations started 2024-2026, Topstep 50K (pass / fail; with one tick per leg; coin flip with the same
trades and sizes, average of 50 random draws):

| Rule | 1+1 NG | One tick per leg | Coin flip | 5+5 MNG | One tick | Coin flip |
|---|---|---|---|---|---|---|
| P0 the plan | 24.4% / 74.9% | 17.0% | 25.4% | 14.0% / 40.7% | 5.0% | 7.8% |
| E1 confirmation entry, stop 10 | 20.9% / 77.8% | 15.8% | 25.4% | 9.8% / 55.3% | 6.8% | 7.8% |
| 3x biggest candle, target 1R (chosen) | 34.3% / 65.7% | 28.2% | 27.3% (16-40) | 29.6% / 59.0% | 16.4% | 20.0% |

Apex 50K gives the same picture (candle rule 38.6% at 1+1 NG, coin flip 31.9%). The candle stop survives one tick of
cost much better (28% against 17% passes), and the chosen rule passes more often than random trade direction at the
same size, but still inside the 5-95% range of single random draws: most of the pass rate comes from the size and the
day rules, not from an edge.

## 11. Fixed targets: stop 15, contract 1 at +20, contract 2 at +40 (2026-12-03)
`backend/app/lab/ngfixed.py`, pre-registered before any result; `backend/data/lab/ngfixed_results.json`; tests in
`backend/tests/test_innout.py`. The trader's rule on the NG plan's setups, 1+1 full-size NG: both contracts with a stop
15 ticks from the fill ($150 each, $300 per trade); contract 1 out at +20 ticks ($200), contract 2 out at +40 ($400);
contract 2 keeps the 15-tick stop after contract 1 is out; targets need a one-tick trade-through; stop first when stop
and target share a minute; 240 minutes at most. Two entries (next open after the signal; the green-candle entry of
section 10) and, for comparison, the same with contract 2's stop moved to the entry after +20 (break-even). No
choice is made from the results. Numbers on roll-adjusted prices (section 12).

| Version (average per contract, before costs) | 2019-2023 | t | 2024-2026 | t | 2019-2026 | t | Winners | Reached +20 | Reached +40 |
|---|---|---|---|---|---|---|---|---|---|
| The NG plan (stop 10, +40, runner to RSI 50) | +1.45 | 3.09 | +0.24 | 0.46 | +0.95 | 2.70 | 29% | - | 14% |
| **Next open, stop 15, +20 / +40 (the trader's rule)** | **+0.66** | 1.51 | **+0.63** | 1.17 | +0.65 | 1.91 | 45% | 38% | 18% |
| Next open, same with break-even after +20 | +0.79 | 1.83 | +0.61 | 1.18 | +0.71 | 2.16 | 45% | 38% | 16% |
| Green candle, stop 15, +20 / +40 | +0.23 | 0.52 | +0.94 | 1.70 | +0.52 | 1.50 | 45% | 38% | 18% |
| Green candle, same with break-even | +0.27 | 0.62 | +0.82 | 1.56 | +0.50 | 1.48 | 45% | 38% | 15% |

The trader's rule by year (1+1 NG): 2019 +$5,070, 2020 +$9,890, 2021 +$110, 2022 +$9,020, 2023 -$1,300,
2024 +$8,260, 2025 -$600, 2026 +$7,430 (2,931 trades, about 1.5 a day, 1 hour 51 minutes on average); 54% of
trades lose without reaching +20. Before the roll correction: +0.44 / +0.51 per contract, 2021 -$5,320 and 2025
-$10,090.

**Neighbourhood** (next open, the trader's management; average per contract 2019-2023 / 2024-2026):
- First target: with stop 15 and second target 40, +15 / +20 / +25 give +0.52 / +0.66 / +0.83 and +0.49 / +0.63 /
  +0.92: a further first target is better in both periods.
- Stop: 10 ticks is best in 2019-2023 (+1.06 with +25 / +40, t 2.66) and close to nothing in 2024-2026 (+0.24);
  20 ticks is the reverse (+0.62, then +1.77, t 2.74). Averaged over the nine target pairs: stop 10 +0.89 / +0.04,
  stop 15 +0.68 / +0.63, stop 20 +0.50 / +1.41. The best stop flips between periods; 15 is the one that does about
  the same in both.
- Second target 30 / 40 / 50 changes little (+0.62 / +0.66 / +0.73 and +0.49 / +0.63 / +0.60).

**Prop replay**, 1+1 NG with +$1,200 / 5 trades a day, Topstep 50K (pass; with one tick per contract; coin flip average
of 50 draws and its 5-95% range):

| Version | Started 2019-2023 | One tick | Coin flip | Started 2024-2026 | One tick | Coin flip |
|---|---|---|---|---|---|---|
| The NG plan | 39.3% | 26.6% | 26.4% (17-36) | 24.4% | 17.0% | 25.4% (13-37) |
| **Next open, 15 / +20 / +40** | **31.1%** | 20.8% | 25.2% (16-38) | **34.0%** | 21.9% | 27.2% (13-41) |
| Next open, with break-even | 32.8% | 23.4% | 25.3% (16-36) | 35.2% | 19.1% | 25.1% (13-43) |
| Green candle, 15 / +20 / +40 | 29.5% | 12.8% | 26.0% (16-35) | 32.3% | 26.2% | 26.6% (13-43) |
| Green candle, with break-even | 30.9% | 14.4% | 25.6% (16-39) | 34.3% | 23.8% | 24.9% (12-38) |

Apex 50K: the same order (next open 37.8% started 2019-2023 and 40.6% started 2024-2026; coin flips 27.9% and
30.1%). At 5+5 MNG most evaluations run out of days (next open 22.1% passes, 2024-2026; coin flip 7.5%).

- **The most even result so far across the two periods** (+0.66 and +0.63 ticks per contract), with 45% winners,
  and on roll-adjusted prices now better than the plan on the held-out years. But it is small: t 1.9 over seven years
  is not significant by this project's standard (t >= 3 for "proven"), and one tick of cost per contract turns it to
  about -0.35.
- **Break-even after +20 helps a little** in 2019-2023 and not in 2024-2026 (+0.71 overall).
- **In the prop replay it passed more often than random direction on both sets of years** (31% against 25% started
  2019-2023, 34% against 27% started 2024-2026), as did its break-even and green-candle versions, while the plan did
  so only on the earlier years; each is still inside the range of single random draws. The green-candle entry, best
  on 2024-2026, is the weakest on 2019-2023 (+0.23 per contract).

## 12. Correction: contract rolls and mixed-contract bars (2026-12-03)
- **Rolls.** The 1-minute history is Databento's continuous front contract (`NG.v.0`), which switches to the next
  contract at 00:00 UTC on the roll date: 19:00 or 20:00 New York, in the middle of the evening session. The price
  jumps there by the spread between the two contracts (NG since July 2019: 93 rolls, median 0.121 = 121 ticks,
  largest 1.541). Sections 1-11 first used these prices unadjusted: a simulated trade open across a roll gained or
  lost the jump, which no real position sees, and the indicators (RSI, standard deviation, EMAs) read the jump as a
  move. The NG trades open across a roll summed -59 to -208 ticks per contract depending on the rule, and about 12
  signals per rule fell on a roll bar.
- **Mixed-contract bars.** On days with Databento bars, Yahoo bars filled missing minutes, and around rolls they came
  from the other contract (NG 2026-11-22 18:53 at 3.649 among bars at 3.297; GC 74 such bars on 2026-11-26). The merge
  now keeps only Databento bars on Databento's days (`intraday.databento_only_on_its_days`); Yahoo bars are used only
  after the last Databento bar.
- **The fix.** `backend/app/lab/rolls.py`: roll dates from Databento's symbology (a free metadata call, cached in
  `backend/data/lab/rolls/{SYM}.json`) and an additive back-adjustment (every bar before a roll is shifted by that
  roll's jump), so prices stay on the tick grid, price differences and P&L are exact, and the latest contract keeps
  its real prices. Tests: `test_roll_adjustment_removes_the_jump_and_keeps_ticks`,
  `test_roll_times_are_midnight_utc_in_new_york`, `test_merge_keeps_only_databento_on_its_days`.
- **Impact** (average ticks per leg or contract before costs, 2019-2023 / 2024-2026):

| Rule | Unadjusted | Roll-adjusted |
|---|---|---|
| The NG plan | +1.05 (t 2.26) / +0.43 (t 0.75) | +1.45 (t 3.09) / **+0.24 (t 0.46)** |
| The trader's 15 / +20 / +40, next open | +0.44 (t 1.01) / +0.51 (t 0.94) | +0.66 (t 1.51) / **+0.63 (t 1.17)** |
| 15 / +20 / +40, green candle | +0.27 (t 0.61) / +0.59 (t 1.05) | +0.23 (t 0.52) / +0.94 (t 1.70) |

- **Re-run on adjusted prices**: the NG plan card and its WIZARD preset (from 2026-12-03, before the first forward
  trade; the plan's rules are unchanged, so its forward record is not restarted) and sections 7, 9, 10 and 11, whose
  numbers above are the adjusted ones. **Not re-run**: sections 1-6 (`innout.py`, `innout2.py`, `innout_prop.py`, hours
  of computing) still use unadjusted prices, so their numbers can move by a few tenths of a tick per trade, as the
  plan's did. The Signal Lab, the Agentic Trader and the other lab studies also still read unadjusted bars; moving them
  to `rolls.adjusted_m1` is the next step.

## 13. Top-down: does the signal work better on higher timeframes? (2026-12-03)
`backend/app/lab/innout_tf.py`, pre-registered before any result; `backend/data/lab/innout_tf_results.json`; tests in
`backend/tests/test_innout.py`. The trader's idea: the 3-sigma + RSI signal is more likely to work the higher the
timeframe (1m standard, then 5m, 15m, 1h, 4h, daily, weekly). Roll-adjusted 1-minute bars; the timeframe bars are built
from them (4h from 18:00 New York, the daily bar is the 18:00-17:00 trading day, the week starts Sunday 18:00). Before
costs, with a one-tick check.

**Part A, the signal on each timeframe as its own strategy.** RSI 14 <= 30 and the close 3 standard deviations (20
bars) below its average: long; the mirror for shorts; a looser 2-sigma version alongside. The trader's 15 / +20 / +40
bracket scaled to the timeframe: entry at the next bar's open, stop 5.2 x the ATR 14 of that timeframe (5.2 x the
median NG 1-minute ATR is 15 ticks), contract 1 out at 4/3 of the stop, contract 2 at 8/3, contract 2 keeps the stop,
out after 240 bars; paths on 1-minute bars; one position at a time. Compared with random bars of the same timeframe and
the same bracket.

NG, 3-sigma signal (first target before the stop; 1R = both contracts stopped):

| Timeframe | Signals 2019-2026 | First target | Random bars | Average R | t | Median stop (ticks, $ per NG contract) |
|---|---|---|---|---|---|---|
| 1m | 8,359 | 38.7% | 38.1% | +0.035 | 2.55 | 16 ($160) |
| 5m | 1,929 | 37.8% | 36.2% | +0.001 | 0.04 | 38 ($380) |
| 15m | 810 | 41.1% | 39.1% | +0.035 | 0.81 | 68 ($680) |
| 1h | 235 | 40.0% | 42.0% | +0.034 | 0.41 | 152 ($1,520) |
| 4h | 31 | 41.9% | 41.0% | +0.091 | 0.39 | 310 ($3,100) |
| daily | 1 | - | 36.9% | - | - | 1,906 |
| weekly | 0 | - | - | - | - | - |

- **The probability does not rise with the timeframe.** On NG the first target comes first 38-42% of the time on
  every timeframe from 1m to 4h, within 2 points of random entries with the same bracket; the pre-registered trend
  test (timeframes with 20+ trades) is flat: rank correlation -0.1 (one-sided p 0.61), weighted slope +0.04 points
  per doubling of the timeframe (z 0.1). The average R does not rise either (rank correlation 0.1). Pooled over ES NQ
  YM GC CL NG (44,938 signals on 1m down to 194 on 4h): 38-41% against 37-41% random, rank correlation -0.6, slope
  -0.23 points per doubling (z -1.5): if anything slightly down. The 2-sigma version: the same (NG rank correlation
  0.1, slope -0.26, z -0.8).
- **The higher timeframes hardly ever give the signal.** NG had one 3-sigma daily signal in 7.4 years (a short on
  2026-01-21) and no weekly one; 12 daily and 3 weekly with 2 sigma. Pooled over six markets: 19 daily and 4 weekly.
- **And they need stops a prop account cannot carry at full size**: the stop that matches the trader's 15 ticks on 1m
  is about 150 ticks on 1h ($1,520 per NG contract), 310 on 4h and 750-1,900 on the daily chart, against a 50K
  account's $2,000 drawdown. Only micros (MNG, $1 a tick) make 1h-4h signals possible.
- **Costs shrink with the timeframe** (one tick per contract is 0.08 R on 1m and almost nothing from 1h up), the one
  real advantage of the higher timeframes, but there is no edge before costs to keep: the 1m signal's +0.035 R becomes
  -0.042 R with one tick.
- The one cell pointing the trader's way: the 2-sigma version on 4h and daily bars pooled over the six markets hit the
  first target 45% and 44% of the time against 40% and 37% random (470 and 75 trades; +0.10 R and +0.15 R, positive in
  both halves of the data), about 2 and 1 standard errors. The 3-sigma version on the same timeframes did not (38%
  and 37%), and among 14 timeframe-by-version cells one at 2 standard errors is what chance gives.

**The trader's own bracket from each timeframe's signal** (NG, fixed 15 / +20 / +40 ticks from the next bar's open):
the 1-minute signal is the best timeframe for it (39.3% reach +20 first against 34.3% at random minutes; +0.024 R
against -0.071 R, largely because the signal comes when the market moves enough to resolve the bracket); then the
higher the timeframe, the worse: 5m 41.7% (random 42.5%), 15m 41.1% (41.1%), 1h 37.0% (42.0%), 4h 31.8% (41.8%, 44
trades); trend z -5.1. A higher-timeframe extreme does not help a 15-tick bracket: by the next bar's open the move is
old and often keeps running.

**Part B, higher timeframes as a filter for the trader's 1-minute rule** (the NG plan's setups, next open, stop 15,
+20 / +40, 1+1 NG). At each signal minute, the RSI 14 of the 5m, 15m, 1h, 4h, daily and weekly charts as they stood
(finished bars plus the current price, no look-ahead), in the trade's direction (100 - RSI for a short): <= 30 means
that chart is stretched the same way ("agrees").

| Higher timeframes also at RSI <= 30 | Trades | +20 first | Average per contract | 2019-2023 | 2024-2026 |
|---|---|---|---|---|---|
| none | 2,117 | 37.6% | +0.67 | +0.85 | +0.43 |
| 1 | 523 | 35.4% | +0.07 | -0.50 | +1.02 |
| 2 | 231 | 40.3% | +1.49 | +1.51 | +1.44 |
| 3 | 47 | 44.7% | +2.80 | +2.36 | +3.50 |
| 4 or more | 13 | 30.8% | -2.54 | -1.50 | -6.00 |

By chart, +20 first when that chart agrees: 5m 36.8% (649 trades), 15m 40.4% (265), 1h 43.0% (86), 4h 42.4% (33),
daily 47.4% (38), weekly 32.7% (107, all before 2024); all trades 37.5%.

Filters (27, fixed list) chosen on 2019-2023 by the t of daily P&L with 150+ trades: **the 1h RSI >= 50 in the trade's
direction** (the 1-minute fade taken only with the 1-hour chart on its side): +1.28 ticks per contract in 2019-2023
(t 2.26, 1,018 trades) against +0.66 for all trades; **2024-2026: +0.68 (t 0.99, 710 trades) against +0.63**. Prop
replay (Topstep 50K, 1+1 NG, +$1,200 / 5 trades a day): 23.5% pass started 2024-2026 (coin flip 22.7%) against 34.0%
without the filter (27.2%); 20.9% against 31.1% started 2019-2023. On the green-candle entry the same filter gives
+0.95 / +0.81 against +0.23 / +0.94 without it.

- **The filter chosen on the earlier years did not survive the held-out years**: it doubled 2019-2023 and added
  nothing on 2024-2026, while removing 41% of the trades, which cut the prop pass rate by a third (fewer trades reach
  the target within 60 days).
- **Agreement of several higher timeframes is the closest thing to the trader's idea**: with 2 or 3 other charts also
  stretched the same way, +20 came first 40-45% of the time (37.5% overall) and the average was +1.4 to +3.5 ticks per
  contract in both periods. But that is about 30 trades a year (2 charts) or 6 (3 charts), t about 1 in each period:
  too few to tell from luck, and with 4 or more charts agreeing it turned negative (13 trades).
- The runner-up on 2019-2023, the 4h RSI <= 50 in the trade's direction (the 4-hour chart leaning the same way as the
  1-minute extreme), held up better: +1.59 then +1.21 ticks per contract (t 2.03 and 1.41; 602 and 462 trades).
  Promoting it now would be choosing on the held-out years, so it is only a candidate for the forward record.
- **Verdict**: the higher timeframe does not make this signal more reliable, alone or as a filter, on seven years of
  data. Nothing here changes the NG plan or the trader's rule; the higher-timeframe agreement could be logged next to
  the forward paper trades so that the next 250 trades confirm or reject it.
