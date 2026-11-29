"""Your strategy packages on every chart timeframe (1, 2, 3, 5, 15, 30 minutes), Databento history, micro costs.

    cd backend
    python -m app.lab.search_tf         # writes data/lab/search_tf.json and docs/EDGE_SEARCH_TF.md (internal)

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Packages (app/lab/fivemin.py, unchanged rules and grids; chart-style: indicator periods and lookbacks in bars):
    rsi_pivot      RSI divergence at std-dev pivot / VWAP bands
    spike_flow     multi-timeframe sigma spike + opposing volume (order-flow estimate) -> back to the moving average
    fib_ma         Fibonacci 50 / 61.8% pullback where a moving average or VWAP sits on the level
    micro_fakeout  small false breakout (hour, daily or round-number level) + RSI(7) extreme, tight stop
    ma_pullback5   VWAP / 20 EMA pullback on trend days
  (The first/last-30-minutes rule is defined in clock time, not in bars, so it is not re-run per timeframe.)
  Timeframes: 1, 2, 3, 5, 15, 30 minutes. Every (timeframe, package, parameter set) is one trial in the snooping tests.
  Data: Databento 1-minute bars, regular session, July 2024 - November 2026, ES NQ YM GC CL NG pooled, FOMC days skipped.
  Unit: R at MICRO costs ($1.50 per round turn per micro + 1 tick per market/stop fill). Fills on the chart's own bars;
    the worst-case model is computed for every trial.
  Gates for 'edge found' (as app/lab/search.py): walk-forward of the selection over all trials (first 200 sessions,
    re-selected every 60, chosen on the past only: >= 120 trades, worst-case average R > 0, highest t), then
    G1 out-of-sample n >= 150, t >= 2.0, PF >= 1.15; G2 worst case > 0; G3 Hansen SPA p <= 0.05; G4 PBO < 0.5;
    G5 >= 60% of periods positive. SPA and PBO also reported on decidable trials only.
  Also reported, for reading only: per package and timeframe, the best training configuration (before 2025-12-18) and
    its later results, so you can see which timeframe suits which idea.
"""
from __future__ import annotations

import argparse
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
TFS = (1, 2, 3, 5, 15, 30)
PACKAGES = ("rsi_pivot", "spike_flow", "fib_ma", "micro_fakeout", "ma_pullback5")
CUT = "2025-12-18"
_MD = None


def variants() -> list[tuple]:
    return [(tf, fam, i) for tf in TFS for fam in PACKAGES for i in range(len(F.GRIDS[fam]))]


def _r_micro(t: dict) -> float:
    return t["pnl_micro"] / (t["risk"] / 10)


def _orders(m: str, tf: int, fam: str, i: int, g, days):
    sp = H.spec(m)
    fd = CE.fomc_days()
    seen = set()
    for d, od in F.FUNCS[fam](g, days, sp.tick, **F.GRIDS[fam][i]):
        if d.date in fd or d.date in seen:
            continue
        seen.add(d.date)
        yield d, od


def worker(args) -> dict:
    """All packages and parameter sets for one market on one timeframe, as compact arrays (trial x day)."""
    m, tf = args
    g, days, _ = F.build(_MD, m, tf=tf)
    sp = H.spec(m)
    A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    dl = [d.date for d in days]
    dix = {d: k for k, d in enumerate(dl)}
    vs = [(tf, fam, i) for fam in PACKAGES for i in range(len(F.GRIDS[fam]))]
    Ro = np.full((len(vs), len(dl)), np.nan, np.float32)
    Rw = np.full((len(vs), len(dl)), np.nan, np.float32)
    Fo = np.full((len(vs), len(dl)), np.nan, np.float32)
    Fw = np.full((len(vs), len(dl)), np.nan, np.float32)
    for k, (_, fam, i) in enumerate(vs):
        for d, od in _orders(m, tf, fam, i, g, days):
            a = sim.run_np(*A, od, sp.tick, sp.pv, "ohlc")
            if not a:
                continue
            w = sim.run_np(*A, od, sp.tick, sp.pv, "conservative")
            Ro[k, dix[d.date]] = _r_micro(a)
            Rw[k, dix[d.date]] = _r_micro(w) if w else np.nan
            Fo[k, dix[d.date]] = a["pnl"] / a["risk"]
            Fw[k, dix[d.date]] = w["pnl"] / w["risk"] if w else np.nan
    return {"market": m, "tf": tf, "days": dl, "vars": vs, "Ro": Ro, "Rw": Rw, "Fo": Fo, "Fw": Fw}


class TFBook:
    """Same interface as search.Book for walk_forward(): rows = (market, date); one R array per trial and fill model."""

    def __init__(self, results: list[dict]):
        self.vars = variants()
        rows = sorted({(r["market"], d) for r in results for d in r["days"]})
        self.mkt = np.array([x[0] for x in rows])
        self.date = np.array([x[1] for x in rows])
        rix = {x: i for i, x in enumerate(rows)}
        self.dates = np.array(sorted(set(self.date)))
        self.di = np.searchsorted(self.dates, self.date)
        self.variants = self.vars
        self.vix = {v: k for k, v in enumerate(self.vars)}
        self.Ro = np.full((len(self.vars), len(rows)), np.nan, np.float32)
        self.Rw = np.full((len(self.vars), len(rows)), np.nan, np.float32)
        for r in results:
            cols = np.array([rix[(r["market"], d)] for d in r["days"]], int)
            ks = np.array([self.vix[v] for v in r["vars"]], int)
            self.Ro[np.ix_(ks, cols)] = r["Ro"]
            self.Rw[np.ix_(ks, cols)] = r["Rw"]

    def combine(self, v, mi):
        return (self.Ro if mi == 0 else self.Rw)[self.vix[v]], None

    def daily(self, r):
        ok = np.isfinite(r)
        n = len(self.dates)
        return (np.bincount(self.di[ok], r[ok], n), np.bincount(self.di[ok], minlength=n).astype(float), np.bincount(self.di[ok], r[ok] ** 2, n))

    def name(self, v):
        tf, fam, i = v
        return f"{tf}m {fam} {F.GRIDS[fam][i]}"


_BUILT: dict = {}


def trades_for(v: tuple, d_from: str, d_to: str) -> list[dict]:
    """Full trade records for one trial (for the prop replay), re-simulated with the same rules as the worker."""
    tf, fam, i = v
    out = []
    for m in EV.MARKETS:
        if (m, tf) not in _BUILT:
            _BUILT[(m, tf)] = F.build(_MD, m, tf=tf)[:2]
        g, days = _BUILT[(m, tf)]
        sp = H.spec(m)
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        for d, od in _orders(m, tf, fam, i, g, days):
            if not (d_from <= d.date <= d_to):
                continue
            a = sim.run_np(*A, od, sp.tick, sp.pv, "ohlc")
            if a:
                a.update(t_entry=g.index[a["e_bar"]], t_exit=g.index[a["x_bar"]] + pd.Timedelta(minutes=tf), market=m, date=d.date, score=1.0,
                         gross=(a["exit"] - a["entry"]) * a["side"] * sp.pv, R=_r_micro(a))
                out.append(a)
    return out


def per_package_table(bk: TFBook) -> list[dict]:
    rows = []
    for tf in TFS:
        for fam in PACKAGES:
            best = None
            for i in range(len(F.GRIDS[fam])):
                r = bk.Ro[bk.vix[(tf, fam, i)]]
                tr = r[(bk.date < CUT) & np.isfinite(r)]
                if len(tr) < 60:
                    continue
                st = S.tstats(tr)
                if best is None or st["t"] > best[1]["t"]:
                    best = (i, st)
            if best is None:
                rows.append({"tf": tf, "package": fam, "params": None, "train": {"n": 0}, "holdout": {"n": 0}, "worst_holdout": {}})
                continue
            i, st = best
            r = bk.Ro[bk.vix[(tf, fam, i)]]
            w = bk.Rw[bk.vix[(tf, fam, i)]]
            ho = (bk.date >= CUT)
            rows.append({"tf": tf, "package": fam, "params": F.GRIDS[fam][i], "train": st, "holdout": S.tstats(r[ho & np.isfinite(r)]),
                         "worst_holdout": S.tstats(w[ho & np.isfinite(w)])})
    return rows


def run(md, procs: int = 4, B: int = 1000) -> dict:
    global _MD
    _MD = md
    with Pool(procs) as pool:
        res = pool.map(worker, [(m, tf) for tf in TFS for m in EV.MARKETS])
    bk = TFBook(res)
    K, nd = len(bk.variants), len(bk.dates)
    agg, X, Xw = {}, np.zeros((nd, K), np.float32), np.zeros((nd, K), np.float32)
    ntr = np.zeros(K)
    gap = np.full(K, np.nan)
    for mi, mode in enumerate(("ohlc", "conservative")):
        Ss, N, Q = (np.zeros((nd, K), np.float32) for _ in range(3))
        for k, v in enumerate(bk.variants):
            r, _ = bk.combine(v, mi)
            Ss[:, k], N[:, k], Q[:, k] = bk.daily(r)
        if mi == 0:
            X[:], ntr = Ss, N.sum(0)
        else:
            Xw[:] = Ss
            with np.errstate(invalid="ignore", divide="ignore"):
                gap = X.sum(0) / ntr - Ss.sum(0) / N.sum(0)
        agg[mode] = (np.cumsum(Ss, 0), np.cumsum(N, 0), np.cumsum(Q, 0))
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "gates": S.GATES, "variants": K, "days": nd,
           "from": str(bk.dates[0]), "to": str(bk.dates[-1]), "unit": "R at micro costs"}
    wf = S.walk_forward(bk, agg)
    rep["walk_forward"] = {k: v for k, v in wf.items() if k != "picks"}
    keep = ntr >= S.MIN_TRADES_SNOOP
    dec = keep & (gap <= 0.02)
    rep["spa"] = S.spa_test(X[:, keep], B=B)
    rep["pbo"] = S.pbo_cscv(X[:, keep])
    rep["diagnostics"] = {"spa_worst_case_fills": S.spa_test(Xw[:, keep], B=B), "decidable_variants": int(dec.sum()),
                          "spa_decidable": S.spa_test(X[:, dec], B=B) if dec.sum() > 1 else None,
                          "pbo_decidable": S.pbo_cscv(X[:, dec]) if dec.sum() > 1 else None}
    Xk = X[:, keep]
    sd = Xk.std(0, ddof=1)
    srs = np.where(sd > 0, Xk.mean(0) / np.where(sd > 0, sd, 1), 0)
    kv = [v for v, k in zip(bk.variants, keep) if k]
    kb = int(np.argmax(srs))
    rep["full_sample_best"] = {"variant": bk.name(kv[kb]), "trades": S.tstats(bk.combine(kv[kb], 0)[0]),
                               "worst_case": S.tstats(bk.combine(kv[kb], 1)[0]), "deflated_sharpe": S.deflated_sharpe(Xk[:, kb].astype(float), srs)}
    rep["top_in_sample"] = [{"variant": bk.name(kv[i]), "daily_sharpe": round(float(srs[i]), 4), "trades": S.tstats(bk.combine(kv[i], 0)[0]),
                             "worst_case": S.tstats(bk.combine(kv[i], 1)[0])} for i in np.argsort(-srs)[:15]]
    rep["per_package"] = per_package_table(bk)
    wf_tr = []
    for v, c, end in wf["picks"]:
        wf_tr += trades_for(v, str(bk.dates[c]), str(bk.dates[end - 1]))
    rep["walk_forward"]["resimulated_check"] = S.tstats(np.array([t["R"] for t in wf_tr]))
    rep["prop"] = S.prop_frontier(wf_tr, [str(x) for x in bk.dates[S.WF_FIRST:]]) if wf_tr else {}
    o, w = rep["walk_forward"]["oos"], rep["walk_forward"]["oos_worst"]
    rep["gates_result"] = {
        "G1_walk_forward": bool(o.get("n", 0) >= S.GATES["n"] and (o.get("avg_r") or 0) > 0 and (o.get("t") or 0) >= S.GATES["t"] and (o.get("pf") or 0) >= S.GATES["pf"]),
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
                      "# Your packages on every chart timeframe (1-30 minutes), micro costs (internal)")
    txt = txt.replace("hourly bars", "1/2/3/5/15/30-minute bars (from Databento 1-minute)").replace("`app/lab/search.py`", "`app/lab/search_tf.py`")
    L = ["", "## Which timeframe suits which idea (best training configuration per package and timeframe; reading aid only)", "",
         "| Package | Timeframe | Best training config | Training n, avg R, t | After 2025-12-18 n, avg R, t | Worst case after |", "|---|---|---|---|---|---|"]
    for r in sorted(rep["per_package"], key=lambda r: (r["package"], r["tf"])):
        t, h, w = r["train"], r["holdout"], r["worst_holdout"]
        L.append(f"| {r['package']} | {r['tf']}m | `{r['params']}` | {t.get('n')}, {t.get('avg_r')}, {t.get('t')} | {h.get('n')}, {h.get('avg_r')}, {h.get('t')} | {w.get('avg_r')} |")
    return txt + "\n".join(L) + "\n"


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
    (ROOT / "data" / "lab" / "search_tf.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "EDGE_SEARCH_TF.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
