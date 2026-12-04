# Data audit of the research history

Generated 2026-12-04 04:08 UTC by `python -m app.data.audit` (the module docstring lists every check). The bars are checked as the studies load them. OK = passes; WARN = explained and handled, not an error in the research series; FAIL = must be fixed before research.

| Check | ES | NQ | YM | GC | CL | NG |
|---|---|---|---|---|---|---|
| structure | OK | OK | OK | OK | OK | OK |
| sessions | WARN | WARN | WARN | WARN | WARN | WARN |
| coverage | WARN | WARN | WARN | WARN | WARN | WARN |
| clock | OK | OK | OK | OK | OK | OK |
| bad_ticks | OK | OK | WARN | WARN | WARN | OK |
| rolls | WARN | WARN | WARN | WARN | WARN | WARN |
| vendor | OK | OK | OK | OK | OK | OK |
| **market** | **WARN** | **WARN** | **WARN** | **WARN** | **WARN** | **WARN** |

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


## Details per market

### ES

```json
{
 "structure": {
  "bars": 2615413,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:44:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 5,
   "off_tick_grid_rounded": 0,
   "off_grid_sources": {}
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1916,
  "sessions_opening_late": 1,
  "sessions_opening_over_10min_late": [
   "2020-07-01 first bar 2020-06-30T20:00:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 170874,
    "YH": 0
   },
   "2020": {
    "DB": 350349,
    "YH": 0
   },
   "2021": {
    "DB": 353363,
    "YH": 0
   },
   "2022": {
    "DB": 354119,
    "YH": 0
   },
   "2023": {
    "DB": 353153,
    "YH": 0
   },
   "2024": {
    "DB": 354799,
    "YH": 0
   },
   "2025": {
    "DB": 352538,
    "YH": 0
   },
   "2026": {
    "DB": 325792,
    "YH": 426
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 259,
   "2022": 258,
   "2023": 258,
   "2024": 259,
   "2025": 258,
   "2026": 239
  },
  "median_bars_per_session": 1380.0,
  "weekdays_without_session": 17,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 1,
  "gaps_touching_09_30_16_00": 0,
  "gaps": [
   "2025-11-27 21:44:00 -> 2025-11-28 08:30:00 (646 min)"
  ],
  "thin_sessions": 2,
  "thin_examples": [
   "2025-11-28 (510 bars)",
   "2026-12-02 (165 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 09:30",
  "result_1": {
   "days": 1911,
   "all": {
    "share_at_0": 95.0,
    "share_at_-1": 0.2,
    "share_at_+1": 1.8,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 94.6,
    "share_at_-1": 0.5,
    "share_at_+1": 2.0,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 95.2,
    "share_at_-1": 0.0,
    "share_at_+1": 1.7,
    "mode_offset": 0
   },
   "median_jump_at_0": 9.9
  },
  "event_2": "Thu 08:30 release",
  "result_2": {
   "days": 384,
   "all": {
    "share_at_0": 63.0,
    "share_at_-1": 1.0,
    "share_at_+1": 13.3,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 60.5,
    "share_at_-1": 0.8,
    "share_at_+1": 14.7,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 64.3,
    "share_at_-1": 1.2,
    "share_at_+1": 12.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.3
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 5,
  "spikes_at_events": 5,
  "spikes_elsewhere": [],
  "jumps_between_minutes": 16,
  "jumps_at_rolls": 16,
  "jumps_at_events": 0,
  "jumps_elsewhere": [],
  "status": "OK"
 },
 "rolls": {
  "contract_moves": 29,
  "moves_per_year": {
   "2019": 2,
   "2020": 4,
   "2021": 4,
   "2022": 4,
   "2023": 4,
   "2024": 4,
   "2025": 4,
   "2026": 3
  },
  "expected_per_year": 4,
  "years_off_cycle": {},
  "flip_backs": [],
  "median_jump_ticks": 134.0,
  "largest_jump_ticks": 296.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 37,
  "lag_sessions_examples": [
   "2019-09-13",
   "2020-03-16",
   "2020-03-17",
   "2020-06-16",
   "2021-03-12",
   "2021-06-11",
   "2022-06-14",
   "2022-09-12",
   "2022-09-13",
   "2022-12-12",
   "2022-12-13",
   "2023-03-14"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1717,
   "correlation": 0.9745,
   "median_abs_diff_bp": 9.7,
   "days_diff_over_1pct": 26,
   "yahoo_roll_like_days_left_out": 5,
   "worst": [
    "2025-03-24 ours +1.61% yahoo +3.46%",
    "2022-03-18 ours +1.83% yahoo -0.02%",
    "2022-02-03 ours -0.58% yahoo -2.39%",
    "2020-04-16 ours +2.18% yahoo +0.45%",
    "2023-12-18 ours +0.43% yahoo +2.08%"
   ]
  },
  "settlement_minute": {
   "days": 1689,
   "correlation": 0.9927,
   "median_abs_diff_bp": 2.5,
   "days_diff_over_1pct": 8,
   "yahoo_roll_like_days_left_out": 3,
   "worst": [
    "2025-03-24 ours +1.72% yahoo +3.46%",
    "2024-03-18 ours +0.63% yahoo +2.19%",
    "2023-12-18 ours +0.54% yahoo +2.08%",
    "2025-12-22 ours +0.59% yahoo +1.95%",
    "2020-09-21 ours -1.13% yahoo -2.37%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```

### NQ

```json
{
 "structure": {
  "bars": 2615189,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:41:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 2,
   "off_tick_grid_rounded": 0,
   "off_grid_sources": {}
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1916,
  "sessions_opening_late": 2,
  "sessions_opening_over_10min_late": [
   "2020-07-01 first bar 2020-06-30T20:00:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 171042,
    "YH": 0
   },
   "2020": {
    "DB": 349670,
    "YH": 0
   },
   "2021": {
    "DB": 353393,
    "YH": 0
   },
   "2022": {
    "DB": 354112,
    "YH": 0
   },
   "2023": {
    "DB": 353358,
    "YH": 0
   },
   "2024": {
    "DB": 354954,
    "YH": 0
   },
   "2025": {
    "DB": 352509,
    "YH": 0
   },
   "2026": {
    "DB": 325728,
    "YH": 423
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 259,
   "2022": 258,
   "2023": 258,
   "2024": 259,
   "2025": 258,
   "2026": 239
  },
  "median_bars_per_session": 1380.0,
  "weekdays_without_session": 17,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 7,
  "gaps_touching_09_30_16_00": 0,
  "gaps": [
   "2025-11-27 21:44:00 -> 2025-11-28 08:30:00 (646 min)",
   "2020-03-16 01:27:00 -> 2020-03-16 02:48:00 (81 min)",
   "2020-03-16 07:47:00 -> 2020-03-16 09:01:00 (74 min)",
   "2020-03-16 23:42:00 -> 2020-03-17 00:37:00 (55 min)",
   "2020-03-16 05:16:00 -> 2020-03-16 06:07:00 (51 min)",
   "2020-03-16 07:07:00 -> 2020-03-16 07:46:00 (39 min)",
   "2020-03-16 03:00:00 -> 2020-03-16 03:31:00 (31 min)"
  ],
  "thin_sessions": 3,
  "thin_examples": [
   "2020-03-16 (589 bars)",
   "2025-11-28 (508 bars)",
   "2026-12-02 (162 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 09:30",
  "result_1": {
   "days": 1911,
   "all": {
    "share_at_0": 90.0,
    "share_at_-1": 0.0,
    "share_at_+1": 4.9,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 90.0,
    "share_at_-1": 0.0,
    "share_at_+1": 5.6,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 89.9,
    "share_at_-1": 0.0,
    "share_at_+1": 4.6,
    "mode_offset": 0
   },
   "median_jump_at_0": 8.5
  },
  "event_2": "Thu 08:30 release",
  "result_2": {
   "days": 384,
   "all": {
    "share_at_0": 62.8,
    "share_at_-1": 1.0,
    "share_at_+1": 14.8,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 55.8,
    "share_at_-1": 0.8,
    "share_at_+1": 16.3,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 66.3,
    "share_at_-1": 1.2,
    "share_at_+1": 14.1,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.3
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 4,
  "spikes_at_events": 4,
  "spikes_elsewhere": [],
  "jumps_between_minutes": 17,
  "jumps_at_rolls": 17,
  "jumps_at_events": 0,
  "jumps_elsewhere": [],
  "status": "OK"
 },
 "rolls": {
  "contract_moves": 29,
  "moves_per_year": {
   "2019": 2,
   "2020": 4,
   "2021": 4,
   "2022": 4,
   "2023": 4,
   "2024": 4,
   "2025": 4,
   "2026": 3
  },
  "expected_per_year": 4,
  "years_off_cycle": {},
  "flip_backs": [],
  "median_jump_ticks": 517.0,
  "largest_jump_ticks": 1271.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 46,
  "lag_sessions_examples": [
   "2019-09-13",
   "2020-03-16",
   "2020-03-17",
   "2020-06-16",
   "2020-09-14",
   "2020-09-15",
   "2020-12-15",
   "2021-03-15",
   "2021-03-16",
   "2021-06-11",
   "2021-06-14",
   "2021-06-15"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1708,
   "correlation": 0.9737,
   "median_abs_diff_bp": 13.0,
   "days_diff_over_1pct": 59,
   "yahoo_roll_like_days_left_out": 14,
   "worst": [
    "2020-06-22 ours +1.96% yahoo +0.04%",
    "2026-06-25 ours -1.12% yahoo +0.71%",
    "2023-12-18 ours +0.63% yahoo +2.45%",
    "2025-12-22 ours +0.40% yahoo +2.20%",
    "2020-09-21 ours +0.38% yahoo -1.41%"
   ]
  },
  "settlement_minute": {
   "days": 1688,
   "correlation": 0.9936,
   "median_abs_diff_bp": 2.9,
   "days_diff_over_1pct": 13,
   "yahoo_roll_like_days_left_out": 4,
   "worst": [
    "2020-09-21 ours +0.42% yahoo -1.41%",
    "2025-12-22 ours +0.42% yahoo +2.20%",
    "2023-12-18 ours +0.70% yahoo +2.45%",
    "2022-06-21 ours +2.51% yahoo +3.94%",
    "2026-06-22 ours -0.13% yahoo +1.28%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```

### YM

```json
{
 "structure": {
  "bars": 2589708,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:42:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 1,
   "off_tick_grid_rounded": 0,
   "off_grid_sources": {}
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1916,
  "sessions_opening_late": 5,
  "sessions_opening_over_10min_late": [
   "2020-02-28 first bar 2020-02-28T03:00:00.000000",
   "2020-07-01 first bar 2020-06-30T20:00:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 170401,
    "YH": 0
   },
   "2020": {
    "DB": 348012,
    "YH": 0
   },
   "2021": {
    "DB": 352250,
    "YH": 0
   },
   "2022": {
    "DB": 353014,
    "YH": 0
   },
   "2023": {
    "DB": 350428,
    "YH": 0
   },
   "2024": {
    "DB": 349626,
    "YH": 0
   },
   "2025": {
    "DB": 344589,
    "YH": 0
   },
   "2026": {
    "DB": 320967,
    "YH": 421
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 259,
   "2022": 258,
   "2023": 258,
   "2024": 259,
   "2025": 258,
   "2026": 239
  },
  "median_bars_per_session": 1365.0,
  "weekdays_without_session": 17,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 13,
  "gaps_touching_09_30_16_00": 2,
  "gaps": [
   "2025-11-27 21:44:00 -> 2025-11-28 08:30:00 (646 min)",
   "2020-02-28 08:59:00 -> 2020-02-28 15:00:00 (361 min)",
   "2020-02-27 13:20:00 -> 2020-02-27 16:30:00 (190 min)",
   "2020-02-26 20:59:00 -> 2020-02-26 22:37:00 (98 min)",
   "2020-03-16 06:44:00 -> 2020-03-16 07:50:00 (66 min)",
   "2020-03-16 05:39:00 -> 2020-03-16 06:44:00 (65 min)",
   "2020-03-16 08:35:00 -> 2020-03-16 09:23:00 (48 min)",
   "2020-03-16 07:50:00 -> 2020-03-16 08:32:00 (42 min)",
   "2020-03-18 08:44:00 -> 2020-03-18 09:24:00 (40 min)",
   "2020-03-16 01:17:00 -> 2020-03-16 01:57:00 (40 min)",
   "2020-03-16 00:13:00 -> 2020-03-16 00:50:00 (37 min)",
   "2020-03-16 03:47:00 -> 2020-03-16 04:24:00 (37 min)"
  ],
  "thin_sessions": 4,
  "thin_examples": [
   "2020-02-28 (465 bars)",
   "2020-03-16 (597 bars)",
   "2025-11-28 (464 bars)",
   "2026-12-02 (160 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 09:30",
  "result_1": {
   "days": 1910,
   "all": {
    "share_at_0": 93.5,
    "share_at_-1": 0.8,
    "share_at_+1": 2.7,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 93.6,
    "share_at_-1": 0.9,
    "share_at_+1": 2.3,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 93.4,
    "share_at_-1": 0.7,
    "share_at_+1": 2.8,
    "mode_offset": 0
   },
   "median_jump_at_0": 12.6
  },
  "event_2": "Thu 08:30 release",
  "result_2": {
   "days": 384,
   "all": {
    "share_at_0": 60.4,
    "share_at_-1": 2.6,
    "share_at_+1": 12.0,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 58.1,
    "share_at_-1": 5.4,
    "share_at_+1": 10.9,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 61.6,
    "share_at_-1": 1.2,
    "share_at_+1": 12.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.4
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 13,
  "spikes_at_events": 11,
  "spikes_elsewhere": [
   "2021-04-02 08:33:00 high 46 ticks beyond its neighbours",
   "2023-04-07 08:34:00 high 30 ticks beyond its neighbours"
  ],
  "jumps_between_minutes": 15,
  "jumps_at_rolls": 14,
  "jumps_at_events": 0,
  "jumps_elsewhere": [
   "2025-04-13 23:08:00 close 40034 -> 2025-04-13 23:09:00 open 40406"
  ],
  "status": "WARN"
 },
 "rolls": {
  "contract_moves": 29,
  "moves_per_year": {
   "2019": 2,
   "2020": 4,
   "2021": 4,
   "2022": 4,
   "2023": 4,
   "2024": 4,
   "2025": 4,
   "2026": 3
  },
  "expected_per_year": 4,
  "years_off_cycle": {},
  "flip_backs": [],
  "median_jump_ticks": 254.0,
  "largest_jump_ticks": 489.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 43,
  "lag_sessions_examples": [
   "2019-09-13",
   "2019-09-16",
   "2019-09-17",
   "2020-03-13",
   "2020-03-16",
   "2020-03-17",
   "2021-03-12",
   "2021-06-11",
   "2021-12-13",
   "2021-12-14",
   "2022-03-11",
   "2022-03-14"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1718,
   "correlation": 0.9808,
   "median_abs_diff_bp": 8.7,
   "days_diff_over_1pct": 16,
   "yahoo_roll_like_days_left_out": 3,
   "worst": [
    "2023-12-18 ours +0.01% yahoo +1.83%",
    "2020-04-16 ours +1.82% yahoo +0.07%",
    "2025-03-24 ours +1.31% yahoo +3.02%",
    "2020-04-17 ours +1.62% yahoo +3.16%",
    "2020-02-28 ours +0.61% yahoo -0.74%"
   ]
  },
  "settlement_minute": {
   "days": 1686,
   "correlation": 0.9933,
   "median_abs_diff_bp": 2.2,
   "days_diff_over_1pct": 5,
   "yahoo_roll_like_days_left_out": 3,
   "worst": [
    "2023-12-18 ours +0.08% yahoo +1.83%",
    "2025-03-24 ours +1.38% yahoo +3.02%",
    "2021-12-20 ours -1.24% yahoo -2.45%",
    "2024-09-23 ours +0.12% yahoo +1.31%",
    "2024-03-18 ours +0.18% yahoo +1.37%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```

### GC

```json
{
 "structure": {
  "bars": 2590324,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:44:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 1,
   "off_tick_grid_rounded": 423,
   "off_grid_sources": {
    "YH": 423
   }
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1913,
  "sessions_opening_late": 22,
  "sessions_opening_over_10min_late": [
   "2020-02-28 first bar 2020-02-28T03:00:00.000000",
   "2020-07-01 first bar 2020-06-30T20:00:00.000000",
   "2021-01-29 first bar 2021-01-28T18:15:00.000000",
   "2021-05-28 first bar 2021-05-27T18:15:00.000000",
   "2023-02-01 first bar 2023-01-31T18:50:00.000000",
   "2023-05-31 first bar 2023-05-30T18:23:00.000000",
   "2024-01-31 first bar 2024-01-30T18:35:00.000000",
   "2024-11-29 first bar 2024-11-28T18:22:00.000000",
   "2025-01-31 first bar 2025-01-30T18:12:00.000000",
   "2025-05-30 first bar 2025-05-29T18:31:00.000000",
   "2026-07-31 first bar 2026-07-30T20:00:00.000000",
   "2026-11-27 first bar 2026-11-26T18:12:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 170869,
    "YH": 0
   },
   "2020": {
    "DB": 350083,
    "YH": 0
   },
   "2021": {
    "DB": 348357,
    "YH": 0
   },
   "2022": {
    "DB": 349732,
    "YH": 0
   },
   "2023": {
    "DB": 346674,
    "YH": 0
   },
   "2024": {
    "DB": 351320,
    "YH": 0
   },
   "2025": {
    "DB": 350874,
    "YH": 0
   },
   "2026": {
    "DB": 321989,
    "YH": 426
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 258,
   "2022": 258,
   "2023": 257,
   "2024": 259,
   "2025": 258,
   "2026": 238
  },
  "median_bars_per_session": 1379.0,
  "weekdays_without_session": 20,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 100,
  "gaps_touching_09_30_16_00": 18,
  "gaps": [
   "2025-11-27 21:48:00 -> 2025-11-28 08:30:00 (642 min)",
   "2020-02-28 08:59:00 -> 2020-02-28 15:00:00 (361 min)",
   "2020-02-27 13:20:00 -> 2020-02-27 16:30:00 (190 min)",
   "2024-11-28 11:48:00 -> 2024-11-28 13:52:00 (124 min)",
   "2026-02-25 13:00:00 -> 2026-02-25 14:45:00 (105 min)",
   "2024-11-27 23:44:00 -> 2024-11-28 01:29:00 (105 min)",
   "2020-02-26 20:59:00 -> 2020-02-26 22:37:00 (98 min)",
   "2021-11-29 22:21:00 -> 2021-11-29 23:55:00 (94 min)",
   "2020-07-31 06:05:00 -> 2020-07-31 07:33:00 (88 min)",
   "2021-03-30 18:35:00 -> 2021-03-30 20:00:00 (85 min)",
   "2022-11-30 01:46:00 -> 2022-11-30 03:05:00 (79 min)",
   "2021-01-29 04:15:00 -> 2021-01-29 05:30:00 (75 min)"
  ],
  "thin_sessions": 17,
  "thin_examples": [
   "2019-07-31 (298 bars)",
   "2019-11-28 (523 bars)",
   "2020-01-31 (172 bars)",
   "2020-02-28 (480 bars)",
   "2020-07-31 (271 bars)",
   "2021-01-29 (227 bars)",
   "2021-07-30 (195 bars)",
   "2021-11-30 (253 bars)",
   "2022-07-29 (310 bars)",
   "2022-11-30 (254 bars)",
   "2023-01-31 (293 bars)",
   "2023-03-30 (630 bars)",
   "2023-05-31 (135 bars)",
   "2024-11-28 (209 bars)",
   "2025-11-28 (602 bars)",
   "2026-07-30 (622 bars)",
   "2026-12-02 (165 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 08:30",
  "result_1": {
   "days": 1901,
   "all": {
    "share_at_0": 44.1,
    "share_at_-1": 3.5,
    "share_at_+1": 12.6,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 44.6,
    "share_at_-1": 4.4,
    "share_at_+1": 10.8,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 43.8,
    "share_at_-1": 3.1,
    "share_at_+1": 13.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 2.1
  },
  "event_2": "Thu 08:30 release",
  "result_2": {
   "days": 381,
   "all": {
    "share_at_0": 69.3,
    "share_at_-1": 1.8,
    "share_at_+1": 11.3,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 73.8,
    "share_at_-1": 4.0,
    "share_at_+1": 8.7,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 67.1,
    "share_at_-1": 0.8,
    "share_at_+1": 12.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.3
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 34,
  "spikes_at_events": 24,
  "spikes_elsewhere": [
   "2021-08-08 18:57:00 low 231 ticks beyond its neighbours",
   "2023-11-03 08:29:00 low 80 ticks beyond its neighbours",
   "2024-03-27 05:44:00 high 48 ticks beyond its neighbours",
   "2023-03-29 21:09:00 low 35 ticks beyond its neighbours",
   "2026-05-28 10:09:00 high 35 ticks beyond its neighbours",
   "2026-05-28 10:14:00 low 34 ticks beyond its neighbours",
   "2026-05-28 10:46:00 high 34 ticks beyond its neighbours",
   "2024-03-27 05:45:00 high 30 ticks beyond its neighbours",
   "2022-03-30 08:16:00 high 26 ticks beyond its neighbours",
   "2026-05-28 10:19:00 high 26 ticks beyond its neighbours"
  ],
  "jumps_between_minutes": 3,
  "jumps_at_rolls": 3,
  "jumps_at_events": 0,
  "jumps_elsewhere": [],
  "status": "WARN"
 },
 "rolls": {
  "contract_moves": 37,
  "moves_per_year": {
   "2019": 2,
   "2020": 5,
   "2021": 5,
   "2022": 5,
   "2023": 5,
   "2024": 5,
   "2025": 5,
   "2026": 5
  },
  "expected_per_year": 6,
  "years_off_cycle": {},
  "flip_backs": [],
  "median_jump_ticks": 191.0,
  "largest_jump_ticks": 649.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 70,
  "lag_sessions_examples": [
   "2019-11-27",
   "2019-11-28",
   "2020-01-29",
   "2020-01-30",
   "2020-01-31",
   "2020-03-26",
   "2020-03-27",
   "2020-05-25",
   "2020-05-28",
   "2020-07-30",
   "2020-07-31",
   "2020-11-26"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1671,
   "correlation": 0.9275,
   "median_abs_diff_bp": 20.6,
   "days_diff_over_1pct": 64,
   "yahoo_roll_like_days_left_out": 17,
   "worst": [
    "2026-09-16 ours -0.72% yahoo +1.25%",
    "2023-12-14 ours +0.40% yahoo +2.36%",
    "2026-12-02 ours -0.51% yahoo +1.42%",
    "2020-06-11 ours -0.82% yahoo +1.10%",
    "2026-03-23 ours -1.83% yahoo -3.73%"
   ]
  },
  "settlement_minute": {
   "days": 1681,
   "correlation": 0.9995,
   "median_abs_diff_bp": 1.1,
   "days_diff_over_1pct": 0,
   "yahoo_roll_like_days_left_out": 0,
   "worst": [
    "2024-04-01 ours +0.83% yahoo +1.77%",
    "2020-04-06 ours +2.85% yahoo +2.62%",
    "2020-04-09 ours +3.95% yahoo +4.16%",
    "2020-04-14 ours +0.47% yahoo +0.68%",
    "2020-05-01 ours +0.41% yahoo +0.61%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```

### CL

```json
{
 "structure": {
  "bars": 2592316,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:43:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 1,
   "off_tick_grid_rounded": 420,
   "off_grid_sources": {
    "YH": 420
   }
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1913,
  "sessions_opening_late": 21,
  "sessions_opening_over_10min_late": [
   "2020-02-28 first bar 2020-02-28T03:00:00.000000",
   "2020-07-01 first bar 2020-06-30T20:00:00.000000",
   "2021-05-20 first bar 2021-05-19T18:41:00.000000",
   "2021-11-19 first bar 2021-11-18T18:38:00.000000",
   "2022-05-20 first bar 2022-05-19T18:17:00.000000",
   "2022-07-20 first bar 2022-07-19T20:00:00.000000",
   "2024-11-20 first bar 2024-11-19T19:00:00.000000",
   "2026-11-20 first bar 2026-11-19T18:29:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 171717,
    "YH": 0
   },
   "2020": {
    "DB": 350429,
    "YH": 0
   },
   "2021": {
    "DB": 352233,
    "YH": 0
   },
   "2022": {
    "DB": 350548,
    "YH": 0
   },
   "2023": {
    "DB": 348882,
    "YH": 0
   },
   "2024": {
    "DB": 349142,
    "YH": 0
   },
   "2025": {
    "DB": 346890,
    "YH": 0
   },
   "2026": {
    "DB": 322056,
    "YH": 419
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 258,
   "2022": 258,
   "2023": 257,
   "2024": 259,
   "2025": 258,
   "2026": 238
  },
  "median_bars_per_session": 1375.0,
  "weekdays_without_session": 20,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 17,
  "gaps_touching_09_30_16_00": 2,
  "gaps": [
   "2025-11-27 21:47:00 -> 2025-11-28 08:30:00 (643 min)",
   "2020-02-28 08:59:00 -> 2020-02-28 15:00:00 (361 min)",
   "2020-02-27 13:15:00 -> 2020-02-27 16:30:00 (195 min)",
   "2022-05-19 18:17:00 -> 2022-05-19 20:00:00 (103 min)",
   "2020-02-26 20:59:00 -> 2020-02-26 22:37:00 (98 min)",
   "2021-05-19 18:46:00 -> 2021-05-19 20:00:00 (74 min)",
   "2020-08-19 18:52:00 -> 2020-08-19 20:00:00 (68 min)",
   "2026-05-17 18:50:00 -> 2026-05-17 19:56:00 (66 min)",
   "2020-09-21 18:38:00 -> 2020-09-21 19:26:00 (48 min)",
   "2022-04-19 18:23:00 -> 2022-04-19 19:01:00 (38 min)",
   "2020-03-19 18:33:00 -> 2020-03-19 19:10:00 (37 min)",
   "2021-08-19 19:23:00 -> 2021-08-19 20:00:00 (37 min)"
  ],
  "thin_sessions": 3,
  "thin_examples": [
   "2020-02-28 (480 bars)",
   "2025-11-28 (590 bars)",
   "2026-12-02 (159 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 09:00",
  "result_1": {
   "days": 1910,
   "all": {
    "share_at_0": 70.3,
    "share_at_-1": 1.8,
    "share_at_+1": 11.9,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 64.2,
    "share_at_-1": 2.8,
    "share_at_+1": 13.2,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 73.3,
    "share_at_-1": 1.3,
    "share_at_+1": 11.2,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.8
  },
  "event_2": "Wed 10:30 release",
  "result_2": {
   "days": 382,
   "all": {
    "share_at_0": 74.3,
    "share_at_-1": 1.0,
    "share_at_+1": 6.8,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 74.0,
    "share_at_-1": 0.0,
    "share_at_+1": 9.4,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 74.5,
    "share_at_-1": 1.6,
    "share_at_+1": 5.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 5.7
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 2,
  "spikes_at_events": 0,
  "spikes_elsewhere": [
   "2023-05-03 18:04:00 low 182 ticks beyond its neighbours",
   "2024-11-19 10:33:00 low 32 ticks beyond its neighbours"
  ],
  "jumps_between_minutes": 13,
  "jumps_at_rolls": 12,
  "jumps_at_events": 0,
  "jumps_elsewhere": [
   "2020-04-02 10:35:00 close 24.22 -> 2020-04-02 10:37:00 open 25.68"
  ],
  "status": "WARN"
 },
 "rolls": {
  "contract_moves": 89,
  "moves_per_year": {
   "2019": 6,
   "2020": 12,
   "2021": 12,
   "2022": 12,
   "2023": 12,
   "2024": 12,
   "2025": 12,
   "2026": 11
  },
  "expected_per_year": 12,
  "years_off_cycle": {},
  "flip_backs": [],
  "median_jump_ticks": 39.0,
  "largest_jump_ticks": 664.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 125,
  "lag_sessions_examples": [
   "2019-08-16",
   "2019-09-18",
   "2019-09-19",
   "2019-10-18",
   "2019-11-18",
   "2019-11-19",
   "2019-12-17",
   "2019-12-18",
   "2020-01-16",
   "2020-01-17",
   "2020-02-17",
   "2020-02-18"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1410,
   "correlation": 0.9669,
   "median_abs_diff_bp": 37.6,
   "days_diff_over_1pct": 196,
   "yahoo_roll_like_days_left_out": 24,
   "worst": [
    "2026-03-06 ours +14.60% yahoo +11.52%",
    "2025-02-03 ours -2.03% yahoo +0.86%",
    "2025-06-24 ours -3.36% yahoo -6.23%",
    "2025-04-09 ours +7.41% yahoo +4.54%",
    "2026-08-03 ours -8.08% yahoo -5.25%"
   ]
  },
  "settlement_minute": {
   "days": 1410,
   "correlation": 0.9978,
   "median_abs_diff_bp": 5.2,
   "days_diff_over_1pct": 15,
   "yahoo_roll_like_days_left_out": 3,
   "worst": [
    "2020-05-19 ours +0.88% yahoo -1.01%",
    "2020-04-30 ours +20.54% yahoo +22.39%",
    "2020-05-20 ours +4.83% yahoo +3.00%",
    "2020-04-23 ours +19.67% yahoo +18.01%",
    "2025-06-23 ours -7.30% yahoo -8.96%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```

### NG

```json
{
 "structure": {
  "bars": 2362975,
  "from": "2019-07-07 18:00:00",
  "to": "2026-12-01 20:43:00",
  "not_minute_aligned": 0,
  "duplicates": 0,
  "increasing": true,
  "ohlc_inconsistent": 0,
  "ohlc_examples": [],
  "nan": 0,
  "non_positive": 0,
  "off_tick_grid": 0,
  "off_grid_examples": [],
  "zero_volume_bars": 2,
  "removed_while_loading": {
   "not_whole_bar": 1,
   "in_daily_halt": 0,
   "off_tick_grid_rounded": 392,
   "off_grid_sources": {
    "YH": 392
   }
  },
  "status": "OK"
 },
 "sessions": {
  "bars_in_daily_halt": 0,
  "halt_examples": [],
  "bars_on_weekend": 0,
  "weekend_examples": [],
  "sessions": 1913,
  "sessions_opening_late": 6,
  "sessions_opening_over_10min_late": [
   "2020-02-28 first bar 2020-02-28T03:00:00.000000",
   "2020-07-01 first bar 2020-06-30T20:00:00.000000"
  ],
  "source_bars_by_year": {
   "2019": {
    "DB": 153580,
    "YH": 0
   },
   "2020": {
    "DB": 333598,
    "YH": 0
   },
   "2021": {
    "DB": 318002,
    "YH": 0
   },
   "2022": {
    "DB": 309575,
    "YH": 0
   },
   "2023": {
    "DB": 315176,
    "YH": 0
   },
   "2024": {
    "DB": 313841,
    "YH": 0
   },
   "2025": {
    "DB": 319473,
    "YH": 0
   },
   "2026": {
    "DB": 299339,
    "YH": 391
   }
  },
  "status": "WARN"
 },
 "coverage": {
  "sessions_per_year": {
   "2019": 126,
   "2020": 259,
   "2021": 258,
   "2022": 258,
   "2023": 257,
   "2024": 259,
   "2025": 258,
   "2026": 238
  },
  "median_bars_per_session": 1249.0,
  "weekdays_without_session": 20,
  "unexpected_missing_weekdays": [],
  "gaps_over_30min_in_session": 7,
  "gaps_touching_09_30_16_00": 3,
  "gaps": [
   "2025-11-27 21:46:00 -> 2025-11-28 08:30:00 (644 min)",
   "2020-02-28 08:59:00 -> 2020-02-28 15:00:00 (361 min)",
   "2020-02-27 13:20:00 -> 2020-02-27 16:30:00 (190 min)",
   "2020-02-26 20:59:00 -> 2020-02-26 22:37:00 (98 min)",
   "2026-02-25 13:00:00 -> 2026-02-25 13:50:00 (50 min)",
   "2022-10-20 22:00:00 -> 2022-10-20 22:39:00 (39 min)",
   "2021-06-24 18:59:00 -> 2021-06-24 19:30:00 (31 min)"
  ],
  "thin_sessions": 3,
  "thin_examples": [
   "2020-02-28 (476 bars)",
   "2025-11-28 (541 bars)",
   "2026-12-02 (133 bars)"
  ],
  "status": "WARN"
 },
 "clock": {
  "event_1": "daily 09:00",
  "result_1": {
   "days": 1911,
   "all": {
    "share_at_0": 58.7,
    "share_at_-1": 3.6,
    "share_at_+1": 9.8,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 58.9,
    "share_at_-1": 3.9,
    "share_at_+1": 10.4,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 58.6,
    "share_at_-1": 3.5,
    "share_at_+1": 9.5,
    "mode_offset": 0
   },
   "median_jump_at_0": 4.1
  },
  "event_2": "Thu 10:30 release",
  "result_2": {
   "days": 384,
   "all": {
    "share_at_0": 89.3,
    "share_at_-1": 1.0,
    "share_at_+1": 5.2,
    "mode_offset": 0
   },
   "winter_time": {
    "share_at_0": 84.5,
    "share_at_-1": 2.3,
    "share_at_+1": 3.1,
    "mode_offset": 0
   },
   "summer_time": {
    "share_at_0": 91.8,
    "share_at_-1": 0.4,
    "share_at_+1": 6.3,
    "mode_offset": 0
   },
   "median_jump_at_0": 11.4
  },
  "status": "OK"
 },
 "bad_ticks": {
  "one_minute_spikes": 5,
  "spikes_at_events": 5,
  "spikes_elsewhere": [],
  "jumps_between_minutes": 45,
  "jumps_at_rolls": 45,
  "jumps_at_events": 0,
  "jumps_elsewhere": [],
  "status": "OK"
 },
 "rolls": {
  "contract_moves": 89,
  "moves_per_year": {
   "2019": 6,
   "2020": 12,
   "2021": 12,
   "2022": 12,
   "2023": 12,
   "2024": 12,
   "2025": 12,
   "2026": 11
  },
  "expected_per_year": 12,
  "years_off_cycle": {},
  "flip_backs": [
   "2020-03-25: back to an older contract for a day",
   "2020-03-26: back to an older contract for a day",
   "2026-01-23: back to an older contract for a day",
   "2026-01-25: back to an older contract for a day"
  ],
  "median_jump_ticks": 121.0,
  "largest_jump_ticks": 1541.0,
  "max_residual_at_databento_switches_ticks": 0.0,
  "liquid_switches_from_next_contract_bars": 0,
  "lag_sessions_left_out": 92,
  "lag_sessions_examples": [
   "2019-08-23",
   "2019-09-20",
   "2019-09-23",
   "2019-09-24",
   "2019-10-25",
   "2019-11-21",
   "2019-12-23",
   "2019-12-24",
   "2020-03-23",
   "2020-05-21",
   "2020-06-23",
   "2020-07-24"
  ],
  "status": "WARN"
 },
 "vendor": {
  "session_close": {
   "days": 1429,
   "correlation": 0.9546,
   "median_abs_diff_bp": 65.9,
   "days_diff_over_1pct": 468,
   "yahoo_roll_like_days_left_out": 5,
   "worst": [
    "2021-12-30 ours -6.64% yahoo -12.22%",
    "2026-03-19 ours -2.34% yahoo +3.24%",
    "2025-12-29 ours +1.64% yahoo +7.09%",
    "2021-11-29 ours -11.83% yahoo -6.87%",
    "2022-11-08 ours -7.79% yahoo -12.34%"
   ]
  },
  "settlement_minute": {
   "days": 1398,
   "correlation": 0.998,
   "median_abs_diff_bp": 10.7,
   "days_diff_over_1pct": 14,
   "yahoo_roll_like_days_left_out": 24,
   "worst": [
    "2025-09-29 ours +1.79% yahoo +3.68%",
    "2021-02-25 ours -0.86% yahoo -2.74%",
    "2020-03-18 ours -5.66% yahoo -7.50%",
    "2020-06-29 ours +10.34% yahoo +8.67%",
    "2022-05-31 ours -6.95% yahoo -8.57%"
   ]
  },
  "status": "OK"
 },
 "status": "WARN"
}
```
