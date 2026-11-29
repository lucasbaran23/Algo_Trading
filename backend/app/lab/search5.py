"""Edge search on 5-minute bars (Databento 1-minute history), scored at MICRO-contract costs.

    cd backend
    python -m app.lab.search5           # writes data/lab/search5.json and docs/EDGE_SEARCH_5M.md (internal)

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Same method as app/lab/search.py (hourly), on 5-minute bars built from 1-minute bars, regular session per market:
    level   or5 | or15 | or30 | or60 (high/low of the first 5, 15, 30 or 60 minutes) | on (overnight range) | pd (prior
            session high/low); on and pd start after the first hour, with price inside the range
    entry   stop (OCO stop orders at both levels) | close (5-minute close beyond, market next open) | fade (poke beyond and
            close back inside, market the other way) | retest (close beyond, then a limit back at the level)
    window  early (signal within 60 minutes of the level being set) | all (until 30 minutes before the close)
    stop    struct (opposite level; fade: poke extreme + 0.02 daily ATR) | half (range midpoint; fade: extreme + 0.1 daily ATR)
            | d10 | d20 (0.10 or 0.20 daily ATR from the entry)
    target  r1 | r2 | r3 | proj (range width; fade: opposite level) | none (session close)
    filter  none | trend | counter | narrow | wide | calm | turb ; scope All six | Indices | Commodities
  Unit: R at MICRO costs (the contracts actually traded): micro P&L ($1.50 per round turn per micro + 1 tick slippage
    per market/stop fill) divided by the micro risk. FOMC days skipped. Fills: lab simulator on 5-minute bars.
  Walk-forward, gates G1-G5 and diagnostics exactly as app/lab/search.py; finalists are re-checked on 1-minute bars.
"""
from __future__ import annotations

import argparse
import itertools
import math
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import engine as CE
from ..research import hourly as H
from . import evaluate as EV, fivemin as F, search as S, sim

ROOT = Path(__file__).resolve().parents[2]
LEVELS = ("or5", "or15", "or30", "or60", "on", "pd")
OR_BARS = {"or5": 1, "or15": 3, "or30": 6, "or60": 12}
ENTRIES, WINDOWS, TARGETS, FILTERS = S.ENTRIES, S.WINDOWS, S.TARGETS, S.FILTERS
STOPS = ("struct", "half", "d10", "d20")
BASES = list(itertools.product(LEVELS, ENTRIES, WINDOWS, STOPS, TARGETS))
MODES = S.MODES
_DATA: dict = {}


class Book5(S.Book):
    LEVELS_ = LEVELS
    BASES_ = BASES


def _usable(days, fd):
    return [d for d in days if d.date not in fd and not d.ctx.get("roll_like") and d.ctx["sd_d"] > 0
            and d.ctx.get("atr_d", 0) > 0 and len(d.pos) >= 24]


def _level(d, Hh, L, C, kind):
    p = d.pos
    if kind in OR_BARS:
        n = OR_BARS[kind]
        return float(Hh[p[0]:p[n - 1] + 1].max()), float(L[p[0]:p[n - 1] + 1].min()), int(p[n - 1]) + 1
    hi, lo = (d.ctx["onh"], d.ctx["onl"]) if kind == "on" else (d.ctx["pdh"], d.ctx["pdl"])
    if not (np.isfinite(hi) and np.isfinite(lo) and lo < C[p[11]] < hi):
        return None
    return float(hi), float(lo), int(p[11]) + 1


def signal(d, A, kind, entry, window, side):
    O, Hh, L, C = A
    lv = _level(d, Hh, L, C, kind)
    if lv is None:
        return None
    hi, lo, start = lv
    last = int(d.pos[-1])
    wend = min(start + 11, last - 6) if window == "early" else last - 6
    if hi - lo <= 0 or start > wend:
        return None
    if entry == "stop":
        return {"kind": "stop", "px": hi if side > 0 else lo, "start": start, "expiry": wend, "hi": hi, "lo": lo, "ext": None}
    for j in range(start, wend + 1):
        if entry in ("close", "retest"):
            hit = C[j] > hi if side > 0 else C[j] < lo
        else:
            hit = (L[j] < lo and C[j] >= lo) if side > 0 else (Hh[j] > hi and C[j] <= hi)
        if not hit:
            continue
        ext = L[j] if side > 0 else Hh[j]
        if entry == "retest":
            return {"kind": "limit", "px": hi if side > 0 else lo, "start": j + 1, "expiry": last - 6, "hi": hi, "lo": lo, "ext": ext}
        return {"kind": "market", "px": float(O[j + 1]), "start": j + 1, "expiry": None, "hi": hi, "lo": lo, "ext": ext}
    return None


def order(sig, entry, side, stop_m, tgt_m, atr_d, last):
    e, hi, lo = sig["px"], sig["hi"], sig["lo"]
    fade = entry == "fade"
    if stop_m in ("struct", "half"):
        if fade:
            stop = sig["ext"] - side * (0.02 if stop_m == "struct" else 0.10) * atr_d
        else:
            stop = (lo if side > 0 else hi) if stop_m == "struct" else (hi + lo) / 2
    else:
        stop = e - side * (0.10 if stop_m == "d10" else 0.20) * atr_d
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
    return sim.Order(side, sig["kind"], e, sig["start"], last, stop, tp, "search5", sig["expiry"])


def r_micro(t: dict) -> float:
    return t["pnl_micro"] / (t["risk"] / 10)


def market_worker(m: str):
    g, days = _DATA[m]
    sp = H.spec(m)
    A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    days = _usable(days, CE.fomc_days())
    n, nb = len(days), len(BASES)
    R = np.full((nb, 2, 2, n), np.nan, np.float32)
    RF = np.full((nb, 2, 2, n), np.nan, np.float32)                     # full-contract R (NG is traded with full contracts)
    E = np.full((nb, 2, 2, n), -1, np.int32)
    TK = np.full((nb, 2, 2, n), np.nan, np.float32)
    width = {k: np.full(n, np.nan) for k in LEVELS}
    bidx = {b: i for i, b in enumerate(BASES)}
    for i, d in enumerate(days):
        atr, last = d.ctx["atr_d"], int(d.pos[-1])
        for kind in LEVELS:
            lv = _level(d, A[1], A[2], A[3], kind)
            if lv is not None and lv[0] > lv[1]:
                width[kind][i] = (lv[0] - lv[1]) / atr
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
                            R[b, si, mi, i] = r_micro(t)
                            RF[b, si, mi, i] = t["pnl"] / t["risk"]
                            E[b, si, mi, i] = t["e_bar"]
                            TK[b, si, mi, i] = S._tie_key(t, *A)
    meta = {"date": np.array([d.date for d in days]), "trend": np.array([d.ctx.get("trend", 0.0) for d in days]),
            "vol_pct": np.array([d.ctx.get("vol_pct", 0.5) for d in days]), "width": width}
    meta["wmed"] = {k: S._prev_median(w, 60) for k, w in width.items()}
    meta["RF"] = RF
    return m, meta, R, E, TK


def _passes(f, d, side, w_i, wmed_i):
    if f in ("trend", "counter") and np.sign(d.ctx.get("trend", 0.0)) != (side if f == "trend" else -side):
        return False
    if f in ("narrow", "wide") and not (np.isfinite(w_i) and np.isfinite(wmed_i) and ((w_i < wmed_i) == (f == "narrow"))):
        return False
    if f in ("calm", "turb") and ((d.ctx.get("vol_pct", 0.5) < 0.5) != (f == "calm")):
        return False
    return True


def trades_for(v: tuple, date_from: str, date_to: str, mode: str = "ohlc", one_min: dict | None = None) -> list[dict]:
    """Full trade records for variant v. With one_min = {market: 1-minute OHLC frame (bar-start index)}, the same
    orders are simulated on 1-minute bars instead (the finer check)."""
    lvl, ent, win, st, tg = BASES[v[0]]
    f, scope = v[1], v[2]
    fd = CE.fomc_days()
    out = []
    for m in S.SCOPES[scope]:
        g, days = _DATA[m]
        sp = H.spec(m)
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        g1 = one_min.get(m) if one_min else None
        A1 = tuple(g1[k].to_numpy(float) for k in ("o", "h", "l", "c")) if g1 is not None else None
        ud = _usable(days, fd)
        w = np.full(len(ud), np.nan)
        for i, d in enumerate(ud):
            lv = _level(d, A[1], A[2], A[3], lvl)
            if lv is not None and lv[0] > lv[1]:
                w[i] = (lv[0] - lv[1]) / d.ctx["atr_d"]
        wmed = S._prev_median(w, 60)
        for i, d in enumerate(ud):
            if not (date_from <= d.date <= date_to):
                continue
            cands = []
            for side in (1, -1):
                if not _passes(f, d, side, w[i], wmed[i]):
                    continue
                sig = signal(d, A, lvl, ent, win, side)
                od = order(sig, ent, side, st, tg, d.ctx["atr_d"], int(d.pos[-1])) if sig else None
                if not od:
                    continue
                if A1 is not None:
                    i0 = g1.index.searchsorted(g.index[od.start])
                    i1 = g1.index.searchsorted(g.index[od.end] + pd.Timedelta(minutes=5)) - 1
                    ex = None if od.expiry is None else int(g1.index.searchsorted(g.index[od.expiry] + pd.Timedelta(minutes=5)) - 1)
                    if i1 <= i0:
                        continue
                    od = sim.Order(od.side, od.kind, od.level, int(i0), int(i1), od.stop, od.tp, "1m", ex)
                    t = sim.run_np(*A1, od, sp.tick, sp.pv, mode)
                    idx = g1.index
                    if t:
                        t["tk"] = S._tie_key(t, *A1)
                else:
                    t = sim.run_np(*A, od, sp.tick, sp.pv, mode)
                    idx = g.index
                    if t:
                        t["tk"] = S._tie_key(t, *A)
                if t:
                    t["_idx"] = idx
                    cands.append(t)
            if not cands:
                continue
            if len(cands) == 2 and cands[0]["e_bar"] == cands[1]["e_bar"]:
                t = min(cands, key=(lambda x: x["tk"]) if mode == "ohlc" else r_micro)
            else:
                t = min(cands, key=lambda x: x["e_bar"])
            idx = t.pop("_idx")
            for c in cands:
                c.pop("_idx", None)
            gross = (t["exit"] - t["entry"]) * t["side"] * sp.pv
            step = pd.Timedelta(minutes=1 if A1 is not None else 5)
            t.update(market=m, date=d.date, R=r_micro(t), score=1.0, gross=gross,
                     t_entry=idx[t["e_bar"]], t_exit=idx[t["x_bar"]] + step)
            out.append(t)
    return out


def load_one_minute(md) -> dict:
    from ..data import intraday
    out = {}
    for m in EV.MARKETS:
        df, _ = intraday.bars(md, m, sessions=5000)
        df = df[df.get("res", 1) == 1] if "res" in df else df
        g1 = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"]})
        g1.index = g1.index - pd.Timedelta(minutes=1)                 # close stamps -> bar starts
        out[m] = g1.sort_index()
    return out


def run(md, procs: int = 4, B: int = 1000) -> dict:
    global _DATA
    built = {m: F.build(md, m) for m in EV.MARKETS}
    _DATA = {m: b[:2] for m, b in built.items()}
    src = {m: b[2] for m, b in built.items()}
    with Pool(procs) as pool:
        res = pool.map(market_worker, EV.MARKETS)
    bk = Book5(res)
    K, nd = len(bk.variants), len(bk.dates)
    agg = {}
    X = np.zeros((nd, K), np.float32)
    Xw = np.zeros((nd, K), np.float32)
    ntr = np.zeros(K)
    gap = np.full(K, np.nan)
    for mi, mode in enumerate(MODES):
        Ssum = np.zeros((nd, K), np.float32)
        N = np.zeros((nd, K), np.float32)
        Q = np.zeros((nd, K), np.float32)
        for k, v in enumerate(bk.variants):
            r, _ = bk.combine(v, mi)
            Ssum[:, k], N[:, k], Q[:, k] = bk.daily(r)
        if mode == "ohlc":
            X[:] = Ssum
            ntr = N.sum(0)
        else:
            Xw[:] = Ssum
            with np.errstate(invalid="ignore", divide="ignore"):
                gap = X.sum(0) / ntr - Ssum.sum(0) / N.sum(0)
        agg[mode] = (np.cumsum(Ssum, 0), np.cumsum(N, 0), np.cumsum(Q, 0))
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "gates": S.GATES, "variants": K, "days": nd,
           "from": str(bk.dates[0]), "to": str(bk.dates[-1]), "rows": int(len(bk.mkt)), "sources": src, "unit": "R at micro costs"}
    wf = S.walk_forward(bk, agg)
    rep["walk_forward"] = {k: v for k, v in wf.items() if k != "picks"}
    keep = ntr >= S.MIN_TRADES_SNOOP
    Xk = X[:, keep]
    rep["spa"] = S.spa_test(Xk, B=B)
    rep["pbo"] = S.pbo_cscv(Xk)
    dec = keep & (gap <= 0.02)
    rep["diagnostics"] = {"spa_worst_case_fills": S.spa_test(Xw[:, keep], B=B), "decidable_variants": int(dec.sum()),
                          "spa_decidable": S.spa_test(X[:, dec], B=B) if dec.sum() > 1 else None,
                          "pbo_decidable": S.pbo_cscv(X[:, dec]) if dec.sum() > 1 else None}
    sd = Xk.std(0, ddof=1)
    srs = np.where(sd > 0, Xk.mean(0) / np.where(sd > 0, sd, 1), 0)
    kv = [v for v, k in zip(bk.variants, keep) if k]
    kb = int(np.argmax(srs))
    rep["full_sample_best"] = {"variant": bk.name(kv[kb]), "trades": S.tstats(bk.combine(kv[kb], 0)[0]),
                               "worst_case": S.tstats(bk.combine(kv[kb], 1)[0]), "deflated_sharpe": S.deflated_sharpe(Xk[:, kb].astype(float), srs)}
    order_ = np.argsort(-srs)[:15]
    rep["top_in_sample"] = [{"variant": bk.name(kv[i]), "daily_sharpe": round(float(srs[i]), 4), "trades": S.tstats(bk.combine(kv[i], 0)[0]),
                             "worst_case": S.tstats(bk.combine(kv[i], 1)[0])} for i in order_]
    # walk-forward trades with full records, the 1-minute re-check, and the prop replay (micro sizing)
    wf_tr = []
    for v, c, end in wf["picks"]:
        wf_tr += trades_for(v, str(bk.dates[c]), str(bk.dates[end - 1]))
    rep["walk_forward"]["resimulated_check"] = S.tstats(np.array([t["R"] for t in wf_tr]))
    one = load_one_minute(md)
    checks = []
    seen = set()
    for v in [kv[i] for i in order_[:3]] + [v for v, _, _ in wf["picks"]]:
        if v in seen:
            continue
        seen.add(v)
        a = trades_for(v, "2000", "2100")
        b = trades_for(v, "2000", "2100", one_min=one)
        pa = {(t["market"], t["date"]): t["R"] for t in a}
        pb = {(t["market"], t["date"]): t["R"] for t in b}
        keys = sorted(pa.keys() & pb.keys())
        x, y = np.array([pa[k] for k in keys]), np.array([pb[k] for k in keys])
        dl = x - y
        checks.append({"variant": bk.name(v), "n": len(keys), "five_min": S.tstats(x), "one_min": S.tstats(y),
                       "bias_r": round(float(dl.mean()), 4) if len(dl) else None,
                       "bias_t": round(float(dl.mean() / (dl.std(ddof=1) / math.sqrt(len(dl)))), 2) if len(dl) > 2 and dl.std() > 0 else 0.0})
    rep["diagnostics"]["one_minute_check"] = checks
    wf1 = []
    for v, c, end in wf["picks"]:
        wf1 += trades_for(v, str(bk.dates[c]), str(bk.dates[end - 1]), one_min=one)
    rep["walk_forward"]["oos_one_minute"] = S.tstats(np.array([t["R"] for t in wf1]))
    oos_days = [str(x) for x in bk.dates[S.WF_FIRST:]]
    rep["prop"] = S.prop_frontier(wf_tr, oos_days) if wf_tr else {}
    o, w = rep["walk_forward"]["oos"], rep["walk_forward"]["oos_worst"]
    pf = o.get("pf") or 0
    rep["gates_result"] = {
        "G1_walk_forward": bool(o.get("n", 0) >= S.GATES["n"] and (o.get("avg_r") or 0) > 0 and (o.get("t") or 0) >= S.GATES["t"] and pf >= S.GATES["pf"]),
        "G2_worst_case": bool((w.get("avg_r") or -1) > 0),
        "G3_spa": bool(rep["spa"]["p_spa_c"] <= S.GATES["spa_p"]),
        "G4_pbo": bool(rep["pbo"]["pbo"] < S.GATES["pbo"]),
        "G5_periods": bool(wf["periods_positive"] >= S.GATES["pos_periods"]),
    }
    rep["edge_found"] = all(rep["gates_result"].values())
    return rep


def markdown(rep: dict) -> str:
    txt = S.markdown(rep)
    txt = txt.replace("# Edge search: CHAMELEON / WIZARD variants with data-snooping control (internal)",
                      "# Edge search on 5-minute bars, micro-contract costs (internal)")
    txt = txt.replace("hourly bars", "5-minute bars (from Databento 1-minute)").replace("`app/lab/search.py`", "`app/lab/search5.py`")
    L = ["", "## 1-minute re-check (same orders simulated on 1-minute bars)", "",
         f"Walk-forward out-of-sample trades on 1-minute bars: {rep['walk_forward'].get('oos_one_minute')}", "",
         "| Variant | Pairs | 5-minute avg R (t) | 1-minute avg R (t) | 5-minute bias R (t) |", "|---|---|---|---|---|"]
    for x in rep["diagnostics"].get("one_minute_check", []):
        L.append(f"| `{x['variant']}` | {x['n']} | {x['five_min'].get('avg_r')} ({x['five_min'].get('t')}) | "
                 f"{x['one_min'].get('avg_r')} ({x['one_min'].get('t')}) | {x['bias_r']} ({x['bias_t']}) |")
    return txt + "\n".join(L) + "\n"


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--bootstrap", type=int, default=1000)
    a = ap.parse_args()
    md = MarketData(Settings())
    md.load()
    rep = run(md, a.procs, a.bootstrap)
    out = ROOT / "data" / "lab"
    out.mkdir(parents=True, exist_ok=True)
    (out / "search5.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "EDGE_SEARCH_5M.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
