# Signal Lab: editable strategies on real history

The SIGNAL LAB tab (Premium) backtests eight strategy templates on the real Databento 1-minute history (Jul 2019 - today)
for ES NQ YM GC CL NG, with **your** timeframe, parameters and filters, and shows today's setup with entry, stop, TP1, TP2
and a size in the contracts you trade (micros; NG full size). The CHAMELEON tab lists today's setups of every template
with default settings (the signal basket) next to the backtest scoreboard.

## Templates
| Template | Idea | Main parameters |
|---|---|---|
| Gap fill | fade the session's opening gap toward the prior close | gap size range (daily σ), entry at the open or after a confirming bar, stop as a multiple of the gap, TP1/TP2 as shares of the gap filled |
| Opening-range breakout | stop orders at the high/low of the first 5/15/30/60 minutes (one cancels the other) | range length, stop (opposite side / mid / daily-range multiple), range-size filter, with-trend only |
| False breakout | a bar pokes beyond the opening range / prior-day / overnight high-low and closes back inside | level, max poke, RSI(7) confirmation, stop beyond the poke, TP2 at the opposite level |
| RSI divergence | new price extreme over the lookback while RSI is weaker than at the previous extreme | RSI length, lookback, minimum divergence, VWAP-band zone |
| Std-dev spike → mean reversion | price k VWAP-sigmas away with an RSI extreme: fade toward VWAP | k, RSI threshold, wait for a close back inside, TP1 half-way / TP2 at VWAP |
| Supply / demand zone | nearest recent swing high above / swing low below the open: limit order at the zone | sessions to scan, swing width, zone width, stop beyond the level |
| Trend pullback | on a trend day, after a stretch away from VWAP / EMA20, a limit back at it | MA, trend source (intraday / daily), minimum stretch, TP2 at the day's extreme |
| News release breakout | on a release day, stop orders at the range of the first minutes after an in-session release | range minutes, stop, how long the orders live |

Every template has TP1 / TP2 (R multiples or levels), the share closed at TP1 and an optional break-even stop after TP1.
**Scaling out**: TP1 can instead be a fixed number of points from the fill (the form shows the dollars per contract),
and the part left after TP1 (the runner) can exit at TP2, follow a trailing stop (k x the initial risk behind the best
price since TP1, moved at the close of each 1-minute bar and only in the trade's favour) or be held to the session
close behind its stop. "Size at TP1" 50% with 2 contracts = take 1 off at TP1, stop on the other to the entry. The
exit optimiser tries one target, TP2 at 2R, a 1R trail and hold-to-close for every stop and TP1 setting.
Filters for all: volatility regime, daily trend (with / against), release days, earnings-season window, gap size,
weekdays, and an ML probability threshold.

## How the numbers are made (no typed-in data)
- **Fills** on 1-minute bars: limit orders fill only through the price by a tick; a stop or target beyond a bar's open
  fills at the open / target; inside the entry bar the stop is assumed hit if it lies in that bar (worst case).
- **Costs**: $1.50 per micro round turn ($4.50 NG full size) plus 1 tick on market/stop entries and stop/time exits.
  Every backtest also shows the same trades **before costs**, with slippage only, and after all costs, plus the
  average cost per trade in R and in dollars per contract (each trade's own dollars). Costs are a fixed dollar amount,
  so they weigh most when the stop is small: about 0.15-0.2R on a $20-35 micro stop, under 0.02R on a $175 MNQ stop.
- **Probabilities**: P(TP1 before the stop), P(TP2), P(profit), each with a 95% Wilson range, for the whole history and
  for **days like today** (same volatility regime, daily trend and release status).
- **Verdict**: "none" if the average trade loses after costs in the full sample or in the later 30% (held out), "weak"
  if positive in both but t < 2, "promising" if t >= 2, "strong" only with t >= 3 and a profitable later part. Every
  setting you try is another test: settings tuned by hand can look good by luck.
- **Release days**: a scheduled release minute (08:30, 10:00, 10:30, 14:00 ET) traded at least 4x its usual volume, a
  stand-in for the public calendar measured from the data. **Earnings window**: business days 10-40 after a quarter end
  (a calendar proxy, not company-specific).
- **Machine learning**: a logistic model of P(profitable trade) from the day's context and the setup (volatility, gap,
  trend alignment, distance to the 20-day average, RSI and VWAP position at the decision, time, stop size), trained
  only on earlier years and tested on the next one. The lab shows its AUC, Brier score and calibration so you can see
  how much it really knows; the ML filter keeps only trades above your threshold, out of sample.
- **Prop replay**: the strategy's real trades in the later part, drawn as random trading days into 60-day evaluations
  under the firm's rules, at every risk level.
- **Exit optimiser**: tries stop x TP1 x TP2 combinations on the earlier 70% only and shows how the chosen one did on
  the later 30%.
- **Gap fill probabilities** (gap fill template): how often gaps of each size and direction were filled by 10:30, noon
  and the close (futures regular session vs the prior close; for ES/NQ/YM this tracks the cash-index gap closely).

## First results with default settings (2026-11-30)
47 of the 48 template/market pairs lose after micro costs in the full sample or the held-out part; the NQ 15-minute
opening-range breakout is "weak" (+0.038R per trade, t 1.6, positive later too). This matches the earlier research
(docs/MARKET_STRATEGIES.md, docs/ML_STUDY.md). The lab is for exploring and sizing honestly, not a promise of profit.

Before costs, 16 of the 48 pairs are positive (average -0.03R per trade vs -0.13R after micro costs). The best:
GC false breakout +0.080R (t 1.9) that turns into -0.070R after costs, NQ 15-minute ORB +0.056R (t 2.3; +0.038R after
costs), YM / NQ / ES false breakout +0.04-0.05R. None reaches t >= 3 even before costs, and costs cannot be avoided in
real trading, so the before-costs view is for finding ideas that could survive with wider stops or limit entries.

## Scaling out and runners (2026-11-30)
The same orders of all 48 default template/market pairs under seven exit styles fixed in advance (all out at TP1; half
at TP1 + break-even + TP2 at 2R, the default; runner held to the close; runner trailing 1R or 2R; trailing 1R without
break-even; half off at a fixed number of points equal to the pair's median risk + 1R trail). Micro costs, Jul 2019 -
Nov 2026:

| Exit style | Avg R before costs | Avg R after costs | Pairs positive (full and later part) | Avg best prop pass (Topstep 50K) |
|---|---|---|---|---|
| All out at TP1 | -0.034 | -0.127 | 1 | 11.9% |
| Half TP1, BE, half TP2 (default) | -0.029 | -0.127 | 1 | 12.0% |
| Half TP1, BE, runner to the close | -0.011 | -0.113 | 5 | 6.4% |
| Half TP1, BE, trail 1R | -0.028 | -0.130 | 1 | 11.5% |
| Half TP1, BE, trail 2R | -0.021 | -0.123 | 1 | 9.2% |
| Half TP1, no BE, trail 1R | -0.028 | -0.130 | 1 | 11.9% |
| Half at fixed points, BE, trail 1R | -0.021 | -0.124 | 4 | 12.1% |

The exit style moves the average trade by at most about 0.015R: it changes the shape of the results (more scratch
trades, a few large winners), not the edge, because the entries do not show follow-through after TP1 on average and
the break-even exit is a stop that pays fees and a tick. No pair reaches t >= 2 under any style (336 tests). Runners
lower prop pass rates where a 50% consistency rule applies: one big runner day breaks it (NQ std-dev reversion held to
the close: 6.9% with the rule, 33.9% without).

## Portfolio of strategies (2026-11-30)
The PORTFOLIO OF STRATEGIES panel combines the default-setting strategies into one portfolio. Members are chosen at the
start of each calendar year from earlier trades only (walk-forward), so 2021-2026 are out of sample for the choice.
Each trade risks the same 1R; a portfolio day is the sum of its trades. Rules (fixed before the results were seen):

| Members | Avg trade after costs | Before costs | Daily t | Members per year | Best prop pass (Topstep 50K) |
|---|---|---|---|---|---|
| All 48, no selection | -0.118R | -0.029R | -20.9 | 48 | 0% (1 contract each: 3.9% pass, 82.5% fail) |
| Earlier average > 0 | -0.032R | -0.001R | -1.6 | 1-5 | 19.6% |
| Earlier t >= 1 | +0.004R | +0.028R | +0.2 | 1-3 | 26.8% |
| Strategy x volatility-regime cells with earlier average > 0 | -0.028R | +0.012R | -2.0 | 11-21 | 10.3% |
| Top 5 by earlier t | -0.032R | -0.001R | -1.6 | 1-5 | 19.2% |

- The strategies hardly move together (average daily correlation 0.005; the same strategy on ES / NQ / YM 0.23):
  48 strategies are about 42 independent bets. Diversification therefore works, and it makes the average show
  through: all 48 together lose on 71% of days, a near-certain loss (t -21) instead of a noisy one.
- A portfolio's average trade is the average of its members' trades. Combining helps only when the members are each
  slightly profitable: then the t-statistic grows with the square root of the number of independent members.
- Choosing members from earlier years did not carry forward: the "winners so far" were mostly NQ opening-range
  breakout plus a few others, positive in 2024-2025 and negative in 2021-2023 and 2026.
- For comparison, a fair coin flip with no costs passes the same Topstep 50K evaluation 26% (1 trade a day) to 40%
  (2 a day) of the time at the highest risk level: the portfolios' pass rates come from variance, not from an edge.
