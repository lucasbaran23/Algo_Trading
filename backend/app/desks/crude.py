"""Crude Oil Desk (CL): EIA weekly petroleum, real futures curve, crack spreads, Brent-WTI, STEO balance, seasonality
and the report calendar.

Sources (all free, no key):
  EIA Weekly Petroleum Status Report history: www.eia.gov/dnav/pet/hist_xls/<series>w.xls (one file per series,
    refreshed every 6 hours; the report is out Wednesdays 10:30 ET, Thursday after a Monday holiday)
  Futures: Yahoo per-contract CL (CLF27.NYM, ...), RB=F, HO=F, BZ=F, CL=F (delayed)
  Balance and forecast: EIA Short-Term Energy Outlook (tables 2, 3a, 4a)

CL contract rule (NYMEX): trading ends 3 business days before the 25th calendar day of the month before delivery
(if the 25th is not a business day, 3 business days before the last business day preceding the 25th).
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import common as cm

log = logging.getLogger(__name__)

# key: (EIA series id, label, unit, kind) -- kind "stock" (thousand bbl) or "rate" (kb/d or %)
SERIES = {
    "crude": ("WCESTUS1", "Commercial crude (ex-SPR)", "mb", "stock"),
    "cushing": ("W_EPC0_SAX_YCUOK_MBBL", "Cushing, OK crude", "mb", "stock"),
    "gasoline": ("WGTSTUS1", "Gasoline", "mb", "stock"),
    "distillate": ("WDISTUS1", "Distillate", "mb", "stock"),
    "spr": ("WCSSTUS1", "SPR", "mb", "stock"),
    "refinery_util": ("WPULEUS3", "Refinery utilization", "%", "rate"),
    "production": ("WCRFPUS2", "Crude production", "kb/d", "rate"),
    "imports": ("WCRIMUS2", "Crude imports", "kb/d", "rate"),
    "exports": ("WCREXUS2", "Crude exports", "kb/d", "rate"),
    "product_supplied": ("WRPUPUS2", "Total products supplied (demand)", "kb/d", "rate"),
    "gasoline_demand": ("WGFUPUS2", "Gasoline supplied (demand)", "kb/d", "rate"),
}
BAND_KEYS = ("crude", "cushing", "gasoline", "distillate")
HIST_URL = "https://www.eia.gov/dnav/pet/hist_xls/{sid}w.xls"
CUSHING_FLOOR_MB = 20.0          # widely cited operational minimum, ~20 million bbl


# ---------------------------------------------------------------------- contracts
def _is_bd(d: date) -> bool:
    from ..natgas.contracts import is_business_day
    return is_business_day(d)


def last_trade_date(year: int, month: int) -> date:
    from ..natgas.contracts import add_business_days
    py, pm = (year - 1, 12) if month == 1 else (year, month - 1)
    d25 = date(py, pm, 25)
    while not _is_bd(d25):
        d25 -= timedelta(days=1)
    return add_business_days(d25, -3)


def front_contract(d: date) -> tuple[int, int]:
    y, m = d.year, d.month + 1
    if m > 12:
        y, m = y + 1, 1
    while last_trade_date(y, m) < d:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return y, m


def months_from(d: date, n: int) -> list[tuple[int, int]]:
    y, m = front_contract(d)
    out = []
    for _ in range(n):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ---------------------------------------------------------------------- EIA weekly
def _download(sid: str, cache_dir: Path) -> pd.Series:
    import httpx
    import xlrd
    p = Path(cache_dir) / "eia_pet" / f"{sid}.xls"
    if not p.exists() or time.time() - p.stat().st_mtime > 6 * 3600:
        try:
            r = httpx.get(HIST_URL.format(sid=sid), headers={"User-Agent": "Mozilla/5.0"}, timeout=40, follow_redirects=True)
            r.raise_for_status()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.content)
        except Exception:
            if not p.exists():
                raise
    sh = xlrd.open_workbook(p.as_posix()).sheet_by_name("Data 1")
    vals = {}
    for i in range(3, sh.nrows):
        d, v = sh.cell_value(i, 0), sh.cell_value(i, 1)
        if isinstance(d, float) and isinstance(v, float):
            vals[pd.Timestamp(xlrd.xldate_as_datetime(d, 0)).normalize()] = v
    return pd.Series(vals, dtype=float).sort_index()


def _sim_weekly(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(end=pd.Timestamp.today().normalize() - pd.Timedelta(days=7), periods=520, freq="W-FRI")
    w = (idx.isocalendar().week.to_numpy() - 1) / 52
    out = pd.DataFrame(index=idx)
    noise = lambda s: np.cumsum(rng.normal(0, s, len(idx)))  # noqa: E731
    out["crude"] = 440_000 + 15_000 * np.sin(2 * np.pi * (w - 0.1)) + noise(1500)
    out["cushing"] = (35_000 + 6_000 * np.sin(2 * np.pi * (w - 0.15)) + noise(500)).clip(18_000)
    out["gasoline"] = 230_000 + 12_000 * np.cos(2 * np.pi * (w - 0.1)) + noise(900)
    out["distillate"] = 125_000 + 10_000 * np.sin(2 * np.pi * (w - 0.85)) + noise(700)
    out["spr"] = 390_000 + np.cumsum(rng.normal(-50, 300, len(idx)))
    out["refinery_util"] = (90 + 4 * np.sin(2 * np.pi * (w - 0.3)) + rng.normal(0, 1.2, len(idx))).clip(80, 96)
    out["production"] = 12_000 + np.linspace(0, 1_600, len(idx)) + rng.normal(0, 60, len(idx))
    out["imports"] = 6_300 + rng.normal(0, 450, len(idx))
    out["exports"] = 3_800 + rng.normal(0, 600, len(idx))
    out["product_supplied"] = 20_300 + 600 * np.sin(2 * np.pi * (w - 0.3)) + rng.normal(0, 700, len(idx))
    out["gasoline_demand"] = 8_800 + 500 * np.sin(2 * np.pi * (w - 0.3)) + rng.normal(0, 250, len(idx))
    return out


def weekly(md) -> tuple[pd.DataFrame, str, dict]:
    """All weekly series as one DataFrame (week-ending Friday index). Returns (df, source, errors)."""
    def _load():
        errs = {}
        if md.settings.live:
            cols = {}
            for key, (sid, *_r) in SERIES.items():
                try:
                    cols[key] = _download(sid, md.settings.cache_dir)
                except Exception as exc:  # noqa: BLE001
                    errs[key] = f"{type(exc).__name__}: {str(exc)[:120]}"
            if "crude" in cols:
                df = pd.DataFrame(cols)
                df = df[df.index >= df.index[-1] - pd.DateOffset(years=12)]
                return df, "LIVE (EIA weekly petroleum)", errs
        return _sim_weekly(md.settings.sim_seed), "SIM", errs
    return cm.memo(("crude_weekly", md.settings.data_mode), 1800, _load)


def report(df: pd.DataFrame) -> dict:
    """The latest weekly report: level, weekly change, vs last year and vs the 5-year average for the same week."""
    last = df.dropna(subset=["crude"]).index[-1]
    rows = []
    for key, (sid, label, unit, kind) in SERIES.items():
        if key not in df:
            continue
        s = df[key].dropna()
        if s.empty:
            continue
        v = float(s.iloc[-1])
        prev = float(s.iloc[-2]) if len(s) > 1 else None
        same = [_near(s, last - pd.DateOffset(years=k)) for k in range(1, 6)]
        same = [x for x in same if x is not None]
        avg5 = float(np.mean(same)) if len(same) >= 3 else None
        yago = same[0] if same else None
        scale = 1000 if kind == "stock" else 1               # stocks in million barrels
        r = {"key": key, "series": sid, "label": label, "unit": unit, "kind": kind, "week": str(s.index[-1].date()),
             "value": round(v / scale, 2), "chg": round((v - prev) / scale, 2) if prev is not None else None,
             "vs_year_ago": round((v - yago) / scale, 2) if yago is not None else None,
             "vs_5y": round((v - avg5) / scale, 2) if avg5 is not None else None,
             "vs_5y_pct": round(100 * (v / avg5 - 1), 1) if avg5 else None}
        if kind == "rate":
            r["avg4"] = round(float(s.tail(4).mean()), 1)
        rows.append(r)
    by = {r["key"]: r for r in rows}
    # weekly "total" draws: commercial crude + gasoline + distillate (a common headline)
    tot = [by[k]["chg"] for k in ("crude", "gasoline", "distillate") if k in by and by[k]["chg"] is not None]
    reading = []
    c = by.get("crude")
    if c and c["chg"] is not None:
        reading.append(f"Crude {'draw' if c['chg'] < 0 else 'build'} of {abs(c['chg']):.1f} mb; stocks {abs(c['vs_5y_pct'] or 0):.1f}% "
                       f"{'below' if (c['vs_5y_pct'] or 0) < 0 else 'above'} the 5-year average.")
    cu = by.get("cushing")
    if cu:
        if cu["value"] < CUSHING_FLOOR_MB + 5:
            reading.append(f"Cushing at {cu['value']:.1f} mb is close to the ~{CUSHING_FLOOR_MB:.0f} mb operational floor: supports WTI "
                           "front spreads (backwardation).")
        else:
            reading.append(f"Cushing {cu['value']:.1f} mb ({'+' if (cu['chg'] or 0) >= 0 else ''}{cu['chg']:.1f} mb on the week).")
    ru = by.get("refinery_util")
    if ru:
        reading.append(f"Refineries running at {ru['value']:.1f}% ({ru['vs_year_ago']:+.1f} pts vs last year).")
    return {"week": str(last.date()), "rows": rows, "total_draw_mb": round(sum(tot), 2) if tot else None, "reading": reading}


def _near(s: pd.Series, ts: pd.Timestamp, tol_days: int = 4) -> float | None:
    i = s.index.get_indexer([ts], method="nearest")[0]
    if i < 0 or abs((s.index[i] - ts).days) > tol_days:
        return None
    return float(s.iloc[i])


def band(df: pd.DataFrame, key: str) -> dict:
    """Seasonal chart: this year and last year by week of year vs the prior 5-year range and average (million bbl)."""
    s = (df[key].dropna() / 1000)
    wk = s.index.isocalendar().week.clip(upper=52).astype(int)
    yr = s.index.year
    cur_y = int(yr[-1])
    tab = pd.DataFrame({"v": s.to_numpy(), "w": wk.to_numpy(), "y": yr})
    piv = tab.pivot_table(index="w", columns="y", values="v", aggfunc="last").reindex(range(1, 53))
    hist = piv[[c for c in piv.columns if cur_y - 5 <= c < cur_y]]
    r = lambda x: [None if pd.isna(v) else round(float(v), 1) for v in x]  # noqa: E731
    return {"key": key, "label": SERIES[key][1], "weeks": list(range(1, 53)), "current": r(piv.get(cur_y, pd.Series(dtype=float))),
            "last_year": r(piv.get(cur_y - 1, pd.Series(dtype=float))), "avg5": r(hist.mean(axis=1)), "min5": r(hist.min(axis=1)),
            "max5": r(hist.max(axis=1)), "year": cur_y, "range_years": [int(c) for c in hist.columns]}


# ---------------------------------------------------------------------- curve, cracks, Brent
def curve(md, today: date | None = None, n: int = 24) -> dict:
    today = today or date.today()
    front_px = float(md.sessions["CL"].last) if "CL" in md.sessions else 70.0

    def sim(k, y, m):
        return front_px * (1 - 0.006 * k + 0.0001 * k * k)          # mild backwardation, flattening out

    def _build():
        st = cm.strip("CL", "NYM", months_from(today, n), last_trade_date, today, md.settings.live, sim)
        v = st.pop("valid")
        get = lambda i: v[i]["last"] if len(v) > i else None  # noqa: E731
        m1, m2, m6, m12 = get(0), get(1), get(5), get(11)
        sp = lambda a, b: round(a - b, 2) if a and b else None  # noqa: E731
        m1m2 = sp(m1, m2)
        dec = [r for r in v if r["month"] == 12][:2]
        st["summary"] = {"front": v[0]["code"] if v else None, "front_last_trade": v[0]["last_trade"] if v else None,
                         "m1_m2": m1m2, "m1_m6": sp(m1, m6), "m1_m12": sp(m1, m12),
                         "shape": None if m1m2 is None else "BACKWARDATION" if m1m2 > 0.05 else "CONTANGO" if m1m2 < -0.05 else "FLAT",
                         "dec_dec": sp(dec[0]["last"], dec[1]["last"]) if len(dec) == 2 else None,
                         "dec_codes": [d["code"] for d in dec],
                         "cal_strip_next": round(float(np.mean([r["last"] for r in v if r["year"] == today.year + 1])), 2)
                         if any(r["year"] == today.year + 1 for r in v) else None}
        st["asof"] = today.isoformat()
        return st
    return cm.memo(("crude_curve", md.settings.data_mode, today.isoformat()), 600, _build)


def _sim_prices(seed: int, n: int = 520) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 11)
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
    cl = 72 * np.exp(np.cumsum(rng.normal(0, 0.018, n)))
    crack = 24 + np.cumsum(rng.normal(0, 0.5, n)) * 0.3 + 5 * np.sin(np.arange(n) / 40)
    rb = (cl + crack * 1.1) / 42
    ho = (cl + crack * 0.9 + 3) / 42
    bz = cl + 4 + np.cumsum(rng.normal(0, 0.08, n)) * 0.2
    return pd.DataFrame({"CL": cl, "RB": rb, "HO": ho, "BZ": bz}, index=idx)


def prices(md) -> tuple[pd.DataFrame, str]:
    """Daily closes (2 years) of CL, RB ($/gal), HO ($/gal) and Brent."""
    def _load():
        if md.settings.live:
            try:
                cols = {k: cm.yahoo_daily(y, md.settings.cache_dir, "2y") for k, y in (("CL", "CL=F"), ("RB", "RB=F"), ("HO", "HO=F"), ("BZ", "BZ=F"))}
                return pd.DataFrame(cols).dropna(), "LIVE (Yahoo continuous, delayed)"
            except Exception as exc:  # noqa: BLE001
                log.warning("crack prices failed: %s", exc)
        return _sim_prices(md.settings.sim_seed), "SIM"
    return cm.memo(("crude_px", md.settings.data_mode), 900, _load)


def cracks(md) -> dict:
    """Refining margins in $/bbl: 3-2-1 = (2 x RBOB + 1 x ULSD) x 42 / 3 - WTI; single cracks; Brent-WTI."""
    px, src = prices(md)
    s321 = (2 * px["RB"] * 42 + px["HO"] * 42) / 3 - px["CL"]
    gas = px["RB"] * 42 - px["CL"]
    dist = px["HO"] * 42 - px["CL"]
    bw = px["BZ"] - px["CL"]
    ratio = (px["HO"] * 42) / (px["RB"] * 42)
    out = {"source": src, "asof": str(px.index[-1].date()), "series": {}, "stats": {}}
    for k, s in (("crack_321", s321), ("gasoline_crack", gas), ("distillate_crack", dist), ("brent_wti", bw)):
        out["series"][k] = cm.series_out(s, 260, 2)
        out["stats"][k] = cm.stats_1y(s)
    out["stats"]["ho_rb_ratio"] = cm.stats_1y(ratio)
    last = px.iloc[-1]
    out["legs"] = {"CL": round(float(last["CL"]), 2), "RB_gal": round(float(last["RB"]), 4), "HO_gal": round(float(last["HO"]), 4),
                   "BZ": round(float(last["BZ"]), 2), "RB_bbl": round(float(last["RB"]) * 42, 2), "HO_bbl": round(float(last["HO"]) * 42, 2)}
    c = out["stats"]["crack_321"]
    out["reading"] = (f"3-2-1 crack ${c['last']:.2f}/bbl, {c['pctile_1y']:.0f}th percentile of the last year: "
                      + ("strong margins keep refiners buying crude (supportive for CL)." if c["pctile_1y"] >= 70 else
                         "weak margins can mean run cuts and less crude demand." if c["pctile_1y"] <= 30 else "margins are mid-range."))
    return out


# ---------------------------------------------------------------------- STEO balance
US_CODES = {"COPRPUS": "us_production", "COPRPM": "permian", "PATCPUSX": "us_consumption", "COSXPUS": "us_crude_stocks"}
WORLD_CODES = {"papr_world": "world_supply", "patc_world": "world_demand", "t3_stchange_world": "world_stock_draw",
               "papr_opec": "opec_supply", "patc_ch": "china_demand"}
PRICE_CODES = {"WTIPUUS": "wti", "BREPUUS": "brent"}


def balance(md) -> dict:
    def _load():
        if md.settings.live:
            try:
                tabs, fc, fdate = cm.steo_tables(md.settings.cache_dir, {"4atab": "COPRPUS", "3atab": "papr_world", "2tab": "WTIPUUS"})
                return tabs, fc, fdate, "LIVE (EIA STEO)"
            except Exception as exc:  # noqa: BLE001
                log.warning("STEO petroleum failed: %s", exc)
        return _sim_steo(), pd.Timestamp(date.today().replace(day=1)), "SIM", "SIM"
    tabs, fc, fdate, src = cm.memo(("crude_steo", md.settings.data_mode, date.today().isoformat()), 3600, _load)
    today = pd.Timestamp.today()
    start, end = str((today - pd.DateOffset(months=24)).date()), str((today + pd.DateOffset(months=14)).date())
    us = cm.monthly_rows(tabs["4atab"], US_CODES, fc, start, end)
    world = cm.monthly_rows(tabs["3atab"], WORLD_CODES, fc, start, end)
    px = cm.monthly_rows(tabs["2tab"], PRICE_CODES, fc, start, end)
    for r in world:
        if r.get("world_supply") is not None and r.get("world_demand") is not None:
            r["surplus"] = round(r["world_supply"] - r["world_demand"], 2)
    fut = [r for r in world if r["forecast"] and r.get("surplus") is not None][:12]
    avg_surplus = round(float(np.mean([r["surplus"] for r in fut])), 2) if fut else None
    reading = None
    if avg_surplus is not None:
        reading = (f"EIA sees the world {'oversupplied' if avg_surplus > 0 else 'undersupplied'} by {abs(avg_surplus):.2f} mb/d on average "
                   f"over the next {len(fut)} months: {'inventories build (bearish)' if avg_surplus > 0 else 'inventories draw (bullish)'}.")
    return {"source": src, "forecast_date": fdate, "forecast_start": str(fc.date()) if fc is not None else None,
            "us": us, "world": world, "prices": px, "avg_surplus_12m": avg_surplus, "reading": reading}


def _sim_steo() -> dict:
    idx = pd.date_range("2023-01-01", "2028-12-01", freq="MS")
    t = np.arange(len(idx))
    m = idx.month.to_numpy()
    us = pd.DataFrame({"COPRPUS": 12.9 + 0.02 * t, "COPRPM": 6.0 + 0.015 * t, "PATCPUSX": 20.3 + 0.4 * np.sin(2 * np.pi * (m - 4) / 12),
                       "COSXPUS": 430 + 15 * np.sin(2 * np.pi * (m - 2) / 12)}, index=idx)
    sup = 102 + 0.08 * t
    dem = 102.4 + 0.06 * t + 0.8 * np.sin(2 * np.pi * (m - 5) / 12)
    world = pd.DataFrame({"papr_world": sup, "patc_world": dem, "t3_stchange_world": dem - sup, "papr_opec": 32 + 0.0 * t,
                          "patc_ch": 16.5 + 0.01 * t}, index=idx)
    prices_ = pd.DataFrame({"WTIPUUS": 70 - 0.1 * t, "BREPUUS": 74 - 0.1 * t}, index=idx)
    return {"4atab": us, "3atab": world, "2tab": prices_}


# ---------------------------------------------------------------------- calendar
def report_calendar(today: date | None = None, days: int = 14) -> dict:
    from ..daytrade import calendar as dcal
    today = today or date.today()
    api = cm.next_weekday_at(today, 1)
    eia = cm.next_weekday_at(today, 2)
    events = []
    for i in range(days):
        d = today + timedelta(days=i)
        for e in dcal.events_for(d):
            if "CL" in e["markets"]:
                events.append({"date": d.isoformat(), **e})
    return {"next_api": {"date": api.isoformat(), "time": "16:30 ET" if api.weekday() == 1 else "16:30 ET (holiday-shifted)"},
            "next_eia": {"date": eia.isoformat(), "time": "10:30 ET" if eia.weekday() == 2 else "11:00 ET (holiday-shifted)"},
            "events": events,
            "note": "API (private survey) is out Tuesdays after the close, EIA Wednesdays 10:30 ET; both slip a day after a Monday holiday. "
                    "Check eia.gov/petroleum/supply/weekly/schedule.php for exceptions."}


# ---------------------------------------------------------------------- the desk
def desk(md) -> dict:
    today = date.today()
    df, wsrc, errs = weekly(md)
    out = {"asof": today.isoformat(), "weekly_source": wsrc, "errors": errs}
    out["report"] = report(df)
    out["bands"] = {k: band(df, k) for k in BAND_KEYS if k in df}
    out["flows"] = {k: cm.series_out(df[k].dropna(), 156, 1) for k in ("production", "imports", "exports", "refinery_util", "product_supplied")
                    if k in df}
    for k, fn in (("curve", lambda: curve(md, today)), ("cracks", lambda: cracks(md)), ("balance", lambda: balance(md)),
                  ("calendar", lambda: report_calendar(today))):
        try:
            out[k] = fn()
        except Exception as exc:  # noqa: BLE001
            log.warning("crude desk %s failed: %s", k, exc)
            out[k] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:
        daily = md.daily["CL"]
        s = pd.Series(daily["close"].to_numpy(), index=pd.to_datetime(daily["date"]))
        out["seasonality"] = cm.seasonality(s)
        out["seasonality"]["source"] = md.sources.get("CL", {}).get("prices", "SIM")
    except Exception as exc:  # noqa: BLE001
        out["seasonality"] = {"error": str(exc)[:160]}
    if "CL" in md.sessions:
        out["quote"] = md.quote("CL")
    return out
