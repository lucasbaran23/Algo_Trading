"""CHAMELEON: the adaptive market playbook (one card per market, rebuilt every day).

Not a buy/sell signal. The research (docs/MARKET_STRATEGIES.md, docs/ML_STUDY.md, docs/EVENT_STUDY.md) found no rule that
beats micro costs reliably, but it did measure three things a trader can use:
  1. Regime: the daily trend (price vs the 20/50/200-day averages) was the most informative input of the ML study (a weak
     tilt, not an edge). Shown as context: trade with it, do not fight it.
  2. Noise: how far price normally swings in 5 / 15 / 30 minutes. A stop inside the typical 15-minute swing is mostly noise.
  3. Releases: the first minutes after CPI, payrolls, FOMC and the EIA reports move a large share of the day's range in a
     coin-flip direction. Lockout windows keep you flat through them.
Plus position size in the contracts you trade (micros; NG full size) for a stop and a risk budget.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
MICRO = {"ES": "MES", "NQ": "MNQ", "YM": "MYM", "GC": "MGC", "CL": "MCL"}
FULL = {"NG"}
RTH = {"ES": ("09:30", "16:00"), "NQ": ("09:30", "16:00"), "YM": ("09:30", "16:00"), "GC": ("08:20", "13:30"),
       "CL": ("09:00", "14:30"), "NG": ("09:00", "14:30")}
LOCKOUT = (5, 15)                     # flat from 5 minutes before to 15 minutes after a top-tier release
_CACHE: dict = {}
ET = ZoneInfo("America/New_York")


def _event_key(name: str) -> str | None:
    n = name.lower()
    if "cpi" in n and "pce" not in n:
        return "cpi"
    if "payroll" in n or "employment situation" in n:
        return "nfp"
    if n.startswith("fomc rate decision"):
        return "fomc"
    if "eia weekly petroleum" in n:
        return "eia_crude"
    if "eia natural gas storage" in n:
        return "eia_gas"
    return None


def research_events() -> dict:
    """Measured first-minutes behaviour per release (docs/EVENT_STUDY.md), keyed by event."""
    p = ROOT / "data" / "lab" / "events.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text()).get("descriptive", {})
    out = {}
    for k, v in d.items():
        key = k.split(" ")[0]
        x = v.get("5m", {})
        out[key] = {"market": k.split("(")[-1].rstrip(")"), "first5_move_x_range": x.get("median_first_move_x_daily_range"),
                    "continued_60m_pct": x.get("continued_60m_pct"), "events": x.get("events")}
    return out


def _rsi(c: np.ndarray, n: int = 14) -> float:
    d = np.diff(c)
    if len(d) < n:
        return float("nan")
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = up[:n].mean(), dn[:n].mean()
    for u, w in zip(up[n:], dn[n:]):
        au, ad = (au * (n - 1) + u) / n, (ad * (n - 1) + w) / n
    return float(100 - 100 / (1 + au / ad)) if ad > 0 else 100.0


def regime(daily: pd.DataFrame) -> dict:
    c = daily["close"].to_numpy(float)
    h, l = daily["high"].to_numpy(float), daily["low"].to_numpy(float)
    if len(c) < 60:
        return {"label": "Not enough history"}
    ma = {n: float(np.mean(c[-n:])) if len(c) >= n else float("nan") for n in (20, 50, 200)}
    last = float(c[-1])
    ret = np.diff(np.log(c))
    sd = float(np.std(ret[-20:]) * last)
    above = {n: (last > v) if np.isfinite(v) else None for n, v in ma.items()}
    slope = float((np.mean(c[-20:]) / np.mean(c[-25:-5]) - 1) * 100)
    if above[20] and above[50] and above.get(200) is not False and ma[20] > ma[50]:
        label, bias = "Uptrend", "Favour longs; do not fade strength"
    elif above[20] is False and above[50] is False and above.get(200) is not True and ma[20] < ma[50]:
        label, bias = "Downtrend", "Favour shorts; do not buy weakness blindly"
    else:
        label, bias = "Mixed / range", "No trend tilt: smaller size, quicker profits"
    tr = np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])
    atr = float(np.mean(tr[-20:]))
    vols = pd.Series(ret).rolling(20).std().dropna().to_numpy()
    vpct = float((vols[-251:-1] < vols[-1]).mean()) if len(vols) > 30 else 0.5
    return {"label": label, "bias": bias, "last": last, "ma": {str(k): round(v, 4) for k, v in ma.items()},
            "above": {str(k): v for k, v in above.items()}, "slope20_pct": round(slope, 2),
            "dist_ma20_sigma": round((last - ma[20]) / sd, 2) if sd > 0 else None, "rsi14": round(_rsi(c[-120:]), 1),
            "atr20": atr, "vol_pct": round(vpct, 2),
            "vol_state": "High volatility" if vpct >= 0.8 else "Calm" if vpct <= 0.2 else "Normal volatility"}


def noise(intraday: pd.DataFrame, sym: str, sessions: int = 20) -> dict:
    """Typical high-low swing inside 5/15/30-minute windows of the regular session, last `sessions` days (points)."""
    if intraday is None or not len(intraday):
        return {}
    df = intraday[["open", "high", "low", "close"]].copy()
    df.index = df.index - pd.Timedelta(minutes=1)                   # bar close -> bar start
    a, b = RTH[sym]
    t = df.index.strftime("%H:%M")
    df = df[(t >= a) & (t < b) & (df.index.dayofweek < 5)]
    days = sorted(set(df.index.normalize()))[-sessions:]
    df = df[df.index.normalize().isin(days)]
    out = {}
    for w in (5, 15, 30):
        r = df.resample(f"{w}min", label="left", closed="left").agg({"high": "max", "low": "min"}).dropna()
        rng = (r["high"] - r["low"]).to_numpy()
        if len(rng):
            out[f"m{w}_median"] = float(np.median(rng))
            out[f"m{w}_p80"] = float(np.percentile(rng, 80))
    out["sessions"] = len(days)
    return out


def contract(sym: str) -> dict:
    from .. import universe
    c = universe.get(sym)
    if sym in FULL:
        return {"name": f"{sym} (full size)", "point_value": c.point_value, "tick": c.tick_size, "fee_rt": 4.50}
    return {"name": MICRO[sym], "point_value": c.point_value / 10, "tick": c.tick_size, "fee_rt": 1.50}


def events_for(sym: str, now: datetime) -> list[dict]:
    from ..econ import calendar as EC
    stats = research_events()
    out = []
    for d in (now.date(), now.date() + timedelta(days=1)):
        for e in EC.events(d):
            mk = e.get("markets")
            if not (mk == "ALL" or sym in (mk or [])):
                continue
            key = _event_key(e["name"])
            if key is None or (key in ("eia_crude",) and sym != "CL") or (key == "eia_gas" and sym != "NG"):
                continue
            hh, mm = map(int, e["time"].split(":"))
            t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET)
            st = stats.get(key, {})
            out.append({"day": d.isoformat(), "time": e["time"], "name": e["name"], "key": key, "estimated": e.get("estimated", False),
                        "lockout_from": (t - timedelta(minutes=LOCKOUT[0])).strftime("%H:%M"),
                        "lockout_to": (t + timedelta(minutes=LOCKOUT[1])).strftime("%H:%M"),
                        "first5_move_x_range": st.get("first5_move_x_range"), "continued_60m_pct": st.get("continued_60m_pct"),
                        "measured_on": st.get("market"), "past_events": st.get("events")})
    return out


def card(md, sym: str, now: datetime | None = None) -> dict:
    from ..data import intraday
    now = now or datetime.now(ET)
    daily = md.daily[sym]
    rg = regime(daily)
    try:
        bars, src = intraday.bars(md, sym, sessions=25)
    except Exception:  # noqa: BLE001
        bars, src = None, "unavailable"
    nz = noise(bars, sym)
    ct = contract(sym)
    stop = nz.get("m15_p80")
    atr = rg.get("atr20")
    guide = []
    if rg.get("label") in ("Uptrend", "Downtrend"):
        guide.append(f"{rg['label']}: {rg['bias']}. (The daily trend was the most informative input in our ML study; a tilt, not an edge.)")
    else:
        guide.append("No clear daily trend: the research found no reliable intraday edge without one. Reduce size or wait.")
    if stop:
        guide.append(f"Stops tighter than about {stop:.4g} points (the typical 15-minute swing) are mostly noise.")
    if rg.get("vol_pct", 0.5) >= 0.8:
        guide.append("Volatility is in the top fifth of the last year: the same risk in dollars buys fewer contracts.")
    ev = events_for(sym, now)
    if ev:
        guide.append("Top-tier release ahead: be flat from 5 minutes before to 15 minutes after (see the lockouts).")
    return {"symbol": sym, "contract": ct, "regime": rg, "noise": nz, "noise_source": src, "suggested_min_stop": stop,
            "atr20_usd_per_contract": round(atr * ct["point_value"], 2) if atr else None, "events": ev, "guidance": guide}


def playbook(md) -> dict:
    hit = _CACHE.get("pb")
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    now = datetime.now(ET)
    cards = {}
    for m in MARKETS:
        try:
            cards[m] = card(md, m, now)
        except Exception as e:  # noqa: BLE001
            cards[m] = {"symbol": m, "error": str(e)}
    out = {"generated": now.strftime("%Y-%m-%d %H:%M ET"), "cards": cards, "lockout_minutes": {"before": LOCKOUT[0], "after": LOCKOUT[1]},
           "research": research_summary()}
    _CACHE["pb"] = (time.time(), out)
    return out


def research_summary() -> list[str]:
    return ["About 50,000 rule variants and an adaptive machine-learning model were tested on 7.4 years of 1-minute CME data "
            "(2019-2026) at micro costs: none beat costs reliably. CHAMELEON therefore gives context and risk limits, not trade calls.",
            "The daily trend (distance to the 20/50/200-day averages) carried the most information: a weak tilt worth respecting.",
            "In the first 5 minutes after CPI, ES moves about a fifth of its daily range, and the direction holds an hour later "
            "only about 4 times in 10: stops near the release are mostly paid to the market.",
            "Micro fees are about 3x a mini's per unit of exposure: fewer, larger-target trades lose less to costs."]
