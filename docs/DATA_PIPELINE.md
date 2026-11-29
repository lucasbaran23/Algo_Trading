# Market database: building 1-minute history every day

The research lab (`python -m app.lab.study`, `python -m app.lab.study5`) reads one store per market:
`backend/.cache/intraday/<ROOT>_bars.csv.gz` (bars stamped at their close, New York time). Three sources feed it, and
when they overlap the better one wins per minute: **Databento > TradingView > Yahoo**. Nothing is ever overwritten by
a lower-priority source. Every TradingView file is also archived per timeframe in `backend/.cache/history/<ROOT>/`.

Check what you have at any time: `cd backend && python -m app.tools.import_tv --coverage`, or `/api/data/coverage`.

## 1. Databento (recommended for history and the daily top-up)
- Official API, years of CME 1-minute bars in minutes, a few dollars at most; the terminal enforces `DATABENTO_MAX_USD` (default 5).
- In `.env`: `DATABENTO_API_KEY=db-...` (the key itself, from databento.com → API Keys).
- One-time history: `python -m app.tools.backfill ES --years 2.4` (repeat for NQ YM GC CL NG; `--dry-run` shows the cost first).
- Daily: when the terminal runs in live mode with a key, it tops up every market at start-up and each evening ~18:30 ET
  (only the new bars; markets set by `DATABENTO_MARKETS`, default all six).

### True order flow (Databento trades)
The 5-minute lab estimates buying vs selling volume from bar shapes (bulk volume classification). With Databento you can
replace the estimate with the real aggressor side of every trade (Cont, Kukanov and Stoikov 2014: order-flow imbalance
explains short-term price moves far better than volume alone):

- `python -m app.tools.backfill ES --flow --days 60 --dry-run` shows the cost first. Trades data is much larger than
  1-minute bars: start with 30-60 days per market and raise `--max-usd` only after checking the cost.
- The download is aggregated to per-minute buyer- and seller-initiated volume in `backend/.cache/intraday/<ROOT>_flow.csv.gz`
  (only these sums are stored, not individual trades). When the file exists, the 5-minute lab uses it automatically wherever
  it covers the bars (the source shows "+ true order flow"), and keeps the estimate elsewhere.

### What the purchased history looks like (checked 2026-11-29)
- 2.4 years of 1-minute bars for ES NQ YM GC CL NG (Jul 2024 - Nov 2026, about 620 sessions each), kept in the private
  repository under `backend/data/market/` and loaded automatically into the local store.
- Symbol `<ROOT>.v.0` = Databento's continuous contract ranked by volume. It is not back-adjusted: rolls show as price
  gaps, which the lab flags (`roll_like`).
- On 3-5% of days per market the series is thin, mostly holidays (Thanksgiving, 3 July, Labor Day, Juneteenth) plus a few roll
  days on which the expiring contract is still selected (CL around the 18th-19th). Keep this in mind for roll-day signals.
- Without a live CME licence, Databento history ends a few hours before now; the downloader stops there automatically.

## 2. TradingView exports (your Pro subscription)
TradingView's terms do not allow automated access to their site, so the export click stays manual (about a minute a day).
Everything after the click is automatic.

1. Open a chart per market on the continuous contract (`ES1!`, `NQ1!`, `YM1!`, `GC1!`, `CL1!`, `NG1!`; micros also work),
   **1-minute** timeframe, showing the full electronic session (not regular hours only). Indicators on the chart are fine:
   their columns are ignored and recomputed by the lab.
2. Scroll back so the chart loads as much history as your plan allows, then use **Export chart data…** (in the layout menu
   at the top of the chart; TradingView occasionally moves it). Either time format (UNIX or ISO) works.
3. Keep TradingView's file name (for example `CME_MINI_ES1!, 1.csv`): the importer reads the market and timeframe from it.
4. In `.env`: `TV_IMPORT_DIR=C:\Users\<you>\Downloads` (or a folder you save the exports to). While the terminal runs it scans
   that folder every 5 minutes, imports TradingView files of the six markets and moves them to `imported\`. Other files are left alone.
   Manual alternative: `python -m app.tools.import_tv --scan` or `python -m app.tools.import_tv "path\to\file.csv"`.

**How often:** an export holds about your plan's bar limit (around 10,000 bars on many plans: roughly 7 trading days of
1-minute bars on a 23-hour futures chart). Export at least once a week; daily is safest. Overlaps are removed, so exporting
too often never hurts. Other timeframes (5, 15, 60 minutes, daily) can be exported too and are archived, but the lab builds
them from 1-minute bars, so 1-minute is the one that matters.

**Licence:** TradingView/exchange data is for your own research. Do not redistribute the raw data or serve it to customers.

## 3. Yahoo (automatic, free)
Fills the last 30 days at 1 minute and 60 days at 5 minutes whenever the terminal runs in live mode. It never replaces
Databento or TradingView bars.

## Settings (`.env`)
| Setting | Meaning |
|---|---|
| `DATABENTO_API_KEY` | Databento key (`db-...`) |
| `DATABENTO_MAX_USD` | spend cap per download (default 5) |
| `DATABENTO_MARKETS` | markets the daily top-up covers (default `ES,NQ,YM,GC,CL,NG`) |
| `TV_IMPORT_DIR` | folder scanned for TradingView exports |
| `TV_TIMEZONE` | time zone for exports whose ISO times carry no offset (default `America/New_York`) |
| `HISTORY_DIR` | where per-timeframe archives go (default `backend/.cache/history`) |
