"""IN-N-OUT: the trader's TradingView 1-minute strategy (RSI extreme + standard-deviation spike, stop-and-reverse),
replicated, tested on 7 years of 1-minute bars and optimised walk-forward.

The TradingView script (Pine v4, "Custom Strategy"): RSI 14 of the close; stdev 14 of the close (population);
avgStdDev = SMA 14 of the stdev; BUY when stdev > avgStdDev and RSI <= 30, SELL when stdev > avgStdDev and RSI >= 70;
strategy.entry / strategy.close on the opposite signal = always in the market, stop-and-reverse, no stop, no target;
orders fill at the next bar's open; 1 contract; no commission. Replicated on CL 1-minute bars for 2026-11-08 to
2026-12-01: 171 trades, 64.3% winners, PF 1.16, largest win / loss $1,300 / -$2,380 (TradingView: 172, 65.1%, 1.14,
$1,300 / -$2,380); the prices matched TradingView's export on every overlapping minute.

PRE-REGISTERED 2026-12-02, before any multi-year result was seen. Judged BEFORE COSTS at the trader's request (P&L
per contract at the next bar's open, as TradingView fills); the cost hurdle is reported beside it.
  Grid (504 variants): RSI length 7 / 14 / 21; RSI levels 30-70 / 25-75 / 20-80; volatility filter either
  (a) stdev(n) / SMA(stdev, n) >= k with n 14 / 20 and k 1 / 1.5 / 2 / 3 (k = 1 is the script; the trader's "3 sigma"
  read as a 3x volatility spike) or (b) the close at least z = 2 / 2.5 / 3 standard deviations (n 14 / 20) away from its
  n-bar average on the side of the trade (the "3 sigma move" reading); exit either stop-and-reverse on the opposite
  signal (the script) or flat when RSI crosses back through 50 (and reverse on an opposite signal); trading hours either
  all (the script) or entries only in the regular session (CL / NG 09:00-14:30, GC 08:20-13:30, ES / NQ / YM
  09:30-16:00) and flat at its end.
  Gaps across the daily break or a weekend larger than 0.6% of price are left out of the P&L (contract rolls in the
  continuous series hide there); smaller gaps count.
  Walk-forward: at the start of every half-year from 2021, choose the variant with the highest t-statistic of daily
  P&L on all earlier data, trade it for the next half-year; the chained out-of-sample half-years are the result.
  Also reported: the script's own settings year by year; probability of backtest overfitting (CSCV, 16 blocks);
  Hansen's SPA test (stationary bootstrap) over all 504; deflated Sharpe of the best full-sample variant.
  Markets: CL (the trader's), and NG, GC, ES, NQ, YM. Gate: an edge needs the walk-forward result above 0 with t >= 2
  and the best variant surviving PBO < 0.5 and SPA p < 0.05.

    cd backend && DATA_MODE=live python -m app.lab.innout          # writes data/lab/innout_results.json
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..strategylab import data as D
from . import search as S

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
PV = {"CL": 1000.0, "NG": 10000.0, "GC": 100.0, "ES": 50.0, "NQ": 20.0, "YM": 5.0}            # $ per point, full contract
TICK = {"CL": 0.01, "NG": 0.001, "GC": 0.1, "ES": 0.25, "NQ": 0.25, "YM": 1.0}
SCRIPT = {"rsi": 14, "lo": 30, "hi": 70, "vol": "ratio", "n": 14, "k": 1.0, "exit": "reverse", "hours": "all"}
GAP_LIMIT = 0.006


def grid() -> list[dict]:
    out = []
    for rsi, (lo, hi) in itertools.product((7, 14, 21), ((30, 70), (25, 75), (20, 80))):
        vols = [("ratio", n, k) for n in (14, 20) for k in (1.0, 1.5, 2.0, 3.0)] + [("z", n, z) for n in (14, 20) for z in (2.0, 2.5, 3.0)]
        for (vol, n, k), ex, hrs in itertools.product(vols, ("reverse", "rsi50"), ("all", "rth")):
            out.append({"rsi": rsi, "lo": lo, "hi": hi, "vol": vol, "n": n, "k": k, "exit": ex, "hours": hrs})
    return out


def name(p: dict) -> str:
    v = f"stdev{p['n']}>={p['k']:g}x avg" if p["vol"] == "ratio" else f"|z{p['n']}|>={p['k']:g}"
    return f"RSI{p['rsi']} {p['lo']}/{p['hi']}, {v}, {'reverse' if p['exit'] == 'reverse' else 'out at RSI 50'}, {'all hours' if p['hours'] == 'all' else 'RTH only'}"


class Series:
    """1-minute arrays and cached indicators of one market."""

    def __init__(self, m1: pd.DataFrame, sym: str):
        m = m1[["o", "h", "l", "c"]].astype(float)
        self.sym, self.idx = sym, m.index
        self.O, self.C = m["o"].to_numpy(), m["c"].to_numpy()
        n = len(m)
        inc = np.r_[self.O[1:] - self.O[:-1], 0.0]
        dt = np.r_[(m.index[1:] - m.index[:-1]).total_seconds() / 60, 0]
        gap = np.r_[np.abs(self.O[1:] - self.C[:-1]) / self.C[:-1], 0]
        bad = (dt >= 50) & (gap > GAP_LIMIT)
        inc[bad] = (self.C - self.O)[bad]                    # keep the bar's own move, drop the gap to the next session
        self.inc = inc
        day = (m.index + pd.Timedelta(hours=6)).normalize()  # 18:00 ET starts the next trading day
        self.days, self.day_id = np.unique(day.values, return_inverse=True)
        a, b = (D._minutes(x) for x in D.RTH[sym])
        mins = np.asarray(m.index.hour * 60 + m.index.minute)
        wk = np.asarray(m.index.dayofweek < 5)
        self.rth = (mins >= a) & (mins < b) & wk
        self.rth_end = (mins == b - 1) & wk
        self._rsi, self._sd = {}, {}
        self.n = n

    def rsi(self, L: int) -> np.ndarray:
        if L not in self._rsi:
            d = np.diff(self.C, prepend=self.C[0])
            up = pd.Series(np.clip(d, 0, None)).ewm(alpha=1 / L, adjust=False).mean().to_numpy()
            dn = pd.Series(np.clip(-d, 0, None)).ewm(alpha=1 / L, adjust=False).mean().to_numpy()
            with np.errstate(divide="ignore", invalid="ignore"):
                self._rsi[L] = np.where(dn == 0, 100.0, 100 - 100 / (1 + up / dn))
        return self._rsi[L]

    def vol(self, n: int):
        if n not in self._sd:
            s = pd.Series(self.C)
            sd = s.rolling(n).std(ddof=0)
            avg = sd.rolling(n).mean()
            mean = s.rolling(n).mean()
            with np.errstate(divide="ignore", invalid="ignore"):
                self._sd[n] = ((sd / avg).to_numpy(), ((s - mean) / sd).to_numpy())
        return self._sd[n]


def positions(S_: Series, p: dict) -> np.ndarray:
    """The position decided at each bar's close (+1 long, -1 short, 0 flat)."""
    r = S_.rsi(p["rsi"])
    ratio, z = S_.vol(p["n"])
    if p["vol"] == "ratio":
        vb = vs = (ratio > p["k"]) if p["k"] == 1.0 else (ratio >= p["k"])
    else:
        vb, vs = z <= -p["k"], z >= p["k"]
    buy = vb & (r <= p["lo"])
    sell = vs & (r >= p["hi"])
    if p["hours"] == "rth":
        buy &= S_.rth
        sell &= S_.rth
    e = np.full(S_.n, np.nan)
    if p["exit"] == "rsi50":
        cross = (np.r_[False, (r[1:] - 50) * (r[:-1] - 50) < 0])
        e[cross] = 0.0
    if p["hours"] == "rth":
        e[S_.rth_end] = 0.0
    e[buy] = 1.0
    e[sell] = -1.0
    return pd.Series(e).ffill().fillna(0.0).to_numpy()


def run(S_: Series, p: dict, delay: int = 0):
    """Per-bar P&L (points per contract) and the trades of one variant. Orders decided at a bar's close fill at the next
    bar's open, as in TradingView."""
    pos = positions(S_, p)
    q = np.r_[np.zeros(1 + delay), pos[:-1 - delay]]           # position held from this bar's open to the next open
                                                               # (delay = extra bars before the fill, a robustness check)
    pnl = q * S_.inc
    chg = np.flatnonzero(np.r_[True, q[1:] != q[:-1]])
    ends = np.r_[chg[1:], S_.n]
    cs = np.r_[0.0, np.cumsum(pnl)]
    seg_pnl = cs[ends] - cs[chg]
    held = q[chg] != 0
    trades = seg_pnl[held]
    trade_day = S_.day_id[chg[held]]
    return pnl, trades, trade_day


def daily(S_: Series, pnl: np.ndarray) -> np.ndarray:
    return np.bincount(S_.day_id, weights=pnl, minlength=len(S_.days))


def summary(S_: Series, trades: np.ndarray, d: np.ndarray, mask_days: np.ndarray | None = None) -> dict:
    pv = PV[S_.sym]
    if mask_days is not None:
        d = d[mask_days]
    if len(trades) == 0:
        return {"trades": 0}
    w, l = trades[trades > 0], trades[trades < 0]
    sd = d.std(ddof=1)
    cum = np.cumsum(d)
    return {"trades": int(len(trades)), "per_day": round(len(trades) / max(len(d), 1), 1), "net_usd": round(float(trades.sum() * pv)),
            "avg_usd": round(float(trades.mean() * pv), 2), "avg_ticks": round(float(trades.mean() / TICK[S_.sym]), 2),
            "win_pct": round(100 * float((trades > 0).mean()), 1), "pf": round(float(w.sum() / -l.sum()), 3) if len(l) else None,
            "t_daily": round(float(d.mean() / (sd / math.sqrt(len(d)))), 2) if sd > 0 else None,
            "max_dd_usd": round(float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max() * pv))}


def halves(days: np.ndarray) -> list[tuple]:
    d = pd.DatetimeIndex(days)
    out = []
    for y in range(2021, d.max().year + 1):
        for h in (1, 7):
            a = pd.Timestamp(y, h, 1)
            b = pd.Timestamp(y + (h == 7), 7 if h == 1 else 1, 1)
            if a <= d.max():
                out.append((a, b))
    return out


def study(m1: pd.DataFrame, sym: str, variants: list[dict]) -> dict:
    S_ = Series(m1, sym)
    X, nt = np.zeros((len(S_.days), len(variants))), np.zeros(len(variants), int)
    tr_all = {}
    for i, p in enumerate(variants):
        pnl, trades, tday = run(S_, p)
        X[:, i] = daily(S_, pnl)
        nt[i] = len(trades)
        if p == SCRIPT:
            tr_all["script"] = (trades, tday)
    days = pd.DatetimeIndex(S_.days)
    active = X.any(axis=1)                                     # days the market traded
    X, days = X[active], days[active]
    pv = PV[sym]
    if "script" not in tr_all:                                 # a sub-family without the script's own settings
        script = None
    else:
        script = _script_view(S_, X, variants, tr_all, days, pv)
    return _study_rest(S_, X, nt, variants, days, script, sym, pv)


def _script_view(S_, X, variants, tr_all, days, pv):
    tr, tday = tr_all["script"]
    dfull = X[:, variants.index(SCRIPT)]
    tdays = pd.DatetimeIndex(S_.days[tday])
    by_year = {}
    for y in sorted(set(days.year)):
        sel = tdays.year == y
        by_year[str(y)] = {"trades": int(sel.sum()), "net_usd": round(float(tr[sel].sum() * pv)), "avg_usd": round(float(tr[sel].mean() * pv), 2) if sel.any() else None,
                           "win_pct": round(100 * float((tr[sel] > 0).mean()), 1) if sel.any() else None}
    return {**summary(S_, tr, dfull), "by_year": by_year}


def _study_rest(S_, X, nt, variants, days, script, sym, pv):
    # walk-forward selection
    oos, picks = [], []
    for a, b in halves(days.values):
        train = days < a
        test = (days >= a) & (days < b)
        if train.sum() < 250 or not test.any():
            continue
        Xt = X[train]
        sd = Xt.std(0, ddof=1)
        t = np.where(sd > 0, Xt.mean(0) / (sd / math.sqrt(len(Xt))), -np.inf)
        best = int(np.argmax(t))
        picks.append({"from": str(a.date()), "variant": name(variants[best]), "train_t": round(float(t[best]), 2),
                      "test_usd": round(float(X[test, best].sum() * pv)), "test_days": int(test.sum())})
        oos.append(X[test, best])
    o = np.concatenate(oos) if oos else np.array([])
    wf = {"days": int(len(o)), "net_usd": round(float(o.sum() * pv)), "avg_day_usd": round(float(o.mean() * pv), 2) if len(o) else None,
          "t_daily": round(float(o.mean() / (o.std(ddof=1) / math.sqrt(len(o)))), 2) if len(o) > 2 and o.std() > 0 else None,
          "positive_halves": int(sum(1 for p in picks if p["test_usd"] > 0)), "halves": len(picks), "picks": picks}
    # best full-sample variant, overfitting checks
    sdx = X.std(0, ddof=1)
    tt = np.where(sdx > 0, X.mean(0) / (sdx / math.sqrt(len(X))), -np.inf)
    b = int(np.argmax(tt))
    sr = np.where(sdx > 0, X.mean(0) / sdx, 0.0)
    best = {"variant": name(variants[b]), "t_daily": round(float(tt[b]), 2), "net_usd": round(float(X[:, b].sum() * pv)), "trades": int(nt[b]),
            "avg_trade_usd": round(float(X[:, b].sum() * pv / max(nt[b], 1)), 2)}
    top = np.argsort(-tt)[:10]
    return {"market": sym, "days": int(len(days)), "from": str(days.min().date()), "to": str(days.max().date()),
            "script": script, "walk_forward": wf, "best_full_sample": best,
            "top10": [{"variant": name(variants[i]), "t_daily": round(float(tt[i]), 2), "net_usd": round(float(X[:, i].sum() * pv)), "trades": int(nt[i])} for i in top],
            "share_variants_positive": round(100 * float((X.sum(0) > 0).mean()), 1),
            "pbo": S.pbo_cscv(X, S=16), "spa": S.spa_test(X, B=500), "deflated_sharpe": S.deflated_sharpe(X[:, b], sr)}


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    variants = grid()
    assert SCRIPT in variants
    res = {"variants": len(variants), "markets": {}}
    for sym in ("CL", "NG", "GC", "ES", "NQ", "YM"):
        res["markets"][sym] = study(D.market(md, sym).m1, sym, variants)
        r = res["markets"][sym]
        print(sym, "script:", {k: r["script"][k] for k in ("trades", "net_usd", "avg_usd", "win_pct", "pf", "t_daily")},
              "| walk-forward:", {k: r["walk_forward"][k] for k in ("net_usd", "t_daily", "positive_halves", "halves")},
              "| best:", r["best_full_sample"], "| PBO", r["pbo"]["pbo"], "SPA p", r["spa"]["p_spa_c"], "DSR", r["deflated_sharpe"]["dsr"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "innout_results.json").write_text(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------- the Signal Lab panel
_SERIES: dict = {}
LIMITS = {"rsi": (2, 50), "lo": (5, 49), "hi": (51, 95), "n": (5, 100), "k": (0.5, 5.0), "delay": (0, 3)}


def clean(params: dict | None) -> dict:
    p = {**SCRIPT, "delay": 0, **{k: v for k, v in (params or {}).items() if v is not None}}
    out = {}
    for k in ("rsi", "lo", "hi", "n", "delay"):
        v = int(float(p[k]))
        lo, hi = LIMITS[k]
        if not lo <= v <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        out[k] = v
    k = float(p["k"])
    if not LIMITS["k"][0] <= k <= LIMITS["k"][1]:
        raise ValueError("the volatility threshold must be between 0.5 and 5")
    out["k"] = k
    for key, allowed in (("vol", ("ratio", "z")), ("exit", ("reverse", "rsi50")), ("hours", ("all", "rth"))):
        if p[key] not in allowed:
            raise ValueError(f"{key} must be one of {allowed}")
        out[key] = p[key]
    return out


def _series(md, sym: str) -> Series:
    mk = D.market(md, sym)
    key = (len(mk.m1), str(mk.m1.index[-1]))
    hit = _SERIES.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    s = Series(mk.m1, sym)
    _SERIES[sym] = (key, s)
    return s


def view(md, sym: str, params: dict | None = None) -> dict:
    """Backtest of one In-N-Out setting on the full 1-minute history (before costs, TradingView fills), with the study's
    walk-forward verdict for the market and where the strategy stands on the latest bar."""
    if sym not in PV:
        raise ValueError(f"market must be one of {list(PV)}")
    p = clean(params)
    S_ = _series(md, sym)
    pnl, trades, tday = run(S_, p, p["delay"])
    d = daily(S_, pnl)
    act = np.flatnonzero(d != 0)
    days = pd.DatetimeIndex(S_.days)
    pv, tk = PV[sym], TICK[sym]
    s = summary(S_, trades, d[act]) if len(trades) else {"trades": 0}
    by_year = []
    tdays = pd.DatetimeIndex(S_.days[tday]) if len(trades) else pd.DatetimeIndex([])
    for y in sorted(set(days[act].year)):
        sel = tdays.year == y
        if sel.any():
            by_year.append({"year": int(y), "trades": int(sel.sum()), "net_usd": round(float(trades[sel].sum() * pv)),
                            "avg_ticks": round(float(trades[sel].mean() / tk), 2), "win_pct": round(100 * float((trades[sel] > 0).mean()), 1)})
    cum = np.cumsum(d[act]) * pv
    step = max(1, len(act) // 200)
    eq = [[str(days[act][i].date()), round(float(cum[i]))] for i in range(0, len(act), step)]
    if len(act) and eq[-1][0] != str(days[act][-1].date()):
        eq.append([str(days[act][-1].date()), round(float(cum[-1]))])
    # where it stands now
    r = S_.rsi(p["rsi"]); ratio, z = S_.vol(p["n"])
    last = S_.n - 1
    vb = ratio[last] >= p["k"] if p["vol"] == "ratio" else z[last] <= -p["k"]
    vs = ratio[last] >= p["k"] if p["vol"] == "ratio" else z[last] >= p["k"]
    sig = "BUY" if vb and r[last] <= p["lo"] else "SELL" if vs and r[last] >= p["hi"] else "none"
    pos = positions(S_, p)
    sig_idx = np.flatnonzero(np.r_[False, pos[1:] != pos[:-1]])
    now = {"bar": str(S_.idx[last]), "close": float(S_.C[last]), "rsi": round(float(r[last]), 1), "stdev_ratio": round(float(ratio[last]), 2),
           "z": round(float(z[last]), 2), "signal_on_last_bar": sig, "position": {1: "LONG", -1: "SHORT", 0: "FLAT"}[int(pos[last])],
           "since": str(S_.idx[sig_idx[-1]]) if len(sig_idx) else None}
    study = {}
    for f, key in (("innout_results.json", "grid"), ("innout_three_sigma.json", "three_sigma")):
        fp = OUT / f
        if fp.exists():
            j = json.loads(fp.read_text())
            m = j["markets"][sym] if "markets" in j else j.get(sym)
            if m:
                study[key] = {"walk_forward": {k: m["walk_forward"][k] for k in ("net_usd", "t_daily", "positive_halves", "halves")},
                              "best": m["best_full_sample"], "pbo": m["pbo"]["pbo"], "spa_p": m["spa"]["p_spa_c"]}
    sub_tick = s.get("avg_ticks") is not None and abs(s["avg_ticks"]) < 1
    return {"market": sym, "params": p, "name": name(p), "from": str(days[act][0].date()) if len(act) else None,
            "to": str(days[act][-1].date()) if len(act) else None, "summary": s, "by_year": by_year, "equity": eq, "now": now, "study": study,
            "tick_usd": round(tk * pv, 2),
            "notes": ["Before costs, filled at the next bar's open like TradingView (no slippage, no commission). Contract rolls in the "
                      "continuous series are left out of the P&L.",
                      ("The average trade is smaller than one tick: buying at the offer and selling at the bid costs about a tick per round "
                       "trip, so this result cannot be captured with market orders." if sub_tick else
                       "Check the 'fill 1 minute later' setting: a real edge survives it; bid-ask bounce does not."),
                      "Settings tried here are extra tests on the same history: the walk-forward line is the honest one."]}
