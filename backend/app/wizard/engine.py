"""THE WIZARD: Markov regime-switching intraday strategy.

1. Regime observations per session (hourly bars), all known at that session's close:
     er    efficiency ratio |close - open| / sum |hourly moves|: 1 = one-way trend day, 0 = chop
     ac5   lag-1 autocorrelation of hourly returns over the last 5 sessions: > 0 moves continue, < 0 they reverse
     vol   log(session range / median range of the previous 60 sessions)
2. A 3-state Gaussian HMM per asset is refit at every month start on all earlier sessions (expanding window). States
   are labelled from their means: highest er + ac5 -> TREND, lowest -> MEAN-REVERSION, the other -> NEUTRAL.
3. For each session the forecast is P(state today) = P(state yesterday | data to yesterday) x A, the Markov step
   through the transition matrix. Filtered (one-sided) probabilities only: no look-ahead.
4. Playbooks: TREND -> breakout / momentum components, MEAN-REVERSION -> fade components, NEUTRAL -> the validated
   compressed-range breakout. Two versions are evaluated: the a-priori mapping above, and a learned mapping
   (walk-forward selection of component x forecast-regime cells, as in CHAMELEON).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..chameleon import engine as CE
from ..research import hourly as H
from .hmm import GaussianHMM

LABELS = ("TREND", "NEUTRAL", "MEAN-REVERSION")
PLAYBOOK = {"TREND": {"c1", "c2", "c4", "c6"}, "MEAN-REVERSION": {"c3", "c5"}, "NEUTRAL": {"core"}}


def observations(S: list[H.Session], mode: str = "fast") -> pd.DataFrame:
    """mode 'fast': the session's own behaviour. mode 'slow': 20-session averages (persistent, multi-week regimes):
    er = mean efficiency ratio, ac5 = 20-session hourly autocorrelation, vol = 20-session range vs 120-session median."""
    if mode == "slow":
        f = observations(S, "fast")
        rets = [np.diff(np.log(np.r_[s.o[0], s.c])) for s in S]
        ac20 = []
        for i in range(len(S)):
            w = np.concatenate(rets[max(0, i - 19):i + 1])
            ac20.append(float(np.corrcoef(w[:-1], w[1:])[0, 1]) if len(w) > 10 and w[:-1].std() > 0 else 0.0)
        rng = pd.Series([s.h.max() - s.l.min() for s in S], index=f.index)
        out = pd.DataFrame({"er": f["er"].rolling(20, min_periods=10).mean(), "ac5": ac20,
                            "vol": np.log(rng.rolling(20, min_periods=10).mean() / rng.rolling(120, min_periods=40).median().shift(1))},
                           index=f.index)
        return out.dropna()
    rows = []
    rets: list[np.ndarray] = []
    rng = np.array([s.h.max() - s.l.min() for s in S])
    for i, s in enumerate(S):
        path = np.r_[s.o[0], s.c]
        moves = np.abs(np.diff(path)).sum()
        er = abs(s.c[-1] - s.o[0]) / moves if moves > 0 else 0.0
        r = np.diff(np.log(path))
        rets.append(r)
        w = np.concatenate(rets[-5:])
        ac = float(np.corrcoef(w[:-1], w[1:])[0, 1]) if len(w) > 6 and w[:-1].std() > 0 and w[1:].std() > 0 else 0.0
        past = rng[max(0, i - 60):i]
        vol = float(np.log(rng[i] / np.median(past))) if len(past) >= 20 and np.median(past) > 0 else 0.0
        rows.append({"date": str(s.date.date()), "er": er, "ac5": ac, "vol": vol})
    return pd.DataFrame(rows).set_index("date")


def _label(h: GaussianHMM) -> dict[int, str]:
    score = h.mu[:, 0] + h.mu[:, 1]                      # standardised er + ac5
    order = np.argsort(-score)
    return {int(order[0]): "TREND", int(order[-1]): "MEAN-REVERSION", **{int(j): "NEUTRAL" for j in order[1:-1]}}


def forecasts(obs: pd.DataFrame, start: str, k: int = 3, min_train: int = 120) -> pd.DataFrame:
    """Walk-forward regime forecast for every session from `start`: probabilities of TREND / NEUTRAL / MEAN-REVERSION
    for that session using only earlier sessions, plus the most likely label and the fitted transition persistence."""
    dates = list(obs.index)
    X_all = obs[["er", "ac5", "vol"]].to_numpy(float)
    out = []
    months = sorted({d[:7] for d in dates if d >= start})
    for m in months:
        m0 = m + "-01"
        n_train = sum(1 for d in dates if d < m0)
        if n_train < min_train:
            continue
        mu, sd = X_all[:n_train].mean(axis=0), X_all[:n_train].std(axis=0) + 1e-9
        Z = (X_all - mu) / sd
        h = GaussianHMM(k).fit(Z[:n_train])
        lab = _label(h)
        filt = h.filter(Z)                                   # row t uses observations up to t only
        for i, d in enumerate(dates):
            if d[:7] != m or d < start or i == 0:
                continue
            p = h.predict(filt[i - 1])                       # yesterday's filtered state -> today via the transition matrix
            probs = {L: 0.0 for L in LABELS}
            for j, L in lab.items():
                probs[L] += float(p[j])
            best = max(probs, key=probs.get)
            stay = float(np.diag(h.A)[[j for j, L in lab.items() if L == best][0]])
            out.append({"date": d, **{f"p_{L}": probs[L] for L in LABELS}, "regime": best, "persistence": stay})
    return pd.DataFrame(out).set_index("date") if out else pd.DataFrame()


def tag(cands: list[dict], fc: pd.DataFrame) -> list[dict]:
    out = []
    for t in cands:
        if t["date"] in fc.index:
            r = fc.loc[t["date"]]
            t = {**t, "regime": r["regime"], "p_regime": float(r[f"p_{r['regime']}"]),
                 "reg": {**t.get("reg", {}), "state": r["regime"]}}
            out.append(t)
    return out


def r_stats(tr: list[dict]) -> dict:
    return CE.r_stats(tr)


def apriori(tagged: list[dict], core: list[dict], min_p: float = 0.5) -> list[dict]:
    """A-priori regime switching: TREND -> breakout/momentum components, MEAN-REVERSION -> fade components,
    NEUTRAL (or an unsure forecast) -> the validated core trade. One trade per market per day, earliest trigger wins."""
    core_by = {(t["market"], t["date"]): t for t in core}
    by: dict[tuple, list[dict]] = {}
    regime_of: dict[tuple, str] = {}
    for t in tagged:
        key = (t["market"], t["date"])
        regime = t["regime"] if t["p_regime"] >= min_p else "NEUTRAL"
        regime_of[key] = regime
        if regime != "NEUTRAL" and t["comp"] in PLAYBOOK[regime]:
            by.setdefault(key, []).append(t)
    out = [min(v, key=lambda x: x["t_entry"]) for v in by.values()]
    out += [t for k, t in core_by.items() if regime_of.get(k) == "NEUTRAL"]
    return out
