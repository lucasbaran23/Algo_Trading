"""Hourly-bar research engine for intraday futures strategies (ES, NQ, YM, GC, CL, NG).

Data: Yahoo 60-minute bars, which go back ~730 days (1- to 30-minute bars only go back 60 days). Bars are aligned
to the hour in New York time; bar "10" covers 10:00-11:00 ET. The file is stored and merged on every run, so the
history keeps growing. A Databento 1-minute backfill can replace this later for finer fills.

Regular sessions used (bar start hours, ET):
  ES NQ YM  9..15   (the 9:00 bar includes the half hour before the 9:30 cash open)
  CL NG     9..14   (pit hours 9:00-14:30)
  GC        8..13   (pit hours 8:20-13:30)
Every trade is flat by the end of the last session bar, which is inside every prop firm's daily cut-off.

Fill model (deliberately conservative on 1-hour bars, where the order of high and low inside a bar is unknown):
  market entries at the bar open; stop entries at the trigger price, or the bar open if the bar gaps through it
  if a bar touches both the stop and the target, the STOP is assumed to fill first
  on the entry bar a stop inside that bar's range counts as hit; a target on the entry bar only counts when the
    entry was at the bar open
  costs per round turn: commissions and fees $4.50 per full contract ($1.50 per micro) + 1 tick slippage on
    every entry, stop and time exit (targets are limit orders: no slippage)
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

SESSIONS = {"ES": (9, 15), "NQ": (9, 15), "YM": (9, 15), "CL": (9, 14), "NG": (9, 14), "GC": (8, 13)}
MICRO = {"ES": "MES", "NQ": "MNQ", "YM": "MYM", "GC": "MGC", "CL": "MCL", "NG": "MNG"}
RT_FULL, RT_MICRO, SLIP_TICKS = 4.50, 1.50, 1.0


# ---------------------------------------------------------------------- data
def load_bars(sym: str, cache_dir: Path, refresh_s: int = 6 * 3600) -> pd.DataFrame:
    """60-minute bars (ET index) for a market's continuous front contract, merged into a growing local store."""
    import httpx
    from .. import universe
    c = universe.get(sym)
    store = Path(cache_dir) / "research" / f"{sym}_60m.csv.gz"
    old = pd.read_csv(store, index_col=0, parse_dates=True) if store.exists() else None
    if old is not None and time.time() - store.stat().st_mtime < refresh_s:
        return old
    try:
        r = httpx.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{c.yahoo}", params={"range": "730d", "interval": "60m"},
                      headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        q = res["indicators"]["quote"][0]
        idx = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
        new = pd.DataFrame({"o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q["volume"]}, index=idx).dropna()
        new = new[new.index.minute == 0]
        df = new if old is None else pd.concat([old[old.index < new.index[0]], new])
        df = df[~df.index.duplicated(keep="last")].sort_index()
        store.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(store, compression="gzip")
        return df
    except Exception:
        if old is None:
            raise
        return old


@dataclass
class Session:
    date: pd.Timestamp
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    prev_close: float
    feat: dict = field(default_factory=dict)


def sessions(df: pd.DataFrame, sym: str, lookback: int = 20) -> list[Session]:
    """Complete regular sessions with the features the strategies need (all computed from PAST sessions only)."""
    a, b = SESSIONS[sym]
    rth = df[(df.index.hour >= a) & (df.index.hour <= b) & (df.index.dayofweek < 5)]
    out: list[Session] = []
    prev = None
    n_bars = b - a + 1
    for d, g in rth.groupby(rth.index.normalize()):
        if len(g) != n_bars or (g.index.hour.to_numpy() != np.arange(a, b + 1)).any():
            prev = None
            continue
        if prev is not None:
            out.append(Session(d, g.o.to_numpy(float), g.h.to_numpy(float), g.l.to_numpy(float), g.c.to_numpy(float), prev))
        prev = float(g.c.iloc[-1])
    _features(out, lookback)
    return out


def _features(S: list[Session], lb: int) -> None:
    r1 = np.array([s.c[0] / s.prev_close - 1 for s in S])          # overnight + first hour (Baltussen et al. signal)
    gap = np.array([s.o[0] / s.prev_close - 1 for s in S])
    rng = np.array([np.mean(s.h - s.l) for s in S])                # average hourly range in price units
    orw = np.array([(s.h[0] - s.l[0]) / s.o[0] for s in S])
    close = np.array([s.c[-1] for s in S])
    noise = np.array([np.abs(s.c / s.o[0] - 1) for s in S])        # |move from the open| at each bar close
    for i, s in enumerate(S):
        if i < lb:
            s.feat["ok"] = False
            continue
        w = slice(i - lb, i)
        s.feat = {"ok": True, "sd_r1": float(np.std(r1[w])), "r1": float(r1[i]), "sd_gap": float(np.std(gap[w])), "gap": float(gap[i]),
                  "atr_h": float(np.mean(rng[w])), "or_pct": float((orw[w] < orw[i]).mean()),
                  "trend": float(close[i - 1] / close[i - lb] - 1), "noise": noise[i - 14:i].mean(axis=0)}
        # roll days: a gap > 6 sigma on a continuous contract is almost always the contract switch, not a move
        s.feat["roll_like"] = bool(s.feat["sd_gap"] > 0 and abs(gap[i]) > 6 * s.feat["sd_gap"])


# ---------------------------------------------------------------------- execution
@dataclass
class Spec:
    sym: str
    tick: float
    pv: float           # $ per 1.0 price move, one full contract

    @property
    def tick_value(self) -> float:
        return self.tick * self.pv


def spec(sym: str) -> Spec:
    from .. import universe
    c = universe.get(sym)
    return Spec(sym, c.tick_size, c.point_value)


def simulate(s: Session, side: int, i0: int, entry: float, stop: float | None, tp: float | None, at_open: bool,
             exit_bar: int | None = None, band_exit=None, be_at: float | None = None) -> dict:
    """Walk the trade bar by bar. Returns exit price, reason, exit bar and excursions (price units, signed by side).
    be_at: once a bar CLOSES at least be_at x the initial risk in profit, the stop moves to the entry price for the
    following bars (never inside the bar that triggered it)."""
    last = len(s.c) - 1 if exit_bar is None else exit_bar
    mfe = mae = 0.0
    risk0 = abs(entry - stop) if stop is not None else None
    for j in range(i0, last + 1):
        o, h, l, c = s.o[j], s.h[j], s.l[j], s.c[j]
        if j > i0:
            if stop is not None and (o - stop) * side <= 0:
                return _x(o, "stop (gap)", j, mfe, max(mae, (entry - o) * side))
            if tp is not None and (o - tp) * side >= 0:
                return _x(o, "target (gap)", j, max(mfe, (o - entry) * side), mae)
        fav, adv = ((h - entry) * side, (entry - l) * side) if side > 0 else ((entry - l), (h - entry))
        mfe, mae = max(mfe, fav), max(mae, adv)
        if stop is not None and ((l <= stop) if side > 0 else (h >= stop)):
            return _x(stop, "stop", j, mfe, mae)
        if tp is not None and ((h >= tp) if side > 0 else (l <= tp)) and (j > i0 or at_open):
            return _x(tp, "target", j, mfe, mae)
        if band_exit is not None and j > i0 and band_exit(j, c):
            return _x(c, "band", j, mfe, mae)
        if be_at and risk0 and (c - entry) * side >= be_at * risk0 and (stop - entry) * side < 0:
            stop = entry                                       # breakeven from the next bar on
    return _x(s.c[last], "time", last, mfe, mae)


def _x(px, why, j, mfe, mae):
    return {"exit": float(px), "why": why, "bar": int(j), "mfe": float(mfe), "mae": float(mae)}


def trade(sp: Spec, s: Session, side: int, i0: int, entry: float, stop, tp, at_open: bool, risk_px: float, **kw) -> dict:
    x = simulate(s, side, i0, entry, stop, tp, at_open, **kw)
    gross = (x["exit"] - entry) * side * sp.pv
    slip = SLIP_TICKS * sp.tick_value * (1 if x["why"].startswith("target") else 2)
    return {"date": str(s.date.date()), "side": side, "entry": entry, "exit": x["exit"], "why": x["why"], "bar_in": i0, "bar_out": x["bar"],
            "pnl": gross - RT_FULL - slip, "pnl_micro": gross / 10 - RT_MICRO - slip / 10,
            "risk": max(risk_px * sp.pv, sp.tick_value * 4), "mfe": x["mfe"] * sp.pv, "mae": x["mae"] * sp.pv}


# ---------------------------------------------------------------------- strategies
def imom(sp: Spec, S: list[Session], thr: float, sl: float | None, hold: int, trend: bool) -> list[dict]:
    """Market intraday momentum (Gao, Han, Li & Zhou 2018, JFE; Baltussen, Da, Lammers & Martens 2021, JFE, futures in
    all asset classes): the return from the prior close to the end of the first hour predicts the last part of the day.
    Enter at the open of the last `hold` bars in the direction of that return, exit at the close."""
    out = []
    for s in S:
        f = s.feat
        if not f["ok"] or f["roll_like"] or abs(f["r1"]) < thr * f["sd_r1"] or f["r1"] == 0:
            continue
        side = 1 if f["r1"] > 0 else -1
        if trend and np.sign(f["trend"]) != side:
            continue
        i0 = len(s.c) - hold
        e = s.o[i0]
        risk = (sl or 1.0) * f["atr_h"]
        out.append(trade(sp, s, side, i0, e, e - side * sl * f["atr_h"] if sl else None, None, True, risk))
    return out


def orb(sp: Spec, S: list[Session], stop_frac: float, tp_mult: float | None, filt: str, nr: float = 0.5,
        last_entry: int | None = None, be_at: float | None = None) -> list[dict]:
    """Opening-range breakout (Crabel 1990; Zarattini & Aziz 2023, ORB on index futures/ETFs): the first hour sets the
    range; trade the first break of its high or low, stop a fraction of the range back, target a multiple of it."""
    out = []
    for s in S:
        f = s.feat
        if not f["ok"] or f["roll_like"]:
            continue
        if filt == "narrow" and f["or_pct"] > nr:
            continue
        hi, lo = s.h[0], s.l[0]
        R = hi - lo
        if R <= 0:
            continue
        for j in range(1, len(s.c) if last_entry is None else min(len(s.c), last_entry + 1)):
            up, dn = s.h[j] > hi, s.l[j] < lo
            if up and dn:
                # Both sides in one hour. Skipping these days would drop whipsaws (mostly losers) with hindsight; the
                # OCO pair fills on the side reached first: the gapped side, else by the bar path (up bar: low first).
                o = s.o[j]
                up = o > hi or (not o < lo and s.c[j] < o)
                dn = not up
            if up or dn:
                side = 1 if up else -1
                if filt == "trend" and np.sign(f["trend"]) != side:
                    break
                lvl = hi if up else lo
                at_open = (s.o[j] - lvl) * side >= 0
                e = s.o[j] if at_open else lvl
                stop = e - side * stop_frac * R
                tp = e + side * tp_mult * R if tp_mult else None
                out.append(trade(sp, s, side, j, e, stop, tp, at_open, stop_frac * R, be_at=be_at))
                break
    return out


def noise(sp: Spec, S: list[Session], mult: float, exit_mode: str, trend: bool) -> list[dict]:
    """Noise-area momentum (Zarattini, Aziz & Barbon 2024, "Beat the Market"): a band around the open sized by the
    average move-from-open at each hour over the last 14 days; a close outside it starts a trend trade, held until
    the close or until price falls back inside the band."""
    out = []
    for s in S:
        f = s.feat
        if not f["ok"] or f["roll_like"]:
            continue
        up_b = max(s.o[0], s.prev_close) * (1 + mult * f["noise"])
        dn_b = min(s.o[0], s.prev_close) * (1 - mult * f["noise"])
        for j in range(0, len(s.c) - 1):
            side = 1 if s.c[j] > up_b[j] else -1 if s.c[j] < dn_b[j] else 0
            if not side or (trend and np.sign(f["trend"]) != side):
                continue
            i0 = j + 1
            e = s.o[i0]
            band = up_b if side > 0 else dn_b
            stop = band[j] if exit_mode == "band" else None
            bx = (lambda k, c, side=side, band=band: (c - band[k]) * side < 0) if exit_mode == "band" else None
            out.append(trade(sp, s, side, i0, e, None if stop is None or (e - stop) * side <= 0 else stop, None, True,
                             max(abs(e - band[j]), 0.5 * f["atr_h"]), band_exit=bx))
            break
    return out


def gapfade(sp: Spec, S: list[Session], z: float, sl_mult: float, tp_mode: str) -> list[dict]:
    """Overnight gap reversal (Berkman, Koch, Tuttle & Zhang 2012; Lou, Polk & Skouras 2019 "tug of war"): large
    overnight moves tend to partly reverse during the day. Fade a gap of more than z sigma at the session open."""
    out = []
    for s in S:
        f = s.feat
        if not f["ok"] or f["roll_like"] or f["sd_gap"] <= 0 or abs(f["gap"]) < z * f["sd_gap"]:
            continue
        side = -1 if f["gap"] > 0 else 1
        e = s.o[0]
        g = abs(e - s.prev_close)
        tp = s.prev_close if tp_mode == "fill" else e + side * 0.5 * g if tp_mode == "half" else None
        out.append(trade(sp, s, side, 0, e, e - side * sl_mult * g, tp, True, sl_mult * g))
    return out


STRATEGIES = {
    "IMOM": {"name": "Intraday momentum (first hour -> last hours)", "fn": imom,
             "grid": [dict(thr=t, sl=sl, hold=h, trend=tr) for t in (0.0, 0.5, 1.0) for sl in (None, 1.0) for h in (1, 2) for tr in (False, True)],
             "cite": "Gao, Han, Li & Zhou (2018) J. Financial Economics; Baltussen, Da, Lammers & Martens (2021) J. Financial Economics"},
    "ORB": {"name": "Opening-range breakout (first hour)", "fn": orb,
            "grid": [dict(stop_frac=sf, tp_mult=tp, filt=fl) for sf in (0.5, 1.0) for tp in (1.0, 2.0, 3.0, None) for fl in ("none", "trend", "narrow")],
            "cite": "Crabel (1990); Zarattini & Aziz (2023) SSRN 4416622"},
    "NOISE": {"name": "Noise-area momentum", "fn": noise,
              "grid": [dict(mult=m, exit_mode=x, trend=tr) for m in (1.0, 1.5, 2.0) for x in ("band", "close") for tr in (False, True)],
              "cite": "Zarattini, Aziz & Barbon (2024) SSRN 4824172"},
    "GAPFADE": {"name": "Overnight gap fade", "fn": gapfade,
                "grid": [dict(z=z, sl_mult=s, tp_mode=t) for z in (1.0, 1.5, 2.0) for s in (1.0, 2.0) for t in ("fill", "half", "close")],
                "cite": "Berkman, Koch, Tuttle & Zhang (2012) JFQA; Lou, Polk & Skouras (2019) J. Financial Economics"},
}


# ---------------------------------------------------------------------- statistics & optimisation
def stats(tr: list[dict], key: str = "pnl") -> dict:
    p = np.array([t[key] for t in tr], float)
    n = len(p)
    if n == 0:
        return {"n": 0}
    sd = p.std(ddof=1) if n > 1 else 0.0
    w, lo = p[p > 0], p[p <= 0]
    eq = np.cumsum(p)
    dd = float(np.max(np.maximum.accumulate(np.r_[0, eq])[1:] - eq)) if n else 0.0
    return {"n": n, "total": round(float(p.sum()), 0), "avg": round(float(p.mean()), 2), "win_pct": round(100 * len(w) / n, 1),
            "pf": round(float(w.sum() / -lo.sum()), 2) if lo.sum() < 0 else 99.0,
            "t": round(float(p.mean() / (sd / math.sqrt(n))), 2) if sd > 0 else 0.0, "max_dd": round(dd, 0),
            "avg_win": round(float(w.mean()), 0) if len(w) else 0, "avg_loss": round(float(lo.mean()), 0) if len(lo) else 0}


def optimise(sym: str, S: list[Session], split: float = 0.6, min_is: int = 25) -> list[dict]:
    """For each strategy: run the whole parameter grid, pick the best config on the first `split` of sessions
    (by t-statistic, at least `min_is` trades), and report it on the untouched remainder."""
    sp = spec(sym)
    cut = S[int(len(S) * split)].date
    res = []
    for key, st in STRATEGIES.items():
        rows = []
        for params in st["grid"]:
            tr = st["fn"](sp, S, **params)
            is_, oos = [t for t in tr if pd.Timestamp(t["date"]) < cut], [t for t in tr if pd.Timestamp(t["date"]) >= cut]
            rows.append({"params": params, "trades": tr, "is": stats(is_), "oos": stats(oos)})
        ok = [r for r in rows if r["is"].get("n", 0) >= min_is]
        best = max(ok, key=lambda r: r["is"]["t"]) if ok else None
        pos_oos = sum(1 for r in rows if r["oos"].get("n", 0) and r["oos"]["avg"] > 0) / len(rows)
        res.append({"market": sym, "strategy": key, "name": st["name"], "cite": st["cite"], "configs": len(rows),
                    "share_configs_profitable_oos": round(pos_oos, 2), "split_date": str(cut.date()),
                    "best": None if best is None else {"params": best["params"], "is": best["is"], "oos": best["oos"],
                                                       "trades": best["trades"]}})
    return res


def verdict(best: dict | None) -> str:
    if not best:
        return "NO TRADES"
    o, i = best["oos"], best["is"]
    if o.get("n", 0) < 20:
        return "TOO FEW OOS TRADES"
    if o["avg"] > 0 and o["t"] >= 1.5 and o["pf"] >= 1.15 and i["t"] >= 1.5:
        return "KEEP"
    if o["avg"] > 0 and o["t"] >= 0.8:
        return "WATCH"
    return "REJECT"


def dumps(x) -> str:
    return json.dumps(x, default=lambda o: o.item() if hasattr(o, "item") else str(o))
