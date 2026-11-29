"""Run strategies through the simulator and score them (R multiples, per market and pooled)."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..research import hourly as H
from . import data as D, sim, strategies as ST

MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
GROUPS = {"Indices": ["ES", "NQ", "YM"], "Commodities": ["GC", "CL", "NG"]}
OCO = {"orb", "on_break", "sigma_pivot", "round_touch", "round_break"}
_DATA: dict = {}


def load(cache_dir: Path) -> dict:
    if "d" not in _DATA:
        _DATA["d"] = {m: D.build(m, cache_dir) for m in MARKETS}
    return _DATA["d"]


def trades(data: dict, family: str, params: dict, markets: list[str], mode: str = "ohlc") -> list[dict]:
    out = []
    for m in markets:
        g, days = data[m]
        sp = H.spec(m)
        orders = ST.FUNCS[family](g, days, sp.tick, **params)
        res = []
        for d, od in orders:
            t = sim.run(g, od, sp.tick, sp.pv, mode)
            if t:
                res.append((d, t))
        if family in OCO:                                      # one-cancels-other: keep the first fill of the day
            by: dict[str, list] = {}
            for d, t in res:
                by.setdefault(d.date, []).append((d, t))
            res = []
            for v in by.values():
                v.sort(key=lambda x: x[1]["e_bar"])
                tie = [x for x in v if x[1]["e_bar"] == v[0][1]["e_bar"]]
                if len(tie) > 1:                               # both sides filled in the same hour: never skip the day
                    res.append(_first_of_tie(g, tie, mode))    # (that would drop whipsaws with hindsight)
                else:
                    res.append(v[0])
        for d, t in res:
            t.update({"market": m, "date": d.date, "family": family, "R": t["pnl"] / t["risk"],
                      "t_entry": g.index[t["e_bar"]], "t_exit": g.index[t["x_bar"]] + pd.Timedelta(hours=1)})
            out.append(t)
    return out


def _first_of_tie(g: pd.DataFrame, tie: list, mode: str):
    """OCO orders both triggered inside one bar: the worse outcome in the worst-case mode; otherwise the order whose
    fill price the bar's path reaches first (up bar: open -> low -> high; down bar: open -> high -> low)."""
    if mode == "conservative":
        return min(tie, key=lambda x: x[1]["pnl"] / x[1]["risk"])
    j = tie[0][1]["e_bar"]
    o, c = float(g["o"].iloc[j]), float(g["c"].iloc[j])
    down_first = c >= o

    def key(x):
        px = x[1]["entry"]
        on_first_leg = (px <= o) == down_first
        return (0 if on_first_leg else 1, abs(px - o))
    return min(tie, key=key)


def rstats(tr: list[dict]) -> dict:
    r = np.array([t["R"] for t in tr], float)
    n = len(r)
    if n < 3:
        return {"n": n}
    sd = r.std(ddof=1)
    return {"n": n, "avg_r": round(float(r.mean()), 3), "t": round(float(r.mean() / (sd / math.sqrt(n))), 2) if sd else 0.0,
            "pf": round(float(r[r > 0].sum() / -r[r <= 0].sum()), 2) if (r <= 0).any() else None, "win_pct": round(100 * float((r > 0).mean()), 1)}


def split(tr: list[dict], cut: str) -> tuple[list[dict], list[dict]]:
    return [t for t in tr if t["date"] < cut], [t for t in tr if t["date"] >= cut]
