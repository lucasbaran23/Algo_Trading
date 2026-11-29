"""YM vs ES vs NQ: how the three U.S. index futures move together and apart.

Daily statistics use the cash indices (Dow ^DJI, S&P 500 ^GSPC, Nasdaq-100 ^NDX) because continuous
futures jump at the quarterly roll; intraday statistics use the futures' own 5-minute bars.

  rolling correlation   20 / 60-day correlation of daily returns for each pair
  beta                  how much the Dow typically moves per 1% Nasdaq / S&P move
  divergence            how often the Dow and Nasdaq close in opposite directions, and lately vs the year
  conditional moves     what the Dow did on Nasdaq +/-1% days, and the Nasdaq on Dow +/-1% days
  rotation              Nasdaq minus Dow return: 20-day cumulative spread and its z-score (growth vs value)
  intraday              correlation of 5-minute futures returns, session by session
  volatility            VIX / VXN / VXD levels, 1-year percentiles and implied daily moves in index points
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..data import intraday

PAIRS = [("DJI", "NDX"), ("DJI", "SPX"), ("SPX", "NDX")]
LABEL = {"DJI": "Dow (YM)", "SPX": "S&P 500 (ES)", "NDX": "Nasdaq-100 (NQ)"}


def _rets(daily: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in ("DJI", "SPX", "NDX") if c in daily]
    return np.log(daily[cols]).diff().dropna()


def daily_stats(daily: pd.DataFrame) -> dict:
    r = _rets(daily)
    y = r.tail(250)
    out = {"days": len(y)}
    roll = {}
    for a, b in PAIRS:
        c20 = r[a].rolling(20).corr(r[b]).tail(250)
        c60 = r[a].rolling(60).corr(r[b]).tail(250)
        roll[f"{a}_{b}"] = {"c20": [round(float(v), 3) if np.isfinite(v) else None for v in c20],
                            "c60": [round(float(v), 3) if np.isfinite(v) else None for v in c60],
                            "now20": round(float(c20.iloc[-1]), 2), "now60": round(float(c60.iloc[-1]), 2),
                            "avg250": round(float(y[a].corr(y[b])), 2)}
    out["rolling"] = roll
    out["dates"] = [str(d.date()) for d in r.tail(250).index]

    def beta(a, b, n):
        z = r.tail(n)
        return round(float(np.cov(z[a], z[b])[0, 1] / z[b].var()), 2)
    out["beta"] = {"dow_per_nasdaq_60": beta("DJI", "NDX", 60), "dow_per_nasdaq_250": beta("DJI", "NDX", 250),
                   "dow_per_sp_60": beta("DJI", "SPX", 60), "nasdaq_per_sp_60": beta("NDX", "SPX", 60)}
    # divergence: sign table Dow vs Nasdaq (flat = within +/-0.1%)
    sgn = lambda s: np.where(s > 0.001, "up", np.where(s < -0.001, "down", "flat"))  # noqa: E731
    tab = pd.crosstab(pd.Series(sgn(y["DJI"]), name="dow"), pd.Series(sgn(y["NDX"]), name="nasdaq"))
    out["sign_table"] = {d: {n: int(tab.loc[d, n]) if d in tab.index and n in tab.columns else 0 for n in ("up", "flat", "down")}
                         for d in ("up", "flat", "down")}
    opp = lambda z: float(((z["DJI"] > 0.001) & (z["NDX"] < -0.001) | (z["DJI"] < -0.001) & (z["NDX"] > 0.001)).mean())  # noqa: E731
    out["opposite_pct"] = {"last_20": round(100 * opp(r.tail(20)), 0), "last_60": round(100 * opp(r.tail(60)), 0),
                           "last_250": round(100 * opp(y), 0)}

    def cond(lead, follow, thr):
        m = y[lead] >= thr if thr > 0 else y[lead] <= thr
        z = y.loc[m, follow]
        if len(z) < 3:
            return {"n": int(len(z))}
        return {"n": int(len(z)), "avg_pct": round(100 * float(z.mean()), 2), "up_pct": round(100 * float((z > 0).mean()), 0),
                "opposite_pct": round(100 * float((np.sign(z) == -np.sign(thr)).mean()), 0)}
    out["conditional"] = {"nasdaq_up_1": cond("NDX", "DJI", 0.01), "nasdaq_down_1": cond("NDX", "DJI", -0.01),
                          "dow_up_1": cond("DJI", "NDX", 0.01), "dow_down_1": cond("DJI", "NDX", -0.01)}
    # rotation: Nasdaq minus Dow
    spread = (r["NDX"] - r["DJI"])
    cum20 = spread.rolling(20).sum()
    z = (cum20 - cum20.tail(250).mean()) / cum20.tail(250).std()
    zn = float(z.iloc[-1])
    out["rotation"] = {"spread_20d_pct": round(100 * float(cum20.iloc[-1]), 2), "z": round(zn, 2),
                       "label": "TECH LEADING (Nasdaq over Dow)" if zn > 1 else "VALUE / DOW LEADING" if zn < -1 else "IN STEP",
                       "series": [round(100 * float(v), 2) if np.isfinite(v) else None for v in cum20.tail(250)]}
    # regression: typical Dow move for a given Nasdaq move (60 days)
    z60 = r.tail(60)
    b = float(np.cov(z60["DJI"], z60["NDX"])[0, 1] / z60["NDX"].var())
    a0 = float(z60["DJI"].mean() - b * z60["NDX"].mean())
    resid = float((z60["DJI"] - a0 - b * z60["NDX"]).std())
    out["dow_given_nasdaq"] = {"beta": round(b, 2), "resid_sd_pct": round(100 * resid, 2),
                               "table": [{"nasdaq_pct": x, "dow_pct": round(100 * (a0 + b * x / 100), 2)} for x in (-2, -1, -0.5, 0.5, 1, 2)]}
    return out


def today(intra: dict, daily: pd.DataFrame) -> dict | None:
    if not all(k in intra for k in ("DJI", "SPX", "NDX")):
        return None
    ch = {k: 100 * (intra[k]["last"] / intra[k]["prev_close"] - 1) for k in ("DJI", "SPX", "NDX")}
    s = {k: np.array(intra[k]["series"]) for k in ("DJI", "SPX", "NDX")}
    n = min(len(v) for v in s.values())
    corr = None
    if n > 12:
        rr = {k: np.diff(np.log(v[-n:])) for k, v in s.items()}
        corr = round(float(np.corrcoef(rr["DJI"], rr["NDX"])[0, 1]), 2)
    spread = ch["NDX"] - ch["DJI"]
    r = _rets(daily).tail(250)
    sd = float((r["NDX"] - r["DJI"]).std() * 100)
    return {"chg_pct": {k: round(v, 2) for k, v in ch.items()}, "nasdaq_minus_dow_pct": round(spread, 2),
            "spread_z": round(spread / sd, 2) if sd else None, "intraday_corr_5m": corr,
            "divergent": bool(np.sign(ch["DJI"]) != np.sign(ch["NDX"]) and min(abs(ch["DJI"]), abs(ch["NDX"])) > 0.1)}


def futures_intraday(md, sessions: int = 20) -> dict:
    """Per-session correlation of 5-minute returns between the futures (YM, ES, NQ)."""
    frames = {}
    src = None
    for sym in ("YM", "ES", "NQ"):
        df, src = intraday.bars(md, sym, sessions)
        c = df["close"].resample("5min").last()
        frames[sym] = c
    px = pd.DataFrame(frames).dropna()
    rets = np.log(px).diff().dropna()
    rets = rets[(rets.index.hour * 60 + rets.index.minute >= 9 * 60 + 35) & (rets.index.hour * 60 + rets.index.minute <= 16 * 60)]
    rows = []
    for day, g in rets.groupby(rets.index.normalize()):
        if len(g) < 30:
            continue
        rows.append({"date": str(day.date()), "ym_nq": round(float(g["YM"].corr(g["NQ"])), 2), "ym_es": round(float(g["YM"].corr(g["ES"])), 2),
                     "es_nq": round(float(g["ES"].corr(g["NQ"])), 2),
                     "ym_pct": round(100 * float(g["YM"].sum()), 2), "nq_pct": round(100 * float(g["NQ"].sum()), 2)})
    rows = rows[-sessions:]
    avg = lambda k: round(float(np.mean([x[k] for x in rows])), 2) if rows else None  # noqa: E731
    return {"source": src, "sessions": rows, "avg": {"ym_nq": avg("ym_nq"), "ym_es": avg("ym_es"), "es_nq": avg("es_nq")}}


def vol(daily: pd.DataFrame, intra: dict) -> dict:
    out = {}
    for v, idx in (("VIX", "SPX"), ("VXN", "NDX"), ("VXD", "DJI")):
        if v not in daily or idx not in daily:
            continue
        s = daily[v].dropna()
        last = float(intra.get(v, {}).get("last", s.iloc[-1]))
        lvl = float(intra.get(idx, {}).get("last", daily[idx].dropna().iloc[-1]))
        pct = round(100 * float((s.tail(250) < last).mean()), 0)
        rv = float(np.log(daily[idx]).diff().tail(20).std() * math.sqrt(252) * 100)
        out[v] = {"index": idx, "last": round(last, 2), "pct_1y": pct, "realised_20d": round(rv, 1),
                  "implied_day_move_pts": round(lvl * last / 100 / math.sqrt(252), 0),
                  "implied_day_move_pct": round(last / math.sqrt(252), 2), "series": [round(float(x), 2) for x in s.tail(250)]}
    if "VXN" in out and "VXD" in out:
        out["vxn_minus_vxd"] = round(out["VXN"]["last"] - out["VXD"]["last"], 2)
    return out
