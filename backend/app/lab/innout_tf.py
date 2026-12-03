"""IN-N-OUT ACROSS TIMEFRAMES: does the 3-sigma + RSI signal work better on higher timeframes, and does agreement of the
higher timeframes raise the odds of the trader's 1-minute rule? (the trader's question, 2026-12-03)

PRE-REGISTERED 2026-12-03, before any result was seen. Roll-adjusted 1-minute bars (app/lab/rolls.py). Before costs,
with a one-tick-per-contract check.

PART A, the signal on each timeframe as its own strategy. Timeframes 1m, 5m, 15m, 1h, 4h (from 18:00 New York), 1D
(the 18:00-17:00 trading day) and 1W (the trading week, Sunday 18:00 to Friday 17:00), built from the 1-minute bars.
  Signal at a bar's close: RSI 14 (Wilder) <= 30 and the close at least 3 standard deviations (population, 20 bars)
  below its 20-bar average -> long; RSI >= 70 and 3 above -> short; the first bar of each run. LOOSE (reported because
  3-sigma bars are rare on high timeframes): the same with 2 standard deviations.
  Trade = the trader's 15 / 20 / 40 rule scaled to the timeframe: entry at the next bar's open (the first minute of the
  next timeframe bar); two contracts; stop k x ATR 14 (Wilder) of that timeframe at the signal bar, k chosen so that a
  stop of k x the median 1-minute ATR of NG (2019-2023) is the trader's 15 ticks; contract 1 out at +4/3 of the stop
  (20/15), contract 2 at +8/3 (40/15), contract 2 keeps the stop; targets need a one-tick trade-through; stop first
  when stop and target share a minute; a stop gapped through fills at the open; out after 240 bars of the timeframe
  (the trader's 240 minutes on 1m) or at the end of the data. Paths on 1-minute bars. One position at a time per
  timeframe. Reference row: raw 1-minute signals with the trader's fixed 15 / +20 / +40 ticks.
  Measures per timeframe: trades; P(contract 1 reaches its target before the stop) with a 95% Wilson range; average
  result in R (1R = both contracts stopped) and its t; the same after one tick per contract; 2019-2023 and 2024-2026.
  Baseline per timeframe: up to 4,000 random bars of that timeframe (seeded), random direction, the same trade: what
  the bracket does with no signal. Excess = signal - baseline.
  Also on NG (secondary): each timeframe's strict signal traded with the trader's own fixed bracket (15 / +20 / +40
  ticks from the next bar's open, the same management), against random bars of that timeframe with the same bracket:
  does a higher-timeframe signal make the trader's 1-minute bracket work more often?
  H1 (the trader's claim): the excess P(target first) and the excess average R rise with the timeframe. Spearman rank
  correlation over the timeframes with a one-sided exact p (all orderings), and a weighted least-squares slope of the
  excess on log2(minutes) with its standard error (Agresti-Coull standard errors for the shares). A timeframe enters
  the trend test only with at least 20 trades. NG strict is primary; ES NQ YM GC CL NG pooled (each on its own
  roll-adjusted bars, the same k) is the check with more trades.

PART B, higher-timeframe agreement for the trader's 1-minute rule (NG prop plan setups, entry at the next open, stop 15,
  +20 / +40, contract 2 keeps the stop, 1+1 NG; app/lab/ngfixed.py). At each trade's signal minute, the live RSI 14 of
  every higher timeframe (5m 15m 1h 4h 1D 1W): its completed bars plus the current price as the bar in progress, as a
  chart shows it (no look-ahead). In the trade's direction (for a short, 100 - RSI) the groups are <= 30 (oversold:
  agrees with the 1-minute signal), 30-50, 50-70, >= 70 (the opposite extreme); also the number of higher timeframes
  <= 30, and (descriptive) whether the full signal (RSI and 3 sigma) is live on that timeframe.
  Filters (fixed list): for each higher timeframe X, RSI_X <= 30, RSI_X <= 50, RSI_X >= 50, RSI_X < 70; and at least c
  higher timeframes <= 30 for c = 1, 2, 3 (27 filters). Chosen on 2019-2023 by the t of daily P&L (at least 150
  trades there); judged on 2024-2026; prop replay (Topstep / Apex / TPT / MFF 50K, +$1,200 / 5 trades a day, 1+1 NG,
  evaluations started 2019-2023 and 2024-2026) of the chosen filter and of no filter, with one tick per contract and
  the 50-draw coin flip. The chosen filter is also shown on the green-candle entry (no choice made there).

    cd backend && DATA_MODE=live python -m app.lab.innout_tf      # writes data/lab/innout_tf_results.json
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout_prop as IP, ngfixed as NF, rolls as R
from .ngvolume import Market

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
CUT = pd.Timestamp("2024-01-01")
TFS = ["1m", "5m", "15m", "1h", "4h", "1D", "1W"]
TF_MIN = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1D": 1440, "1W": 7200}
HTFS = TFS[1:]
MARKETS = ["NG", "CL", "GC", "ES", "NQ", "YM"]
CAP_BARS, N_BASE, MIN_TREND = 240, 4000, 20
T1, T2 = 4 / 3, 8 / 3


# ------------------------------------------------------------------------------------------------ timeframe bars
def tf_key(idx: pd.DatetimeIndex, tf: str) -> np.ndarray:
    """Bar key of each 1-minute bar (New York times, bar starts) for a timeframe."""
    if tf == "1m":
        return idx.values
    if tf in ("5m", "15m", "1h"):
        return idx.floor({"5m": "5min", "15m": "15min", "1h": "60min"}[tf]).values
    six = pd.Timedelta(hours=6)
    if tf == "4h":
        return ((idx + six).floor("4h") - six).values                     # 18-22, 22-02, 02-06, 06-10, 10-14, 14-18
    day = (idx + six).normalize()                                          # the trading day (18:00 starts the next one)
    if tf == "1D":
        return day.values
    return (day - pd.to_timedelta(day.dayofweek, unit="D")).values         # 1W: the trading week's Monday


class TF:
    """Bars of one timeframe built from the 1-minute arrays, with the indicators of the signal."""

    def __init__(self, idx: pd.DatetimeIndex, O, H, L, C, tf: str):
        key = tf_key(idx, tf)
        first = np.r_[0, np.flatnonzero(key[1:] != key[:-1]) + 1]
        self.tf, self.first = tf, first
        self.last = np.r_[first[1:] - 1, len(key) - 1]
        self.time = pd.DatetimeIndex(key[first])
        self.o, self.c = O[first], C[self.last]
        self.h, self.l = np.maximum.reduceat(H, first), np.minimum.reduceat(L, first)
        c = self.c
        d = np.diff(c, prepend=c[0])
        self.au = pd.Series(np.clip(d, 0, None)).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
        self.ad = pd.Series(np.clip(-d, 0, None)).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            self.rsi = np.where(self.ad == 0, 100.0, 100 - 100 / (1 + self.au / self.ad))
        s = pd.Series(c)
        mean, sd = s.rolling(20).mean(), s.rolling(20).std(ddof=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            self.z = ((s - mean) / sd).to_numpy()
        pc = np.r_[c[0], c[:-1]]
        tr = np.maximum(self.h - self.l, np.maximum(np.abs(self.h - pc), np.abs(self.l - pc)))
        self.atr = pd.Series(tr).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
        self.n = len(first)

    def signals(self, zk: float) -> tuple[np.ndarray, np.ndarray]:
        side = np.where((self.rsi <= 30) & (self.z <= -zk), 1, np.where((self.rsi >= 70) & (self.z >= zk), -1, 0))
        start = (side != 0) & (np.r_[0, side[:-1]] != side)
        b = np.flatnonzero(start)
        b = b[(b >= 40) & (b + 1 < self.n)]
        return b, side[b].astype(int)

    def bar_of(self, pos: np.ndarray) -> np.ndarray:
        """Timeframe bar that contains each 1-minute position."""
        return np.searchsorted(self.first, pos, side="right") - 1

    def live_rsi(self, pos: np.ndarray, price: np.ndarray) -> np.ndarray:
        """RSI 14 as a chart shows it at 1-minute position `pos`: completed bars + `price` as the bar in progress."""
        b = self.bar_of(pos)
        out = np.full(len(pos), np.nan)
        ok = b >= 1
        p = b[ok] - 1
        ch = price[ok] - self.c[p]
        au = self.au[p] + (np.clip(ch, 0, None) - self.au[p]) / 14
        ad = self.ad[p] + (np.clip(-ch, 0, None) - self.ad[p]) / 14
        with np.errstate(divide="ignore", invalid="ignore"):
            out[ok] = np.where(ad == 0, 100.0, 100 - 100 / (1 + au / ad))
        return out

    def live_z(self, pos: np.ndarray, price: np.ndarray) -> np.ndarray:
        b = self.bar_of(pos)
        out = np.full(len(pos), np.nan)
        for i, (bb, px) in enumerate(zip(b, price)):
            if bb >= 19:
                w = np.r_[self.c[bb - 19:bb], px]
                sd = w.std()
                out[i] = (px - w.mean()) / sd if sd > 0 else np.nan
        return out


# ------------------------------------------------------------------------------------------------ trade engine
def first_idx(arr: np.ndarray, a: int, b: int, le: bool, level: float) -> int:
    """First position i in [a, b] with arr[i] <= level (le) or >= level; b + 1 if none. Searches in growing chunks."""
    i, step = a, 512
    while i <= b:
        j = min(b + 1, i + step)
        seg = arr[i:j]
        k = np.flatnonzero(seg <= level if le else seg >= level)
        if len(k):
            return i + int(k[0])
        i, step = j, step * 4
    return b + 1


def bracket(A: dict, e: int, end: int, fill: float, s: int, st: int, t1: int, t2: int, tick: float) -> dict:
    """Two contracts from the fill at 1-minute position e: stop st ticks, targets t1 / t2 ticks (one-tick trade-through),
    contract 2 keeps the stop, stop first in a minute, gap fills at the open, time exit at the close of `end`."""
    O, H, L, C = A["O"], A["H"], A["L"], A["C"]
    snap = lambda x: round(x / tick) * tick
    stop, thr1, thr2 = snap(fill - s * st * tick), snap(fill + s * (t1 + 1) * tick), snap(fill + s * (t2 + 1) * tick)
    lo, hi = (L, H) if s > 0 else (H, L)
    i_stop = first_idx(lo, e, end, s > 0, stop)
    i1 = first_idx(hi, e, min(i_stop, end), s < 0, thr1)
    px = lambda i: O[i] if ((O[i] < stop) if s > 0 else (O[i] > stop)) else stop
    if i1 > end or i1 >= i_stop:
        if i_stop <= end:
            r = (px(i_stop) - fill) * s / tick
            return {"e": e, "x": i_stop, "leg1": r, "leg2": r, "win1": False, "win2": False}
        r = (C[end] - fill) * s / tick
        return {"e": e, "x": end, "leg1": r, "leg2": r, "win1": False, "win2": False}
    i2 = first_idx(hi, i1, min(i_stop, end), s < 0, thr2)
    if i2 <= end and i2 < i_stop:
        return {"e": e, "x": i2, "leg1": float(t1), "leg2": float(t2), "win1": True, "win2": True}
    if i_stop <= end:
        return {"e": e, "x": i_stop, "leg1": float(t1), "leg2": (px(i_stop) - fill) * s / tick, "win1": True, "win2": False}
    return {"e": e, "x": end, "leg1": float(t1), "leg2": (C[end] - fill) * s / tick, "win1": True, "win2": False}


def sizes(stop_price: float, tick: float, fixed: tuple | None = None) -> tuple[int, int, int]:
    if fixed:
        return fixed
    st = max(1, int(round(stop_price / tick)))
    return st, max(1, int(round(st * T1))), max(2, int(round(st * T2)))


def run_tf(A: dict, idx: pd.DatetimeIndex, B: TF, zk: float, k: float, tick: float, fixed: tuple | None = None) -> pd.DataFrame:
    """The signal on timeframe B as its own strategy, one position at a time."""
    b_sig, side = B.signals(zk)
    rows, busy = [], -1
    n1 = len(A["O"])
    for b, s in zip(b_sig, side):
        e = int(B.first[b + 1])
        if e <= busy:
            continue
        end = int(B.last[min(b + CAP_BARS, B.n - 1)])
        end = min(end, n1 - 1)
        st, t1, t2 = sizes(k * B.atr[b], tick, fixed)
        t = bracket(A, e, end, A["O"][e], int(s), st, t1, t2, tick)
        t.update(b=int(b), side=int(s), stop_t=st)
        busy = t["x"]
        rows.append(t)
    return frame(rows, idx)


def run_base(A: dict, idx: pd.DatetimeIndex, B: TF, k: float, tick: float, seed: int, fixed: tuple | None = None) -> pd.DataFrame:
    """Random bars of the timeframe, random direction, the same trade (independent samples)."""
    rng = np.random.default_rng(seed)
    cand = np.arange(40, B.n - 1)
    pick = np.sort(rng.choice(cand, min(N_BASE, len(cand)), replace=False))
    rows = []
    n1 = len(A["O"])
    for b in pick:
        s = int(rng.choice([-1, 1]))
        e = int(B.first[b + 1])
        end = min(int(B.last[min(b + CAP_BARS, B.n - 1)]), n1 - 1)
        st, t1, t2 = sizes(k * B.atr[b], tick, fixed)
        t = bracket(A, e, end, A["O"][e], s, st, t1, t2, tick)
        t.update(b=int(b), side=s, stop_t=st)
        rows.append(t)
    return frame(rows, idx)


def frame(rows: list[dict], idx: pd.DatetimeIndex) -> pd.DataFrame:
    tr = pd.DataFrame(rows, columns=["e", "x", "leg1", "leg2", "win1", "win2", "b", "side", "stop_t"])
    if not len(tr):
        return tr.assign(t_in=pd.Series(dtype="datetime64[ns]"), ticks=[], R=[])
    tr["t_in"] = idx[tr["e"].to_numpy()]
    tr["ticks"] = tr["leg1"] + tr["leg2"]
    tr["R"] = tr["ticks"] / (2 * tr["stop_t"])
    tr["minutes"] = (tr["x"] - tr["e"] + 1)
    return tr


# ------------------------------------------------------------------------------------------------ statistics
def wilson(k: int, n: int) -> list:
    if n == 0:
        return [None, None]
    p, z = k / n, 1.96
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def stats(tr: pd.DataFrame) -> dict:
    n = int(len(tr))
    if n == 0:
        return {"trades": 0}
    r = tr["R"].to_numpy(float)
    rc = r - 1.0 / tr["stop_t"].to_numpy(float)                            # one tick per contract = 2 ticks of 2 x stop
    sd = r.std(ddof=1) if n > 1 else 0.0
    k = int(tr["win1"].sum())
    return {"trades": n, "p_target1": round(100 * k / n, 1), "p_target1_95": wilson(k, n), "p_target2": round(100 * float(tr["win2"].mean()), 1),
            "avg_R": round(float(r.mean()), 3), "t": round(float(r.mean() / (sd / math.sqrt(n))), 2) if sd > 0 and n > 2 else None,
            "avg_R_one_tick": round(float(rc.mean()), 3), "stop_ticks_median": float(np.median(tr["stop_t"])),
            "avg_ticks_per_contract": round(float(tr["ticks"].mean() / 2), 2), "median_hold_minutes": float(np.median(tr["minutes"]))}


def split(tr: pd.DataFrame) -> dict:
    return {"all": stats(tr), "2019-2023": stats(tr[tr["t_in"] < CUT]), "2024-2026": stats(tr[tr["t_in"] >= CUT])}


def spearman_exact(y: list[float]) -> dict:
    """Rank correlation of y with the timeframe order and the one-sided exact p of a rise (all orderings)."""
    y = np.asarray(y, float)
    ok = ~np.isnan(y)
    y = y[ok]
    n = len(y)
    if n < 3:
        return {"rho": None, "p_one_sided": None, "n": n}
    ry = pd.Series(y).rank().to_numpy()
    x = np.arange(1, n + 1)
    rho = lambda a: float(np.corrcoef(x, a)[0, 1])
    r0 = rho(ry)
    perms = itertools.permutations(ry)
    ge = sum(1 for p_ in perms if rho(np.asarray(p_)) >= r0 - 1e-12)
    return {"rho": round(r0, 3), "p_one_sided": round(ge / math.factorial(n), 4), "n": n}


def wls_slope(y: list, se: list, tfs: list[str]) -> dict:
    x = np.log2([TF_MIN[t] for t in tfs])
    y, se = np.asarray(y, float), np.asarray(se, float)
    ok = ~np.isnan(y) & ~np.isnan(se) & (se > 0)
    if ok.sum() < 3:
        return {"slope_per_doubling": None}
    w = 1 / se[ok] ** 2
    X = np.c_[np.ones(ok.sum()), x[ok]]
    cov = np.linalg.inv(X.T @ (w[:, None] * X))
    beta = cov @ (X.T @ (w * y[ok]))
    return {"slope_per_doubling": round(float(beta[1]), 4), "se": round(float(math.sqrt(cov[1, 1])), 4),
            "z": round(float(beta[1] / math.sqrt(cov[1, 1])), 2)}


# ------------------------------------------------------------------------------------------------ part A
def arrays(md, sym: str) -> tuple[dict, pd.DatetimeIndex]:
    m1 = R.adjusted_m1(D.market(md, sym).m1, sym)
    g = lambda c: m1[c].to_numpy(np.float64)
    return {"O": g("o"), "H": g("h"), "L": g("l"), "C": g("c")}, m1.index


def k_from_ng(A: dict, idx: pd.DatetimeIndex) -> float:
    B = TF(idx, A["O"], A["H"], A["L"], A["C"], "1m")
    early = np.asarray(idx < CUT)
    return round(15 * 0.001 / float(np.median(B.atr[early][100:])), 1)


def part_a_market(A: dict, idx: pd.DatetimeIndex, sym: str, k: float, seed: int = 7) -> dict:
    tick = R.TICK[sym]
    res = {}
    for tf in TFS:
        B = TF(idx, A["O"], A["H"], A["L"], A["C"], tf)
        strict, loose = run_tf(A, idx, B, 3.0, k, tick), run_tf(A, idx, B, 2.0, k, tick)
        base = run_base(A, idx, B, k, tick, seed + TFS.index(tf))
        res[tf] = {"bars": int(B.n), "strict": split(strict), "loose": split(loose), "baseline": split(base),
                   "_strict": strict, "_loose": loose, "_base": base}
        if tf in ("1D", "1W"):
            res[tf]["strict_list"] = [{"date": str(B.time[int(t.b)].date()), "side": "long" if t.side > 0 else "short",
                                       "stop_ticks": int(t.stop_t), "R": round(float(t.R), 2), "target1": bool(t.win1)}
                                      for t in strict.itertuples()]
        if sym == "NG":                                       # the trader's own bracket from this timeframe's signal
            fx = run_tf(A, idx, B, 3.0, k, tick, fixed=(15, 20, 40))
            fxb = run_base(A, idx, B, k, tick, seed + 50 + TFS.index(tf), fixed=(15, 20, 40))
            res[tf]["fixed_15_20_40"], res[tf]["baseline_fixed_15_20_40"] = split(fx), split(fxb)
            res[tf]["_fixed"], res[tf]["_base_fixed"] = fx, fxb
        print(sym, tf, "bars", B.n, "| strict", res[tf]["strict"]["all"], "| loose n", res[tf]["loose"]["all"]["trades"],
              "| base", {q: res[tf]["baseline"]["all"].get(q) for q in ("trades", "p_target1", "avg_R")}, flush=True)
    return res


def ac_var(k: int, n: int) -> float:
    """Agresti-Coull variance of a share (stays sensible for a handful of trades)."""
    p = (k + 2) / (n + 4)
    return p * (1 - p) / (n + 4)


def excess_table(res: dict, which: str, base: str = "_base") -> dict:
    """Signal minus baseline per timeframe, and the trend tests of H1 (timeframes with >= MIN_TREND trades)."""
    rows = {}
    for tf in TFS:
        sig, bas = res[tf]["_" + which], res[tf][base]
        if not len(sig):
            rows[tf] = {"trades": 0}
            continue
        k1, k0 = int(sig["win1"].sum()), int(bas["win1"].sum())
        p1, p0 = k1 / len(sig), k0 / len(bas)
        se_p = math.sqrt(ac_var(k1, len(sig)) + ac_var(k0, len(bas)))
        se_r = math.sqrt(sig["R"].var(ddof=1) / len(sig) + bas["R"].var(ddof=1) / len(bas)) if len(sig) > 1 else float("nan")
        rows[tf] = {"trades": int(len(sig)), "p_target1": round(100 * p1, 1), "baseline_p_target1": round(100 * p0, 1),
                    "excess_p_target1": round(100 * (p1 - p0), 1), "se_p": round(100 * se_p, 1),
                    "avg_R": round(float(sig["R"].mean()), 3), "baseline_avg_R": round(float(bas["R"].mean()), 3),
                    "excess_R": round(float(sig["R"].mean() - bas["R"].mean()), 3), "se_R": round(se_r, 3),
                    "in_trend_test": bool(len(sig) >= MIN_TREND)}
    use = [t for t in TFS if rows[t].get("in_trend_test")]
    g = lambda key: [rows[t][key] for t in use]
    return {"rows": rows, "trend_test_timeframes": use,
            "H1_p_target1": {"spearman": spearman_exact(g("excess_p_target1")), "wls": wls_slope(g("excess_p_target1"), g("se_p"), use)},
            "H1_avg_R": {"spearman": spearman_exact(g("excess_R")), "wls": wls_slope(g("excess_R"), g("se_R"), use)}}


def pooled(per_market: dict) -> dict:
    out = {}
    for which in ("strict", "loose", "baseline"):
        key = "_" + {"strict": "strict", "loose": "loose", "baseline": "base"}[which]
        out[which] = {tf: split(pd.concat([per_market[m][tf][key] for m in per_market], ignore_index=True)) for tf in TFS}
    fake = {tf: {"strict": {"all": out["strict"][tf]["all"]}, "loose": {"all": out["loose"][tf]["all"]},
                 "baseline": {"all": out["baseline"][tf]["all"]},
                 "_strict": pd.concat([per_market[m][tf]["_strict"] for m in per_market], ignore_index=True),
                 "_loose": pd.concat([per_market[m][tf]["_loose"] for m in per_market], ignore_index=True),
                 "_base": pd.concat([per_market[m][tf]["_base"] for m in per_market], ignore_index=True)} for tf in TFS}
    out["excess_strict"], out["excess_loose"] = excess_table(fake, "strict"), excess_table(fake, "loose")
    return out


# ------------------------------------------------------------------------------------------------ part B
def htf_state(M: Market, A: dict, idx: pd.DatetimeIndex, tr: pd.DataFrame, side: np.ndarray) -> pd.DataFrame:
    j = tr["j"].to_numpy(int)
    px = A["C"][j]
    out = pd.DataFrame(index=tr.index)
    for tf in HTFS:
        B = TF(idx, A["O"], A["H"], A["L"], A["C"], tf)
        r = B.live_rsi(j, px)
        z = B.live_z(j, px)
        out[f"rsi_{tf}"] = np.where(side > 0, r, 100 - r)                    # in the trade's direction
        out[f"sig_{tf}"] = np.where(side > 0, (r <= 30) & (z <= -3), (r >= 70) & (z >= 3))
    out["n_oversold"] = sum((out[f"rsi_{tf}"] <= 30).astype(int) for tf in HTFS)
    return out


def filters(st: pd.DataFrame) -> dict:
    f = {}
    for tf in HTFS:
        r = st[f"rsi_{tf}"]
        f[f"{tf} RSI <= 30 (agrees)"] = r <= 30
        f[f"{tf} RSI <= 50"] = r <= 50
        f[f"{tf} RSI >= 50 (with the {tf} trend)"] = r >= 50
        f[f"{tf} RSI < 70 (not the opposite extreme)"] = r < 70
    for c in (1, 2, 3):
        f[f"at least {c} higher timeframes <= 30"] = st["n_oversold"] >= c
    return f


def groups(tr: pd.DataFrame, st: pd.DataFrame) -> dict:
    out = {}
    for tf in HTFS:
        r = st[f"rsi_{tf}"]
        bins = {"<= 30 (agrees)": r <= 30, "30-50": (r > 30) & (r <= 50), "50-70": (r > 50) & (r < 70),
                ">= 70 (opposite extreme)": r >= 70}
        rows = [{"group": name, **stats_ticks(tr[m.to_numpy()])} for name, m in bins.items()]
        live = tr[st[f"sig_{tf}"].to_numpy(bool)]
        out[tf] = {"rows": rows, "full_signal_live": stats_ticks(live)}
    out["count"] = [{"n_htf_oversold": int(c), **stats_ticks(tr[(st["n_oversold"] == c).to_numpy()])} for c in range(0, 4)]
    out["count"].append({"n_htf_oversold": "4+", **stats_ticks(tr[(st["n_oversold"] >= 4).to_numpy()])})
    return out


def stats_ticks(g: pd.DataFrame) -> dict:
    n = int(len(g))
    if n == 0:
        return {"trades": 0}
    k = int(g["tp1"].sum())
    e, l_ = g[g["t_in"] < CUT], g[g["t_in"] >= CUT]
    return {"trades": n, "p_target1": round(100 * k / n, 1), "p_target1_95": wilson(k, n),
            "avg_ticks_per_contract": round(float(g["ticks"].mean() / 2), 2),
            "early_avg": round(float(e["ticks"].mean() / 2), 2) if len(e) else None, "early_n": int(len(e)),
            "late_avg": round(float(l_["ticks"].mean() / 2), 2) if len(l_) else None, "late_n": int(len(l_))}


def day_t(tr: pd.DataFrame, days: pd.DatetimeIndex) -> float | None:
    d = tr.groupby("day")["ticks"].sum().reindex(days, fill_value=0.0).to_numpy()
    sd = d.std(ddof=1)
    return round(float(d.mean() / (sd / math.sqrt(len(d)))), 2) if sd > 0 else None


def prop(tr: pd.DataFrame, alld: pd.DatetimeIndex) -> dict:
    d2 = pd.DatetimeIndex(sorted(set(tr["day"]) | set(alld)))
    d2 = d2[d2.dayofweek < 5]
    out = {}
    for per, sel in (("started 2019-2023", d2 < CUT), ("started 2024-2026", d2 >= CUT)):
        st = np.flatnonzero(sel)
        st = st[st + IP.HORIZON < len(d2)]
        out[per] = {}
        for firm, plan in IP.FIRMS:
            rules = firm_rules(firm, plan)
            mod = {"loss_stop": None, "profit_cap": 1200 / rules.target, "max_trades": 5}
            P = IP.day_paths(tr, d2, 10, mod, rules)
            P1 = IP.day_paths(tr.assign(ticks=tr["ticks"] - 2.0), d2, 10, mod, rules)
            out[per][rules.name] = {"before_costs": IP.replay(P, rules, st), "one_tick_per_contract": IP.replay(P1, rules, st),
                                    "coin_flip": IP.coin_flip(tr, d2, 10, rules, st, mod)}
    return out


def part_b(md) -> dict:
    A, idx = arrays(md, "NG")
    M = Market(R.adjusted_m1(D.market(md, "NG").m1, "NG"))
    side_of = dict(zip(M.sig_j.tolist(), M.sig_side.tolist()))
    days = pd.DatetimeIndex(sorted(set((M.idx[M.sig_j] + pd.Timedelta(hours=6)).normalize())))
    alld = pd.bdate_range(days.min(), days.max())
    early, late = alld[alld < CUT], alld[alld >= CUT]
    out = {}
    streams = {"next open": NF.run(M, "plan", 15, 20, 40, False), "green candle": NF.run(M, "confirm", 15, 20, 40, False)}
    states = {}
    for name, tr in streams.items():
        side = np.array([side_of[int(j)] for j in tr["j"]])
        states[name] = htf_state(M, A, idx, tr, side)
    tr, st = streams["next open"], states["next open"]
    out["base"] = {"early": NF.score(tr[tr["t_in"] < CUT], early), "late": NF.score(tr[tr["t_in"] >= CUT], late)}
    out["groups"] = groups(tr, st)
    rows = {}
    for name, m in filters(st).items():
        g = tr[m.to_numpy()]
        ge, gl = g[g["t_in"] < CUT], g[g["t_in"] >= CUT]
        rows[name] = {"early_trades": int(len(ge)), "early_avg": round(float(ge["ticks"].mean() / 2), 2) if len(ge) else None,
                      "early_t": day_t(ge, early) if len(ge) else None, "late_trades": int(len(gl)),
                      "late_avg": round(float(gl["ticks"].mean() / 2), 2) if len(gl) else None, "late_t": day_t(gl, late) if len(gl) else None,
                      "early_p_target1": round(100 * float(ge["tp1"].mean()), 1) if len(ge) else None,
                      "late_p_target1": round(100 * float(gl["tp1"].mean()), 1) if len(gl) else None}
    out["filters"] = rows
    elig = [n for n, r in rows.items() if r["early_trades"] >= 150 and r["early_t"] is not None]
    chosen = max(elig, key=lambda n: rows[n]["early_t"])
    out["chosen_on_2019_2023"] = chosen
    mask = filters(st)[chosen].to_numpy()
    out["chosen_late"] = rows[chosen]
    out["base_rows"] = {"early_t": day_t(tr[tr["t_in"] < CUT], early), "late_t": day_t(tr[tr["t_in"] >= CUT], late)}
    gm = filters(states["green candle"])[chosen].to_numpy()
    tg = streams["green candle"]
    out["chosen_on_green_candle"] = {"early": NF.score(tg[gm & (tg["t_in"] < CUT).to_numpy()], early),
                                     "late": NF.score(tg[gm & (tg["t_in"] >= CUT).to_numpy()], late),
                                     "unfiltered_early": NF.score(tg[tg["t_in"] < CUT], early), "unfiltered_late": NF.score(tg[tg["t_in"] >= CUT], late)}
    out["prop"] = {"no filter": prop(tr, alld), f"filter: {chosen}": prop(tr[mask], alld)}
    return out


def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if not str(k).startswith("_")}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    A, idx = arrays(md, "NG")
    k = k_from_ng(A, idx)
    print("k =", k, "x ATR 14", flush=True)
    per_market = {"NG": part_a_market(A, idx, "NG", k)}
    res = {"k_atr": k, "NG": strip(per_market["NG"]), "NG_excess_strict": excess_table(per_market["NG"], "strict"),
           "NG_excess_loose": excess_table(per_market["NG"], "loose"),
           "NG_excess_fixed_15_20_40": excess_table(per_market["NG"], "fixed", "_base_fixed")}
    print("NG excess strict", res["NG_excess_strict"], flush=True)
    for sym in MARKETS[1:]:
        A2, idx2 = arrays(md, sym)
        per_market[sym] = part_a_market(A2, idx2, sym, k)
        res[sym] = {tf: {"strict": strip(per_market[sym][tf]["strict"]), "loose": strip(per_market[sym][tf]["loose"]),
                         "baseline": strip(per_market[sym][tf]["baseline"])} for tf in TFS}
    res["pooled"] = pooled(per_market)
    print("pooled excess strict", res["pooled"]["excess_strict"], flush=True)
    res["part_b"] = part_b(md)
    print("part B chosen", res["part_b"]["chosen_on_2019_2023"], res["part_b"]["chosen_late"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "innout_tf_results.json").write_text(json.dumps(strip(res), indent=1, default=str))
    print("written", flush=True)


if __name__ == "__main__":
    main()
