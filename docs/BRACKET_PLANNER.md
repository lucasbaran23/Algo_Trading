# Bracket planner: automatic stop and target for the trader's own order

**What it is.** The PROP desk's order ticket picks the stop, target and size when the trader types a limit price (or
chooses a market order). Next to the ticket it shows how the same order went at the same time of day in past sessions.

**What it is not.** It is not a signal. The trader picks the market, the side and the price. The research found no
entry rule with an edge after costs (docs/PREMIA.md, docs/PREMIA2.md, docs/MARKET_STRATEGIES.md). The planner does
not claim that one target length is better than another. It shows what each one needs and how often each was
reached.

Code:
- `backend/app/risk/bracket.py`;
- `POST /api/prop/bracket` (Pro, under `/api/prop`);
- `frontend/ticket.js` (the PROP view);
- tests in `backend/tests/test_bracket.py`.

## The picks

| | Rule | Why |
|---|---|---|
| Stop | The 80th percentile of the regular session's 15-minute high-low ranges over the last 20 sessions, rounded up to whole ticks (at least 4). This is CHAMELEON's minimum stop. | A stop inside the normal 15-minute swing is mostly noise. |
| Target | 2x the stop (2R). If, at this time of day, more than half of the filled orders would still be open at the close-out, it drops to 1.5R, then 1R. If even 1R leaves most orders open, the planner warns. | The session rarely travels 2R in the time left late in the day. No target length showed an edge, so the rule is about reachability and the win rate a target needs. |
| Size | Contracts such that a stop-out (stop plus round-turn commissions) costs the chosen share of the smaller of the drawdown buffer and the daily-loss allowance. Capped by the account's maximum contracts. | The same sizing as SIZE IT; the account's own rules and commissions. |
| Check | The account's pre-trade check: contract cap, plus whether the stop-out would breach the drawdown or the daily loss limit. | Blocks orders that could end the evaluation. |

Editing the stop or target, or tapping a row of the table, switches to the trader's own bracket. The odds are then for
that bracket. A stop tighter than the noise stop is flagged.

## The odds: the same order replayed on past sessions

- **Sample.** About a year of sessions (the latest 250 the app holds), from the 1-minute bars:
  - roll-adjusted (`rolls.adjusted_m1`);
  - without the sessions the data audit leaves out (`audit.excluded_sessions`: roll lag, source gaps, thin days);
  - without the planned session and any session not yet complete.

  Simulated bars are refused.
- **Same time of day.** The order is placed at the same New York minute as now, at the price of the first bar within
  five minutes. It runs until the close-out (default 16:10 New York, editable).

  When the market is closed (weekend, the 17:00-18:00 halt) or the close-out has passed, the plan is for the next
  session's 18:00 open, and the panel says so.
- **Scaled to each day's noise.** The stop, the target and the limit's distance from the market are multiplied by
  that session's noise measure (the same 80th percentile, from the 20 sessions before it) divided by today's.

  So a quiet day and a wild day are compared in the same units. This is the main modelling assumption. It treats
  distances as equivalent when they are the same multiple of the normal swing.
- **Fills, in whole ticks (exact comparisons):**
  - **Limit entry and target:**
    - they fill only when price trades one tick through them (a touch may not fill);
    - a limit at or through the market fills at once, at most one tick worse than the market;
    - limits still unfilled 15 minutes before the close-out are cancelled.
  - **Market entry:** fills one tick worse than the open of its bar.
  - **Stop:**
    - triggers on a touch and fills one tick worse;
    - if the bar opens beyond the stop, it fills one tick worse than that open.
  - **Close-out:** a market order on the last close before the close-out, one tick worse.
  - **Worst case inside a bar:**
    - a bar that reaches both the stop and the target counts as a stop;
    - in the bar that fills the entry limit, only the stop is checked.
- **Costs.** Results are in R (P&L per contract / stop distance), after the account's commissions (round turn = 2 x
  per side).

  With no edge, the average result is about minus the costs: commissions plus one tick in and one tick out. This
  figure is shown as "no edge" beside the average.

## Reading the panel

| Tile / column | Meaning |
|---|---|
| Limit filled | The share of past sessions in which the limit filled before the cancel time, and the median minutes to fill. |
| Target first / Stop first / Open at close-out | How the filled orders ended. The target-first share has a 95% Wilson range. |
| Average result | The mean result in R after costs, with its 95% range, beside the no-edge figure. A range that includes the no-edge figure means the past shows no edge for this order. |
| Wins needed | The share of trades that must reach the target to break even after costs, if every trade ended at the target or the stop. Compare it with your own win rate at this R (WIZARD uses the same arithmetic). |

**Warnings:**
- a top-tier release before the close-out (the CHAMELEON lockout, from 5 minutes before to 15 after);
- the side against the daily trend (a weak tilt in the research, not an edge);
- a limit that filled in under 30% of past sessions;
- less than an hour (or 15 minutes) before the close-out;
- fewer than 40 past sessions;
- a risk budget that allows zero contracts;
- the account's pre-trade check.

## The order path

- **Paper.**
  - Limit and stop entries rest as working orders.
  - When one fills, its stop and target are attached from the fill price as an OCO pair. Before this change, only
    market orders got their bracket.
  - Bracket prices are on the tick grid.
- **Live.**
  - The Tradovate and ProjectX adapters send the entry only.
  - A live order that carries a stop or target is refused, with a message, rather than sent without it.
  - Limit and stop orders need a price, rounded to the tick grid.

## Example (real data, planned on 2026-12-05, a Saturday)

MES, buy limit at 7295.25, 20 ticks below the market (7300.25). The plan is for the next session's 18:00 open, with
225 sessions (2026-01-15 to 2026-12-01) and 5 left out by the audit:

- **Stop:** 7263.00, 129 ticks, $161 per contract.
- **Target:** 7359.75 (2R).
- **Size:** 3 MES at 20% of a $2,500 buffer.
- **Fills:** the limit filled in 95% of sessions, median 2 minutes.

| Target | Target first | Stop first | Open at close-out | Average result (95%) | Wins needed |
|---|---|---|---|---|---|
| 1R | 54% | 46% | 1% | +0.01R (-0.12 to +0.14) | 52% |
| 1.5R | 42% | 57% | 1% | -0.02R (-0.18 to +0.15) | 41% |
| 2R | 33% | 63% | 4% | -0.03R (-0.22 to +0.16) | 35% |
| 3R | 21% | 70% | 9% | -0.06R (-0.28 to +0.16) | 26% |

Every range includes the no-edge figure (-0.09R). As expected, past sessions show no edge for a resting buy 20 ticks
under the market. The table still tells the trader what each target needs and how often it was reached.
