"""Systematic edge search around CHAMELEON (opening range) and WIZARD (overnight range), with data-snooping control.

    cd backend
    python -m app.lab.search            # writes data/lab/search.json and docs/EDGE_SEARCH.md (internal)

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Hypothesis space - every variant below counts as a trial in the snooping tests:
    level   or1 (first session hour) | or2 (first two hours) | on (overnight Globex range, price inside it after the first
            hour) | pd (prior session high/low, price inside it after the first hour)
    entry   stop   - stop orders at both levels, one cancels the other (the original CHAMELEON / WIZARD entry)
            close  - an hourly close beyond a level, market order at the next open (confirmation)
            fade   - a bar pokes beyond a level and closes back inside, market order the other way at the next open
            retest - an hourly close beyond a level, then a limit order back at the level
    window  early (signal within 3 bars of the level being set) | all (until the bar before the session's last)
    stop    struct (opposite level; fade: poke extreme + 0.1 ATR) | half (range midpoint; fade: extreme + 0.5 ATR)
            | atr1 | atr2 (1 or 2 average hourly ranges from the entry)
    target  r1 | r2 | r3 (R multiples) | proj (range width from the entry; fade: the opposite level) | none (session close)
    filter  none | trend / counter (20-session direction) | narrow / wide (range width vs its own previous 60-session
            median) | calm / turb (daily volatility below / above its 1-year median)
    scope   All six | Indices (ES NQ YM) | Commodities (GC CL NG) - one parameter set per scope
  Data: hourly bars from 2024-09-01, one trade per market per day, FOMC days skipped, lab costs and fills (app.lab.sim).
  Primary test: walk-forward of the whole selection procedure. Anchored; first selection after 200 sessions, re-selection
    every 60 sessions, using past data only: >= 120 trades, worst-case average R > 0, then the highest trade-level t
    under the OHLC fill model. If nothing qualifies, no trading in that period.
  'Edge found' requires every gate:
    G1 walk-forward out-of-sample trades: n >= 150, average R > 0, t >= 2.0, profit factor >= 1.15
    G2 the same out-of-sample trades under the strict worst-case fill model: average R > 0
    G3 Hansen (2005) SPA test over every trial, daily R, stationary bootstrap: p <= 0.05
    G4 probability of backtest overfitting (Bailey, Borwein, Lopez de Prado and Zhu 2017; CSCV, 16 blocks) < 0.5
    G5 at least 60% of walk-forward periods positive
  Added after the first run (2026-11-29), as diagnostics; the gates above are unchanged:
    the SPA test and PBO repeated on worst-case fills and on 'decidable' variants only (OHLC minus worst-case average R
    <= 0.02 per trade, i.e. results that do not depend on the order of prices inside an hourly bar), and a paired check
    of the top variants on 5-minute bars. Reason: in the first run the SPA test passed on variants whose stop sits inside
    one hourly bar, where hourly fills are known to be optimistic.
  Always reported: deflated Sharpe ratio (Bailey and Lopez de Prado 2014) of the full-sample best variant, the top
  full-sample variants (marked in-sample), and a prop replay of the walk-forward trades at every risk level next to a
  no-edge baseline (same trades with random signs).
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
from datetime import date
from multiprocessing import Pool
from pathlib import Path
from statistics import NormalDist

import numpy as np

from ..chameleon import engine as CE, prop as CP
from ..research import hourly as H, propsim as P
from . import data as D, evaluate as EV, sim

ROOT = Path(__file__).resolve().parents[2]
TRAIN_FROM = "2024-09-01"
LEVELS = ("or1", "or2", "on", "pd")
ENTRIES = ("stop", "close", "fade", "retest")
WINDOWS = ("early", "all")
STOPS = ("struct", "half", "atr1", "atr2")
TARGETS = ("r1", "r2", "r3", "proj", "none")
FILTERS = ("none", "trend", "counter", "narrow", "wide", "calm", "turb")
SCOPES = {"All six": list(EV.MARKETS), **{k: list(v) for k, v in EV.GROUPS.items()}}
BASES = list(itertools.product(LEVELS, ENTRIES, WINDOWS, STOPS, TARGETS))
MODES = ("ohlc", "conservative")
WF_FIRST, WF_STEP, MIN_TRADES, MIN_TRADES_SNOOP = 200, 60, 120, 60
GATES = {"n": 150, "t": 2.0, "pf": 1.15, "spa_p": 0.05, "pbo": 0.5, "pos_periods": 0.6}
N01 = NormalDist()


# ---------------------------------------------------------------------- orders
def _level(d, Hh, L, C, kind):
    p = d.pos
    if kind == "or1":
        return Hh[p[0]], L[p[0]], p[0] + 1
    if kind == "or2":
        return max(Hh[p[0]], Hh[p[1]]), min(L[p[0]], L[p[1]]), p[0] + 2
    hi, lo = (d.ctx["onh"], d.ctx["onl"]) if kind == "on" else (d.ctx["pdh"], d.ctx["pdl"])
    if not (np.isfinite(hi) and np.isfinite(lo) and lo < C[p[0]] < hi):
        return None
    return float(hi), float(lo), p[0] + 1


def signal(d, A, kind: str, entry: str, window: str, side: int) -> dict | None:
    """The entry for one side, using only bars up to the decision bar."""
    O, Hh, L, C = A
    lv = _level(d, Hh, L, C, kind)
    if lv is None:
        return None
    hi, lo, start = lv
    last = int(d.pos[-1])
    if hi - lo <= 0 or start >= last:
        return None
    wend = min(start + 2, last - 1) if window == "early" else last - 1
    if entry == "stop":
        return {"kind": "stop", "px": hi if side > 0 else lo, "start": start, "expiry": wend, "hi": hi, "lo": lo, "ext": None}
    for j in range(start, wend + 1):
        if entry in ("close", "retest"):
            hit = C[j] > hi if side > 0 else C[j] < lo
        else:                                                    # fade: long after a poke below, short after a poke above
            hit = (L[j] < lo and C[j] >= lo) if side > 0 else (Hh[j] > hi and C[j] <= hi)
        if not hit:
            continue
        ext = L[j] if side > 0 else Hh[j]
        if entry == "retest":
            if j + 1 > last - 1:
                return None
            return {"kind": "limit", "px": hi if side > 0 else lo, "start": j + 1, "expiry": last - 1, "hi": hi, "lo": lo, "ext": ext}
        return {"kind": "market", "px": float(O[j + 1]), "start": j + 1, "expiry": None, "hi": hi, "lo": lo, "ext": ext}
    return None


def order(sig: dict, entry: str, side: int, stop_m: str, tgt_m: str, atr: float, last: int) -> sim.Order | None:
    e, hi, lo = sig["px"], sig["hi"], sig["lo"]
    fade = entry == "fade"
    if stop_m in ("struct", "half"):
        if fade:
            stop = sig["ext"] - side * (0.1 if stop_m == "struct" else 0.5) * atr
        else:
            stop = (lo if side > 0 else hi) if stop_m == "struct" else (hi + lo) / 2
    else:
        stop = e - side * (1.0 if stop_m == "atr1" else 2.0) * atr
    if (e - stop) * side <= 0:
        return None
    if tgt_m == "none":
        tp = None
    elif tgt_m == "proj":
        tp = (hi if side > 0 else lo) if fade else e + side * (hi - lo)
    else:
        tp = e + side * int(tgt_m[1]) * abs(e - stop)
    if tp is not None and (tp - e) * side <= 0:
        return None
    return sim.Order(side, sig["kind"], e, sig["start"], last, stop, tp, "search", sig["expiry"])


def _usable(days, fd):
    return [d for d in days if d.date >= TRAIN_FROM and d.date not in fd and not d.ctx.get("roll_like")
            and d.ctx["atr_h"] > 0 and d.ctx["sd_d"] > 0]


def _tie_key(t, O, Hh, L, C):
    """Bar-path order of a fill inside its bar: lower = reached earlier (up bar: open -> low -> high)."""
    eb, px = t["e_bar"], t["entry"]
    first_leg = (px <= O[eb]) == (C[eb] >= O[eb])
    return (0.0 if first_leg else 1.0) + min(abs(px - O[eb]) / max(Hh[eb] - L[eb], 1e-12), 0.999)


# ---------------------------------------------------------------------- simulation (one worker per market)
def market_worker(args):
    m, cache_dir = args[0], args[1]
    g, days = D.build(m, Path(cache_dir)) if cache_dir else args[2]
    sp = H.spec(m)
    A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    days = _usable(days, CE.fomc_days())
    n, nb = len(days), len(BASES)
    R = np.full((nb, 2, 2, n), np.nan, np.float32)
    E = np.full((nb, 2, 2, n), -1, np.int32)
    TK = np.full((nb, 2, 2, n), np.nan, np.float32)
    width = {k: np.full(n, np.nan) for k in LEVELS}
    bidx = {b: i for i, b in enumerate(BASES)}
    for i, d in enumerate(days):
        atr, last = d.ctx["atr_h"], int(d.pos[-1])
        for kind in LEVELS:
            lv = _level(d, A[1], A[2], A[3], kind)
            if lv is not None and lv[0] > lv[1]:
                width[kind][i] = (lv[0] - lv[1]) / d.ctx["atr_d"]
        for kind, entry, window in itertools.product(LEVELS, ENTRIES, WINDOWS):
            for si, side in enumerate((1, -1)):
                sig = signal(d, A, kind, entry, window, side)
                if sig is None:
                    continue
                for stop_m, tgt_m in itertools.product(STOPS, TARGETS):
                    od = order(sig, entry, side, stop_m, tgt_m, atr, last)
                    if od is None:
                        continue
                    b = bidx[(kind, entry, window, stop_m, tgt_m)]
                    for mi, mode in enumerate(MODES):
                        t = sim.run_np(*A, od, sp.tick, sp.pv, mode)
                        if t:
                            R[b, si, mi, i] = t["pnl"] / t["risk"]
                            E[b, si, mi, i] = t["e_bar"]
                            TK[b, si, mi, i] = _tie_key(t, *A)
    meta = {"date": np.array([d.date for d in days]), "trend": np.array([d.ctx["trend"] for d in days]),
            "vol_pct": np.array([d.ctx.get("vol_pct", 0.5) for d in days]), "width": width}
    meta["wmed"] = {k: _prev_median(w, 60) for k, w in width.items()}
    return m, meta, R, E, TK


def _prev_median(w: np.ndarray, n: int, min_n: int = 20) -> np.ndarray:
    out = np.full(len(w), np.nan)
    for i in range(len(w)):
        past = w[:i][np.isfinite(w[:i])][-n:]
        if len(past) >= min_n:
            out[i] = np.median(past)
    return out


# ---------------------------------------------------------------------- assembling variants
class Book:
    """All simulated bases for all markets, and the per-variant combination (filter, OCO / first signal, scope).
    Subclasses (other bar sizes) override LEVELS_ / BASES_."""
    LEVELS_ = LEVELS
    BASES_ = BASES

    def __init__(self, results: list):
        results = sorted(results, key=lambda x: EV.MARKETS.index(x[0]))
        self.R = np.concatenate([r[2] for r in results], axis=3)
        self.E = np.concatenate([r[3] for r in results], axis=3)
        self.TK = np.concatenate([r[4] for r in results], axis=3)
        self.mkt = np.concatenate([[r[0]] * len(r[1]["date"]) for r in results])
        self.date = np.concatenate([r[1]["date"] for r in results])
        self.trend = np.concatenate([r[1]["trend"] for r in results])
        self.vol = np.concatenate([r[1]["vol_pct"] for r in results])
        self.width = {k: np.concatenate([r[1]["width"][k] for r in results]) for k in self.LEVELS_}
        self.wmed = {k: np.concatenate([r[1]["wmed"][k] for r in results]) for k in self.LEVELS_}
        self.dates = np.array(sorted(set(self.date)))
        self.di = np.searchsorted(self.dates, self.date)
        self.scope = {s: np.isin(self.mkt, m) for s, m in SCOPES.items()}
        self.variants = [(b, f, s) for b in range(len(self.BASES_)) for f in FILTERS for s in SCOPES]

    def name(self, v: tuple) -> str:
        lvl, ent, win, st, tg = self.BASES_[v[0]]
        return f"{lvl}/{ent}/{win}/stop={st}/tp={tg}/filter={v[1]} [{v[2]}]"

    def fmask(self, f: str, level: str, side: int) -> np.ndarray:
        if f == "none":
            return np.ones(len(self.mkt), bool)
        if f in ("trend", "counter"):
            want = side if f == "trend" else -side
            return np.sign(self.trend) == want
        if f in ("narrow", "wide"):
            w, med = self.width[level], self.wmed[level]
            ok = np.isfinite(w) & np.isfinite(med)
            return ok & ((w < med) if f == "narrow" else (w >= med))
        return (self.vol < 0.5) if f == "calm" else (self.vol >= 0.5)

    def combine(self, v: tuple, mi: int) -> tuple[np.ndarray, np.ndarray]:
        """(R per row with NaN where no trade, side per row) for variant v under fill model mi."""
        b, f, s = v
        lvl = self.BASES_[b][0]
        RL, RS = self.R[b, 0, mi], self.R[b, 1, mi]
        EL, ES = self.E[b, 0, mi], self.E[b, 1, mi]
        sc = self.scope[s]
        mL = np.isfinite(RL) & self.fmask(f, lvl, 1) & sc
        mS = np.isfinite(RS) & self.fmask(f, lvl, -1) & sc
        if mi == 0:
            tieL = self.TK[b, 0, 0] <= self.TK[b, 1, 0]
        else:
            tieL = RL <= RS                                     # worst case: the worse leg of a same-bar double trigger
        pickL = mL & (~mS | (EL < ES) | ((EL == ES) & tieL))
        pickS = mS & ~pickL
        r = np.where(pickL, RL, np.where(pickS, RS, np.nan))
        side = np.where(pickL, 1, np.where(pickS, -1, 0))
        return r, side

    def daily(self, r: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        ok = np.isfinite(r)
        n = len(self.dates)
        return (np.bincount(self.di[ok], r[ok], n), np.bincount(self.di[ok], minlength=n).astype(float),
                np.bincount(self.di[ok], r[ok] ** 2, n))


def name(v: tuple) -> str:
    lvl, ent, win, st, tg = BASES[v[0]]
    return f"{lvl}/{ent}/{win}/stop={st}/tp={tg}/filter={v[1]} [{v[2]}]"


# ---------------------------------------------------------------------- statistics
def tstats(r: np.ndarray) -> dict:
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 3:
        return {"n": n}
    sd = r.std(ddof=1)
    neg = -r[r <= 0].sum()
    return {"n": n, "avg_r": round(float(r.mean()), 4), "t": round(float(r.mean() / (sd / math.sqrt(n))), 2) if sd else 0.0,
            "pf": round(float(r[r > 0].sum() / neg), 3) if neg > 0 else None, "win_pct": round(100 * float((r > 0).mean()), 1)}


def stationary_counts(n: int, B: int, mean_block: float, rng) -> np.ndarray:
    """Politis-Romano stationary bootstrap, returned as how often each day is drawn (B x n)."""
    W = np.zeros((B, n), np.float32)
    p = 1.0 / mean_block
    for b in range(B):
        idx = np.empty(n, np.int64)
        idx[0] = rng.integers(n)
        jumps = rng.random(n) < p
        starts = rng.integers(n, size=n)
        for i in range(1, n):
            idx[i] = starts[i] if jumps[i] else (idx[i - 1] + 1) % n
        W[b] = np.bincount(idx, minlength=n)
    return W


def spa_test(X: np.ndarray, B: int = 1000, mean_block: float = 10.0, seed: int = 7) -> dict:
    """Hansen (2005) test of superior predictive ability against a zero benchmark. X = days x variants (daily R).
    Returns the consistent (SPA_c) p-value and White's reality-check p-value (SPA_u)."""
    n, K = X.shape
    rng = np.random.default_rng(seed)
    W = stationary_counts(n, B, mean_block, rng)
    mu = X.mean(0)
    M = (W @ X.astype(np.float32)) / n                           # bootstrap means, B x K
    omega = np.sqrt(n) * M.std(0)
    omega[omega <= 0] = np.inf
    T = max(float(np.max(np.sqrt(n) * mu / omega)), 0.0)
    A = np.sqrt(omega ** 2 / n * 2 * math.log(math.log(n)))
    out = {"T": round(T, 3), "variants": int(K), "days": int(n), "bootstrap": B}
    for lab, g in (("p_spa_c", np.where(mu >= -A, mu, 0.0)), ("p_reality_check", mu)):
        Z = np.sqrt(n) * (M - g) / omega
        Tb = np.maximum(Z.max(1), 0.0)
        out[lab] = round(float((Tb >= T).mean()), 4)
    return out


def pbo_cscv(X: np.ndarray, S: int = 16, chunk: int = 200) -> dict:
    """Probability of backtest overfitting via combinatorially symmetric cross-validation on daily Sharpe."""
    n, K = X.shape
    blocks = np.array_split(np.arange(n), S)
    Bs = np.stack([X[b].sum(0) for b in blocks])
    Bq = np.stack([(X[b] ** 2).sum(0) for b in blocks])
    Bn = np.array([len(b) for b in blocks], float)
    combos = np.array([c for c in itertools.combinations(range(S), S // 2)])
    lam = []
    for k in range(0, len(combos), chunk):
        C = np.zeros((len(combos[k:k + chunk]), S))
        for i, c in enumerate(combos[k:k + chunk]):
            C[i, c] = 1
        O_ = 1 - C
        def sr(Mask):
            nn = Mask @ Bn
            m = (Mask @ Bs) / nn[:, None]
            v = (Mask @ Bq) / nn[:, None] - m ** 2
            return m / np.sqrt(np.maximum(v, 1e-12))
        si, so = sr(C), sr(O_)
        best = si.argmax(1)
        oos_best = so[np.arange(len(best)), best]
        rank = (so < oos_best[:, None]).sum(1) + 0.5 * (so == oos_best[:, None]).sum(1)
        w = np.clip(rank / K, 1e-6, 1 - 1e-6)
        lam += list(np.log(w / (1 - w)))
    lam = np.array(lam)
    return {"pbo": round(float((lam <= 0).mean()), 3), "median_logit": round(float(np.median(lam)), 3), "splits": int(len(lam)), "blocks": S}


def deflated_sharpe(x: np.ndarray, sr_trials: np.ndarray) -> dict:
    """Bailey and Lopez de Prado (2014). x = daily returns of the chosen variant; sr_trials = daily Sharpe of every trial."""
    T = len(x)
    sd = x.std(ddof=1)
    sr = float(x.mean() / sd) if sd > 0 else 0.0
    z = (x - x.mean()) / sd if sd > 0 else x * 0
    skew, kurt = float((z ** 3).mean()), float((z ** 4).mean())
    N = len(sr_trials)
    g = 0.5772156649
    sr0 = float(np.std(sr_trials, ddof=1)) * ((1 - g) * N01.inv_cdf(1 - 1 / N) + g * N01.inv_cdf(1 - 1 / (N * math.e)))
    den = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    return {"daily_sharpe": round(sr, 4), "annual_sharpe": round(sr * math.sqrt(252), 2), "expected_max_sharpe_of_trials": round(sr0, 4),
            "dsr": round(N01.cdf((sr - sr0) * math.sqrt(T - 1) / den), 4), "trials": N}


# ---------------------------------------------------------------------- walk-forward of the selection procedure
def walk_forward(bk: Book, agg: dict) -> dict:
    """agg: per fill model, cumulative daily sums (S, N, Q) of every variant (days x variants)."""
    nd = len(bk.dates)
    steps, oos, oos_w, picks = [], [], [], []
    for c in range(WF_FIRST, nd, WF_STEP):
        S, N, Q = (a[c - 1] for a in agg["ohlc"])
        Sw, Nw = agg["conservative"][0][c - 1], agg["conservative"][1][c - 1]
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = S / N
            var = (Q - N * mean ** 2) / (N - 1)
            t = mean / np.sqrt(var / N)
            worst = Sw / Nw
        ok = (N >= MIN_TRADES) & np.isfinite(t) & (worst > 0)
        end = min(c + WF_STEP, nd)
        period = (str(bk.dates[c]), str(bk.dates[end - 1]))
        if not ok.any():
            steps.append({"period": period, "variant": None, "train": None})
            continue
        k = int(np.argmax(np.where(ok, t, -np.inf)))
        v = bk.variants[k]
        r, _ = bk.combine(v, 0)
        rw, _ = bk.combine(v, 1)
        sel = (bk.di >= c) & (bk.di < end)
        oos.append(r[sel])
        oos_w.append(rw[sel])
        picks.append((v, c, end))
        steps.append({"period": period, "variant": bk.name(v), "train": {"n": int(N[k]), "avg_r": round(float(mean[k]), 4), "t": round(float(t[k]), 2),
                                                                     "worst_avg_r": round(float(worst[k]), 4)},
                      "oos": tstats(r[sel]), "oos_worst": tstats(rw[sel])})
    allr = np.concatenate(oos) if oos else np.array([])
    allw = np.concatenate(oos_w) if oos_w else np.array([])
    pos = [s for s in steps if s.get("oos", {}).get("avg_r") is not None]
    return {"steps": steps, "oos": tstats(allr), "oos_worst": tstats(allw), "picks": picks,
            "periods_positive": round(sum(1 for s in pos if s["oos"]["avg_r"] > 0) / max(1, len(steps)), 2)}


# ---------------------------------------------------------------------- trade lists (for the prop replay)
def trades_for(data: dict, v: tuple, date_from: str, date_to: str, mode: str = "ohlc") -> list[dict]:
    """Re-simulate variant v with full trade records (same rules as the worker)."""
    lvl, ent, win, st, tg = BASES[v[0]]
    f, scope = v[1], v[2]
    fd = CE.fomc_days()
    out = []
    for m in SCOPES[scope]:
        g, days = data[m]
        sp = H.spec(m)
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        ud = _usable(days, fd)
        idx = {d.date: i for i, d in enumerate(ud)}
        w = np.full(len(ud), np.nan)
        for i, d in enumerate(ud):
            lv = _level(d, A[1], A[2], A[3], lvl)
            if lv is not None and lv[0] > lv[1]:
                w[i] = (lv[0] - lv[1]) / d.ctx["atr_d"]
        wmed = _prev_median(w, 60)
        for d in ud:
            if not (date_from <= d.date <= date_to):
                continue
            i = idx[d.date]
            cands = []
            for side in (1, -1):
                if f in ("trend", "counter") and np.sign(d.ctx["trend"]) != (side if f == "trend" else -side):
                    continue
                if f in ("narrow", "wide") and not (np.isfinite(w[i]) and np.isfinite(wmed[i]) and ((w[i] < wmed[i]) == (f == "narrow"))):
                    continue
                if f in ("calm", "turb") and ((d.ctx.get("vol_pct", 0.5) < 0.5) != (f == "calm")):
                    continue
                sig = signal(d, A, lvl, ent, win, side)
                od = order(sig, ent, side, st, tg, d.ctx["atr_h"], int(d.pos[-1])) if sig else None
                t = sim.run_np(*A, od, sp.tick, sp.pv, mode) if od else None
                if t:
                    t["tk"] = _tie_key(t, *A)
                    cands.append(t)
            if not cands:
                continue
            if len(cands) == 2 and cands[0]["e_bar"] == cands[1]["e_bar"]:
                t = min(cands, key=(lambda x: x["tk"]) if mode == "ohlc" else (lambda x: x["pnl"] / x["risk"]))
            else:
                t = min(cands, key=lambda x: x["e_bar"])
            gross = (t["exit"] - t["entry"]) * t["side"] * sp.pv
            t.update(market=m, date=d.date, R=t["pnl"] / t["risk"], score=1.0, gross=gross,
                     t_entry=g.index[t["e_bar"]], t_exit=g.index[t["x_bar"]] + np.timedelta64(1, "h"))
            out.append(t)
    return out


def audit_5m(md, data: dict, v: tuple) -> dict:
    """Paired check on the window with 5-minute bars: the same orders simulated on hourly and on 5-minute bars."""
    import pandas as pd
    from . import fivemin as F
    lvl, ent, win, st, tg = BASES[v[0]]
    f, scope = v[1], v[2]
    fd = CE.fomc_days()
    pairs = []
    for m in SCOPES[scope]:
        g, days = data[m]
        g5 = F.build(md, m)[0]
        first5 = g5.index[0].normalize() + pd.Timedelta(days=1)
        sp = H.spec(m)
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        A5 = tuple(g5[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        ud = _usable(days, fd)
        w = np.full(len(ud), np.nan)
        for i, d in enumerate(ud):
            lv = _level(d, A[1], A[2], A[3], lvl)
            if lv is not None and lv[0] > lv[1]:
                w[i] = (lv[0] - lv[1]) / d.ctx["atr_d"]
        wmed = _prev_median(w, 60)
        for i, d in enumerate(ud):
            if pd.Timestamp(d.date) < first5:
                continue
            ch, c5 = [], []
            for side in (1, -1):
                if f in ("trend", "counter") and np.sign(d.ctx["trend"]) != (side if f == "trend" else -side):
                    continue
                if f in ("narrow", "wide") and not (np.isfinite(w[i]) and np.isfinite(wmed[i]) and ((w[i] < wmed[i]) == (f == "narrow"))):
                    continue
                if f in ("calm", "turb") and ((d.ctx.get("vol_pct", 0.5) < 0.5) != (f == "calm")):
                    continue
                sg = signal(d, A, lvl, ent, win, side)
                od = order(sg, ent, side, st, tg, d.ctx["atr_h"], int(d.pos[-1])) if sg else None
                if not od:
                    continue
                t = sim.run_np(*A, od, sp.tick, sp.pv, "ohlc")
                if t:
                    t["tk"] = _tie_key(t, *A)
                    ch.append(t)
                i0 = g5.index.searchsorted(g.index[od.start])
                i1 = g5.index.searchsorted(g.index[od.end] + pd.Timedelta(hours=1)) - 1
                ex = None if od.expiry is None else int(g5.index.searchsorted(g.index[od.expiry] + pd.Timedelta(hours=1)) - 1)
                if i1 <= i0:
                    continue
                t5 = sim.run_np(*A5, sim.Order(od.side, od.kind, od.level, int(i0), int(i1), od.stop, od.tp, "audit", ex), sp.tick, sp.pv, "ohlc")
                if t5:
                    t5["tk"] = _tie_key(t5, *A5)
                    c5.append(t5)

            def pick(c):
                if not c:
                    return None
                if len(c) == 2 and c[0]["e_bar"] == c[1]["e_bar"]:
                    return min(c, key=lambda x: x["tk"])
                return min(c, key=lambda x: x["e_bar"])
            a, b = pick(ch), pick(c5)
            if a and b:
                pairs.append((a["pnl"] / a["risk"], b["pnl"] / b["risk"]))
    p = np.array(pairs)
    if len(p) < 5:
        return {"n": int(len(p))}
    dl = p[:, 0] - p[:, 1]
    return {"n": int(len(p)), "hourly": tstats(p[:, 0]), "five_min": tstats(p[:, 1]),
            "bias_r": round(float(dl.mean()), 4), "bias_t": round(float(dl.mean() / (dl.std(ddof=1) / math.sqrt(len(dl)))), 2) if dl.std() > 0 else 0.0}


def full_contract_view(trades: list[dict]) -> list[dict]:
    """Make the prop replay size these trades in WHOLE contracts (used for NG): the replay's 'micro' unit becomes one
    full contract and its 'full' unit ten contracts (pass cap_scale=0.1 so the contract limit stays right)."""
    return [dict(t, risk=t["risk"] * 10, pnl=t["pnl"] * 10, pnl_micro=t["pnl"], mfe=t["mfe"] * 10, gross=t["gross"] * 10) for t in trades]


def prop_frontier(trades: list[dict], days: list[str], seeds: int = 10, n_markets: int | None = None, cap_scale: float = 1.0) -> dict:
    """n_markets: markets sharing the firm's contract limit (default all six); cap_scale 0.1 with full_contract_view()."""
    out = {}
    rng = np.random.default_rng(3)
    base = []
    for _ in range(seeds):
        s = rng.choice([-1.0, 1.0], size=len(trades))
        base.append([dict(t, pnl=k * t["gross"] - (t["gross"] - t["pnl"]), pnl_micro=k * t["gross"] / 10 - (t["gross"] / 10 - t["pnl_micro"]))
                     for t, k in zip(trades, s)])
    for firm, plan in P.FIRMS:
        r = P.firm_rules(firm, plan)
        cap = r.max_contracts / (n_markets or len(EV.MARKETS)) * cap_scale
        rows = []
        for bp in (5, 7.5, 10, 12.5, 15, 20):
            ov = dict(base_pct=bp, daily_stop=None, cushion=None, conf=False)
            o = CP.outcomes(trades, r, days, ov, cap)
            b = [CP.outcomes(x, r, days, ov, cap) for x in base]
            rows.append({"risk_pct": bp, **{k: o[k] for k in ("pass_pct", "fail_pct", "open_pct", "median_days_to_pass")},
                         "no_edge_pass_pct": round(float(np.mean([x["pass_pct"] for x in b])), 1),
                         "no_edge_fail_pct": round(float(np.mean([x["fail_pct"] for x in b])), 1)})
        out[r.name] = rows
    return out


# ---------------------------------------------------------------------- driver
def run(cache_dir: Path, procs: int = 4, B: int = 1000) -> dict:
    with Pool(procs) as pool:
        res = pool.map(market_worker, [(m, str(cache_dir)) for m in EV.MARKETS])
    bk = Book(res)
    K, nd = len(bk.variants), len(bk.dates)
    agg = {}
    X = np.zeros((nd, K), np.float32)
    ntr = np.zeros(K)
    Xw = np.zeros((nd, K), np.float32)
    gap = np.full(K, np.nan)
    for mi, mode in enumerate(MODES):
        S = np.zeros((nd, K), np.float32)
        N = np.zeros((nd, K), np.float32)
        Q = np.zeros((nd, K), np.float32)
        for k, v in enumerate(bk.variants):
            r, _ = bk.combine(v, mi)
            S[:, k], N[:, k], Q[:, k] = bk.daily(r)
        if mode == "ohlc":
            X[:] = S
            ntr = N.sum(0)
        else:
            Xw[:] = S
            with np.errstate(invalid="ignore", divide="ignore"):
                gap = X.sum(0) / ntr - S.sum(0) / N.sum(0)
        agg[mode] = (np.cumsum(S, 0), np.cumsum(N, 0), np.cumsum(Q, 0))
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "gates": GATES, "variants": K, "days": nd,
           "from": str(bk.dates[0]), "to": str(bk.dates[-1]), "rows": int(len(bk.mkt))}
    wf = walk_forward(bk, agg)
    rep["walk_forward"] = {k: v for k, v in wf.items() if k != "picks"}
    keep = ntr >= MIN_TRADES_SNOOP
    Xk = X[:, keep]
    rep["spa"] = spa_test(Xk, B=B)
    rep["pbo"] = pbo_cscv(Xk)
    dec = keep & (gap <= 0.02)
    rep["diagnostics"] = {"spa_worst_case_fills": spa_test(Xw[:, keep], B=B), "decidable_variants": int(dec.sum()),
                          "spa_decidable": spa_test(X[:, dec], B=B), "pbo_decidable": pbo_cscv(X[:, dec])}
    sd = Xk.std(0, ddof=1)
    srs = np.where(sd > 0, Xk.mean(0) / np.where(sd > 0, sd, 1), 0)
    kb = int(np.argmax(srs))
    vb = [v for v, k in zip(bk.variants, keep) if k][kb]
    rep["full_sample_best"] = {"variant": name(vb), "trades": tstats(bk.combine(vb, 0)[0]), "worst_case": tstats(bk.combine(vb, 1)[0]),
                               "deflated_sharpe": deflated_sharpe(Xk[:, kb].astype(float), srs)}
    order_ = np.argsort(-srs)[:15]
    kv = [v for v, k in zip(bk.variants, keep) if k]
    rep["top_in_sample"] = [{"variant": name(kv[i]), "daily_sharpe": round(float(srs[i]), 4), "trades": tstats(bk.combine(kv[i], 0)[0]),
                             "worst_case": tstats(bk.combine(kv[i], 1)[0])} for i in order_]
    # prop replay of the walk-forward trades (trades re-simulated with full records)
    data = EV.load(cache_dir)
    try:
        from ..config import Settings
        from ..data.store import MarketData
        md = MarketData(Settings())
        md.load()
        checks = [kv[i] for i in order_[:3]] + [v for v, _, _ in wf["picks"]]
        seen, rows = set(), []
        for v in checks:
            if v in seen:
                continue
            seen.add(v)
            rows.append({"variant": name(v), **audit_5m(md, data, v)})
        rep["diagnostics"]["five_minute_audit"] = rows
    except Exception as e:  # noqa: BLE001
        rep["diagnostics"]["five_minute_audit"] = [{"variant": "-", "error": str(e)}]
    wf_tr = []
    for v, c, end in wf["picks"]:
        wf_tr += trades_for(data, v, str(bk.dates[c]), str(bk.dates[end - 1]))
    check = tstats(np.array([t["R"] for t in wf_tr]))
    rep["walk_forward"]["resimulated_check"] = check
    oos_days = [str(x) for x in bk.dates[WF_FIRST:]]
    rep["prop"] = prop_frontier(wf_tr, oos_days) if wf_tr else {}
    pf = rep["walk_forward"]["oos"].get("pf") or 0
    o, w = rep["walk_forward"]["oos"], rep["walk_forward"]["oos_worst"]
    rep["gates_result"] = {
        "G1_walk_forward": bool(o.get("n", 0) >= GATES["n"] and (o.get("avg_r") or 0) > 0 and (o.get("t") or 0) >= GATES["t"] and pf >= GATES["pf"]),
        "G2_worst_case": bool((w.get("avg_r") or -1) > 0),
        "G3_spa": bool(rep["spa"]["p_spa_c"] <= GATES["spa_p"]),
        "G4_pbo": bool(rep["pbo"]["pbo"] < GATES["pbo"]),
        "G5_periods": bool(wf["periods_positive"] >= GATES["pos_periods"]),
    }
    rep["edge_found"] = all(rep["gates_result"].values())
    return rep


def markdown(rep: dict) -> str:
    o, w = rep["walk_forward"]["oos"], rep["walk_forward"]["oos_worst"]
    L = ["# Edge search: CHAMELEON / WIZARD variants with data-snooping control (internal)", "",
         f"Generated {rep['generated']}. {rep['variants']:,} variants (every one counts as a trial), hourly bars {rep['from']} to {rep['to']}, "
         f"six markets, one trade per market per day, FOMC days skipped, lab costs and fills. Protocol and gates were fixed before the run "
         "(module docstring of `app/lab/search.py`).", "",
         f"## Result: {'EDGE FOUND' if rep['edge_found'] else 'NO EDGE FOUND'}", "",
         "| Gate | Required | Result | Pass |", "|---|---|---|---|",
         f"| G1 walk-forward out-of-sample | n >= {GATES['n']}, t >= {GATES['t']}, PF >= {GATES['pf']} | n {o.get('n')}, avg {o.get('avg_r')}R, t {o.get('t')}, PF {o.get('pf')} | {rep['gates_result']['G1_walk_forward']} |",
         f"| G2 same trades, worst-case fills | avg R > 0 | {w.get('avg_r')}R (t {w.get('t')}) | {rep['gates_result']['G2_worst_case']} |",
         f"| G3 Hansen SPA over all trials | p <= {GATES['spa_p']} | p = {rep['spa']['p_spa_c']} (reality check {rep['spa']['p_reality_check']}) | {rep['gates_result']['G3_spa']} |",
         f"| G4 probability of backtest overfitting | < {GATES['pbo']} | {rep['pbo']['pbo']} | {rep['gates_result']['G4_pbo']} |",
         f"| G5 walk-forward periods positive | >= {int(100 * GATES['pos_periods'])}% | {int(100 * rep['walk_forward']['periods_positive'])}% | {rep['gates_result']['G5_periods']} |",
         *([f"", f"Note: G3 and G4 pass only when every variant is included. On the variants whose result does not depend on the order "
            f"of prices inside one bar, SPA gives p = {rep['diagnostics']['spa_decidable']['p_spa_c']}: the passes come from the hourly "
            "fill bias, not from the market (see Diagnostics)."]
           if rep["gates_result"]["G3_spa"] and (rep.get("diagnostics", {}).get("spa_decidable") or {}).get("p_spa_c", 0) > GATES["spa_p"] else []),
         "", "## Walk-forward (selection on past data only, then traded on the next period)", "",
         "| Out-of-sample period | Variant chosen on the past | Past: n, avg R, t, worst-case avg R | Out-of-sample avg R (t, n) | Worst case |", "|---|---|---|---|---|"]
    for s in rep["walk_forward"]["steps"]:
        if s["variant"] is None:
            L.append(f"| {s['period'][0]} to {s['period'][1]} | none qualified (flat) | — | — | — |")
            continue
        tr, oo, ow = s["train"], s["oos"], s["oos_worst"]
        L.append(f"| {s['period'][0]} to {s['period'][1]} | `{s['variant']}` | {tr['n']}, {tr['avg_r']}, {tr['t']}, {tr['worst_avg_r']} | "
                 f"{oo.get('avg_r')} ({oo.get('t')}, {oo.get('n')}) | {ow.get('avg_r')} |")
    fb = rep["full_sample_best"]
    ds = fb["deflated_sharpe"]
    L += ["", f"Re-simulated walk-forward trades (consistency check): {rep['walk_forward']['resimulated_check']}", "",
          "## Full-sample best variant (in-sample: chosen with hindsight over all trials)", "",
          f"`{fb['variant']}`: {fb['trades']}; worst case {fb['worst_case']}.",
          f"Deflated Sharpe ratio {ds['dsr']} (annualised Sharpe {ds['annual_sharpe']}; the best of {ds['trials']:,} pure-noise trials would be expected "
          f"to reach a daily Sharpe of {ds['expected_max_sharpe_of_trials']}). A DSR below 0.95 means the result is consistent with luck.", "",
          "## Top in-sample variants (hindsight; for idea generation only)", "",
          "| Variant | Daily Sharpe | Trades (n, avg R, t, PF) | Worst case avg R |", "|---|---|---|---|"]
    for x in rep["top_in_sample"]:
        t = x["trades"]
        L.append(f"| `{x['variant']}` | {x['daily_sharpe']} | {t.get('n')}, {t.get('avg_r')}, {t.get('t')}, {t.get('pf')} | {x['worst_case'].get('avg_r')} |")
    if rep.get("prop"):
        L += ["", "## Prop replay of the walk-forward trades (a new evaluation every out-of-sample day, 60 days each)", ""]
        for f, rows in rep["prop"].items():
            L += [f"**{f}**", "", "| Risk / trade (% of max DD) | Pass % | Fail % | Open % | Days to pass | No-edge pass % | No-edge fail % |", "|---|---|---|---|---|---|---|"]
            L += [f"| {x['risk_pct']}% | {x['pass_pct']} | {x['fail_pct']} | {x['open_pct']} | {x['median_days_to_pass'] or '—'} | {x['no_edge_pass_pct']} | {x['no_edge_fail_pct']} |" for x in rows]
            L.append("")
    dg = rep.get("diagnostics", {})
    if dg:
        L += ["## Diagnostics (the gates are unchanged)", "",
              ("The SPA test passed on all variants, but the top variants had stops inside one bar and lost heavily under the "
               "worst-case fill model, which suggests the 'significance' came from the fill bias, not from the market. Checks:"
               if rep["gates_result"]["G3_spa"] else "Robustness checks of the snooping tests:"), "",
              f"- SPA on worst-case fills, all variants: p = {dg['spa_worst_case_fills']['p_spa_c']}",
              f"- SPA on the {dg['decidable_variants']:,} decidable variants (OHLC minus worst case <= 0.02R/trade): p = {dg['spa_decidable']['p_spa_c']}; "
              f"PBO {dg['pbo_decidable']['pbo']}", ""]
        if dg.get("five_minute_audit"):
            L += ["Paired 5-minute check (same orders on hourly and on 5-minute bars, last ~2 months only):", "",
                  "| Variant | Pairs | Hourly avg R | 5-minute avg R (t) | Hourly bias R (t) |", "|---|---|---|---|---|"]
        for x in dg.get("five_minute_audit", []):
            if "hourly" in x:
                L.append(f"| `{x['variant']}` | {x['n']} | {x['hourly']['avg_r']} | {x['five_min']['avg_r']} ({x['five_min']['t']}) | {x['bias_r']} ({x['bias_t']}) |")
            else:
                L.append(f"| `{x['variant']}` | {x.get('n', '-')} | — | — | {x.get('error', 'too few pairs')} |")
        L.append("")
    L += ["## Snooping statistics", "", f"- SPA: {rep['spa']}", f"- PBO: {rep['pbo']}", ""]
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--bootstrap", type=int, default=1000)
    a = ap.parse_args()
    rep = run(Settings().cache_dir, a.procs, a.bootstrap)
    out = ROOT / "data" / "lab"
    out.mkdir(parents=True, exist_ok=True)
    (out / "search.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "EDGE_SEARCH.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
