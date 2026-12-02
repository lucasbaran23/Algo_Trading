"""IN-N-OUT, deeper: the trader's trade plan on top of the In-N-Out signals (docs/INNOUT.md).

PRE-REGISTERED 2026-12-02, before any result of this grid was seen. Judged before costs (the trader's request).
  Signals (decided at a 1-minute close; a new signal is the first bar of a run of signal bars):
    A  the script: RSI 14 <= 30 / >= 70 with stdev 14 above its 14-bar average;
    B  "3 sigma move": RSI 14 <= 30 / >= 70 with the close at least 3 standard deviations (20 bars) from its average;
    C  "3 sigma spike": RSI 14 <= 30 / >= 70 with stdev 20 at least 3x its average;
    D  fast: RSI 7 <= 20 / >= 80 with the close at least 3 standard deviations (20 bars) from its average.
  Entry: market at the next minute's open; or a limit 1 / 3 / 6 / 10 ticks better than the signal close, live 10
    minutes; or a limit at the nearest higher-timeframe EMA (15m / 1h / 4h / daily EMA 50 and 200, completed bars) on the
    buying side within 30 ticks, live 30 minutes. A limit fills only when price trades through it by one tick (at the
    open if the bar opens beyond it).
  Two contracts. Stop 10 / 20 / 40 ticks; contract 1 takes profit at 5 / 10 / 20 / 40 ticks (also only on a trade-
    through); then the stop moves to the entry (break-even) and contract 2 runs until RSI reaches the opposite extreme
    (overbought for a long, oversold for a short; the trader's rule) or, as the alternative, crosses back through 50;
    it then leaves at the next minute's open. Everything is out after 240 minutes. Same-minute stop and target: the
    stop first. After a limit fill, the rest of that minute counts the stop but not the target.
  Higher-timeframe EMA filter: none; support / resistance (a 15m / 1h / 4h / daily EMA 50 or 200 within 20 ticks on the
    near side: below for a long, above for a short); trend (long only above the 1-hour EMA 200, short only below).
  One position per market at a time. 4 x 6 x 3 x 4 x 2 x 3 = 1,728 settings per market.
  Walk-forward: each half-year from 2021 traded with the setting that had the best t-statistic of daily P&L on all
  earlier data; PBO (CSCV), Hansen's SPA and the deflated Sharpe over all 1,728. Markets CL and NG (the trader's) plus
  GC, ES, NQ, YM.

    cd backend && DATA_MODE=live python -m app.lab.innout2         # writes data/lab/innout2_results.json
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..strategylab import data as D
from . import innout as IO, search as S, topdown as TD

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
W = 240                                                        # minutes a trade may last
SIGNALS = {"A script": {"rsi": 14, "lo": 30, "hi": 70, "vol": "ratio", "n": 14, "k": 1.0},
           "B 3-sigma move": {"rsi": 14, "lo": 30, "hi": 70, "vol": "z", "n": 20, "k": 3.0},
           "C 3x stdev spike": {"rsi": 14, "lo": 30, "hi": 70, "vol": "ratio", "n": 20, "k": 3.0},
           "D fast 3-sigma": {"rsi": 7, "lo": 20, "hi": 80, "vol": "z", "n": 20, "k": 3.0}}
ENTRIES = ["market", "limit 1", "limit 3", "limit 6", "limit 10", "htf ema"]
STOPS, TP1S, RUNNERS, FILTERS = (10, 20, 40), (5, 10, 20, 40), ("rsi extreme", "rsi 50"), ("none", "htf s/r", "1h trend")
HTF = [(tf, ma) for tf in ("15m", "1h", "4h", "D") for ma in ("ema50", "ema200")]


def grid() -> list[dict]:
    return [{"signal": s, "entry": e, "stop": st, "tp1": tp, "runner": r, "filter": f}
            for s, e, st, tp, r, f in itertools.product(SIGNALS, ENTRIES, STOPS, TP1S, RUNNERS, FILTERS)]


def name(v: dict) -> str:
    return f"{v['signal']} | {v['entry']} | stop {v['stop']}t, TP1 {v['tp1']}t, runner to {v['runner']} | filter {v['filter']}"


class Book:
    """Every signal of one signal set with its next 240 minutes and its higher-timeframe levels."""

    def __init__(self, S_: IO.Series, m1: pd.DataFrame, htf: pd.DataFrame, sig: dict, tick: float):
        r = S_.rsi(sig["rsi"])
        ratio, z = S_.vol(sig["n"])
        if sig["vol"] == "ratio":
            vb = vs = (ratio > sig["k"]) if sig["k"] == 1.0 else (ratio >= sig["k"])
        else:
            vb, vs = z <= -sig["k"], z >= sig["k"]
        side = np.where(vb & (r <= sig["lo"]), 1, np.where(vs & (r >= sig["hi"]), -1, 0))
        start = (side != 0) & (np.r_[0, side[:-1]] != side)           # first bar of each run
        j = np.flatnonzero(start)
        j = j[j + W + 1 < S_.n]
        self.j, self.side = j, side[j].astype(float)
        cols = j[:, None] + 1 + np.arange(W)[None, :]
        # prices on the tick grid in 64-bit, so a low that touches a stop exactly is a touch (32-bit prices missed
        # some exact touches and flattered results before 2026-12-02)
        grid = lambda a: np.round(np.asarray(a, np.float64) / tick) * tick
        H, L = grid(m1["h"].to_numpy()), grid(m1["l"].to_numpy())
        self.O, self.H, self.L, self.C = grid(S_.O)[cols], H[cols], L[cols], grid(S_.C)[cols]
        self.R = r.astype(np.float32)[cols]
        self.c = grid(S_.C[j])
        self.lo, self.hi = sig["lo"], sig["hi"]
        self.tick = tick
        t = S_.idx[j]
        lv = htf.reindex(t, method="ffill")                           # completed higher-timeframe values at the decision
        self.levels = lv[[f"{tf}_{ma}" for tf, ma in HTF]].to_numpy(float)
        self.h1_ema200 = lv["1h_ema200"].to_numpy(float)
        self.day = S_.day_id[j]


def htf_levels(m1: pd.DataFrame) -> pd.DataFrame:
    """15m / 1h / 4h / daily EMA 50 and 200 on completed bars, stamped at the time each bar completes."""
    parts = []
    for tf in ("15m", "1h", "4h", "D"):
        f = TD.frame(m1, tf)
        parts.append(pd.DataFrame({f"{tf}_ema50": f["ema50"].to_numpy(), f"{tf}_ema200": f["ema200"].to_numpy()}, index=f["close_t"]))
    out = pd.concat(parts, axis=1).sort_index().ffill()
    return out[~out.index.duplicated(keep="last")]


def _first(mask: np.ndarray) -> np.ndarray:
    """Index of the first True per row, W when none."""
    has = mask.any(1)
    return np.where(has, mask.argmax(1), W)


def simulate(b: Book, v: dict) -> dict:
    """Ticks per contract of both contracts, exit bar, for every signal (before the one-position rule)."""
    n, tk, s = len(b.j), b.tick, b.side
    sc = s[:, None]
    T = np.arange(W)[None, :]
    keep = np.ones(n, bool)
    if v["filter"] == "htf s/r":
        d = (b.c[:, None] - b.levels) * sc                           # > 0: the level is on the near side
        keep = ((d >= 0) & (d <= 20 * tk)).any(1)
    elif v["filter"] == "1h trend":
        keep = np.where(s > 0, b.c > b.h1_ema200, b.c < b.h1_ema200)
    # ---- entry
    if v["entry"] == "market":
        e = np.zeros(n, int)
        fill = b.O[:, 0].astype(float)
        at_open = np.ones(n, bool)
    else:
        if v["entry"] == "htf ema":
            d = (b.c[:, None] - b.levels) * sc
            ok = (d >= 0) & (d <= 30 * tk)
            dd = np.where(ok, d, np.inf)
            k = dd.argmin(1)
            P = np.round(b.levels[np.arange(n), k] / tk) * tk          # a limit sits on the tick grid
            keep &= np.isfinite(dd.min(1))
            live = 30
        else:
            P = np.round((b.c - s * int(v["entry"].split()[1]) * tk) / tk) * tk
            live = 10
        Pc = P[:, None]
        thr = np.round((P - s * tk) / tk)[:, None] * tk                 # one tick through the limit, on the grid
        through = np.where(sc > 0, b.L <= thr, b.H >= thr) & (T < live)
        e = _first(through)
        keep &= e < W
        ee = np.minimum(e, W - 1)
        o_e = b.O[np.arange(n), ee]
        gapped = np.where(s > 0, o_e <= P, o_e >= P)
        fill = np.where(gapped, o_e, P)
        at_open = gapped
    fc = fill[:, None]
    stop = np.round((fill - s * v["stop"] * tk) / tk) * tk
    tp1 = np.round((fill + s * v["tp1"] * tk) / tk) * tk
    after = T >= e[:, None]
    hit_stop = np.where(sc > 0, b.L <= stop[:, None], b.H >= stop[:, None]) & after
    tp_from = e + np.where(at_open, 0, 1)
    tp_thr = np.round((tp1 + s * tk) / tk) * tk                        # one tick beyond the target, on the grid
    hit_tp = np.where(sc > 0, b.H >= tp_thr[:, None], b.L <= tp_thr[:, None]) & (T >= tp_from[:, None])
    ks, kt = _first(hit_stop), _first(hit_tp)
    rows = np.arange(n)
    # stop first (also when both fall in the same minute)
    stopped = ks <= kt
    ks_c = np.minimum(ks, W - 1)
    o_s = b.O[rows, ks_c]
    gap_stop = (ks > e) & np.where(s > 0, o_s < stop, o_s > stop)
    stop_px = np.where(gap_stop, o_s, stop)
    # runner after TP1
    kt_c = np.minimum(kt, W - 1)
    later = T > kt_c[:, None]
    hit_be = np.where(sc > 0, b.L <= fc, b.H >= fc) & later
    if v["runner"] == "rsi extreme":
        rsi_ok = np.where(sc > 0, b.R >= b.hi, b.R <= b.lo)
    else:
        rsi_ok = np.where(sc > 0, b.R >= 50, b.R <= 50)
    hit_rsi = rsi_ok & (T >= kt_c[:, None]) & (T < W - 1)
    kb, kr = _first(hit_be), _first(hit_rsi)
    kb_c = np.minimum(kb, W - 1)
    o_b = b.O[rows, kb_c]
    be_px = np.where(np.where(s > 0, o_b < fill, o_b > fill), o_b, fill)
    rsi_px = b.O[rows, np.minimum(kr + 1, W - 1)]
    end_px = b.C[:, -1].astype(float)
    runner_px = np.where(kb <= kr, np.where(kb < W, be_px, end_px), np.where(kr < W, rsi_px, end_px))
    runner_bar = np.where(kb <= kr, np.minimum(kb, W - 1), np.minimum(kr + 1, W - 1))
    timed = (ks >= W) & (kt >= W)
    c1 = np.where(stopped & ~timed, stop_px, np.where(timed, end_px, tp1))
    c2 = np.where(stopped & ~timed, stop_px, np.where(timed, end_px, runner_px))
    x = np.where(stopped & ~timed, ks_c, np.where(timed, W - 1, runner_bar))
    t1 = ((c1 - fill) * s / tk).astype(float)
    t2 = ((c2 - fill) * s / tk).astype(float)
    return {"keep": keep, "e": e, "x": x, "t1": t1, "t2": t2}


def one_position(b: Book, r: dict) -> np.ndarray:
    """Indices of the signals actually traded: a new one only after the previous trade is out."""
    idx = np.flatnonzero(r["keep"])
    start = b.j[idx] + 1 + r["e"][idx]
    end = b.j[idx] + 1 + r["x"][idx]
    out, busy = [], -1
    for i, a, z in zip(idx, start, end):
        if a > busy:
            out.append(i)
            busy = z
    return np.array(out, int)


def study_market(md, sym: str) -> dict:
    m1 = D.market(md, sym).m1
    S_ = IO.Series(m1, sym)
    tk, pv = IO.TICK[sym], IO.PV[sym]
    htf = htf_levels(m1)
    variants = grid()
    nd = len(S_.days)
    X = np.zeros((nd, len(variants)), np.float32)                  # $ per day, 2 contracts, before costs
    info = []
    books = {}
    ref = None
    for sname, sig in SIGNALS.items():
        b = Book(S_, m1, htf, sig, tk)
        books[sname] = len(b.j)
        for i, v in enumerate(variants):
            if v["signal"] != sname:
                continue
            r = simulate(b, v)
            sel = one_position(b, r)
            ticks = r["t1"][sel] + r["t2"][sel]                        # both contracts
            X[:, i] = np.bincount(b.day[sel], weights=ticks * tk * pv, minlength=nd)
            info.append((i, len(sel), float(ticks.mean() / 2) if len(sel) else 0.0, float((ticks > 0).mean()) if len(sel) else 0.0))
            if v == {"signal": "A script", "entry": "market", "stop": 20, "tp1": 10, "runner": "rsi extreme", "filter": "none"}:
                ref = (b, r, sel)
        del b
    info = {i: (n, avg, w) for i, n, avg, w in info}
    days = pd.DatetimeIndex(S_.days)
    act = X.any(1)
    X, days = X[act].astype(float), days[act]
    # walk-forward
    oos, picks = [], []
    for a, z in IO.halves(days.values):
        tr, te = days < a, (days >= a) & (days < z)
        if tr.sum() < 250 or not te.any():
            continue
        Xt = X[tr]
        sd = Xt.std(0, ddof=1)
        t = np.where(sd > 0, Xt.mean(0) / (sd / math.sqrt(len(Xt))), -np.inf)
        k = int(np.argmax(t))
        picks.append({"from": str(a.date()), "variant": name(variants[k]), "train_t": round(float(t[k]), 2),
                      "test_usd": round(float(X[te, k].sum())), "avg_ticks": round(info[k][1], 2)})
        oos.append(X[te, k])
    o = np.concatenate(oos)
    sdx = X.std(0, ddof=1)
    tt = np.where(sdx > 0, X.mean(0) / (sdx / math.sqrt(len(X))), -np.inf)
    order = np.argsort(-tt)
    top = [{"variant": name(variants[k]), "t": round(float(tt[k]), 2), "net_usd": round(float(X[:, k].sum())), "trades": info[k][0],
            "avg_ticks_per_contract": round(info[k][1], 2), "win_pct": round(100 * info[k][2], 1)} for k in order[:10]]
    sr = np.where(sdx > 0, X.mean(0) / sdx, 0.0)
    # how each choice does on average across the rest of the grid (median t of the settings that use it)
    effects = {}
    for key, vals in (("signal", list(SIGNALS)), ("entry", ENTRIES), ("stop", STOPS), ("tp1", TP1S), ("runner", RUNNERS), ("filter", FILTERS)):
        effects[key] = {str(val): {"median_t": round(float(np.median(tt[[i for i, v in enumerate(variants) if v[key] == val]])), 2),
                                   "median_avg_ticks": round(float(np.median([info[i][1] for i, v in enumerate(variants) if v[key] == val])), 2)}
                        for val in vals}
    # higher-timeframe EMA support / resistance near the entry: the reference plan, split by the nearest level
    b, r, sel = ref
    d = (b.c[sel][:, None] - b.levels[sel]) * b.side[sel][:, None] / tk          # ticks above support (long) / below resistance
    near = np.where(d >= 0, d, np.inf).min(1)
    against = np.where(d < 0, -d, np.inf).min(1)
    ticks = (r["t1"][sel] + r["t2"][sel]) / 2
    buckets = []
    for lab, m in (("an EMA 0-10 ticks behind the entry", near <= 10), ("10-30 ticks behind", (near > 10) & (near <= 30)),
                   ("none within 30 ticks behind", near > 30), ("an EMA 0-10 ticks in front (in the way)", against <= 10)):
        if m.any():
            buckets.append({"where": lab, "trades": int(m.sum()), "avg_ticks": round(float(ticks[m].mean()), 2),
                            "win_pct": round(100 * float((ticks[m] > 0).mean()), 1)})
    return {"market": sym, "tick_usd": tk * pv, "signals": books, "variants": len(variants), "days": int(len(days)),
            "walk_forward": {"net_usd": round(float(o.sum())), "t_daily": round(float(o.mean() / (o.std(ddof=1) / math.sqrt(len(o)))), 2),
                             "positive_halves": sum(p["test_usd"] > 0 for p in picks), "halves": len(picks), "picks": picks},
            "top10": top, "effects": effects, "share_positive": round(100 * float((X.sum(0) > 0).mean()), 1),
            "pbo": S.pbo_cscv(X, S=16), "spa": S.spa_test(X, B=500), "deflated_sharpe": S.deflated_sharpe(X[:, order[0]], sr),
            "reference_plan": {"variant": name({"signal": "A script", "entry": "market", "stop": 20, "tp1": 10, "runner": "rsi extreme", "filter": "none"}),
                               "trades": int(len(sel)), "avg_ticks": round(float(ticks.mean()), 2), "by_htf_ema": buckets}}


def main(markets: list[str] | None = None) -> None:
    import sys
    from ..config import settings
    from ..data.store import MarketData
    markets = markets or (sys.argv[1].split(",") if len(sys.argv) > 1 else ["CL", "NG", "GC", "ES", "NQ", "YM"])
    md = MarketData(settings); md.load()
    path = OUT / "innout2_results.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    for sym in markets:
        r = study_market(md, sym)
        res[sym] = r
        print(sym, "| walk-forward:", {k: r["walk_forward"][k] for k in ("net_usd", "t_daily", "positive_halves", "halves")},
              "| best:", r["top10"][0], "| PBO", r["pbo"]["pbo"], "SPA p", r["spa"]["p_spa_c"], "DSR", r["deflated_sharpe"]["dsr"],
              "| share positive", r["share_positive"], flush=True)
        OUT.mkdir(parents=True, exist_ok=True)
        cur = json.loads(path.read_text()) if path.exists() else {}
        cur[sym] = r
        path.write_text(json.dumps(cur, indent=1, default=str))


if __name__ == "__main__":
    main()
