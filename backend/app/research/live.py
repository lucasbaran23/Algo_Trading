"""Live state for the researched ORB narrow-range setup (see app.research.propsim and docs/PROP_BACKTEST.md).

Uses the intraday store (1-minute bars for recent days, 5-minute before) to rebuild exactly what the backtest saw on
hourly bars: today's first session hour high/low, and where its width ranks among the previous 20 sessions.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from .hourly import SESSIONS
from .propsim import CONFIGS

REPORT = Path(__file__).resolve().parents[2] / "data" / "validation" / "prop_backtest.json"
_STATS: dict = {}


def backtest_stats(sym: str) -> dict | None:
    """Out-of-sample stats for this market from the last study run (cached in memory)."""
    if "d" not in _STATS:
        try:
            _STATS["d"] = json.loads(REPORT.read_text())
        except Exception:  # noqa: BLE001
            _STATS["d"] = {}
    return (_STATS["d"].get("per_market") or {}).get(sym)


def orb_nr_state(md, sym: str, now_et: datetime) -> dict | None:
    if sym not in CONFIGS:
        return None
    from ..data import intraday
    a, b = SESSIONS[sym]
    mins = now_et.hour * 60 + now_et.minute
    if not ((a + 1) * 60 <= mins < (b + 1) * 60 - 15):        # after the first hour, until 15 min before the last bar ends
        return None
    df, src = intraday.bars(md, sym)
    if df is None or not len(df):
        return None
    first = df[(df.index.hour == a) & (df.index.dayofweek < 5)]
    if not len(first):
        return None
    g = first.groupby(first.index.normalize())
    rng = pd.DataFrame({"h": g["high"].max(), "l": g["low"].min(), "o": g["open"].first(), "n": g.size()})
    today = pd.Timestamp(now_et.date())
    if today not in rng.index:
        return None
    t = rng.loc[today]
    width = (rng["h"] - rng["l"]) / rng["o"]
    past = width[width.index < today].tail(20)
    if len(past) < 10:
        return None
    pct = float((past < width.loc[today]).mean())
    cfg = CONFIGS[sym]
    now_naive = pd.Timestamp(now_et.replace(tzinfo=None))
    after = df[(df.index >= today + pd.Timedelta(hours=a + 1)) & (df.index < min(now_naive, today + pd.Timedelta(hours=b + 1)))]
    broken = bool(len(after) and (after["high"].max() > t.h or after["low"].min() < t.l))
    end = datetime(now_et.year, now_et.month, now_et.day, b + 1, 0, tzinfo=now_et.tzinfo)
    return {"hi": float(t.h), "lo": float(t.l), "range": float(t.h - t.l), "pct": round(pct, 2), "nr": cfg["nr"],
            "qualifies": pct <= cfg["nr"], "already_broken": broken, "tp_mult": cfg["tp_mult"], "stop_frac": cfg["stop_frac"],
            "expires_in": max(60, int((end - now_et).total_seconds())), "source": src, "stats": backtest_stats(sym)}
