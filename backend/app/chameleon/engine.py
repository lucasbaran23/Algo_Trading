"""CHAMELEON: adaptive, per-asset intraday signal. PROPRIETARY - nothing in this module is exposed through the API or UI;
customers only see the resulting orders and the aggregate backtest.

How it works (internal documentation)
  1. Component library (hourly bars, app.research.hourly), each with fixed, literature-default parameters:
       c1 opening-range breakout, stop = other side, target 1x range
       c2 opening-range breakout, stop = other side, target 2x range
       c3 wide-range fade: limit orders at the first-hour high/low back toward the middle (contraction after expansion)
       c4 intraday momentum: first-hour return predicts the last hour (Gao et al. 2018; Baltussen et al. 2021)
       c5 overnight gap fade toward the prior close (Lou, Polk & Skouras 2019)
       c6 noise-area momentum with band exit (Zarattini, Aziz & Barbon 2024)
  2. Regime of every trade, known before entry: first-hour width percentile (narrow / normal / wide), volatility regime
     (hourly range vs its trailing 120-session median), and whether the trade is with or against the 20-session trend.
  3. Walk-forward selection, per asset, re-done at every month start using ONLY earlier trades: each (component, regime)
     cell gets a shrunk score = sum(w*R) / (sum(w) + k), w = time decay; cells with score > theta are switched on for the
     month. On each day the asset takes at most one trade: the first active candidate to trigger (ties: higher score).
  4. Prop overlays (tested on the prop objective): daily stop after a loss of D x the per-trade risk, size scaled by the
     remaining drawdown cushion, size tilted by cell confidence.
The meta-settings (k, theta, decay, regime granularity, overlays) are chosen on the 2025 walk-forward period only; the
reported verdict is the holdout from the ORB study's split date onward.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..research import hourly as H

MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]


# ---------------------------------------------------------------------- extra component
def wrf(sp: H.Spec, S: list[H.Session], stop_frac: float = 0.5) -> list[dict]:
    """Wide-range fade: after the first hour, fade the first touch of its high or low back toward the middle."""
    out = []
    for s in S:
        f = s.feat
        if not f["ok"] or f["roll_like"]:
            continue
        hi, lo = s.h[0], s.l[0]
        R = hi - lo
        if R <= 0:
            continue
        mid = (hi + lo) / 2
        for j in range(1, len(s.c)):
            th, tl = s.h[j] >= hi, s.l[j] <= lo
            if th and tl:
                break
            if th or tl:
                side = -1 if th else 1
                lvl = hi if th else lo
                at_open = (s.o[j] - lvl) * side <= 0          # opened beyond the level: the limit fills at the open
                e = s.o[j] if at_open else lvl
                out.append(H.trade(sp, s, side, j, e, e - side * stop_frac * R, mid, at_open, stop_frac * R))
                break
    return out


COMPONENTS = {
    "c1": (H.orb, dict(stop_frac=1.0, tp_mult=1.0, filt="none")),
    "c2": (H.orb, dict(stop_frac=1.0, tp_mult=2.0, filt="none")),
    "c3": (wrf, dict(stop_frac=0.5)),
    "c4": (H.imom, dict(thr=0.5, sl=None, hold=1, trend=False)),
    "c5": (H.gapfade, dict(z=1.0, sl_mult=1.0, tp_mode="fill")),
    "c6": (H.noise, dict(mult=1.0, exit_mode="band", trend=False)),
}


# ---------------------------------------------------------------------- regimes
def regimes(S: list[H.Session]) -> dict[str, dict]:
    """date -> regime features known before the session's first trade."""
    atr = np.array([s.feat.get("atr_h", np.nan) if s.feat.get("ok") else np.nan for s in S])
    out = {}
    for i, s in enumerate(S):
        if not s.feat.get("ok"):
            continue
        past = atr[max(0, i - 120):i]
        past = past[np.isfinite(past)]
        vol_hi = bool(len(past) >= 30 and atr[i] > np.median(past))
        orp = s.feat["or_pct"]
        out[str(s.date.date())] = {"or": "N" if orp <= 0.33 else "W" if orp >= 0.67 else "M", "vol": "H" if vol_hi else "L",
                                   "trend": float(np.sign(s.feat["trend"]))}
    return out


GRANULARITY = {
    "comp": lambda t, r: (t["comp"],),
    "comp+or": lambda t, r: (t["comp"], r["or"]),
    "comp+or+vol": lambda t, r: (t["comp"], r["or"], r["vol"]),
    "comp+or+align": lambda t, r: (t["comp"], r["or"], "W" if t["side"] == r["trend"] else "A"),
}


_FOMC: set[str] = set()


def fomc_days() -> set[str]:
    """FOMC decision days (federalreserve.gov, cached; built-in list as fallback)."""
    if not _FOMC:
        from ..econ import fomc
        from ..config import Settings
        st = Settings()
        _FOMC.update(x["date"] for x in fomc.meetings(st.cache_dir, st.live)[0])
    return _FOMC


def candidates(sym: str, S: list[H.Session], skip_fomc: bool = True) -> list[dict]:
    """Every component trade for one market, tagged with its regime and R multiple. Day-trader rule: no trades on FOMC
    decision days (the 14:00 ET statement breaks the intraday structure; in-sample those days lost money)."""
    sp = H.spec(sym)
    reg = regimes(S)
    skip = fomc_days() if skip_fomc else set()
    a = H.SESSIONS[sym][0]
    out = []
    for cid, (fn, params) in COMPONENTS.items():
        for t in fn(sp, S, **params):
            r = reg.get(t["date"])
            if r is None or t["date"] in skip:
                continue
            t.update({"comp": cid, "market": sym, "R": t["pnl"] / t["risk"], "reg": r,
                      "t_entry": pd.Timestamp(t["date"]) + pd.Timedelta(hours=a + t["bar_in"]),
                      "t_exit": pd.Timestamp(t["date"]) + pd.Timedelta(hours=a + t["bar_out"] + 1)})
            out.append(t)
    return out


# ---------------------------------------------------------------------- walk-forward selection
def walk_forward(cands: list[dict], days: list[str], hp: dict, start: str) -> list[dict]:
    """Selected trades from `start` on. Each month's active cells use only trades that exited before the month began."""
    key = GRANULARITY[hp["gran"]]
    for t in cands:
        t["cell"] = key(t, t["reg"])
    dix = {d: i for i, d in enumerate(days)}
    by_day: dict[str, list[dict]] = {}
    for t in cands:
        by_day.setdefault(t["date"], []).append(t)
    hist = sorted(cands, key=lambda t: t["date"])
    sel = []
    months = sorted({d[:7] for d in days if d >= start})
    for m in months:
        m0 = m + "-01"
        train = [t for t in hist if t["date"] < m0]
        if not train:
            continue
        i_now = dix.get(next((d for d in days if d >= m0), days[-1]), len(days))
        cells: dict[tuple, list[float]] = {}
        for t in train:
            age = i_now - dix.get(t["date"], 0)
            w = 0.5 ** (age / hp["hl"]) if hp["hl"] else 1.0
            c = cells.setdefault(t["cell"], [0.0, 0.0, 0])
            c[0] += w * t["R"]
            c[1] += w
            c[2] += 1
        score = {c: v[0] / (v[1] + hp["k"]) for c, v in cells.items() if v[2] >= hp.get("min_n", 8)}
        active = {c: s for c, s in score.items() if s > hp["theta"]}
        for d in [d for d in days if d[:7] == m and d >= start]:
            opts = [t for t in by_day.get(d, []) if t["cell"] in active]
            if not opts:
                continue
            best = min(opts, key=lambda t: (t["t_entry"], -active[t["cell"]]))
            sel.append({**best, "score": active[best["cell"]]})
    return sel


def r_stats(tr: list[dict]) -> dict:
    r = np.array([t["R"] for t in tr], float)
    if len(r) < 3:
        return {"n": len(r)}
    sd = r.std(ddof=1)
    return {"n": len(r), "avg_r": round(float(r.mean()), 3), "t": round(float(r.mean() / (sd / math.sqrt(len(r)))), 2) if sd else 0.0,
            "pf": round(float(r[r > 0].sum() / -r[r <= 0].sum()), 2) if (r <= 0).any() else None, "win_pct": round(100 * float((r > 0).mean()), 1)}


# ---------------------------------------------------------------------- data for a full study
def load_all(cache_dir: Path) -> dict:
    data = {}
    for m in MARKETS:
        S = H.sessions(H.load_bars(m, cache_dir), m)
        data[m] = {"S": S, "days": [str(s.date.date()) for s in S], "cands": candidates(m, S),
                   "cut": str(S[int(len(S) * 0.6)].date.date())}
    return data


def run(data: dict, hp: dict, start: str) -> list[dict]:
    out = []
    for m, d in data.items():
        cs = [dict(t) for t in d["cands"]]
        out += walk_forward(cs, d["days"], hp, start)
    return out


HP_GRID = [dict(gran=g, k=k, theta=th, hl=hl) for g in GRANULARITY for k in (10, 30) for th in (0.0, 0.05, 0.10, 0.15) for hl in (None, 120)]
