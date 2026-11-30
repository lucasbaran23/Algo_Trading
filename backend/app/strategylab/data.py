"""Market data for the Signal Lab: the real 1-minute history (Databento archive + live store), one context row per
session, and chart bars at any timeframe. Nothing here is simulated: if a market has no real history the lab refuses.

Per-session context (everything known before the session's first decision unless noted):
  open/high/low/close of the regular session, prior close, gap (points and in daily sigmas), daily sigma (20-session
  std of log returns, in points), average daily range (20 sessions), volatility percentile (1 year), daily trend
  (prior close vs the 20/50-day averages), overnight high/low, weekday,
  release day: a scheduled release minute (08:30, 10:00, 10:30, 14:00 New York) traded >= 4x its usual volume. This is
    a stand-in for the public economic calendar (known in advance), measured from the data instead of typed-in dates.
  earnings window: business days from the 10th to the 40th day after each quarter end (a calendar proxy for the
    mega-cap earnings season, clearly not company-specific).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
RTH = {"ES": ("09:30", "16:00"), "NQ": ("09:30", "16:00"), "YM": ("09:30", "16:00"),
       "CL": ("09:00", "14:30"), "NG": ("09:00", "14:30"), "GC": ("08:20", "13:30")}
RELEASE_MINUTES = {"ES": ("08:30", "10:00", "14:00"), "NQ": ("08:30", "10:00", "14:00"), "YM": ("08:30", "10:00", "14:00"),
                   "GC": ("08:30", "10:00", "14:00"), "CL": ("08:30", "10:30", "14:00"), "NG": ("08:30", "10:30")}
TIMEFRAMES = (1, 2, 3, 5, 15, 30, 60)
_MEM: dict = {}


@dataclass
class Market:
    sym: str
    m1: pd.DataFrame                     # 1-minute bars, bar-START timestamps (New York), columns o h l c v
    days: pd.DataFrame                   # one row per regular session (index = date string)
    src: str
    tf_cache: dict = field(default_factory=dict)


def _minutes(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def load_minutes(md, sym: str) -> tuple[pd.DataFrame, str]:
    from ..data import intraday
    df, src = intraday.bars(md, sym, sessions=5000)
    if "res" in df:
        df = df[df["res"] == 1]
    g = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"]})
    g.index = g.index - pd.Timedelta(minutes=1)                  # stored stamps are bar closes
    return g[~g.index.duplicated(keep="last")].sort_index(), src


def session_table(sym: str, m1: pd.DataFrame) -> pd.DataFrame:
    a, b = (_minutes(x) for x in RTH[sym])
    mins = m1.index.hour * 60 + m1.index.minute
    rth = m1[(mins >= a) & (mins < b) & (m1.index.dayofweek < 5)]
    key = rth.index.normalize()
    g = rth.groupby(key)
    ts = rth.index.to_series().groupby(key)
    d = pd.DataFrame({"o": g["o"].first(), "h": g["h"].max(), "l": g["l"].min(), "c": g["c"].last(), "v": g["v"].sum(),
                      "n": g["c"].size(), "t0": ts.first(), "t1": ts.last()})
    d = d[d["n"] >= 0.8 * (b - a)]                                # complete sessions only
    d.index = d.index.strftime("%Y-%m-%d")
    d["prev_c"] = d["c"].shift(1)
    d["prev_h"], d["prev_l"] = d["h"].shift(1), d["l"].shift(1)
    r = np.log(d["c"]).diff()
    d["sd"] = r.rolling(20, min_periods=15).std().shift(1)         # known before the session
    d["sigma_pts"] = d["sd"] * d["prev_c"]
    d["atr"] = (d["h"] - d["l"]).rolling(20, min_periods=15).mean().shift(1)
    d["vol_pct"] = d["sd"].rolling(250, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    d["ma20"] = d["c"].rolling(20).mean().shift(1)
    d["ma50"] = d["c"].rolling(50).mean().shift(1)
    d["trend"] = np.where((d["prev_c"] > d["ma20"]) & (d["ma20"] > d["ma50"]), 1,
                          np.where((d["prev_c"] < d["ma20"]) & (d["ma20"] < d["ma50"]), -1, 0))
    d["dist_ma20"] = (d["prev_c"] - d["ma20"]) / d["sigma_pts"]
    d["prev_ret"] = r.shift(1) / d["sd"]
    d["gap"] = d["o"] - d["prev_c"]
    d["gap_z"] = d["gap"] / d["sigma_pts"]
    # overnight range: from the previous session's end to this session's open
    on_h, on_l = [], []
    t1 = d["t1"].shift(1)
    for i, (k, row) in enumerate(d.iterrows()):
        if pd.isna(t1.iloc[i]):
            on_h.append(np.nan)
            on_l.append(np.nan)
            continue
        w = m1.loc[t1.iloc[i] + pd.Timedelta(minutes=1):row["t0"] - pd.Timedelta(minutes=1)]
        on_h.append(float(w["h"].max()) if len(w) else np.nan)
        on_l.append(float(w["l"].min()) if len(w) else np.nan)
    d["on_h"], d["on_l"] = on_h, on_l
    # release days: release-minute volume spike vs the same minute on the previous 20 sessions
    rel = np.zeros(len(d), bool)
    rel_t = [""] * len(d)
    for t in RELEASE_MINUTES[sym]:
        hh, mm = map(int, t.split(":"))
        v = m1["v"][(m1.index.hour == hh) & (m1.index.minute == mm)]
        v.index = v.index.strftime("%Y-%m-%d")
        v = v[~v.index.duplicated()].reindex(d.index)
        base = v.rolling(20, min_periods=10).median().shift(1)
        hit = (v >= 4 * base).fillna(False).to_numpy()
        for i in np.where(hit)[0]:
            rel_t[i] = ",".join(x for x in (rel_t[i], t) if x)       # every release minute of the day, e.g. "08:30,10:00"
        rel |= hit
    d["release"] = rel
    d["release_time"] = rel_t
    dt = pd.to_datetime(d.index)
    q_end = (dt - pd.offsets.QuarterBegin(startingMonth=1)).normalize() - pd.Timedelta(days=1)
    since = (dt - q_end).days
    d["earnings"] = (since >= 10) & (since <= 40)
    d["weekday"] = dt.dayofweek
    return d


def market(md, sym: str) -> Market:
    hit = _MEM.get(sym)
    if hit and time.time() - hit[0] < 6 * 3600:                    # years of history: reload a few times a day at most
        return hit[1]
    m1, src = load_minutes(md, sym)
    if src == "SIM" or not len(m1):
        raise ValueError(f"No real intraday history for {sym}: the Signal Lab only backtests real data.")
    mk = Market(sym, m1, session_table(sym, m1), src)
    mk.md, mk.refreshed = md, time.time()
    _MEM[sym] = (time.time(), mk)
    return mk


def refresh_recent(mk: Market, min_age: float = 60) -> None:
    """Append the latest live bars (today's session) without reloading the years of history."""
    if time.time() - getattr(mk, "refreshed", 0) < min_age:
        return
    from ..data import intraday
    df, _ = intraday.bars(mk.md, mk.sym, sessions=3)
    if "res" in df:
        df = df[df["res"] == 1]
    g = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"]})
    g.index = g.index - pd.Timedelta(minutes=1)
    m1 = pd.concat([mk.m1, g])
    mk.m1 = m1[~m1.index.duplicated(keep="last")].sort_index()
    mk.tf_cache.clear()
    mk.refreshed = time.time()


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    a = 1.0 / n
    au = pd.Series(up).ewm(alpha=a, adjust=False).mean().to_numpy()
    ad = pd.Series(dn).ewm(alpha=a, adjust=False).mean().to_numpy()
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-12, ad))


def bars(mk: Market, tf: int) -> tuple[pd.DataFrame, dict]:
    """Chart bars of `tf` minutes for the regular session, with indicators, and {date: array of row positions}."""
    if tf in mk.tf_cache:
        return mk.tf_cache[tf]
    a, b = (_minutes(x) for x in RTH[mk.sym])
    m = mk.m1
    mins = m.index.hour * 60 + m.index.minute
    rth = m[(mins >= a) & (mins < b) & (m.index.dayofweek < 5)]
    rth = rth[rth.index.strftime("%Y-%m-%d").isin(mk.days.index)]
    if tf == 1:
        g = rth.copy()
    else:
        # bins anchored at the session open so a 15-minute chart starts exactly at the open
        off = pd.Timedelta(minutes=a % tf) if tf < 60 else pd.Timedelta(minutes=a % 60)
        g = rth.resample(f"{tf}min", label="left", closed="left", offset=off).agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
    c = g["c"].to_numpy(float)
    g["rsi14"], g["rsi7"] = rsi(c, 14), rsi(c, 7)
    g["ema20"] = pd.Series(c).ewm(span=20, adjust=False).mean().to_numpy()
    g["ema50"] = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy()
    g["atr"] = (g["h"] - g["l"]).rolling(20, min_periods=5).mean().shift(1).bfill().to_numpy()
    date = g.index.strftime("%Y-%m-%d")
    g["date"] = date
    tp = (g["h"] + g["l"] + g["c"]) / 3
    v = g["v"].clip(lower=1)
    grp = pd.Series(date, index=g.index)
    cv = v.groupby(grp.values).cumsum()
    vw = (tp * v).groupby(grp.values).cumsum() / cv
    var = ((tp - vw) ** 2 * v).groupby(grp.values).cumsum() / cv
    g["vwap"], g["vwap_sd"] = vw.to_numpy(), np.sqrt(var.clip(lower=0)).to_numpy()
    pos = {}
    idx = np.arange(len(g))
    for d0, ix in pd.Series(idx).groupby(date):
        pos[d0] = ix.to_numpy()
    mk.tf_cache[tf] = (g, pos)
    return g, pos
