"""Gold Desk (GC): real yields, the dollar, the futures curve and carry, positioning, ETF flow proxy, ratios,
seasonality and the Fed calendar.

Sources (free, no key):
  U.S. Treasury daily par real yield curve (TIPS) and nominal curve: home.treasury.gov CSV, one file per year
  Yahoo: GC=F, per-contract GC (GCG27.CMX ...), SI=F, CL=F, DX-Y.NYB (dollar index), GLD
  CFTC COT (already loaded by the terminal), FOMC dates from federalreserve.gov

GC contract rule (COMEX): active months Feb, Apr, Jun, Aug, Oct, Dec. Trading ends on the 3rd-last business day of
the delivery month; first notice is the last business day of the month before, so speculators roll before then.
"""
from __future__ import annotations

import io
import logging
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import common as cm

log = logging.getLogger(__name__)
ACTIVE = (2, 4, 6, 8, 10, 12)
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
            "?type={kind}&field_tdr_date_value={y}&page&_format=csv")


# ---------------------------------------------------------------------- contracts
def _bd(d: date) -> bool:
    from ..natgas.contracts import is_business_day
    return is_business_day(d)


def last_trade_date(year: int, month: int) -> date:
    d = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1))
    n = 0
    while True:
        if _bd(d):
            n += 1
            if n == 3:
                return d
        d -= timedelta(days=1)


def first_notice(year: int, month: int) -> date:
    d = date(year, month, 1) - timedelta(days=1)
    while not _bd(d):
        d -= timedelta(days=1)
    return d


def active_months(today: date, n: int = 9) -> list[tuple[int, int]]:
    """Active contracts still trading: the spot month (if before last trade) then the bi-monthly cycle."""
    out = []
    y, m = today.year, today.month
    if m in ACTIVE and last_trade_date(y, m) >= today:
        out.append((y, m))
    while len(out) < n:
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if m in ACTIVE:
            out.append((y, m))
    return out


# ---------------------------------------------------------------------- yields
def _treasury_year(y: int, kind: str, cache_dir: Path) -> pd.DataFrame:
    import httpx
    p = Path(cache_dir) / "treasury" / f"{kind}_{y}.csv"
    fresh = p.exists() and (y < date.today().year or time.time() - p.stat().st_mtime < 6 * 3600)
    if not fresh:
        try:
            r = httpx.get(TREASURY.format(y=y, kind=kind), headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
            r.raise_for_status()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(r.text)
        except Exception:
            if not p.exists():
                raise
    df = pd.read_csv(io.StringIO(p.read_text()))
    df["Date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y")
    return df.set_index("Date").sort_index()


def yields(md, years: int = 3) -> tuple[pd.DataFrame, str]:
    """Daily 10-year real (TIPS) and nominal yields, breakeven = nominal - real, 3-month bill (percent)."""
    def _load():
        if md.settings.live:
            try:
                ys = range(date.today().year - years + 1, date.today().year + 1)
                real = pd.concat([_treasury_year(y, "daily_treasury_real_yield_curve", md.settings.cache_dir) for y in ys])
                nom = pd.concat([_treasury_year(y, "daily_treasury_yield_curve", md.settings.cache_dir) for y in ys])
                df = pd.DataFrame({"real10": real["10 YR"], "nominal10": nom["10 Yr"], "bill3m": nom["3 Mo"]}).dropna(subset=["real10", "nominal10"])
                df["breakeven10"] = df["nominal10"] - df["real10"]
                return df[~df.index.duplicated()].sort_index(), "LIVE (U.S. Treasury)"
            except Exception as exc:  # noqa: BLE001
                log.warning("Treasury yields failed: %s", exc)
        rng = np.random.default_rng(md.settings.sim_seed + 5)
        idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=750)
        real = 1.8 + np.cumsum(rng.normal(0, 0.03, len(idx)))
        be = 2.3 + np.cumsum(rng.normal(0, 0.012, len(idx))) * 0.5
        df = pd.DataFrame({"real10": real, "breakeven10": be, "bill3m": 4.2 + np.cumsum(rng.normal(0, 0.01, len(idx)))}, index=idx)
        df["nominal10"] = df["real10"] + df["breakeven10"]
        return df, "SIM"
    return cm.memo(("gold_yields", md.settings.data_mode), 1800, _load)


# ---------------------------------------------------------------------- prices
def prices(md) -> tuple[pd.DataFrame, str]:
    """Daily closes, 2 years: gold, silver, crude, dollar index, GLD (+ GLD volume)."""
    def _load():
        if md.settings.live:
            try:
                cols = {k: cm.yahoo_daily(s, md.settings.cache_dir, "2y") for k, s in
                        (("GC", "GC=F"), ("SI", "SI=F"), ("CL", "CL=F"), ("DXY", "DX-Y.NYB"), ("GLD", "GLD"))}
                df = pd.DataFrame(cols).ffill().dropna()
                try:
                    df["GLD_vol"] = _yahoo_volume("GLD", md.settings.cache_dir).reindex(df.index)
                except Exception:  # noqa: BLE001
                    df["GLD_vol"] = np.nan
                return df, "LIVE (Yahoo, delayed)"
            except Exception as exc:  # noqa: BLE001
                log.warning("gold prices failed: %s", exc)
        rng = np.random.default_rng(md.settings.sim_seed + 9)
        n = 520
        idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n)
        gc = 2400 * np.exp(np.cumsum(rng.normal(0.0006, 0.009, n)))
        si = gc / (82 + np.cumsum(rng.normal(0, 0.4, n)))
        dxy = 103 + np.cumsum(rng.normal(0, 0.3, n))
        return pd.DataFrame({"GC": gc, "SI": si, "CL": 72 * np.exp(np.cumsum(rng.normal(0, 0.018, n))), "DXY": dxy,
                             "GLD": gc / 10.9, "GLD_vol": rng.lognormal(15.9, 0.35, n)}, index=idx), "SIM"
    return cm.memo(("gold_px", md.settings.data_mode), 900, _load)


def _yahoo_volume(symbol: str, cache_dir: Path) -> pd.Series:
    import json
    p = Path(cache_dir) / "desks" / f"yahoo_{symbol}_2y.json"
    if not p.exists():
        cm.yahoo_daily(symbol, cache_dir, "2y")
    res = json.loads(p.read_text())["chart"]["result"][0]
    ts = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    s = pd.Series(res["indicators"]["quote"][0]["volume"], index=ts, dtype=float)
    return s[~s.index.duplicated(keep="last")]


# ---------------------------------------------------------------------- analytics
def drivers(px: pd.DataFrame, yl: pd.DataFrame) -> dict:
    """How gold has been trading against real yields and the dollar: rolling correlations and sensitivities."""
    d = pd.DataFrame({"GC": px["GC"], "DXY": px["DXY"]}).join(yl[["real10", "breakeven10", "nominal10"]], how="inner").dropna()
    r = pd.DataFrame({"gc": np.log(d["GC"]).diff() * 100, "dxy": np.log(d["DXY"]).diff() * 100,
                      "real": d["real10"].diff() * 100, "be": d["breakeven10"].diff() * 100}).dropna()   # % and bp
    out = {"rows": int(len(d))}
    for k, lab in (("real", "real10"), ("dxy", "dxy"), ("be", "breakeven10")):
        out[f"corr60_{lab}"] = round(float(r["gc"].tail(60).corr(r[k])), 2) if len(r) > 60 else None
        out[f"corr250_{lab}"] = round(float(r["gc"].tail(250).corr(r[k])), 2) if len(r) > 250 else None
    w = r.tail(120)
    if len(w) > 30:
        X = np.column_stack([np.ones(len(w)), w["real"], w["dxy"]])
        b, *_ = np.linalg.lstsq(X, w["gc"].to_numpy(), rcond=None)
        out["beta_per_10bp_real"] = round(float(b[1] * 10), 2)          # gold % per +10bp real yield
        out["beta_per_1pct_dxy"] = round(float(b[2]), 2)                # gold % per +1% dollar
    roll = r["gc"].rolling(60).corr(r["real"]).dropna()
    out["rolling_corr_real"] = cm.series_out(roll, 500, 2)
    lv = d.tail(500)
    out["levels"] = {"dates": [str(x.date()) for x in lv.index], "gold": [round(float(v), 1) for v in lv["GC"]],
                     "real10": [round(float(v), 3) for v in lv["real10"]], "dxy": [round(float(v), 2) for v in lv["DXY"]]}
    c = out.get("corr60_real10")
    out["reading"] = ("Gold is trading inversely to real yields again (falling real yields help it)." if c is not None and c < -0.3 else
                      "Gold is ignoring real yields: central-bank and haven buying dominate, so rate moves are a weak guide." if c is not None and c > -0.15 else
                      "Gold's link to real yields is loose.")
    return out


def curve(md, yl: pd.DataFrame, today: date | None = None) -> dict:
    today = today or date.today()
    spot = float(md.sessions["GC"].last) if "GC" in md.sessions else 2400.0
    bill = float(yl["bill3m"].dropna().iloc[-1]) if "bill3m" in yl and yl["bill3m"].notna().any() else 4.2

    def sim(k, y, m):
        return spot * (1 + (bill / 100) * (k * 2 + 1) / 12)

    def _build():
        months = active_months(today)
        st = cm.strip("GC", "CMX", months, last_trade_date, today, md.settings.live, sim)
        v = st.pop("valid")
        for r in st["contracts"]:
            fn = first_notice(r["year"], r["month"])
            r["first_notice"] = fn.isoformat()
            r["days_to_fnd"] = (fn - today).days
        carry = []
        for a, b in zip(v, v[1:]):
            days = (date.fromisoformat(b["last_trade"]) - date.fromisoformat(a["last_trade"])).days
            if days > 0:
                carry.append({"from": a["code"], "to": b["code"], "spread": round(b["last"] - a["last"], 1),
                              "implied_rate_pct": round(100 * ((b["last"] / a["last"]) ** (365 / days) - 1), 2)})
        tradeable = [r for r in st["contracts"] if r["last"] and r["days_to_fnd"] > 3]
        imp = float(np.median([c["implied_rate_pct"] for c in carry[:4]])) if carry else None
        st["summary"] = {"active": tradeable[0]["code"] if tradeable else None,
                         "active_fnd": tradeable[0]["first_notice"] if tradeable else None,
                         "implied_rate_pct": round(imp, 2) if imp is not None else None, "bill3m_pct": round(bill, 2),
                         "lease_proxy_pct": round(bill - imp, 2) if imp is not None else None}
        st["carry"] = carry
        st["asof"] = today.isoformat()
        return st
    return cm.memo(("gold_curve", md.settings.data_mode, today.isoformat()), 600, _build)


def flows(px: pd.DataFrame) -> dict:
    """GLD flow proxy: dollar volume on up days minus down days (20-day sum), vs its 1-year typical size.
    It is a proxy only: true ETF flows come from changes in shares outstanding / tonnes held."""
    d = px[["GLD", "GLD_vol"]].dropna()
    if len(d) < 60:
        return {"available": False}
    dv = d["GLD"] * d["GLD_vol"] / 1e6
    sign = np.sign(d["GLD"].diff()).fillna(0)
    pressure = (sign * dv).rolling(20).sum()
    z = (pressure - pressure.rolling(250, min_periods=60).mean()) / pressure.rolling(250, min_periods=60).std()
    return {"available": True, "pressure_20d_musd": round(float(pressure.iloc[-1]), 0), "z": round(float(z.iloc[-1]), 2) if pd.notna(z.iloc[-1]) else None,
            "dollar_volume_20d_avg_musd": round(float(dv.tail(20).mean()), 0), "dollar_volume_1y_avg_musd": round(float(dv.tail(250).mean()), 0),
            "series": cm.series_out(pressure.dropna(), 260, 0)}


def cot(md) -> dict:
    from ..signals import fundamental
    df = md.cot.get("GC")
    if df is None or not len(df):
        return {"available": False}
    last = df.iloc[-1]
    idx = fundamental.cot_index(df.mm_net, 156)
    return {"available": True, "source": md.sources.get("GC", {}).get("cot", "SIM"), "date": str(pd.Timestamp(last.date).date()),
            "mm_net": int(last.mm_net), "mm_chg": int(last.mm_net - df.mm_net.iloc[-2]) if len(df) > 1 else None,
            "mm_index_3y": idx, "pm_net": int(last.pm_net), "oi": int(last.open_interest),
            "series": {"dates": [str(pd.Timestamp(x).date()) for x in df.date.tail(156)], "values": [int(v) for v in df.mm_net.tail(156)]},
            "reading": ("Managed money is near its most long of the last 3 years: crowded, vulnerable to liquidation." if idx is not None and idx >= 85 else
                        "Managed money is near its least long of the last 3 years: room to buy." if idx is not None and idx <= 15 else
                        "Positioning is mid-range.")}


def desk(md) -> dict:
    from ..daytrade import calendar as dcal
    from ..econ import fomc
    today = date.today()
    px, psrc = prices(md)
    yl, ysrc = yields(md)
    out = {"asof": today.isoformat(), "price_source": psrc, "yield_source": ysrc}
    ylast = yl.dropna(subset=["real10"]).iloc[-1]
    y20 = yl.dropna(subset=["real10"]).iloc[-21] if len(yl) > 21 else ylast
    out["rates"] = {"date": str(yl.dropna(subset=["real10"]).index[-1].date()), "real10": round(float(ylast["real10"]), 2),
                    "nominal10": round(float(ylast["nominal10"]), 2), "breakeven10": round(float(ylast["breakeven10"]), 2),
                    "bill3m": round(float(ylast["bill3m"]), 2) if pd.notna(ylast.get("bill3m")) else None,
                    "real10_chg20d_bp": round(100 * float(ylast["real10"] - y20["real10"]), 0),
                    "breakeven_chg20d_bp": round(100 * float(ylast["breakeven10"] - y20["breakeven10"]), 0)}
    out["market"] = {k: cm.stats_1y(px[k]) for k in ("GC", "DXY", "SI")}
    out["ratios"] = {"gold_silver": cm.stats_1y(px["GC"] / px["SI"]), "gold_oil": cm.stats_1y(px["GC"] / px["CL"])}
    out["ratios"]["gold_silver_series"] = cm.series_out(px["GC"] / px["SI"], 260, 2)
    for k, fn in (("drivers", lambda: drivers(px, yl)), ("curve", lambda: curve(md, yl, today)), ("flows", lambda: flows(px)), ("cot", lambda: cot(md))):
        try:
            out[k] = fn()
        except Exception as exc:  # noqa: BLE001
            log.warning("gold desk %s failed: %s", k, exc)
            out[k] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:
        daily = md.daily["GC"]
        out["seasonality"] = cm.seasonality(pd.Series(daily["close"].to_numpy(), index=pd.to_datetime(daily["date"])))
        out["seasonality"]["source"] = md.sources.get("GC", {}).get("prices", "SIM")
    except Exception as exc:  # noqa: BLE001
        out["seasonality"] = {"error": str(exc)[:160]}
    rows, fsrc = fomc.meetings(md.settings.cache_dir, md.settings.live)
    out["fomc"] = {"source": fsrc, "next": fomc.next_meeting(today, md.settings.cache_dir, md.settings.live),
                   "upcoming": [x for x in rows if x["date"] >= today.isoformat()][:8]}
    out["events"] = [{"date": (today + timedelta(days=i)).isoformat(), **e} for i in range(14) for e in dcal.events_for(today + timedelta(days=i))
                     if "GC" in e["markets"]]
    if "GC" in md.sessions:
        out["quote"] = md.quote("GC")
    return out
