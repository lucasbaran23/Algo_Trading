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
- **History with the day rules** (Jul 2019 - Dec 2026, before costs): 3,001 trades (1.6 a day), +0.80 ticks per leg
  (t 2.2), 28% winners, both legs stopped on 69%, +$47,730 on 1+1 NG; 2023 (-$4,430) and 2025 (-$11,500) lost.
  Split in time (section 9): +1.05 ticks per leg in 2019-2023 (t 2.3), **+0.43 in 2024-2026 (t 0.75, not significant)**.
  The first run reported +1.40 ticks (t 3.8) and +$83,350.
- **Prop replay of the plan's own trades** (evaluations started 2024-2026, 1+1 NG with the day rules): Topstep 50K
  28.1% pass, 70.2% fail; 14.5% with one tick per leg; **a coin flip with the same trades and sizes passes 25.4% on
  average (single random draws 12-39%)**. Apex 32.9% (coin flip 29.1%). Under these rules the plan is only slightly
  above random direction at the same size and well inside the range of random outcomes.
- **Live state**: RSI, distance from the average, nearest higher-timeframe EMA, a setup on the last bar, and the plan's
  latest trade (entry, stop, first target, status), on the delayed data. Paper information only.
- **Forward paper record** (`backend/data/innout/ng_plan_log.json`, pre-registered): every plan trade of completed
  trading days from 2026-12-03, logged by the evening update and never rewritten. After 250 trades: CONFIRMED if the
  average per leg is above 0 with t >= 2.5 (before costs); TRADEABLE if that still holds after one tick per leg;
  REJECTED if at or below 0; otherwise INCONCLUSIVE. Changing the plan restarts the record.
- **WIZARD preset**: fills the simulator with the plan's own numbers (26.1% winners, average win 3.02 R with 1 R = both
  legs stopped, about 1 trade a day, costs 0) and replays random trading days of the plan's real 2021-2026 trades with its
  day rules under the chosen firm for the chosen number of days, per size (Topstep 50K, 60 days, 1+1 NG: 30% pass,
  66% fail). The card and WIZARD now read the cost and coin-flip figures from the results files instead of fixed text.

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
Thresholds chosen on 2019-2023, judged on 2024-2026.

**Part A, description (2019-2023, 1,818 trades, quintiles):**

| Measure | Low quintile | High quintile | Reading |
|---|---|---|---|
| Signal bar volume ratio (climax) | P(first target) 14.3%, +0.19 tick/leg | 14.3%, +1.62 | no relation to reaching the first target |
| Volume of the first 10 minutes after entry | 18.7%, +4.90 | 8.5%, -3.37 | heavy volume right after a fade = the move keeps going against it |
| Share of that volume in the trade's direction | 3.3%, -4.98 | 24.2%, +8.56 | strong, but mostly the price move itself |
| Runner after the first target | about +35 to +52 ticks in every quintile of every measure | | volume does not tell how far the runner goes |

**Part B, exit rules (average ticks per leg before costs):**

| Rule | 2019-2023 (choice) | t | 2024-2026 (held out) | t |
|---|---|---|---|---|
| B0 the plan (runner to RSI 50) | +1.05 | 2.26 | **+0.43** | 0.75 |
| B1 hold the runner to RSI 70/30 when the last 10 minutes have share >= 0.65 and ratio >= 1.5 (chosen) | +1.09 | 2.31 | +0.37 | 0.66 |
| B2 decide at the first target: runner on with volume, both out without | +0.90 to +1.00 | 2.0-2.1 | +0.32 to +0.37 | 0.6 |
| B3 volume stop: out after 10 minutes if volume pushes against the trade | +0.67 to +0.83 | 1.6-2.1 | +0.25 to +0.47 | 0.5-0.95 |
| B4 B1 + B3 | +0.84 | 2.11 | +0.41 | 0.83 |
| B5 both legs out at the first target | +0.95 | 2.09 | +0.25 | 0.46 |
| B6 runner always to RSI 70/30 | +1.00 | 2.10 | +0.39 | 0.68 |

Prop replay, evaluations started 2024-2026, Topstep 50K: B0 28.1% pass (one tick per leg 14.5%, coin flip 25.4%);
B1 25.9% (15.5%, coin flip 27.1%). Apex: B0 32.9%, B1 36.5% (coin flips 29.1% and 31.2%).

- **No volume rule beats the plan on the held-out years.** The rule chosen on 2019-2023 (B1) is worse on 2024-2026.
- **Selling both contracts at the first target (B5) is worse** on both periods: the runner is where the plan's money is.
- **Holding the runner to the opposite RSI extreme (B6) is a little worse** than the RSI 50 exit held out.
- **Rising volume right after the signal is a warning, not a reason to hold**: in the first 10 minutes it means the
  move the trade fades is continuing. The volume stop (B3) at the loosest threshold did best held out (+0.47) but it
  was not the threshold chosen on the earlier years, and it is not significant.
- Volume on the signal bar itself (the "climax") says nothing about the outcome.

## 10. Confirmation entry and a candle-based stop (2026-12-03)
`backend/app/lab/ngconfirm.py`, pre-registered before any result; `backend/data/lab/ngconfirm_results.json`; tests in
`backend/tests/test_innout.py`. The trader's idea on the NG plan's setups: instead of entering at the next open after
the signal, buy at the close of the first green 1-minute candle (sell at the first red one for a short), within 10
minutes of the signal; stop at 2x or 3x the biggest candle against the trade from 19 bars before the signal to the
confirming candle (measured high-low or open-close). First target 40 ticks (the plan) or 1R; the rest as the plan.
The order at the close fills at the next minute's open. Chosen on 2019-2023 by t of daily P&L in R, judged on 2024-2026.

- The confirming candle almost always comes (98% of setups): 1 minute after the signal in 44% of cases, 2 minutes in
  23%. The entry is on average 0.4 tick worse than the plan's (worse in 60% of setups).

| Rule (average per leg before costs) | 2019-2023 | t (R) | 2024-2026 (held out) | t (R) | Median stop | Winners 2024-26 |
|---|---|---|---|---|---|---|
| P0 the plan: next open, stop 10, target 40 | +1.05 ticks (+0.105 R) | 2.26 | **+0.43 (+0.043 R)** | 0.75 | 10 ticks ($200 at 1+1 NG) | 27% |
| E1 confirmation entry, stop 10, target 40 | +0.86 (+0.086 R) | 1.75 | +0.34 (+0.034 R) | 0.58 | 10 | 26% |
| 2x biggest candle (high-low), target 40 | +1.72 (+0.087 R) | 2.18 | +0.17 (+0.030 R) | 0.64 | 16 ticks | 37% |
| **3x biggest candle (high-low), target 40 (chosen)** | +2.29 (+0.066 R) | 2.20 | +0.29 (+0.035 R) | 0.95 | 24 ticks ($480) | 44% |
| 2x / 3x biggest candle, target 1R | +0.86 / +1.79 | 0.7 / 2.2 | +0.25 / +0.01 | 0.35 / 0.42 | 16 / 24 | 50% |
| 2x / 3x biggest candle body (open-close), target 40 | +0.85 / +1.92 | 1.7 / 2.1 | +0.02 / +0.08 | 0.44 / 0.88 | 14 / 21 | 32% / 40% |
| 2x / 3x biggest candle body, target 1R | +0.27 / +1.47 | 0.8 / 1.3 | -0.23 / -0.25 | -0.9 / -0.2 | 14 / 21 | 48% / 49% |

- **Waiting for the green candle alone makes the plan a little worse** (E1): the bounce has started, so the entry is
  higher and the 40-tick target further away.
- **Wider candle stops win more often (32-52% instead of 26-30%) but not more per unit of risk**: in R the early
  years are unchanged (t about 2.2 vs 2.26) and every candle-stop version is below the plan on 2024-2026. With a 1R
  target, half the trades win and the average is about zero.
- **The stop size varies a lot**: for the chosen rule the median is 24 ticks ($480 for 1+1 NG), one trade in ten needs
  57 ticks or more ($1,140 at 1+1 NG, over half of a 50K account's $2,000 drawdown), and the largest was 510 ticks. The
  quarter of trades with the widest stops (42+ ticks) lost slightly on average (-0.016 R).
- Filling at the confirming candle's close instead of the next open makes almost no difference (2024-2026 +0.38 ticks
  per leg instead of +0.29; the next open equals the close half of the time).
- **One point in its favour, costs**: a wider stop makes one tick of cost smaller relative to the trade.

Prop replay, evaluations started 2024-2026, Topstep 50K (pass / fail; with one tick per leg; coin flip with the same
trades and sizes, average of 50 random draws):

| Rule | 1+1 NG | One tick per leg | Coin flip | 5+5 MNG | One tick | Coin flip |
|---|---|---|---|---|---|---|
| P0 the plan | 28.1% / 70.2% | 14.5% | 25.4% | 11.0% / 45.7% | 6.6% | 8.9% |
| E1 confirmation entry, stop 10 | 30.5% / 64.4% | 14.4% | 26.4% | 9.5% / 49.1% | 4.0% | 8.2% |
| 3x biggest candle, target 40 | 29.5% / 70.2% | 24.2% | 27.9% | 23.5% / 68.1% | 16.8% | 20.3% |

Apex 50K gives the same picture (candle rule 33.5% at 1+1 NG, coin flip 33.6%). The candle stop survives one tick of
cost much better (24% vs 14.5% passes), but no version passes clearly more often than random trade direction at the
same size (all are inside the 5-95% range of single random draws): the pass rate comes mostly from the size and the
day rules, not from an edge.

## 11. Fixed targets: stop 15, contract 1 at +20, contract 2 at +40 (2026-12-03)
`backend/app/lab/ngfixed.py`, pre-registered before any result; `backend/data/lab/ngfixed_results.json`; tests in
`backend/tests/test_innout.py`. The trader's rule on the NG plan's setups, 1+1 full-size NG: both contracts with a stop
15 ticks from the fill ($150 each, $300 per trade); contract 1 out at +20 ticks ($200), contract 2 out at +40 ($400);
contract 2 keeps the 15-tick stop after contract 1 is out; targets need a one-tick trade-through; stop first when stop
and target share a minute; 240 minutes at most. Two entries (next open after the signal; the green-candle entry of
section 10) and, for comparison, the same with contract 2's stop moved to the entry after +20 (break-even). No
choice is made from the results.

| Version (average per contract, before costs) | 2019-2023 | t | 2024-2026 | t | 2019-2026 | t | Winners | Reached +20 | Reached +40 |
|---|---|---|---|---|---|---|---|---|---|
| The NG plan (stop 10, +40, runner to RSI 50) | +1.05 | 2.26 | +0.43 | 0.75 | +0.80 | 2.22 | 28% | - | 14% |
| **Next open, stop 15, +20 / +40 (the trader's rule)** | **+0.44** | 1.01 | **+0.51** | 0.94 | +0.47 | 1.38 | 45% | 38% | 18% |
| Next open, same with break-even after +20 | +0.62 | 1.42 | +0.63 | 1.18 | +0.62 | 1.85 | 45% | 38% | 17% |
| Green candle, stop 15, +20 / +40 | +0.27 | 0.61 | +0.59 | 1.05 | +0.40 | 1.14 | 45% | 38% | 18% |
| Green candle, same with break-even | +0.31 | 0.71 | +0.63 | 1.17 | +0.44 | 1.30 | 45% | 38% | 15% |

The trader's rule by year (1+1 NG): 2019 +$8,710, 2020 +$9,240, 2021 -$5,320, 2022 +$5,060, 2023 -$2,330,
2024 +$10,010, 2025 -$10,090, 2026 +$12,060 (2,904 trades, about 1.5 a day, 1 hour 50 minutes on average); 54% of
trades lose without reaching +20.

**Neighbourhood** (next open, the trader's management; average per contract 2019-2023 / 2024-2026):
- First target: with stop 15 and second target 40, +15 / +20 / +25 give +0.31 / +0.44 / +0.61 and +0.38 / +0.51 /
  +0.78: a further first target is better in both periods.
- Stop: 10 ticks is best in 2019-2023 (+0.79 with +25 / +40, t 1.95) and close to nothing in 2024-2026 (+0.24);
  20 ticks is the reverse (+0.26, then +1.45, t 2.17). The best stop flips between periods; 15 is the one that does
  about the same in both.
- Second target 30 / 40 / 50 changes little.

**Prop replay**, 1+1 NG with +$1,200 / 5 trades a day, Topstep 50K (pass; with one tick per contract; coin flip average
of 50 draws and its 5-95% range):

| Version | Started 2019-2023 | One tick | Coin flip | Started 2024-2026 | One tick | Coin flip |
|---|---|---|---|---|---|---|
| The NG plan | 41.9% | 28.4% | 26.4% (17-39) | 28.1% | 14.5% | 25.4% (12-39) |
| Next open, 15 / +20 / +40 | 29.8% | 14.4% | 25.9% (18-34) | 26.8% | 16.5% | 24.7% (9-38) |
| Next open, with break-even | 30.6% | 15.4% | 25.7% (15-36) | 24.4% | 16.2% | 24.1% (9-39) |
| Green candle, 15 / +20 / +40 | 28.3% | 17.2% | 24.1% (16-34) | 37.5% | 27.2% | 25.4% (13-38) |
| Green candle, with break-even | 28.7% | 17.1% | 25.2% (16-34) | 38.5% | 28.3% | 24.0% (10-40) |

Apex 50K: the same order (green candle 39.2% started 2024-2026, coin flip 28.6%). At 5+5 MNG most evaluations run out
of days (green candle 14.7% passes, 2024-2026).

- **The most even result so far across the two periods** (+0.44 and +0.51 ticks per contract), with 45% winners,
  but small: t 1.4 over seven years is not significant, and one tick of cost per contract turns it to about -0.5.
- **Break-even after +20 helps a little** on both periods (+0.62 overall).
- **The green-candle entry with these targets passed 37.5% of evaluations started 2024-2026 against 25% for random
  direction** (at the top of the random range), and survived one tick of cost (27%). On evaluations started
  2019-2023 it passed 28% against 24%. The plan itself did the opposite (42% early, 28% late): whatever looks best on
  one set of years has faded on the other so far, so neither is an edge yet.
