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
