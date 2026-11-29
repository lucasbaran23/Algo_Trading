"""One strategy per market: a per-market edge search over the whole strategy library (Databento history).

    cd backend
    python -m app.lab.search_mkt        # writes data/lab/search_mkt.json and docs/MARKET_STRATEGIES.md (internal)

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Goal: for each market separately (ES NQ YM GC CL NG), find a rule that is profitable for THAT market. The products are
  then the best index-market rule and the best commodity-market rule, if any passes.
  Contracts and costs: micro contracts for ES NQ YM GC CL ($1.50 per round turn per micro + 1 tick per market/stop fill,
    sized only in micros); NG in whole full-size contracts ($4.50 + 1 tick). Unit: R in those contracts.
  Library (every item is a trial for the market):
    A  6,720 level strategies on 5-minute bars (app/lab/search5.py: or5/15/30/60, overnight, prior day x stop / close /
       fade / retest entries x 2 windows x 4 stops x 5 targets x 7 filters)
    B  816 package settings on 1/2/3/5/15/30-minute charts (app/lab/search_tf.py: RSI divergence at pivots, sigma spike +
       opposing flow, Fibonacci + MA, micro false breakout, VWAP/EMA pullback)
    C  72 noise-area intraday momentum rules (Zarattini, Aziz and Barbon 2024, 'Beat the Market'): the band around the day's
       open (max/min of open and prior close) widened by mult x the average absolute move from the open at that time of
       day over the last 14 sessions; checked every 15/30/60 minutes; enter when a check closes outside the band; exit
       when a check closes back past the trailing level (band, VWAP, or the tighter of both), optionally also intrabar
       at that level; optional re-entry; flat at the close. mult in {1.0, 1.5}. Risk unit (R and sizing): the distance
       to the trailing level, at least 10% of the 20-day average daily range (changed after a pilot of two settings showed
       that the bare distance can be a tick or two, which makes R and position size meaningless).
    D  6 first/last-30-minute momentum rules (Gao et al. 2018)
  Per market: walk-forward of the selection over all its trials (first 200 sessions, re-selected every 60, chosen on the
  past only: >= 80 trades, worst-case average R > 0, highest t). Gates, all required:
    G1 out-of-sample n >= 100, t >= 2.0, profit factor >= 1.15     G2 the same trades under worst-case fills: average R > 0
    G3 Hansen SPA over the market's trials p <= 0.05 / 6 (six markets are searched)   G4 PBO < 0.5   G5 >= 60% periods positive
  Prop replay of the walk-forward trades on the firm's full contract limit (one market), micro sizing (NG whole contracts),
  next to a no-edge baseline.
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
from ..research.hourly import RT_FULL, RT_MICRO
from . import evaluate as EV, fivemin as F, search as S, search5 as S5, search_tf as T, sim

ROOT = Path(__file__).resolve().parents[2]
FULL = {"NG"}                                    # traded in whole full-size contracts
INDEX, COMMOD = ("ES", "NQ", "YM"), ("GC", "CL", "NG")
NOISE_GRID = [dict(mult=m, every=e, stop=s, exit=x, reentry=r) for m in (1.0, 1.5) for e in (15, 30, 60)
              for s in ("band", "vwap", "band_vwap") for x in ("checkpoint", "intrabar") for r in (False, True)]
IMOM_GRID = F.GRIDS["imom30"]
BONFERRONI = 6
_D5: dict = {}


def unit_r(t: dict, m: str) -> float:
    return t["pnl"] / t["risk"] if m in FULL else t["pnl_micro"] / (t["risk"] / 10)


# ---------------------------------------------------------------------- C: noise-area intraday momentum
def _noise_sigma(g, days) -> tuple[np.ndarray, np.ndarray]:
    """rel[i][k] = 5-minute slot of bar k of day i; sigma[i][slot] = mean |close/open - 1| at that slot, previous 14 days."""
    C = g["c"].to_numpy(float)
    O = g["o"].to_numpy(float)
    n_slots = 1 + max(int((g.index[d.pos[-1]] - g.index[d.pos[0]]).total_seconds() // 300) for d in days)
    M = np.full((len(days), n_slots), np.nan)
    rel = []
    for i, d in enumerate(days):
        r = ((g.index[d.pos] - g.index[d.pos[0]]).total_seconds() // 300).astype(int).to_numpy()
        rel.append(r)
        M[i, r] = np.abs(C[d.pos] / O[d.pos[0]] - 1)
    sig = np.full_like(M, np.nan)
    for i in range(len(days)):
        past = M[max(0, i - 14):i]
        if len(past) >= 10:
            with np.errstate(invalid="ignore"):
                sig[i] = np.nanmean(past, axis=0)
    return rel, sig


def noise_trades(g, days, m: str, mult: float, every: int, stop: str, exit: str, reentry: bool, rel=None, sig=None) -> list[dict]:
    sp = H.spec(m)
    O, Hh, L, C = (g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    if rel is None:
        rel, sig = _noise_sigma(g, days)
    out = []
    step = every // 5
    for i, d in enumerate(days):
        if not np.isfinite(sig[i]).any() or not np.isfinite(d.ctx.get("pdc", np.nan)):
            continue
        o0, pdc = O[d.pos[0]], d.ctx["pdc"]
        hi0, lo0 = max(o0, pdc), min(o0, pdc)
        vw = d.ctx["vwap"]
        side, e, stp, r0, e_bar, mfe, traded = 0, 0.0, 0.0, 0.0, 0, 0.0, False
        n = len(d.pos)

        def close_trade(px, why, j):
            nonlocal side
            gross = (px - e) * side * sp.pv
            slip = 2 * sp.tick * sp.pv
            risk = max(r0, 4 * sp.tick) * sp.pv
            t = {"side": side, "entry": e, "exit": px, "why": why, "e_bar": e_bar, "x_bar": j, "gross": gross,
                 "pnl": gross - RT_FULL - slip, "pnl_micro": gross / 10 - RT_MICRO - slip / 10, "risk": risk, "mfe": mfe * sp.pv,
                 "market": m, "date": d.date, "score": 1.0, "t_entry": g.index[e_bar], "t_exit": g.index[j] + pd.Timedelta(minutes=5)}
            t["R"] = unit_r(t, m)
            out.append(t)
            side = 0

        for k in range(n):
            j = d.pos[k]
            if side and exit == "intrabar":                       # stop resting between checks (no target: no ordering issue)
                if side > 0 and L[j] <= stp:
                    close_trade(min(O[j], stp), "stop", j)
                elif side < 0 and Hh[j] >= stp:
                    close_trade(max(O[j], stp), "stop", j)
            if side:
                mfe = max(mfe, (Hh[j] - e) if side > 0 else (e - L[j]))
            if k == n - 1:
                if side:
                    close_trade(C[j], "time", j)
                break
            if (rel[i][k] + 1) % step or rel[i][k] + 1 < step:
                continue
            s_ = sig[i][rel[i][k]]
            if not np.isfinite(s_):
                continue
            ub, lb = hi0 * (1 + mult * s_), lo0 * (1 - mult * s_)
            trail_l = {"band": ub, "vwap": vw[k], "band_vwap": max(ub, vw[k])}[stop]
            trail_s = {"band": lb, "vwap": vw[k], "band_vwap": min(lb, vw[k])}[stop]
            if side > 0:
                if C[j] < trail_l:
                    close_trade(O[j + 1], "trail", j + 1)
                else:
                    stp = max(stp, trail_l)
            elif side < 0:
                if C[j] > trail_s:
                    close_trade(O[j + 1], "trail", j + 1)
                else:
                    stp = min(stp, trail_s)
            if side == 0 and (reentry or not traded):
                new = 1 if C[j] > ub else -1 if C[j] < lb else 0
                if new:
                    e = O[j + 1]
                    lvl = trail_l if new > 0 else trail_s
                    if (e - lvl) * new > 0:                       # risk unit: stop distance, at least 10% of the daily range
                        side, stp, r0, e_bar, mfe, traded = new, lvl, max(abs(e - lvl), 0.1 * d.ctx["atr_d"]), j + 1, 0.0, True
    return out


def worker_cd(m: str) -> dict:
    """Noise-area (C) and first/last-30-minute (D) rules for one market: per-day R (multiple trades in a day are summed)."""
    g, days = _D5[m]
    fd = CE.fomc_days()
    days = [d for d in days if d.date not in fd and not d.ctx.get("roll_like")]
    rel, sig = _noise_sigma(g, days)
    dl = [d.date for d in days]
    dix = {x: k for k, x in enumerate(dl)}
    res = {}
    for i, p in enumerate(NOISE_GRID):
        arr = np.full(len(dl), np.nan)
        for t in noise_trades(g, days, m, rel=rel, sig=sig, **p):
            k = dix[t["date"]]
            arr[k] = (0 if np.isnan(arr[k]) else arr[k]) + t["R"]
        res[("C", i)] = (arr, arr.copy())
    sp = H.spec(m)
    A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    for i, p in enumerate(IMOM_GRID):
        ro, rw = np.full(len(dl), np.nan), np.full(len(dl), np.nan)
        for d, od in F.imom30(g, days, sp.tick, **p):
            a = sim.run_np(*A, od, sp.tick, sp.pv, "ohlc")
            w = sim.run_np(*A, od, sp.tick, sp.pv, "conservative")
            if a:
                ro[dix[d.date]] = unit_r(a, m)
            if w:
                rw[dix[d.date]] = unit_r(w, m)
        res[("D", i)] = (ro, rw)
    return {"market": m, "days": dl, "res": res}


def worker_a(m: str):
    return S5.market_worker(m)


# ---------------------------------------------------------------------- per-market book
class MarketBook:
    def __init__(self, m: str, dates: list[str], trials: list[tuple], Ro: np.ndarray, Rw: np.ndarray):
        self.m, self.dates, self.variants = m, np.array(dates), trials
        self.Ro, self.Rw = Ro, Rw
        self.di = np.arange(len(dates))
        self.vix = {v: k for k, v in enumerate(trials)}

    def combine(self, v, mi):
        return (self.Ro if mi == 0 else self.Rw)[self.vix[v]], None

    def daily(self, r):
        ok = np.isfinite(r)
        return np.where(ok, r, 0.0), ok.astype(float), np.where(ok, r ** 2, 0.0)

    def name(self, v):
        if v[0] == "A":
            lvl, ent, win, st, tg = S5.BASES[v[1]]
            return f"[5m levels] {lvl}/{ent}/{win}/stop={st}/tp={tg}/filter={v[2]}"
        if v[0] == "B":
            return f"[{v[1]}m package] {v[2]} {F.GRIDS[v[2]][v[3]]}"
        if v[0] == "C":
            return f"[noise-area momentum] {NOISE_GRID[v[1]]}"
        return f"[first/last 30 min] {IMOM_GRID[v[1]]}"


def build_market_books(res_a, res_b, res_cd) -> dict:
    """One MarketBook per market from the three worker sets (R in the market's own contract unit)."""
    S.SCOPES.update({m: [m] for m in EV.MARKETS})
    # A: replace micro R by full-contract R for the whole-contract markets
    fixed = []
    for (m, meta, R, E, TK) in res_a:
        fixed.append((m, meta, meta["RF"] if m in FULL else R, E, TK))
    bk_a = S5.Book5(fixed)
    bk_b = T.TFBook([dict(r, Ro=r["Fo"], Rw=r["Fw"]) if r["market"] in FULL else r for r in res_b])
    books = {}
    for m in EV.MARKETS:
        cd = next(r for r in res_cd if r["market"] == m)
        dates = sorted(set(bk_a.date[bk_a.mkt == m]) | set(bk_b.date[bk_b.mkt == m]) | set(cd["days"]))
        pos = {d: k for k, d in enumerate(dates)}
        trials, Ro, Rw = [], [], []
        rows_a = np.where(bk_a.mkt == m)[0]
        cols_a = np.array([pos[d] for d in bk_a.date[rows_a]])
        for b in range(len(S5.BASES)):
            for f in S.FILTERS:
                v = (b, f, m)
                ro, rw = np.full(len(dates), np.nan), np.full(len(dates), np.nan)
                ro[cols_a] = bk_a.combine(v, 0)[0][rows_a]
                rw[cols_a] = bk_a.combine(v, 1)[0][rows_a]
                trials.append(("A", b, f))
                Ro.append(ro)
                Rw.append(rw)
        rows_b = np.where(bk_b.mkt == m)[0]
        cols_b = np.array([pos[d] for d in bk_b.date[rows_b]])
        for v in bk_b.variants:
            ro, rw = np.full(len(dates), np.nan), np.full(len(dates), np.nan)
            ro[cols_b] = bk_b.combine(v, 0)[0][rows_b]
            rw[cols_b] = bk_b.combine(v, 1)[0][rows_b]
            trials.append(("B",) + tuple(v))
            Ro.append(ro)
            Rw.append(rw)
        cols_cd = np.array([pos[d] for d in cd["days"]])
        for key, (ro_, rw_) in cd["res"].items():
            ro, rw = np.full(len(dates), np.nan), np.full(len(dates), np.nan)
            ro[cols_cd], rw[cols_cd] = ro_, rw_
            trials.append(key)
            Ro.append(ro)
            Rw.append(rw)
        books[m] = MarketBook(m, dates, trials, np.array(Ro, np.float32), np.array(Rw, np.float32))
    return books


def trades_for(m: str, v: tuple, d_from: str, d_to: str) -> list[dict]:
    if v[0] == "A":
        tr = S5.trades_for((v[1], v[2], m), d_from, d_to)
    elif v[0] == "B":
        tr = [t for t in T.trades_for(v[1:], d_from, d_to) if t["market"] == m]
    elif v[0] == "C":
        g, days = _D5[m]
        fd = CE.fomc_days()
        days = [d for d in days if d.date not in fd and not d.ctx.get("roll_like")]
        tr = [t for t in noise_trades(g, days, m, **NOISE_GRID[v[1]]) if d_from <= t["date"] <= d_to]
    else:
        g, days = _D5[m]
        sp = H.spec(m)
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        tr = []
        for d, od in F.imom30(g, days, sp.tick, **IMOM_GRID[v[1]]):
            if d_from <= d.date <= d_to and d.date not in CE.fomc_days():
                a = sim.run_np(*A, od, sp.tick, sp.pv, "ohlc")
                if a:
                    a.update(market=m, date=d.date, score=1.0, gross=(a["exit"] - a["entry"]) * a["side"] * sp.pv,
                             t_entry=g.index[a["e_bar"]], t_exit=g.index[a["x_bar"]] + pd.Timedelta(minutes=5))
                    tr.append(a)
    for t in tr:
        t["R"] = unit_r(t, m)
        t.setdefault("score", 1.0)
    return tr


def analyse_market(bk: MarketBook, B: int) -> dict:
    K, nd = len(bk.variants), len(bk.dates)
    agg, X, Xw = {}, np.zeros((nd, K), np.float32), np.zeros((nd, K), np.float32)
    ntr = np.zeros(K)
    gap = np.full(K, np.nan)
    for mi, mode in enumerate(("ohlc", "conservative")):
        R = bk.Ro if mi == 0 else bk.Rw
        ok = np.isfinite(R).T
        Ss, N, Q = np.where(ok, R.T, 0.0).astype(np.float32), ok.astype(np.float32), np.where(ok, R.T ** 2, 0.0).astype(np.float32)
        if mi == 0:
            X[:], ntr = Ss, N.sum(0)
        else:
            Xw[:] = Ss
            with np.errstate(invalid="ignore", divide="ignore"):
                gap = X.sum(0) / ntr - Ss.sum(0) / N.sum(0)
        agg[mode] = (np.cumsum(Ss, 0), np.cumsum(N, 0), np.cumsum(Q, 0))
    old = S.MIN_TRADES
    S.MIN_TRADES = 80
    try:
        wf = S.walk_forward(bk, agg)
    finally:
        S.MIN_TRADES = old
    keep = ntr >= S.MIN_TRADES_SNOOP
    dec = keep & (gap <= 0.02)
    rep = {"market": bk.m, "trials": K, "days": nd, "walk_forward": {k: v for k, v in wf.items() if k != "picks"},
           "spa": S.spa_test(X[:, keep], B=B), "pbo": S.pbo_cscv(X[:, keep]),
           "spa_decidable": S.spa_test(X[:, dec], B=B) if dec.sum() > 1 else None}
    Xk = X[:, keep]
    sd = Xk.std(0, ddof=1)
    srs = np.where(sd > 0, Xk.mean(0) / np.where(sd > 0, sd, 1), 0)
    kv = [v for v, k in zip(bk.variants, keep) if k]
    top = np.argsort(-srs)[:8]
    rep["top_in_sample"] = [{"variant": bk.name(kv[i]), "daily_sharpe": round(float(srs[i]), 4), "trades": S.tstats(bk.combine(kv[i], 0)[0]),
                             "worst_case": S.tstats(bk.combine(kv[i], 1)[0])} for i in top]
    rep["deflated_sharpe_best"] = S.deflated_sharpe(Xk[:, int(np.argmax(srs))].astype(float), srs)
    # latest selection (what the product would trade now) and its prop replay on the walk-forward trades
    wf_tr = []
    for v, c, end in wf["picks"]:
        wf_tr += trades_for(bk.m, v, str(bk.dates[c]), str(bk.dates[end - 1]))
    rep["walk_forward"]["resimulated_check"] = S.tstats(np.array([t["R"] for t in wf_tr]))
    rep["current_choice"] = bk.name(wf["picks"][-1][0]) if wf["picks"] else None
    if wf_tr:
        days = [str(x) for x in bk.dates[S.WF_FIRST:]]
        if bk.m in FULL:
            rep["prop"] = S.prop_frontier(S.full_contract_view(wf_tr), days, n_markets=1, cap_scale=0.1)
        else:
            micro_only = [dict(t, pnl=t["pnl_micro"] * 10) for t in wf_tr]
            rep["prop"] = S.prop_frontier(micro_only, days, n_markets=1)
    o, w = rep["walk_forward"]["oos"], rep["walk_forward"]["oos_worst"]
    rep["gates_result"] = {
        "G1_walk_forward": bool(o.get("n", 0) >= 100 and (o.get("avg_r") or 0) > 0 and (o.get("t") or 0) >= 2.0 and (o.get("pf") or 0) >= 1.15),
        "G2_worst_case": bool((w.get("avg_r") or -1) > 0),
        "G3_spa_bonferroni": bool(rep["spa"]["p_spa_c"] <= 0.05 / BONFERRONI),
        "G4_pbo": bool(rep["pbo"]["pbo"] < 0.5),
        "G5_periods": bool(wf["periods_positive"] >= 0.6),
    }
    rep["edge_found"] = all(rep["gates_result"].values())
    return rep


def run(md, procs: int = 4, B: int = 1000) -> dict:
    global _D5
    _D5 = {m: F.build(md, m)[:2] for m in EV.MARKETS}
    S5._DATA = _D5
    T._MD = md
    with Pool(procs) as pool:
        res_a = pool.map(worker_a, EV.MARKETS)
        res_cd = pool.map(worker_cd, EV.MARKETS)
        res_b = pool.map(T.worker, [(m, tf) for tf in T.TFS for m in EV.MARKETS])
    books = build_market_books(res_a, res_b, res_cd)
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "markets": {}}
    for m in EV.MARKETS:
        rep["markets"][m] = analyse_market(books[m], B)
    for grp, mk in (("index", INDEX), ("commodity", COMMOD)):
        ok = [m for m in mk if rep["markets"][m]["edge_found"]]
        best = max(ok, key=lambda m: rep["markets"][m]["walk_forward"]["oos"].get("t") or -9) if ok else None
        rep[f"product_{grp}"] = {"market": best, "rule": rep["markets"][best]["current_choice"] if best else None}
    return rep


def markdown(rep: dict) -> str:
    L = ["# One strategy per market (internal)", "",
         f"Generated {rep['generated']}. Databento history, July 2024 - November 2026. Micro contracts for ES NQ YM GC CL, whole "
         "contracts for NG. Protocol and gates fixed before the run (module docstring of `app/lab/search_mkt.py`).", "",
         f"**Index product:** {rep['product_index']['market'] or 'none passes'} - {rep['product_index']['rule'] or ''}",
         f"**Commodity product:** {rep['product_commodity']['market'] or 'none passes'} - {rep['product_commodity']['rule'] or ''}", "",
         "| Market | Trials | Walk-forward OOS (n, avg R, t, PF) | Worst case | SPA p (needed <= 0.0083) | PBO | Periods + | Edge |",
         "|---|---|---|---|---|---|---|---|"]
    for m, r in rep["markets"].items():
        o, w = r["walk_forward"]["oos"], r["walk_forward"]["oos_worst"]
        L.append(f"| {m} | {r['trials']:,} | {o.get('n')}, {o.get('avg_r')}, {o.get('t')}, {o.get('pf')} | {w.get('avg_r')} | {r['spa']['p_spa_c']} | "
                 f"{r['pbo']['pbo']} | {int(100 * r['walk_forward']['periods_positive'])}% | {'YES' if r['edge_found'] else 'no'} |")
    for m, r in rep["markets"].items():
        L += ["", f"## {m}", "", f"Rule the procedure would trade now: `{r['current_choice']}`",
              f"Deflated Sharpe of the in-sample best: {r['deflated_sharpe_best']['dsr']} (best of {r['deflated_sharpe_best']['trials']:,} trials).", "",
              "| Out-of-sample period | Chosen on the past | Past (n, avg R, t) | Out-of-sample avg R (t, n) |", "|---|---|---|---|"]
        for s in r["walk_forward"]["steps"]:
            if s["variant"] is None:
                L.append(f"| {s['period'][0]} to {s['period'][1]} | none qualified | — | — |")
            else:
                tr, oo = s["train"], s["oos"]
                L.append(f"| {s['period'][0]} to {s['period'][1]} | `{s['variant']}` | {tr['n']}, {tr['avg_r']}, {tr['t']} | {oo.get('avg_r')} ({oo.get('t')}, {oo.get('n')}) |")
        L += ["", "Top in-sample (hindsight):", ""]
        L += [f"- `{x['variant']}`: {x['trades']}" for x in r["top_in_sample"][:5]]
        if r.get("prop"):
            L += ["", "Prop replay of the walk-forward trades (single market, firm's full contract limit):", ""]
            for f, rows in r["prop"].items():
                L += [f"**{f}**: " + "; ".join(f"{x['risk_pct']}% risk: pass {x['pass_pct']} / fail {x['fail_pct']} (no edge {x['no_edge_pass_pct']} / {x['no_edge_fail_pct']})" for x in rows)]
    return "\n".join(L) + "\n"


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=4)
    a = ap.parse_args()
    md = MarketData(Settings())
    md.load()
    rep = run(md, a.procs)
    (ROOT / "data" / "lab").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "lab" / "search_mkt.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "MARKET_STRATEGIES.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
