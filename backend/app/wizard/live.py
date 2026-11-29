"""Live WIZARD state for one market (internal): overnight high/low, whether today qualifies, and the order levels."""
from __future__ import annotations

from datetime import datetime

import pandas as pd

from ..research.hourly import SESSIONS
from . import product


def state(md, sym: str, now_et: datetime) -> dict | None:
    from ..chameleon.engine import fomc_days
    from ..data import intraday
    if sym not in SESSIONS or now_et.date().isoformat() in fomc_days():
        return None
    from ..chameleon.core import is_live
    if not is_live(product.load_public()):
        return None                                           # paused until validated on 1-minute data
    guard = product.load_state().get(sym)
    if guard is not None and not guard.get("active", True):
        return None
    a, b = SESSIONS[sym]
    mins = now_et.hour * 60 + now_et.minute
    if not ((a + 1) * 60 <= mins < (b + 1) * 60 - 15):
        return None
    df, _ = intraday.bars(md, sym)
    if df is None or not len(df):
        return None
    today = pd.Timestamp(now_et.date())
    now = pd.Timestamp(now_et.replace(tzinfo=None))
    rth = df[(df.index.hour >= a) & (df.index.hour <= b) & (df.index.dayofweek < 5)]
    prev_days = sorted({d for d in rth.index.normalize() if d < today})
    if not prev_days:
        return None
    on = df[(df.index >= prev_days[-1] + pd.Timedelta(hours=b + 1)) & (df.index < today + pd.Timedelta(hours=a))]
    first = df[(df.index >= today + pd.Timedelta(hours=a)) & (df.index < today + pd.Timedelta(hours=a + 1))]
    if len(on) < 5 or not len(first):
        return None
    onh, onl = float(on["high"].max()), float(on["low"].min())
    if not (onl < float(first["close"].iloc[-1]) < onh):
        return None
    after = df[(df.index >= today + pd.Timedelta(hours=a + 1)) & (df.index < now)]
    if len(after) and (after["high"].max() > onh or after["low"].min() < onl):
        return None                                           # already triggered today
    end = datetime(now_et.year, now_et.month, now_et.day, b + 1, 0, tzinfo=now_et.tzinfo)
    pub = product.load_public() or {}
    return {"hi": onh, "lo": onl, "range": onh - onl, "stop_frac": product.PARAMS["stop_frac"], "tp_r": product.PARAMS["tp_r"],
            "expires_in": max(60, int((end - now_et).total_seconds())),
            "sizing": {f: v["recommended_risk_pct"] for f, v in (pub.get("firms") or {}).items()},
            "holdout": (pub.get("per_market") or {}).get(sym)}
