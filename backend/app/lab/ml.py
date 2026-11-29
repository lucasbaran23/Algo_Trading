"""Adaptive, top-down machine-learning strategies per market (Databento 2019-2026, 1-minute execution).

    cd backend
    python -m app.lab.ml                # writes data/lab/ml.json and docs/ML_STUDY.md (internal)

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Decision points: 60, 120 and 210 minutes after each market's regular-session open (FOMC days skipped).
  Features (top-down, all known at the decision; price distances in units of the daily standard deviation):
    daily   prior-day and 5-day return, distance to the 20/50/200-day moving averages, 20-day MA slope, daily RSI(14),
            volatility percentile (1 year) and 5-day / 60-day volatility ratio, classic pivots (P, R1, S1 of the prior
            day), position in the 20-day high-low swing and distance to its 38.2 / 50 / 61.8% Fibonacci levels, opening
            gap, prior close position in its range, distance to the prior-day high and low, weekday
    intraday  return since the open, distance to VWAP, RSI(14) on 5- and 15-minute bars, distance to the 5-minute EMA20 /
            EMA50, position in and width of the first-30-minute range, position vs the overnight range, relative volume
            (cumulative vs the same time on the last 20 days), last-30-minute return, minutes since the open
  Label: return from the next minute's open to the horizon, in units of the daily sigma scaled to the horizon.
  Models: gradient-boosted trees (shallow, strongly regularised) and ridge regression; pooled over all six markets
    (with a market code) or one model per market. Adaptive: retrained every quarter on all earlier data only (one-day gap),
    first test quarter 2021-01; out of sample 2021-2026.
  Trade: when |prediction| is in the top 40% or 20% of the training predictions, enter in its direction at the next
    minute's open, protective stop 1.5 sigma (horizon-scaled), exit at the horizon (60 minutes, or 5 minutes before the
    close). Simulated on 1-minute bars. Micro costs for ES NQ YM GC CL, whole contracts for NG.
  Variants: 2 models x 2 poolings x 2 horizons x 2 thresholds = 16, evaluated per market = 96 trials.
  A (market, variant) has an edge only if ALL hold: out-of-sample trades >= 300, t >= 3.0, profit factor >= 1.15, positive
    in 2021-2023 and in 2024-2026, positive in >= 60% of calendar years; and family-wide Hansen SPA over the 96 daily
    series p <= 0.05.
"""
from __future__ import annotations

import argparse
import itertools
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import engine as CE
from ..research import hourly as H
from . import data as LD, evaluate as EV, fivemin as F, search as S, sim

ROOT = Path(__file__).resolve().parents[2]
FULL = {"NG"}
DECISIONS = (60, 120, 210)
HORIZONS = ("60", "close")
MODELS, POOLS, QS = ("gbm", "ridge"), ("pooled", "per_market"), (0.6, 0.8)
VARIANTS = list(itertools.product(MODELS, POOLS, HORIZONS, QS))
FIRST_TEST = "2021-01-01"
STOP_SIG = 1.5
FEATURES = ["d_ret1", "d_ret5", "d_ma20", "d_ma50", "d_ma200", "d_slope20", "d_rsi", "vol_pct", "vol_ratio", "piv_p", "piv_r1", "piv_s1",
            "swing_pos", "fib_dist", "gap", "pclose_pos", "d_pdh", "d_pdl", "dow", "r_open", "vwap_z", "rsi5", "rsi15", "ema20", "ema50",
            "or_pos", "or_width", "on_pos", "rel_vol", "r30", "tod", "mkt"]


def _rsi(x: np.ndarray, n: int = 14) -> np.ndarray:
    return LD.rsi(np.asarray(x, float), n)


def features(m: str, g5: pd.DataFrame, days: list, g1: pd.DataFrame) -> pd.DataFrame:
    """One row per (day, decision): features known at the decision, entry/exit indices on the 1-minute bars, labels."""
    fd = CE.fomc_days()
    O, Hh, L, C, V = (g5[k].to_numpy(float) for k in ("o", "h", "l", "c", "v"))
    c15 = g5["c"].resample("15min", label="left", closed="left").last().dropna()
    r15 = pd.Series(_rsi(c15.to_numpy()), index=c15.index + pd.Timedelta(minutes=15)).reindex(g5.index + pd.Timedelta(minutes=5), method="ffill").to_numpy()
    # daily regular-session bars
    dd = pd.DataFrame([{"date": d.date, "o": O[d.pos[0]], "h": Hh[d.pos].max(), "l": L[d.pos].min(), "c": C[d.pos[-1]]} for d in days])
    lc = np.log(dd["c"])
    ret = lc.diff()
    sd = ret.rolling(20, min_periods=15).std()
    dd["sd"] = sd
    dd["ma20"], dd["ma50"], dd["ma200"] = (dd["c"].rolling(n, min_periods=int(n * 0.8)).mean() for n in (20, 50, 200))
    dd["rsi"] = _rsi(dd["c"].to_numpy())
    dd["vpct"] = sd.rolling(250, min_periods=60).apply(lambda x: (x[:-1] < x[-1]).mean(), raw=True)
    dd["vr"] = ret.rolling(5).std() / ret.rolling(60, min_periods=40).std()
    dd["hi20"], dd["lo20"] = dd["h"].rolling(20).max(), dd["l"].rolling(20).min()
    prev = dd.shift(1)                                          # everything daily is known from the PRIOR session
    t1 = g1.index
    o1, c1 = g1["o"].to_numpy(float), g1["c"].to_numpy(float)
    cumv = {}
    rows = []
    for i, d in enumerate(days):
        p = prev.iloc[i]
        if i < 21 or not np.isfinite(p["sd"]) or p["sd"] <= 0 or d.date in fd:
            continue
        pc = p["c"]
        su = p["sd"] * pc                                       # one daily sigma in price
        n = len(d.pos)
        cv = np.cumsum(V[d.pos])
        cumv[d.date] = cv
        piv = (p["h"] + p["l"] + pc) / 3
        r1, s1 = 2 * piv - p["l"], 2 * piv - p["h"]
        ormax, ormin = Hh[d.pos[:6]].max(), L[d.pos[:6]].min()
        day_end = g5.index[d.pos[-1]] + pd.Timedelta(minutes=5)
        for mins in DECISIONS:
            k = mins // 5
            if k >= n - 2:
                continue
            j = d.pos[k - 1]
            px = C[j]
            t_dec = g5.index[j] + pd.Timedelta(minutes=5)
            ie = t1.searchsorted(t_dec)
            if ie >= len(t1) or t1[ie] - t_dec > pd.Timedelta(minutes=3):
                continue
            past = [cumv[x.date][k - 1] for x in days[max(0, i - 20):i] if x.date in cumv and len(cumv[x.date]) > k - 1]
            sw = p["hi20"] - p["lo20"]
            fibs = [p["lo20"] + f * sw for f in (0.382, 0.5, 0.618)] if np.isfinite(sw) and sw > 0 else []
            row = {"market": m, "date": d.date, "mins": mins, "t_dec": t_dec, "ie": int(ie), "su": su,
                   "d_ret1": (pc / prev.iloc[i - 1]["c"] - 1) / p["sd"] if i >= 2 else np.nan,
                   "d_ret5": (pc / dd["c"].iloc[i - 6] - 1) / (p["sd"] * math.sqrt(5)),
                   "d_ma20": (pc - p["ma20"]) / su, "d_ma50": (pc - p["ma50"]) / su, "d_ma200": (pc - p["ma200"]) / su,
                   "d_slope20": (p["ma20"] - dd["ma20"].iloc[i - 6]) / su if i >= 6 else np.nan, "d_rsi": p["rsi"] - 50,
                   "vol_pct": p["vpct"], "vol_ratio": p["vr"], "piv_p": (px - piv) / su, "piv_r1": (px - r1) / su, "piv_s1": (px - s1) / su,
                   "swing_pos": (px - p["lo20"]) / sw if sw and sw > 0 else np.nan,
                   "fib_dist": min((abs(px - f) for f in fibs), default=np.nan) / su,
                   "gap": (O[d.pos[0]] - pc) / su, "pclose_pos": (pc - p["l"]) / (p["h"] - p["l"]) if p["h"] > p["l"] else 0.5,
                   "d_pdh": (px - p["h"]) / su, "d_pdl": (px - p["l"]) / su, "dow": pd.Timestamp(d.date).dayofweek,
                   "r_open": (px - O[d.pos[0]]) / su, "vwap_z": (px - d.ctx["vwap"][k - 1]) / su, "rsi5": g5["rsi14"].iloc[j] - 50,
                   "rsi15": r15[j] - 50, "ema20": (px - g5["ema20"].iloc[j]) / su, "ema50": (px - g5["ema50"].iloc[j]) / su,
                   "or_pos": (px - ormin) / (ormax - ormin) - 0.5 if ormax > ormin else 0.0, "or_width": (ormax - ormin) / su,
                   "on_pos": ((px - d.ctx["onl"]) / (d.ctx["onh"] - d.ctx["onl"]) - 0.5) if np.isfinite(d.ctx.get("onh", np.nan)) and d.ctx["onh"] > d.ctx["onl"] else np.nan,
                   "rel_vol": cv[k - 1] / np.median(past) if len(past) >= 10 and np.median(past) > 0 else np.nan,
                   "r30": (px - C[d.pos[k - 7]]) / su if k >= 7 else np.nan, "tod": mins, "mkt": EV.MARKETS.index(m)}
            for hz in HORIZONS:
                t_end = t_dec + pd.Timedelta(minutes=60) if hz == "60" else day_end - pd.Timedelta(minutes=5)
                t_end = min(t_end, day_end - pd.Timedelta(minutes=5))
                ix = t1.searchsorted(t_end) - 1
                if ix <= ie:
                    row[f"ix_{hz}"], row[f"y_{hz}"] = -1, np.nan
                    continue
                h_min = max((t_end - t_dec).total_seconds() / 60, 5)
                row[f"ix_{hz}"] = int(ix)
                row[f"sig_{hz}"] = su * math.sqrt(h_min / 390)
                row[f"y_{hz}"] = (c1[ix] - o1[ie]) / row[f"sig_{hz}"]
            rows.append(row)
    return pd.DataFrame(rows)


def _model(kind: str):
    if kind == "gbm":
        from sklearn.ensemble import HistGradientBoostingRegressor
        return HistGradientBoostingRegressor(max_depth=3, learning_rate=0.03, max_iter=250, min_samples_leaf=200, l2_regularization=1.0, random_state=0)
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), Ridge(alpha=10.0))


def _fit_predict(kind: str, tr: pd.DataFrame, te: pd.DataFrame, y: str) -> tuple[np.ndarray, np.ndarray]:
    Xtr, Xte = tr[FEATURES].to_numpy(float), te[FEATURES].to_numpy(float)
    if kind == "ridge":                                         # ridge needs complete rows: clip and fill with 0 (the mean)
        Xtr, Xte = (np.nan_to_num(np.clip(X, -10, 10)) for X in (Xtr, Xte))
    mdl = _model(kind)
    mdl.fit(Xtr, tr[y].to_numpy(float))
    return mdl.predict(Xtr), mdl.predict(Xte)


def walk_forward(feat: pd.DataFrame) -> dict:
    """Quarterly retraining; returns the selected out-of-sample decisions per variant (one fit serves both thresholds)."""
    feat = feat.sort_values(["date", "market", "mins"]).reset_index(drop=True)
    quarters = pd.period_range(FIRST_TEST, feat["date"].max(), freq="Q")
    preds = {v: [] for v in VARIANTS}
    for model, pool, hz in itertools.product(MODELS, POOLS, HORIZONS):
        y = f"y_{hz}"
        base = feat[np.isfinite(feat[y])]
        groups = [base] if pool == "pooled" else [base[base["market"] == m] for m in EV.MARKETS]
        for qt in quarters:
            q0, q1 = str(qt.start_time.date()), str(qt.end_time.date())
            for gdf in groups:
                tr = gdf[gdf["date"] < str((qt.start_time - pd.Timedelta(days=1)).date())]
                te = gdf[(gdf["date"] >= q0) & (gdf["date"] <= q1)]
                if len(tr) < 500 or not len(te):
                    continue
                p_tr, p_te = _fit_predict(model, tr, te, y)
                for q in QS:
                    thr = np.quantile(np.abs(p_tr), q)
                    keep = np.abs(p_te) >= thr
                    sel = te[keep].copy()
                    sel["pred"] = p_te[keep]
                    preds[(model, pool, hz, q)].append(sel)
    return {v: (pd.concat(x) if x else pd.DataFrame()) for v, x in preds.items()}


def simulate(sel: pd.DataFrame, g1s: dict, hz: str) -> list[dict]:
    """One trade per selected decision (a market's later decisions are skipped while a trade is open)."""
    out = []
    busy = {}
    arrays = {}
    for r in sel.sort_values("t_dec").itertuples():
        m = r.market
        if busy.get(m) is not None and r.t_dec < busy[m]:
            continue
        g1 = g1s[m]
        sp = H.spec(m)
        if m not in arrays:
            arrays[m] = tuple(g1[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        A = arrays[m]
        ie, ix = int(r.ie), int(getattr(r, f"ix_{hz}"))
        if ix <= ie:
            continue
        side = 1 if r.pred > 0 else -1
        e = A[0][ie]
        stop = e - side * STOP_SIG * getattr(r, f"sig_{hz}")
        t = sim.run_np(*A, sim.Order(side, "market", e, ie, ix, stop, None, "ml"), sp.tick, sp.pv, "ohlc")
        if not t:
            continue
        t.update(market=m, date=r.date, score=1.0, gross=(t["exit"] - t["entry"]) * t["side"] * sp.pv,
                 t_entry=g1.index[t["e_bar"]], t_exit=g1.index[t["x_bar"]] + pd.Timedelta(minutes=1))
        t["R"] = t["pnl"] / t["risk"] if m in FULL else t["pnl_micro"] / (t["risk"] / 10)
        busy[m] = t["t_exit"]
        out.append(t)
    return out


def _gate(tr: list[dict]) -> dict:
    r = np.array([t["R"] for t in tr])
    d = np.array([t["date"] for t in tr])
    st = S.tstats(r)
    yrs = sorted({x[:4] for x in d})
    by_year = {y: round(float(r[np.char.startswith(d.astype(str), y)].mean()), 4) for y in yrs}
    a, b = r[d < "2024-01-01"], r[d >= "2024-01-01"]
    st.update(first_half=round(float(a.mean()), 4) if len(a) else None, second_half=round(float(b.mean()), 4) if len(b) else None,
              by_year=by_year, years_positive=round(sum(v > 0 for v in by_year.values()) / max(1, len(by_year)), 2))
    st["pass"] = bool(st.get("n", 0) >= 300 and (st.get("t") or 0) >= 3.0 and (st.get("pf") or 0) >= 1.15 and (st["first_half"] or -1) > 0
                      and (st["second_half"] or -1) > 0 and st["years_positive"] >= 0.6)
    return st


def run(md) -> dict:
    from .events import load_minutes
    g1s = load_minutes(md)
    feats = []
    for m in EV.MARKETS:
        g5, days, _ = F.build(md, m)
        feats.append(features(m, g5, days, g1s[m]))
    feat = pd.concat(feats, ignore_index=True)
    preds = walk_forward(feat)
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "rows": int(len(feat)),
           "from": str(feat["date"].min()), "to": str(feat["date"].max()), "results": {}, "trades": {}}
    series = {}
    for v, sel in preds.items():
        for m in EV.MARKETS:
            s_m = sel[sel["market"] == m] if len(sel) else sel
            tr = simulate(s_m, g1s, v[2]) if len(s_m) else []
            key = f"{m}|{'/'.join(map(str, v))}"
            rep["results"][key] = _gate(tr) if tr else {"n": 0, "pass": False}
            series[key] = pd.Series([t["R"] for t in tr], index=[t["date"] for t in tr]).groupby(level=0).sum() if tr else pd.Series(dtype=float)
            rep["trades"][key] = tr
    dates = sorted({d for s in series.values() for d in s.index})
    X = np.zeros((len(dates), len(series)), np.float32)
    pos = {d: i for i, d in enumerate(dates)}
    keys = list(series)
    for j, k in enumerate(keys):
        for d, r in series[k].items():
            X[pos[d], j] = r
    keep = (X != 0).sum(0) >= 30
    rep["spa"] = S.spa_test(X[:, keep], B=2000)
    passing = [k for k, r in rep["results"].items() if r.get("pass")]
    rep["edge_found"] = bool(passing) and rep["spa"]["p_spa_c"] <= 0.05
    rep["passing"] = passing
    # what the trees look at (last pooled model, 'close' horizon): permutation importance on the last two years
    try:
        from sklearn.inspection import permutation_importance
        base = feat[np.isfinite(feat["y_close"])]
        tr, te = base[base["date"] < "2025-01-01"], base[base["date"] >= "2025-01-01"]
        mdl = _model("gbm").fit(tr[FEATURES].to_numpy(float), tr["y_close"].to_numpy(float))
        pi = permutation_importance(mdl, te[FEATURES].to_numpy(float), te["y_close"].to_numpy(float), n_repeats=5, random_state=0)
        rep["importance"] = sorted(((f, round(float(x), 5)) for f, x in zip(FEATURES, pi.importances_mean)), key=lambda x: -x[1])[:12]
    except Exception as e:  # noqa: BLE001
        rep["importance"] = [("error", str(e))]
    # prop replay of passing variants (else of the best by t, for information)
    best = passing or sorted(rep["results"], key=lambda k: -(rep["results"][k].get("t") or -9))[:2]
    rep["prop"] = {}
    for k in best:
        tr = rep["trades"][k]
        if not tr:
            continue
        m = k.split("|")[0]
        days = sorted({t["date"] for t in tr} | {d for d in dates if d >= FIRST_TEST})
        view = S.full_contract_view(tr) if m in FULL else [dict(t, pnl=t["pnl_micro"] * 10) for t in tr]
        rep["prop"][k] = S.prop_frontier(view, days, n_markets=1, cap_scale=0.1 if m in FULL else 1.0)
    rep.pop("trades")
    return rep


def markdown(rep: dict) -> str:
    L = ["# Adaptive top-down machine-learning study (internal)", "",
         f"Generated {rep['generated']}. Databento 1-minute history {rep['from']} to {rep['to']}, {rep['rows']:,} decision points. Retrained every quarter "
         "on earlier data only; out of sample 2021-2026. Micro costs (NG whole contracts). Protocol fixed before the run (`app/lab/ml.py`).", "",
         f"## Result: {'EDGE FOUND' if rep['edge_found'] else 'NO EDGE FOUND'}", "",
         f"Family-wide SPA over {rep['spa']['variants']} market x model series: p = {rep['spa']['p_spa_c']}. Passing every per-variant gate: "
         f"{', '.join(rep['passing']) or 'none'}.", "",
         "| Market / model / pooling / horizon / threshold | Trades | Avg R | t | PF | 2021-23 | 2024-26 | Years + | Pass |", "|---|---|---|---|---|---|---|---|---|"]
    for k, r in sorted(rep["results"].items(), key=lambda kv: -(kv[1].get("t") or -9)):
        L.append(f"| {k} | {r.get('n')} | {r.get('avg_r')} | {r.get('t')} | {r.get('pf')} | {r.get('first_half')} | {r.get('second_half')} | "
                 f"{r.get('years_positive')} | {'PASS' if r.get('pass') else '—'} |")
    L += ["", "## What the model uses most (permutation importance, gradient-boosted trees, 2025-2026)", ""]
    L += [f"- {f}: {x}" for f, x in rep.get("importance", [])]
    for k, fr in rep.get("prop", {}).items():
        L += ["", f"## Prop replay: {k}", ""]
        for f, rows in fr.items():
            L.append(f"**{f}**: " + "; ".join(f"{x['risk_pct']}%: pass {x['pass_pct']} / fail {x['fail_pct']} (no edge {x['no_edge_pass_pct']})" for x in rows))
    return "\n".join(L) + "\n"


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    argparse.ArgumentParser().parse_args()
    md = MarketData(Settings())
    md.load()
    rep = run(md)
    (ROOT / "data" / "lab").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "lab" / "ml.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "ML_STUDY.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
