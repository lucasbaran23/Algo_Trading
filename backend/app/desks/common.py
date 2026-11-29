"""Shared building blocks for the market desks (crude, gold): Yahoo series, futures strips, seasonality, STEO tables.

Everything here degrades to labelled simulated data when a source is down or DATA_MODE=sim, so the desks always
render and the tests run offline.
"""
from __future__ import annotations

import json
import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

MONTH_CODES = "FGHJKMNQUVXZ"
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_YH = {"User-Agent": "Mozilla/5.0"}
_MEM: dict = {}


def memo(key, ttl: float, fn):
    """Small in-process cache: returns fn() and reuses it for ttl seconds."""
    hit = _MEM.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _MEM[key] = (time.time(), val)
    return val


def safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception as exc:  # noqa: BLE001
        log.info("desk source failed: %s", exc)
        return None


# ---------------------------------------------------------------------- Yahoo
def yahoo_daily(symbol: str, cache_dir: Path, rng: str = "2y") -> pd.Series:
    """Daily closes for any Yahoo symbol (e.g. RB=F, DX-Y.NYB, GLD), cached on disk for 30 minutes.
    A stale cached copy is used if the fresh download fails."""
    import httpx
    p = Path(cache_dir) / "desks" / f"yahoo_{symbol.replace('=', '_').replace('^', '_')}_{rng}.json"
    payload = None
    if p.exists() and time.time() - p.stat().st_mtime < 1800:
        payload = json.loads(p.read_text())
    if payload is None:
        try:
            r = httpx.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", params={"range": rng, "interval": "1d"},
                          headers=_YH, timeout=20)
            r.raise_for_status()
            payload = r.json()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(payload))
        except Exception:
            if not p.exists():
                raise
            payload = json.loads(p.read_text())
    res = payload["chart"]["result"][0]
    ts = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    s = pd.Series(res["indicators"]["quote"][0]["close"], index=ts, dtype=float).dropna()
    s = s[~s.index.duplicated(keep="last")]
    meta = res.get("meta", {})
    if meta.get("regularMarketPrice") and len(s):
        s.iloc[-1] = float(meta["regularMarketPrice"])
    return s[s > 0]


def yahoo_quote(symbol: str) -> dict | None:
    import httpx
    r = httpx.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", params={"range": "5d", "interval": "1d"},
                  headers=_YH, timeout=15)
    if r.status_code != 200:
        return None
    res = r.json()["chart"]["result"][0]
    closes = [c for c in res["indicators"]["quote"][0].get("close") or [] if c is not None]
    meta = res["meta"]
    last = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    if not last:
        return None
    return {"last": float(last), "prev": float(prev) if prev else None, "time": meta.get("regularMarketTime"),
            "volume": meta.get("regularMarketVolume")}


# ---------------------------------------------------------------------- futures strip
def strip(root: str, suffix: str, months: list[tuple[int, int]], last_trade, today: date, live: bool,
          sim_curve) -> dict:
    """Contract-by-contract prices for e.g. CL (suffix NYM) or GC (CMX).

    months: (year, month) contracts to show, front first. last_trade(y, m) -> date. sim_curve(k, y, m) -> price
    for the synthetic fallback."""
    rows, source = [], "SIM"
    codes = [f"{root}{MONTH_CODES[m - 1]}{y % 100:02d}" for y, m in months]
    if live:
        with ThreadPoolExecutor(max_workers=6) as pool:
            quotes = list(pool.map(lambda c: safe(yahoo_quote, f"{c}.{suffix}"), codes))
        if sum(1 for q in quotes if q) >= max(2, len(months) // 2):
            source = "LIVE (Yahoo, delayed)"
            rows = [_row(c, y, m, last_trade, today, q) for c, (y, m), q in zip(codes, months, quotes)]
    if not rows:
        rows = [_row(c, y, m, last_trade, today, {"last": round(sim_curve(k, y, m), 2), "prev": round(sim_curve(k, y, m) * 0.995, 2)})
                for k, (c, (y, m)) in enumerate(zip(codes, months))]
    _drop_bad_prints(rows)
    valid = [r for r in rows if r["last"]]
    for r in rows:
        r["vs_front"] = round(r["last"] - valid[0]["last"], 3) if r["last"] and valid else None
    return {"source": source, "contracts": rows, "valid": valid}


def _drop_bad_prints(rows: list[dict], tol: float = 0.03) -> None:
    """Thin deferred contracts sometimes show a stray trade (e.g. CLN28 +10% while its neighbours are flat).
    A contract more than `tol` away from the midpoint of its neighbours falls back to its prior settle, or is
    blanked, and is flagged `suspect`."""
    lasts = [r["last"] for r in rows]
    for i in range(len(rows)):
        nb = [x for x in lasts[max(0, i - 2):i] + lasts[i + 1:i + 3] if x]
        b = lasts[i]
        if not b or len(nb) < 2:
            continue
        mid = float(np.median(nb))
        t = tol * (3 if i == 0 else 1)                # the front can sit far from the next months in a steep curve
        if abs(b / mid - 1) > t:
            prev = rows[i]["prev"]
            ok = prev and abs(prev / mid - 1) <= t
            rows[i].update({"last": prev if ok else None, "chg": 0.0 if ok else None, "chg_pct": 0.0 if ok else None,
                            "suspect": f"stray print {b} ignored"})


def _row(code, y, m, last_trade, today, q):
    ltd = last_trade(y, m)
    last, prev = (q or {}).get("last"), (q or {}).get("prev")
    return {"code": code, "year": y, "month": m, "label": f"{MONTH_ABBR[m - 1]} {str(y)[2:]}", "last_trade": ltd.isoformat(),
            "days_to_ltd": (ltd - today).days, "last": last, "prev": prev, "volume": (q or {}).get("volume"),
            "chg": round(last - prev, 3) if last and prev else None,
            "chg_pct": round(100 * (last / prev - 1), 2) if last and prev else None}


# ---------------------------------------------------------------------- seasonality
def seasonality(close: pd.Series, years: int = 15) -> dict:
    """Month-of-year returns (average, median, % of years up) and this year's path vs the average path.
    `close` is a daily close series (ideally roll-adjusted)."""
    s = close.dropna()
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    mret = s.resample("ME").last().pct_change().dropna() * 100
    mret = mret.iloc[:-1] if mret.index[-1].month == s.index[-1].month and s.index[-1].day < 25 else mret
    months = []
    for m in range(1, 13):
        v = mret[mret.index.month == m]
        if len(v):
            months.append({"month": m, "label": MONTH_ABBR[m - 1], "avg_pct": round(float(v.mean()), 2),
                           "median_pct": round(float(v.median()), 2), "up_pct": round(100 * float((v > 0).mean()), 0), "years": int(len(v))})
    # year-to-date path, % from the first close of each year, sampled by day of year
    paths = {}
    for y, g in s.groupby(s.index.year):
        if len(g) < 20:
            continue
        doy = g.index.dayofyear
        paths[int(y)] = pd.Series(100 * (g.to_numpy() / g.iloc[0] - 1), index=doy)
    cur_y = int(s.index[-1].year)
    grid = list(range(1, 366, 7))
    past = [p.reindex(range(1, 367)).ffill() for y, p in paths.items() if y != cur_y and len(p) > 200]
    avg = [round(float(np.nanmean([p.loc[d] for p in past])), 2) if past else None for d in grid]
    cur = paths.get(cur_y)
    cur_path = [round(float(cur.reindex(range(1, 367)).ffill().loc[d]), 2) if cur is not None and d <= cur.index[-1] else None for d in grid]
    nxt = s.index[-1].month % 12 + 1
    return {"months": months, "path": {"doy": grid, "avg": avg, "current": cur_path, "years": len(past), "year": cur_y},
            "this_month": next((x for x in months if x["month"] == s.index[-1].month), None),
            "next_month": next((x for x in months if x["month"] == nxt), None)}


def stats_1y(s: pd.Series) -> dict:
    """Latest value, 20-day change and where it sits in its 1-year range (percentile)."""
    s = s.dropna()
    if not len(s):
        return {}
    last = float(s.iloc[-1])
    yr = s[s.index >= s.index[-1] - pd.Timedelta(days=365)]
    return {"last": round(last, 3), "chg_20d": round(last - float(s.iloc[-21]), 3) if len(s) > 21 else None,
            "pctile_1y": round(100 * float((yr <= last).mean()), 0), "min_1y": round(float(yr.min()), 3), "max_1y": round(float(yr.max()), 3)}


def series_out(s: pd.Series, n: int = 260, nd: int = 3) -> dict:
    s = s.dropna().tail(n)
    return {"dates": [str(d.date()) for d in s.index], "values": [round(float(v), nd) for v in s.to_numpy()]}


# ---------------------------------------------------------------------- EIA STEO tables
STEO_URL = "https://www.eia.gov/outlooks/steo/xls/STEO_m.xlsx"


def steo_tables(cache_dir: Path, sheets: dict[str, str]) -> tuple[dict[str, pd.DataFrame], pd.Timestamp | None, str]:
    """Several STEO tables at once. sheets = {sheet name: code whose cell shading marks the forecast start}.
    Returns ({sheet: monthly DataFrame}, forecast start, forecast date text). Uses the same cached workbook as the
    NG balance (refreshed daily)."""
    import openpyxl
    from ..natgas.balance import _download
    wb = openpyxl.load_workbook(_download(cache_dir), data_only=True)
    out, fc_start, fdate = {}, None, ""
    for sheet, fc_code in sheets.items():
        ws = wb[sheet]
        years, months = [c.value for c in ws[3]], [c.value for c in ws[4]]
        fdate = fdate or str(ws.cell(4, 1).value or "")
        cols, y = [], None
        for j in range(2, len(months)):
            y = years[j] or y
            if months[j] and y:
                cols.append((j, pd.Timestamp(f"{int(y)}-{months[j]}-01")))
        data = {}
        for row in ws.iter_rows(min_row=5, max_row=ws.max_row):
            code = row[0].value
            if not code or not isinstance(code, str) or code.startswith("Table") or code.strip() in data:
                continue
            vals = []
            for j, ts in cols:
                v = row[j].value
                vals.append(float(v) if isinstance(v, (int, float)) else np.nan)
                f = row[j].fill.fgColor
                if fc_start is None and code.strip() == fc_code and f.type == "theme" and (f.tint or 0) < 0:
                    fc_start = ts
            data[code.strip()] = vals
        out[sheet] = pd.DataFrame(data, index=pd.DatetimeIndex([ts for _, ts in cols], name="month"))
    return out, fc_start, fdate


def monthly_rows(df: pd.DataFrame, codes: dict[str, str], fc_start, start: str, end: str, nd: int = 2) -> list[dict]:
    d = df[(df.index >= start) & (df.index <= end)]
    rows = []
    for ts, r in d.iterrows():
        row = {"month": ts.strftime("%Y-%m"), "forecast": bool(fc_start is not None and ts >= fc_start)}
        for code, key in codes.items():
            v = r.get(code)
            row[key] = None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), nd)
        rows.append(row)
    return rows


# ---------------------------------------------------------------------- dates
def next_weekday_at(today: date, weekday: int, shift_for_holiday: bool = True) -> date:
    """Next date (today included) falling on `weekday`; pushed one day later when a holiday earlier in that week
    delays the schedule (EIA/API slip a day after a Monday holiday)."""
    from ..daytrade.calendar import holiday
    d = today
    while True:
        base = d + timedelta(days=(weekday - d.weekday()) % 7)
        rel = base
        if shift_for_holiday:
            monday = base - timedelta(days=base.weekday())
            if any(holiday(monday + timedelta(days=i)) for i in range(weekday + 1)):
                rel = base + timedelta(days=1)
        if rel >= today:
            return rel
        d = base + timedelta(days=1)
