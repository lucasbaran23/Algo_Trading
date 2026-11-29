"""Dow 30 analytics for YM traders.

The Dow is price-weighted: DJIA = sum(member prices) / divisor. So every $1 move in ANY member moves
the index by 1/divisor points (about 6 points), whatever the company's size. A 1% move in a $590 stock
is worth ~10x a 1% move in a $60 stock. That is why a few high-priced names (UNH, GS, MSFT, CAT, HD,
SHW, V, AMGN ...) dominate YM's day.

Here:
  divisor          sum of member closes / DJIA close, every day; a jump means a split or a membership
                   change the member list doesn't know about (flagged).
  weights          price / sum(prices); points per $1 and per 1% move for each member.
  contributions    today's Dow points from each member: (price - prior close) / divisor.
  risk share       each member's share of the Dow's daily variance (60-day covariance).
  correlation      60-day correlation of daily returns, ordered by sector.
  scenario         shocks to some members -> Dow points, directly and with the typical co-movement of the
                   other members (conditional mean of a multivariate normal fitted on 250 days).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import data as idd


def _members_frame(daily: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    mem = [m for m in idd.members() if m["ticker"] in daily.columns]
    px = daily[[m["ticker"] for m in mem]].dropna(how="all").ffill()
    return mem, px


def divisor_series(daily: pd.DataFrame) -> pd.Series:
    mem, px = _members_frame(daily)
    if "DJI" not in daily:
        return pd.Series(dtype=float)
    return (px.sum(axis=1) / daily["DJI"]).dropna()


def divisor_check(daily: pd.DataFrame, intra: dict | None = None) -> dict:
    """Is the member list right? (1) today's member moves should explain the Dow's move;
    (2) the implied divisor should have no lasting level shift (a shift = split or membership change;
    Yahoo history is split-adjusted, so a member split also shows up here, harmlessly)."""
    d = divisor_series(daily).tail(160)
    if len(d) < 30:
        return {"divisor": float(d.iloc[-1]) if len(d) else idd.SIM_DIVISOR, "stable": True, "shifts": []}
    shifts = []
    for i in range(10, len(d) - 10):
        before, after = d.iloc[i - 10:i].median(), d.iloc[i:i + 10].median()
        if abs(after / before - 1) > 0.003 and (not shifts or (d.index[i] - pd.Timestamp(shifts[-1]["date"])).days > 15):
            shifts.append({"date": str(d.index[i].date()), "change_pct": round(100 * float(after / before - 1), 2)})
    last = float(d.iloc[-1])
    out = {"divisor": round(last, 6), "points_per_dollar": round(1 / last, 4), "stable": not shifts, "shifts": shifts[-3:]}
    if intra and "DJI" in intra:
        mem = [m["ticker"] for m in idd.members() if m["ticker"] in intra]
        pts = sum((intra[t]["last"] - intra[t]["prev_close"]) for t in mem) / last
        actual = intra["DJI"]["last"] - intra["DJI"]["prev_close"]
        if abs(actual) > 20:
            out["explained_pct"] = round(100 * pts / actual, 0)
            out["explained_points"] = round(pts, 1)
            out["actual_points"] = round(actual, 1)
    ok = out.get("explained_pct") is None or 85 <= out["explained_pct"] <= 115
    out["note"] = ("Member list checks out." if ok else
                   "Today's member moves don't add up to the Dow's move: the member list may be out of date (backend/data/dow30.json).")
    return out


def weights(daily: pd.DataFrame, intra: dict) -> list[dict]:
    mem, px = _members_frame(daily)
    div = float(divisor_series(daily).iloc[-1]) if "DJI" in daily else idd.SIM_DIVISOR
    rets = np.log(px).diff().dropna()
    rv20 = rets.tail(20).std() * math.sqrt(252)
    rows, total = [], 0.0
    for m in mem:
        t = m["ticker"]
        q = intra.get(t) or {}
        last = q.get("last", float(px[t].iloc[-1]))
        prev = q.get("prev_close", float(px[t].iloc[-2]))
        total += last
        rows.append({"ticker": t, "name": m["name"], "sector": m["sector"], "price": round(last, 2), "prev_close": round(prev, 2),
                     "chg_pct": round(100 * (last / prev - 1), 2) if prev else None,
                     "points": round((last - prev) / div, 1), "pts_per_1pct": round(last * 0.01 / div, 2),
                     "rv20_pct": round(100 * float(rv20.get(t, np.nan)), 1),
                     "exp_day_move_pts": round(last * float(rv20.get(t, np.nan)) / math.sqrt(252) / div, 1)})
    for r in rows:
        r["weight_pct"] = round(100 * r["price"] / total, 2)
    rows.sort(key=lambda r: -r["weight_pct"])
    return rows


def risk_share(daily: pd.DataFrame, window: int = 60) -> list[dict]:
    mem, px = _members_frame(daily)
    rets = np.log(px).diff().dropna().tail(window)
    w = px.iloc[-1] / px.iloc[-1].sum()
    cov = rets.cov()
    port = cov.to_numpy() @ w.to_numpy()
    var = float(w.to_numpy() @ port)
    out = [{"ticker": t, "risk_pct": round(100 * float(w[t] * port[i] / var), 1), "weight_pct": round(100 * float(w[t]), 2)}
           for i, t in enumerate(cov.columns)]
    return sorted(out, key=lambda r: -r["risk_pct"])


def correlation(daily: pd.DataFrame, window: int = 60) -> dict:
    mem, px = _members_frame(daily)
    order = [m["ticker"] for m in sorted(mem, key=lambda m: (m["sector"], m["ticker"]))]
    rets = np.log(px[order]).diff().dropna().tail(window)
    c = rets.corr()
    dji = np.log(daily["DJI"]).diff().reindex(rets.index) if "DJI" in daily else None
    to_dow = {t: round(float(rets[t].corr(dji)), 2) for t in order} if dji is not None else {}
    avg = float((c.to_numpy().sum() - len(order)) / (len(order) ** 2 - len(order)))
    return {"tickers": order, "sectors": {m["ticker"]: m["sector"] for m in mem},
            "matrix": [[round(float(v), 2) for v in row] for row in c.to_numpy()], "to_dow": to_dow,
            "avg_pairwise": round(avg, 2), "window": window}


def scenario(daily: pd.DataFrame, shocks: dict[str, float], window: int = 250) -> dict:
    """shocks: {ticker: % move}. Dow points directly, and with the expected co-movement of the others."""
    mem, px = _members_frame(daily)
    div = float(divisor_series(daily).iloc[-1]) if "DJI" in daily else idd.SIM_DIVISOR
    last = px.iloc[-1]
    rets = np.log(px).diff().dropna().tail(window)
    shocks = {k.upper(): float(v) for k, v in shocks.items() if k.upper() in px.columns}
    if not shocks:
        return {"error": "no known tickers in the scenario"}
    s_idx = list(shocks)
    o_idx = [t for t in px.columns if t not in shocks]
    direct = sum(last[t] * shocks[t] / 100 for t in s_idx) / div
    cov = rets.cov()
    S = cov.loc[s_idx, s_idx].to_numpy()
    OS = cov.loc[o_idx, s_idx].to_numpy()
    x = np.array([math.log(1 + shocks[t] / 100) for t in s_idx])
    cond = OS @ np.linalg.solve(S + 1e-10 * np.eye(len(s_idx)), x)          # E[r_others | r_shocked]
    others = {t: float(math.expm1(v)) for t, v in zip(o_idx, cond)}
    spill = sum(last[t] * others[t] for t in o_idx) / div
    top = sorted(others.items(), key=lambda kv: -abs(last[kv[0]] * kv[1]))[:6]
    dji = float(daily["DJI"].dropna().iloc[-1]) if "DJI" in daily else float(last.sum() / div)
    return {"shocks": shocks, "direct_points": round(direct, 1), "co_movement_points": round(spill, 1),
            "total_points": round(direct + spill, 1), "dow_pct_direct": round(100 * direct / dji, 2),
            "dow_pct_total": round(100 * (direct + spill) / dji, 2), "ym_points_per_contract_usd": 5.0,
            "usd_per_ym_contract": round(5.0 * (direct + spill), 0), "usd_per_mym_contract": round(0.5 * (direct + spill), 0),
            "followers": [{"ticker": t, "move_pct": round(100 * v, 2), "points": round(last[t] * v / div, 1)} for t, v in top],
            "note": ("Direct = the price-weighted effect of your moves alone: use it for company-specific news (earnings, a downgrade). "
                     "With co-movement = what the other members typically did on days when these stocks moved like this (250-day covariance): "
                     "use it when the move is part of a broad market or sector swing. Averages, not forecasts.")}
