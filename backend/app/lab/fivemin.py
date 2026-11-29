"""5-minute lab: session data, indicators and the confluence packages built from day-trader ideas.

Data: the intraday store (Databento 1-minute backfill when present, else Yahoo 1-/5-minute, ~60 days), resampled to
5-minute bars stamped at the bar START in New York time. Regular sessions: ES NQ YM 09:30-16:00, CL NG 09:00-14:30,
GC 08:20-13:30 (the 08:20 bar is the first full one).

Indicators (all causal):
  vwap, vwap_sd     session VWAP and the volume-weighted standard deviation of price around it (bands = vwap +/- k sd)
  z5, z15, z60      (close - vwap) in units of the 5-, 15- and 60-minute return volatility scaled to the time since the open
  ema20, ema50      on the continuous 5-minute series; ema20_15 on 15-minute closes (forward-filled)
  rsi14, rsi7       Wilder RSI on 5-minute closes
  bvc_buy           bulk volume classification (Easley, Lopez de Prado & O'Hara 2012): buy share of each bar's volume =
                    Phi(dP / sigma_dP); delta = volume x (2 x buy share - 1)
Packages (each one order per market per day, flat at the session end; the simulator from app.lab.sim):
  P1 rsi_pivot      RSI divergence at a statistical pivot band (prior close +/- k daily sigma or VWAP +/- 2 sd)
  P2 spike_flow     multi-timeframe sigma spike + opposing order flow (absorption) -> revert to the 20 EMA / VWAP
  P3 fib_ma         Fibonacci 50-61.8% pullback where a moving average / VWAP sits on the level (confluence)
  P4 micro_fakeout  small false breakout of a liquidity level (prior 1h high/low, prior-day, overnight) with RSI(7)
                    overbought/oversold, contrarian entry with a small stop beyond the sweep
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..research import hourly as H
from . import data as LD
from .sim import Order

RTH = {"ES": ("09:30", "16:00"), "NQ": ("09:30", "16:00"), "YM": ("09:30", "16:00"),
       "CL": ("09:00", "14:30"), "NG": ("09:00", "14:30"), "GC": ("08:20", "13:30")}


@dataclass
class Day5:
    sym: str
    date: str
    pos: np.ndarray
    ctx: dict = field(default_factory=dict)


def _minutes(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def load_flow(md, sym: str, tf: int = 5) -> pd.DataFrame | None:
    """Per-minute aggressor buy/sell volume from Databento trades (python -m app.tools.backfill ES --flow), if present."""
    p = Path(md.settings.cache_dir) / "intraday" / f"{sym}_flow.csv.gz"
    if not p.exists():
        return None
    f = pd.read_csv(p, index_col="ts", parse_dates=["ts"])
    f.index = f.index - pd.Timedelta(minutes=1)                       # close stamps -> bar starts
    return f.resample(f"{tf}min", label="left", closed="left")[["buy", "sell"]].sum()


def load_5m(md, sym: str, tf: int = 5) -> tuple[pd.DataFrame, str]:
    """Bars of `tf` minutes (default 5) built from the 1-minute store, stamped at the bar start."""
    from ..data import intraday
    df, src = intraday.bars(md, sym, sessions=2000)
    res = pd.to_numeric(df.get("res", 1), errors="coerce").fillna(1)
    df = df[["open", "high", "low", "close", "volume"]].rename(columns={"open": "o", "high": "h", "low": "l", "close": "c", "volume": "v"})
    df.index = df.index - pd.to_timedelta(res.to_numpy(), unit="min")     # store stamps bar CLOSE times: convert to bar starts
    g = df.resample(f"{tf}min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
    try:
        fl = load_flow(md, sym, tf)
    except Exception:  # noqa: BLE001
        fl = None
    if fl is not None and len(fl):
        g = g.join(fl, how="left")
        src += " + true order flow"
    return g, src


_ERF = np.frompyfunc(math.erf, 1, 1)


def norm_cdf(x: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + _ERF(np.asarray(x, float) / math.sqrt(2)).astype(float))


def ema(x: np.ndarray, n: int) -> np.ndarray:
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = out[i - 1] + a * (x[i] - out[i - 1])
    return out


def indicators(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    c = g["c"].to_numpy(float)
    g["rsi14"], g["rsi7"] = LD.rsi(c, 14), LD.rsi(c, 7)
    g["ema20"], g["ema50"] = ema(c, 20), ema(c, 50)
    c15 = g["c"].resample("15min", label="left", closed="left").last().dropna()
    e15 = pd.Series(ema(c15.to_numpy(float), 20), index=c15.index + pd.Timedelta(minutes=15))   # known at the 15-min close
    g["ema20_15"] = e15.reindex(g.index, method="ffill").to_numpy()
    dp = np.diff(c, prepend=c[0])
    sd_dp = pd.Series(dp).rolling(100, min_periods=30).std().shift(1).to_numpy()
    buy = norm_cdf(np.where(sd_dp > 0, dp / np.where(sd_dp > 0, sd_dp, 1), 0.0))
    g["delta"] = g["v"].to_numpy(float) * (2 * buy - 1)                 # bulk volume classification estimate
    if "buy" in g and "sell" in g:                                       # Cont, Kukanov & Stoikov: real aggressor imbalance
        real = (g["buy"] - g["sell"]).to_numpy(float)
        g["delta"] = np.where(np.isfinite(real), real, g["delta"].to_numpy(float))
    r = np.log(g["c"]).diff()
    for tf, n in (("5", 1), ("15", 3), ("60", 12)):
        rr = np.log(g["c"]).diff(n)
        g[f"sig{tf}"] = rr.rolling(300 // n * n, min_periods=60).std().shift(1).to_numpy() / math.sqrt(n)   # per-bar sigma
    g["sig1"] = r.rolling(300, min_periods=60).std().shift(1).to_numpy()
    return g


def build(md, sym: str, lookback: int = 20, tf: int = 5) -> tuple[pd.DataFrame, list[Day5], str]:
    """Daily sigma comes from the long daily history (md.daily), so no intraday sessions are spent on warm-up.
    tf = bar size in minutes (the packages are chart-style: indicator periods and lookbacks are counted in bars)."""
    g, src = load_5m(md, sym, tf) if tf != 5 else load_5m(md, sym)
    dly = md.daily[sym]
    dclose = pd.Series(dly["close"].to_numpy(float), index=pd.to_datetime(dly["date"]).dt.normalize())
    dret = np.log(dclose).diff()
    drng = pd.Series((dly["high"] - dly["low"]).to_numpy(float), index=dclose.index) if "high" in dly else dclose * 0.01
    dvol = dret.rolling(20).std()
    g = indicators(g)
    a, b = (_minutes(x) for x in RTH[sym])
    mins = g.index.hour * 60 + g.index.minute
    dates = g.index.normalize()
    pos_all = np.arange(len(g))
    days: list[Day5] = []
    prev = None
    closes: list[float] = []
    for d in sorted(set(dates[(mins >= a) & (mins < b) & (g.index.dayofweek < 5)])):
        m = (dates == d) & (mins >= a) & (mins < b)
        pos = pos_all[m]
        if len(pos) < 0.9 * (b - a) / tf:
            prev = None
            continue
        s = g.iloc[pos]
        past = dret[dret.index < d].dropna().tail(lookback)
        if prev is not None and len(past) >= 10:
            on = g[(g.index >= prev["end"]) & (g.index < g.index[pos[0]])]
            rets = past.to_numpy()
            vh = dvol[dvol.index < d].dropna().tail(250)
            ctx = {"pdh": prev["h"], "pdl": prev["l"], "pdc": prev["c"], "sd_d": float(np.std(rets) * prev["c"]),
                   "atr_d": float(drng[drng.index < d].tail(20).mean()),
                   "trend": float(np.sign(dclose[dclose.index < d].iloc[-1] - dclose[dclose.index < d].iloc[-20])) if (dclose.index < d).sum() >= 20 else 0.0,
                   "vol_pct": float((vh.iloc[:-1] < vh.iloc[-1]).mean()) if len(vh) > 20 else 0.5,
                   "onh": float(on["h"].max()) if len(on) else np.nan, "onl": float(on["l"].min()) if len(on) else np.nan}
            tp = (s["h"] + s["l"] + s["c"]) / 3
            v = s["v"].clip(lower=1)
            cv = v.cumsum()
            vwap = (tp * v).cumsum() / cv
            var = ((tp - vwap) ** 2 * v).cumsum() / cv
            ctx["vwap"] = vwap.to_numpy()
            ctx["vwap_sd"] = np.sqrt(var.clip(lower=0)).to_numpy()
            ctx["atr5"] = float((g["h"] - g["l"]).iloc[max(0, pos[0] - 1000):pos[0]].mean())
            k = np.arange(1, len(pos) + 1)
            ctx["roll_like"] = abs(s["o"].iloc[0] / prev["c"] - 1) > 6 * float(np.std(rets))
            days.append(Day5(sym, str(d.date()), pos, ctx))
        prev = {"h": float(s["h"].max()), "l": float(s["l"].min()), "c": float(s["c"].iloc[-1]), "end": g.index[pos[-1]] + pd.Timedelta(minutes=5)}
        closes.append(prev["c"])
    return g, days, src


def _arr(g):
    return {k: g[k].to_numpy(float) for k in ("o", "h", "l", "c", "v", "rsi14", "rsi7", "ema20", "ema50", "ema20_15", "delta", "sig1")}


def _ok(d):
    return not d.ctx.get("roll_like") and d.ctx["sd_d"] > 0 and d.ctx["atr5"] > 0


def _tp(e, stop, side, r):
    return e + side * r * abs(e - stop) if r else None


# ---------------------------------------------------------------------- P1 RSI divergence at a statistical pivot
def rsi_pivot(g, days, tick, pivot="daily", k=1.5, lb=24, tp="vwap", min_gap=3.0):
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        for i, j in enumerate(d.pos[6:-2], start=6):
            band_hi = d.ctx["pdc"] + k * d.ctx["sd_d"] if pivot == "daily" else d.ctx["vwap"][i] + 2 * d.ctx["vwap_sd"][i]
            band_lo = d.ctx["pdc"] - k * d.ctx["sd_d"] if pivot == "daily" else d.ctx["vwap"][i] - 2 * d.ctx["vwap_sd"][i]
            for side, at_band in ((1, A["l"][j] <= band_lo), (-1, A["h"][j] >= band_hi)):
                if not at_band or j - lb < 0:
                    continue
                w = slice(j - lb, j - 2)
                if side > 0:
                    if A["l"][j] > A["l"][w].min():
                        continue
                    k0 = (j - lb) + int(np.argmin(A["l"][w]))
                else:
                    if A["h"][j] < A["h"][w].max():
                        continue
                    k0 = (j - lb) + int(np.argmax(A["h"][w]))
                if (A["rsi14"][j] - A["rsi14"][k0]) * side < min_gap:
                    continue                                          # no divergence
                stop = (A["l"][j] if side > 0 else A["h"][j]) - side * 0.25 * d.ctx["atr5"]
                e = A["o"][j + 1]
                t = d.ctx["vwap"][i] if tp == "vwap" else _tp(e, stop, side, tp)
                if (e - stop) * side <= 0 or t is None or (t - e) * side <= 0:
                    continue
                out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "rsi_pivot")))
                break
            else:
                continue
            break
    return out


# ---------------------------------------------------------------------- P2 sigma spike + opposing flow -> moving average
def spike_flow(g, days, tick, k=2.5, tfs=2, flow_n=3, tp="ema20", stop_atr=0.5, hv=None):
    """hv: only trade when daily volatility is in its top part of the last year (Nagel 2012: liquidity-provision
    reversals pay most when volatility is high)."""
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d) or (hv is not None and d.ctx.get("vol_pct", 0) < hv):
            continue
        o0 = A["o"][d.pos[0]]
        for i, j in enumerate(d.pos[3:-2], start=3):
            if not np.isfinite(A["sig1"][j]) or A["sig1"][j] <= 0:
                continue
            mv = math.log(A["c"][j] / d.ctx["vwap"][i])
            zs = []
            for n in (1, 3, 12):                                  # 5m, 15m, 60m sigma scaled to the elapsed time
                elapsed = max(1, i + 1)
                zs.append(mv / (A["sig1"][j] * math.sqrt(n) * math.sqrt(elapsed / n)))
            hits = sum(1 for z in zs if abs(z) >= k and np.sign(z) == np.sign(mv))
            if hits < tfs:
                continue
            side = -1 if mv > 0 else 1
            flow = A["delta"][j - flow_n + 1:j + 1].sum()
            if flow * side <= 0:                                  # need volume pressing AGAINST the move (absorption)
                continue
            ext = A["h"][d.pos[0]:j + 1].max() if side < 0 else A["l"][d.pos[0]:j + 1].min()
            stop = ext - side * stop_atr * d.ctx["atr5"]
            e = A["o"][j + 1]
            t = A["ema20"][j] if tp == "ema20" else d.ctx["vwap"][i]
            if (e - stop) * side <= 0 or (t - e) * side <= 0:
                continue
            out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "spike_flow")))
            break
    return out


# ---------------------------------------------------------------------- P3 Fibonacci pullback with MA confluence
def fib_ma(g, days, tick, imp=0.75, level=0.618, ma="ema50", tol=0.25, tp="ext0"):
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        o0 = A["o"][d.pos[0]]
        for i, j in enumerate(d.pos[:-3]):
            mv = A["c"][j] - o0
            if abs(mv) < imp * d.ctx["sd_d"]:
                continue
            side = 1 if mv > 0 else -1
            seg = slice(d.pos[0], j + 1)
            ext = A["h"][seg].max() if side > 0 else A["l"][seg].min()
            base = A["l"][seg].min() if side > 0 else A["h"][seg].max()
            leg = abs(ext - base)
            lvl = ext - side * level * leg
            mav = d.ctx["vwap"][i] if ma == "vwap" else A[ma][j]
            if abs(mav - lvl) > tol * d.ctx["atr5"] * 4:
                break                                             # no confluence at the first qualifying move: skip day
            stop = ext - side * 0.886 * leg - side * 0.1 * d.ctx["atr5"]
            t = ext if tp == "ext0" else ext + side * 0.272 * leg
            if (lvl - stop) * side <= 0 or (A["c"][j] - lvl) * side <= 0:
                break
            out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, t, "fib_ma")))
            break
    return out


# ---------------------------------------------------------------------- P4 micro false breakout + RSI(7) extremes
def micro_fakeout(g, days, tick, level="hour", ob=75, max_poke=0.5, tp_r=1.5, entry="market"):
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        atr = d.ctx["atr5"]
        for j in d.pos[12:-2]:
            if level == "hour":
                hi, lo = A["h"][j - 12:j].max(), A["l"][j - 12:j].min()
            elif level == "round":                                    # Osler: stops cluster just beyond round numbers
                from .data import round_step
                st = round_step(d.ctx["atr_d"], 0.25)
                if st <= 0:
                    break
                hi, lo = (np.floor(A["c"][j - 1] / st) + 1) * st, np.ceil(A["c"][j - 1] / st - 1) * st
            else:
                hi = np.nanmax([d.ctx["pdh"], d.ctx["onh"]])
                lo = np.nanmin([d.ctx["pdl"], d.ctx["onl"]])
            side = 0
            if A["h"][j] > hi and A["c"][j] < hi and A["h"][j] - hi <= max_poke * atr and A["rsi7"][j] >= ob:
                side = -1
            elif A["l"][j] < lo and A["c"][j] > lo and lo - A["l"][j] <= max_poke * atr and A["rsi7"][j] <= 100 - ob:
                side = 1
            if not side:
                continue
            stop = (A["h"][j] if side < 0 else A["l"][j]) - side * 2 * tick
            if entry == "market":
                e = A["o"][j + 1]
                if (e - stop) * side <= 0:
                    continue
                out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, _tp(e, stop, side, tp_r), "micro_fakeout")))
            else:
                lvl = hi if side < 0 else lo
                out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, _tp(lvl, stop, side, tp_r), "micro_fakeout")))
            break
    return out


# ---------------------------------------------------------------------- Gao, Han, Li & Zhou (2018): first / last 30 minutes
def imom30(g, days, tick, thr=0.0, use12=False):
    """Return from the prior close to the end of the first 30 minutes (and optionally the 12th half-hour, the 30
    minutes before the last) predicts the last 30 minutes. Market order at the start of the last 30 minutes, flat at
    the close; protective stop 1 daily sigma away (rarely hit)."""
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d) or len(d.pos) < 14:
            continue
        r1 = A["c"][d.pos[5]] / d.ctx["pdc"] - 1                  # 6 bars = first 30 minutes
        if abs(r1) * d.ctx["pdc"] < thr * d.ctx["sd_d"] or r1 == 0:
            continue
        side = 1 if r1 > 0 else -1
        if use12:
            r12 = A["c"][d.pos[-7]] / A["c"][d.pos[-13]] - 1
            if np.sign(r12) != side:
                continue
        j = d.pos[-6]                                             # first bar of the last 30 minutes
        e = A["o"][j]
        out.append((d, Order(side, "market", e, j, d.pos[-1], e - side * d.ctx["sd_d"], None, "imom30")))
    return out


# ---------------------------------------------------------------------- MA / VWAP pullback on 5-minute bars
def ma_pullback5(g, days, tick, ma="vwap", ext=1.0, stop_atr=2.0, tp="high"):
    """Trend day (price beyond VWAP, 20 EMA beyond 50 EMA) stretched `ext` x 12-bar ranges from VWAP: limit order at
    the VWAP / 20 EMA (Brock, Lakonishok & LeBaron 1992 for moving averages; VWAP as the institutional benchmark)."""
    A = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        unit = d.ctx["atr5"] * 3
        for i, j in enumerate(d.pos[6:-6], start=6):
            vw = d.ctx["vwap"][i]
            side = 1 if (A["c"][j] > vw and A["ema20"][j] > A["ema50"][j]) else -1 if (A["c"][j] < vw and A["ema20"][j] < A["ema50"][j]) else 0
            if not side or (A["c"][j] - vw) * side < ext * unit:
                continue
            lvl = vw if ma == "vwap" else A["ema20"][j]
            stop = lvl - side * stop_atr * d.ctx["atr5"]
            ext_px = A["h"][d.pos[0]:j + 1].max() if side > 0 else A["l"][d.pos[0]:j + 1].min()
            t = ext_px if tp == "high" else _tp(lvl, stop, side, tp)
            if (A["c"][j] - lvl) * side <= 0 or (t - lvl) * side <= 0:
                break
            out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, t, "ma_pullback5")))
            break
    return out


FUNCS = {"imom30": imom30, "ma_pullback5": ma_pullback5, "rsi_pivot": rsi_pivot, "spike_flow": spike_flow, "fib_ma": fib_ma, "micro_fakeout": micro_fakeout}
GRIDS = {
    "rsi_pivot": [dict(pivot=p, k=k, tp=t) for p in ("daily", "vwap") for k in (1.0, 1.5) for t in ("vwap", 1.5, 2.0)],
    "spike_flow": [dict(k=k, tfs=n, flow_n=f, tp=t, hv=h) for k in (2.0, 2.5, 3.0) for n in (2, 3) for f in (3, 6) for t in ("ema20", "vwap") for h in (None, 0.6)],
    "fib_ma": [dict(imp=i, level=lv, ma=m, tp=t) for i in (0.5, 1.0) for lv in (0.5, 0.618) for m in ("ema50", "vwap", "ema20_15") for t in ("ext0", "ext1272")],
    "micro_fakeout": [dict(level=lv, ob=o, tp_r=t, entry=e) for lv in ("hour", "daily", "round") for o in (70, 80) for t in (1.0, 1.5, 2.5) for e in ("market", "limit")],
    "imom30": [dict(thr=t, use12=u) for t in (0.0, 0.25, 0.5) for u in (False, True)],
    "ma_pullback5": [dict(ma=m, ext=e, stop_atr=s_, tp=t) for m in ("vwap", "ema20") for e in (0.5, 1.0) for s_ in (1.0, 2.0) for t in ("high", 2.0)],
}
NAMES = {"imom30": "Intraday momentum, first -> last 30 minutes (Gao et al. 2018)", "ma_pullback5": "VWAP / 20 EMA pullback on trend days",
         "rsi_pivot": "RSI divergence at std-dev pivot / VWAP band", "spike_flow": "Multi-TF sigma spike + opposing volume -> MA",
         "fib_ma": "Fibonacci pullback + moving-average confluence", "micro_fakeout": "Micro false breakout + RSI(7) extreme"}
