"""Day-trading lab data: continuous 24h hourly bars per market with, for every regular session, the context a day
trader uses - prior-day high/low/close, overnight high/low, prior-day value area (POC/VAH/VAL), RSI on the continuous
series, daily volatility. Everything attached to a session is known before or during that session, never after."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..research import hourly as H


@dataclass
class Day:
    sym: str
    date: str
    pos: np.ndarray            # positions of this session's RTH bars in the continuous series
    ctx: dict = field(default_factory=dict)


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    a = 1.0 / n
    au, ad = np.zeros_like(c), np.zeros_like(c)
    for i in range(1, len(c)):
        au[i] = au[i - 1] + a * (up[i] - au[i - 1])
        ad[i] = ad[i - 1] + a * (dn[i] - ad[i - 1])
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-12, ad))


def value_area(o, h, l, c, v, share: float = 0.70, bins: int = 40) -> tuple[float, float, float]:
    """Volume-at-price approximated from hourly bars (each bar's volume spread evenly over its range)."""
    lo, hi = float(l.min()), float(h.max())
    if hi <= lo:
        return lo, lo, lo
    edges = np.linspace(lo, hi, bins + 1)
    mids = (edges[:-1] + edges[1:]) / 2
    vol = np.zeros(bins)
    for bo, bh, bl, bv in zip(o, h, l, v):
        m = (mids >= bl) & (mids <= bh)
        if m.any():
            vol[m] += (bv if bv and bv > 0 else 1.0) / m.sum()
    poc = int(vol.argmax())
    a = b = poc
    tot, need = vol[poc], share * vol.sum()
    while tot < need and (a > 0 or b < bins - 1):
        up = vol[b + 1] if b < bins - 1 else -1
        dn = vol[a - 1] if a > 0 else -1
        if up >= dn:
            b += 1
            tot += vol[b]
        else:
            a -= 1
            tot += vol[a]
    return float(mids[poc]), float(edges[b + 1]), float(edges[a])


def build(sym: str, cache_dir: Path, lookback: int = 20) -> tuple[pd.DataFrame, list[Day]]:
    g = H.load_bars(sym, cache_dir).copy()
    g = g[g.index.dayofweek < 6]
    g["rsi"] = rsi(g["c"].to_numpy(float))
    rng = (g["h"] - g["l"]).to_numpy(float)
    g["atr_h"] = pd.Series(rng, index=g.index).rolling(120, min_periods=40).mean().shift(1).to_numpy()
    a, b = H.SESSIONS[sym]
    hours = g.index.hour.to_numpy()
    dates = g.index.normalize()
    days: list[Day] = []
    prev = None
    closes: list[float] = []
    ranges: list[float] = []
    orw: list[float] = []
    pos_all = np.arange(len(g))
    for d in sorted(set(dates[(hours >= a) & (hours <= b) & (g.index.dayofweek.to_numpy() < 5)])):
        m = (dates == d) & (hours >= a) & (hours <= b)
        pos = pos_all[m]
        if len(pos) != b - a + 1 or (hours[pos] != np.arange(a, b + 1)).any():
            prev = None
            continue
        s = g.iloc[pos]
        if prev is not None and len(closes) >= lookback:
            on = g[(g.index > g.index[prev["pos"][-1]]) & (g.index < g.index[pos[0]])]
            rets = np.diff(np.log(closes[-(lookback + 1):]))
            ctx = {"pdh": prev["h"], "pdl": prev["l"], "pdc": prev["c"], "poc": prev["poc"], "vah": prev["vah"], "val": prev["val"],
                   "onh": float(on["h"].max()) if len(on) else np.nan, "onl": float(on["l"].min()) if len(on) else np.nan,
                   "sd_d": float(np.std(rets) * prev["c"]), "atr_d": float(np.mean(ranges[-lookback:])),
                   "atr_h": float(g["atr_h"].iloc[pos[0]]) if np.isfinite(g["atr_h"].iloc[pos[0]]) else float(np.mean(ranges[-lookback:]) / 4),
                   "or_pct": float((np.array(orw[-lookback:]) < (s["h"].iloc[0] - s["l"].iloc[0]) / s["o"].iloc[0]).mean()),
                   "trend": float(np.sign(closes[-1] - closes[-lookback])),
                   "gap_z": float((s["o"].iloc[0] - prev["c"]) / (np.std(rets) * prev["c"] + 1e-12))}
            ctx["roll_like"] = abs(ctx["gap_z"]) > 6
            days.append(Day(sym, str(d.date()), pos, ctx))
        poc, vah, val = value_area(s["o"].to_numpy(), s["h"].to_numpy(), s["l"].to_numpy(), s["c"].to_numpy(), s["v"].to_numpy())
        prev = {"pos": pos, "h": float(s["h"].max()), "l": float(s["l"].min()), "c": float(s["c"].iloc[-1]), "poc": poc, "vah": vah, "val": val}
        closes.append(prev["c"])
        ranges.append(prev["h"] - prev["l"])
        orw.append(float((s["h"].iloc[0] - s["l"].iloc[0]) / s["o"].iloc[0]))
    return g, days
