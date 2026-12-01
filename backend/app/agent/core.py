"""Agentic Trader: an adaptive agent that reads each market's state before the session and decides which Signal Lab
strategies to arm, or to stand aside. It learns online from every strategy's results (simulated on real 1-minute bars,
after costs) and forgets old ones, so its choices follow the market as it changes.

PRE-REGISTERED (fixed 2026-11-30, before any walk-forward result was seen)
  Universe: the 8 Signal Lab templates with default settings on ES NQ YM GC CL NG (48 strategies), micro costs (NG full).
  State known at the session open (per market): volatility percentile, daily trend, opening gap, previous day's return,
  distance to the 20-day average, a data release before the open, a scheduled weekly report for this market today
  (EIA petroleum for CL, EIA natural gas storage for NG), the earnings-season window, and each strategy's recent form
  (average R of its last 20 and last 60 trades).
  Model: one ridge regression per strategy of its trade result (R after costs) on the state, with exponential forgetting
  (half-life 250 of that strategy's trades), lambda 10 (the intercept is not shrunk), updated after every session with
  that session's results, so a decision only ever uses earlier trades.
  Decision: a strategy is ARMED when it has at least 100 earlier trades and its predicted R minus 1 standard error is
  above 0. On each market the first armed strategy to fill trades (one trade per market per day); no armed strategy =
  stand aside.
  Walk-forward from 2021-01-01 (earlier sessions only train the models). Verdict scale as in the Signal Lab:
  none / weak (t < 2) / promising (2 <= t < 3) / strong (t >= 3 and positive in the most recent 30%).
Robustness variants (reported, never used to pick the shipped rule): z in {0, 0.5, 1, 2} x half-life in {125, 250, 500,
no forgetting}, and a no-context agent (intercept and recent form only).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

FEATURES = ["const", "vol", "trend", "gap", "prev_ret", "ma20", "release_pre_open", "report_today", "earnings", "form20", "form60"]
LABELS = {"vol": "volatility percentile", "trend": "daily trend", "gap": "opening gap", "prev_ret": "yesterday's move",
          "ma20": "distance to the 20-day average", "release_pre_open": "a release before the open",
          "report_today": "a scheduled weekly report today", "earnings": "earnings season", "form20": "its last 20 trades",
          "form60": "its last 60 trades", "const": "baseline"}
START = "2021-01-01"


@dataclass
class Rules:
    z: float = 1.0                 # armed when prediction - z * standard error > 0
    half_life: float | None = 250  # in the strategy's own trades; None = no forgetting
    lam: float = 10.0
    min_n: int = 100
    context: bool = True           # False: intercept and recent form only

    def key(self) -> str:
        return f"z={self.z} hl={self.half_life} lam={self.lam} min_n={self.min_n} ctx={self.context}"


PRIMARY = Rules()


# ---------------------------------------------------------------------- market state known at the open
def _clip(x, lo=-3.0, hi=3.0) -> float:
    return float(min(max(x, lo), hi)) if x is not None and np.isfinite(x) else 0.0


def _weekly_report(sym: str, day: str) -> bool:
    from ..econ import calendar as EC
    try:
        evs = EC.weekly(date.fromisoformat(day))
    except Exception:  # noqa: BLE001 - a calendar failure must not stop the agent
        return False
    return any(e["stars"] >= 3 and isinstance(e["markets"], list) and sym in e["markets"] for e in evs)


def context_table(sym: str, days: pd.DataFrame, rth_open: str) -> pd.DataFrame:
    """Per session: the state features (without the strategy's form) known at the session open."""
    rel = days["release_time"].fillna("").astype(str)
    out = pd.DataFrame(index=days.index)
    out["vol"] = (days["vol_pct"].fillna(0.5) - 0.5).astype(float)
    out["trend"] = days["trend"].fillna(0).astype(float)
    out["gap"] = [_clip(x) for x in days["gap_z"]]
    out["prev_ret"] = [_clip(x) for x in days["prev_ret"]]
    out["ma20"] = [_clip(x) for x in days["dist_ma20"]]
    out["release_pre_open"] = [float(any(t and t < rth_open for t in s.split(","))) for s in rel]   # only releases already out
    out["report_today"] = [float(_weekly_report(sym, d)) for d in days.index]
    out["earnings"] = days["earnings"].fillna(False).astype(float)
    return out


def state_view(row: pd.Series) -> dict:
    """The state in words and numbers for the screen."""
    v = float(row["vol"]) + 0.5
    return {"vol_pct": round(100 * v), "vol_regime": "low" if v < 1 / 3 else "high" if v > 2 / 3 else "normal",
            "trend": {1: "up", -1: "down", 0: "none"}[int(row["trend"])], "gap_sigma": round(float(row["gap"]), 2),
            "prev_ret_sigma": round(float(row["prev_ret"]), 2), "dist_ma20_sigma": round(float(row["ma20"]), 2),
            "release_pre_open": bool(row["release_pre_open"]), "report_today": bool(row["report_today"]),
            "earnings_window": bool(row["earnings"])}


# ---------------------------------------------------------------------- one strategy's online model
@dataclass
class ArmModel:
    k: int
    rules: Rules
    A: np.ndarray = None
    b: np.ndarray = None
    s2: float = 1.0
    n: int = 0
    hist: list = field(default_factory=list)       # past R, for the form features

    def __post_init__(self):
        self.A = np.zeros((self.k, self.k))
        self.b = np.zeros(self.k)
        self._pen = np.eye(self.k) * self.rules.lam
        self._pen[0, 0] = 1e-6                     # the intercept is not shrunk

    @property
    def delta(self) -> float:
        return 1.0 if not self.rules.half_life else 0.5 ** (1 / self.rules.half_life)

    def form(self) -> tuple[float, float]:
        h = self.hist
        f20 = float(np.mean(h[-20:])) if len(h) >= 5 else 0.0
        f60 = float(np.mean(h[-60:])) if len(h) >= 15 else 0.0
        return _clip(f20, -1, 1), _clip(f60, -1, 1)

    def predict(self, x: np.ndarray) -> tuple[float, float]:
        if self.n == 0:
            return 0.0, float("inf")
        M = np.linalg.inv(self.A + self._pen)
        beta = M @ self.b
        return float(x @ beta), float(math.sqrt(max(self.s2, 1e-9) * max(float(x @ M @ x), 0.0)))

    def coef(self) -> np.ndarray:
        return np.linalg.solve(self.A + self._pen, self.b) if self.n else np.zeros(self.k)

    def update(self, x: np.ndarray, y: float) -> None:
        if self.n:
            p, _ = self.predict(x)
            d = self.delta
            self.s2 = d * self.s2 + (1 - d) * (y - p) ** 2 if self.rules.half_life else (self.s2 * self.n + (y - p) ** 2) / (self.n + 1)
        else:
            self.s2 = max(y * y, 0.25)
        d = self.delta
        self.A = d * self.A + np.outer(x, x)
        self.b = d * self.b + x * y
        self.n += 1
        self.hist.append(y)


def features(ctx_row: pd.Series | None, form: tuple[float, float], rules: Rules) -> np.ndarray:
    if ctx_row is None or not rules.context:
        base = [0.0] * 8
    else:
        base = [float(ctx_row[c]) for c in FEATURES[1:9]]
    return np.array([1.0] + base + list(form))


# ---------------------------------------------------------------------- the walk-forward run
def walk_forward(trades: dict, ctx: dict, rules: Rules = PRIMARY, start: str = START, end: str | None = None,
                 keep_models: bool = False) -> dict:
    """trades: {(market, template): [{"d", "R", "Rg", "usd", "t"}, ...]} (one trade per strategy per day at most);
    ctx: {market: context_table}. Decisions for every session from `start` use only trades of earlier sessions."""
    k = len(FEATURES)
    models = {key: ArmModel(k, rules) for key in trades}
    by_day: dict = {}
    for key, tr in trades.items():
        for t in tr:
            by_day.setdefault(t["d"], {})[key] = t
    all_days = sorted(set().union(*[set(c.index) for c in ctx.values()]) | set(by_day))
    if end:
        all_days = [d for d in all_days if d <= end]
    arms_by_mkt: dict = {}
    for key in trades:
        arms_by_mkt.setdefault(key[0], []).append(key)
    taken, decisions, armed_count = [], [], {key: {} for key in trades}
    for d in all_days:
        today = by_day.get(d, {})
        xs = {}
        for key, m in models.items():
            c = ctx.get(key[0])
            row = c.loc[d] if c is not None and d in c.index else None
            xs[key] = features(row, m.form(), rules)
        if d >= start:
            for mkt, keys in arms_by_mkt.items():
                c = ctx.get(mkt)
                if c is None or d not in c.index:
                    continue
                armed = []
                for key in keys:
                    m = models[key]
                    if m.n < rules.min_n:
                        continue
                    p, se = m.predict(xs[key])
                    if p - rules.z * se > 0:
                        armed.append((key, p, se))
                        armed_count[key][d[:4]] = armed_count[key].get(d[:4], 0) + 1
                fills = [(today[key]["t"], -(p - rules.z * se), key, p, se) for key, p, se in armed if key in today]
                took = None
                if fills:
                    _, _, key, p, se = min(fills)
                    t = today[key]
                    took = {"d": d, "m": mkt, "s": key[1], "R": t["R"], "Rg": t["Rg"], "usd": t["usd"], "pred": round(p, 4), "se": round(se, 4),
                            "t": t["t"]}
                    taken.append(took)
                decisions.append({"d": d, "m": mkt, "armed": [(key[1], round(p, 4), round(se, 4)) for key, p, se in armed],
                                  "took": took["s"] if took else None})
        for key, t in today.items():                       # after the session: learn from every strategy's result
            models[key].update(xs[key], t["R"])
    out = {"rules": rules.key(), "taken": taken, "decisions": decisions, "armed_days": armed_count, "days": [d for d in all_days if d >= start]}
    if keep_models:
        out["models"] = models
    return out


def baseline_all(trades: dict, ctx: dict, start: str = START) -> list[dict]:
    """Every strategy armed every day: the first fill per market and day."""
    by: dict = {}
    for key, tr in trades.items():
        for t in tr:
            if t["d"] >= start and key[0] in ctx and t["d"] in ctx[key[0]].index:
                cur = by.get((t["d"], key[0]))
                if cur is None or t["t"] < cur[0]["t"]:
                    by[(t["d"], key[0])] = (t, key[1])
    return [{"d": d, "m": m, "s": s, "R": t["R"], "Rg": t["Rg"], "usd": t["usd"], "t": t["t"]} for (d, m), (t, s) in sorted(by.items())]


# ---------------------------------------------------------------------- scoring
def _t(x) -> float | None:
    x = np.asarray(x, float)
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))) if len(x) > 2 and x.std() > 0 else None


def score(taken: list[dict], days: list[str], key: str = "R") -> dict:
    if not taken:
        return {"n": 0, "avg_r": None, "t": None, "total_r": 0.0, "trade_days_pct": 0.0}
    R = np.array([t[key] for t in taken])
    by: dict = {}
    for t in taken:
        by[t["d"]] = by.get(t["d"], 0.0) + t[key]
    daily = np.array([by.get(d, 0.0) for d in days])
    cum = np.cumsum(daily)
    sd = daily.std(ddof=1) if len(daily) > 1 else 0
    return {"n": int(len(R)), "avg_r": round(float(R.mean()), 4), "t": round(_t(R) or 0, 2), "t_daily": round(float(daily.mean() / (sd / math.sqrt(len(daily)))), 2) if sd > 0 else None,
            "total_r": round(float(R.sum()), 1), "p_win": round(100 * float((R > 0).mean()), 1),
            "max_dd_r": round(float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max()), 1),
            "trade_days_pct": round(100 * len(by) / max(len(days), 1), 1)}


def verdict(full: dict, recent: dict) -> dict:
    if not full.get("n") or full["n"] < 30:
        return {"level": "insufficient", "text": "Fewer than 30 trades: no conclusion possible."}
    if (full.get("avg_r") or 0) <= 0 or (recent.get("avg_r") or 0) <= 0:
        return {"level": "none", "text": "No edge: the agent's trades lose after costs out of sample (since 2021, or in the most recent 30%)."}
    if (full.get("t") or 0) < 2:
        return {"level": "weak", "text": "Positive out of sample but t < 2: could be luck."}
    if (full.get("t") or 0) < 3:
        return {"level": "promising", "text": "t >= 2 out of sample and positive recently: confirm on the forward paper record."}
    return {"level": "strong", "text": "t >= 3 out of sample and positive recently. Still a backtest: confirm on the forward paper record."}
