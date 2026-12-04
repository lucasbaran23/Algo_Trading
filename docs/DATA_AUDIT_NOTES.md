## What the audit found (2026-12-04) and what was done

Every research module reads the same bars: the Databento archive (1-minute, 2019-07 to 2026-12) and the latest days from
Yahoo, through `intraday.bars` (cleaned by `intraday.clean`) and `strategylab.data.load_minutes`. The audit checks those
bars, not a separate copy.

**Fixed while loading** (`intraday.clean`, applied to every consumer; counts in `structure.removed_while_loading`):
1. *Partial bar.* Yahoo also sends the minute that is still forming, stamped at its last trade (e.g. 20:43:23). One
   such bar per market sat at the end of the store and is now dropped. `yahoo_chart` also stops storing it.
2. *Off-grid prices.* Yahoo sends 32-bit floats (NG 4.5709999 for 4.571). Its 392 NG, 420 CL and 423 GC bars (the
   last days only, after the last Databento bar) are now rounded to the tick grid.
3. *Prints inside the daily halt.* A few trades are stamped between 17:00 and 17:59 New York (ES 2020-03-30 17:59, a
   one-price auction print; 2023-10-30 17:00, a 3,000-lot print). Session keys run from 18:00, so a 17:59 bar used to
   become the last bar of the session that had closed at 17:00. These 1-5 bars per market are dropped.

**Checked and correct:**
- *Clock.* Each day's sharpest volume jump falls on the exact minute, in winter and summer time, with the mode at
  offset 0 everywhere:
  - opening minute: ES 95%, NQ 90%, YM 94%, CL 70%;
  - weekly release: NG at the Thursday 10:30 EIA report, 89%.
  
  So the bar-open stamps are neither one minute nor one hour off.
- *Second vendor.* Daily returns at the settlement minute correlate 0.993-0.9995 with Yahoo's daily closes, away from
  the rolls.
- *Bar structure.* Stamps are whole minutes and strictly increasing, with no duplicates. OHLC are consistent, prices
  positive, and every price sits on the tick grid.
- *No jump left after roll adjustment.*

**Found and handled:**
1. ***Roll lag (the important one).*** Databento's continuous front (`.v.0`, ranked by volume) keeps the expiring
   contract 1-3 sessions after the volume has moved to the next one. On those sessions the series shows a thin,
   expiring contract that no trader would be in. Example: GC 2020-01-31, 638 contracts in the series against about
   300,000 a day in the next contract. In CL these days carried the expiring contract's storage squeeze of April 2020
   (2020-04-16/17).
   - Size: 413 sessions over the six markets.
   - Detection: `rolls.lag_sessions` finds sessions in the four before a switch whose volume is under half of the
     normal front volume.
   - Research leaves them out.
   - The proper fix is written (`rolls.fetch_next` + `rolls.liquid`): buy the next contract's bars for the 7 days
     before each roll (302 windows, $6.97 at Databento's quoted price) and use the contract that traded more in the
     previous session. It waits for the owner's approval of the spend.
2. *Flip-backs.* Databento's ranking flipped back to the older contract for a day twice, both in NG (2020-03-25,
   2026-01-23). Each switch is adjusted.
3. *Gaps in the source data* (more than 30 minutes inside a session):

   | Date | Markets | What is missing |
   |---|---|---|
   | 2020-02-26/28 | YM GC CL NG | hours missing (not ES/NQ) |
   | 2020-06-30 | all six | 18:00-20:00 missing |
   | 2025-11-27/28 | all six | 21:45-08:30: CME's Thanksgiving-night outage, a real exchange halt |
   | 2026-02-25 | GC, NG | 13:00-14:45 |

   Also:
   - CL expiry evenings: 18:00-20:00 is empty because the expired contract no longer trades until Databento's switch.
   - Limit-down hours: NQ and YM on 2020-03-16 are real halts.

   Sessions with a gap of more than 30 minutes inside the trading window are left out of research
   (`audit.excluded_sessions`).
4. *Extreme minutes that are real.* These are real exchange prints, not vendor errors, so they stay in the data:
   - CPI, payroll and claims releases at 08:30, and NVDA earnings at 16:20.
   - The gold flash crash of Sunday 2021-08-08 18:57 (231 ticks).
   - CL on 2020-04-02 10:35 (+6% on the production-cut tweet).
   - A YM air pocket on Sunday 2025-04-13 23:08 (-1.3% in two minutes while ES fell 0.2%).
   
   A stop resting there would have filled.
