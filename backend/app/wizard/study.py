"""THE WIZARD study: does a Markov regime model improve the intraday playbook?

    cd backend
    python -m app.wizard.study        # writes data/wizard/report.json and docs/MARKOV_REGIME_RESEARCH.md (about 2 minutes)

Same data, costs, fill model and holdout as CHAMELEON (hourly bars, holdout from the configs' split date).
Variants compared on the holdout: CHAMELEON (flat), a-priori regime switching (fast and slow regimes), learned
component x regime selection (fast and slow), and a regime sizing tilt on the CHAMELEON trades.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np

from ..chameleon import core as CC, engine as CE, prop as CP
from ..research import hourly as H, propsim as P
from . import engine as W
from .hmm import GaussianHMM

ROOT = Path(__file__).resolve().parents[2]
COMP_NAMES = {"c1": "Breakout 1x", "c2": "Breakout 2x", "c3": "Range-edge fade", "c4": "Intraday momentum",
              "c5": "Gap fade", "c6": "Noise-area momentum"}
MODES = {"fast": 3, "slow": 2}


def current_regimes(data: dict) -> dict:
    """Regime now per market (slow model fitted on all sessions): probabilities for the next session, the transition
    matrix and expected regime durations."""
    out = {}
    for m, d in data.items():
        obs = W.observations(d["S"], "slow")
        X = obs[["er", "ac5", "vol"]].to_numpy(float)
        Z = (X - X.mean(axis=0)) / (X.std(axis=0) + 1e-9)
        h = GaussianHMM(2).fit(Z)
        lab = W._label(h)
        p = h.predict(h.filter(Z)[-1])
        out[m] = {"asof": obs.index[-1], "next_session": {lab[j]: round(float(p[j]), 3) for j in lab},
                  "transition": {lab[i]: {lab[j]: round(float(h.A[i, j]), 3) for j in lab} for i in lab},
                  "expected_days": {lab[j]: round(1 / max(1e-6, 1 - float(h.A[j, j])), 1) for j in lab}}
    return out


def study(cache_dir: Path) -> dict:
    data = CE.load_all(cache_dir)
    core, _, cuts = CC.production_trades(cache_dir, data)
    cut = max(cuts.values())
    days = sorted({d for v in data.values() for d in v["days"]})
    ho_days = [d for d in days if d >= cut]
    rep = {"generated": date.today().isoformat(), "holdout_from": cut, "diagnostic": {}, "variants": {}, "prop": {}}
    variants = {"CHAMELEON (flat)": [t for t in core if t["date"] >= CC.BURN]}
    for mode, k in MODES.items():
        tagged, learned, persist = [], [], []
        fcs = {}
        for m, d in data.items():
            fc = W.forecasts(W.observations(d["S"], mode), CC.BURN, k=k)
            fcs[m] = fc
            persist.append(float(fc["persistence"].mean()))
            tg = W.tag([dict(t) for t in d["cands"]], fc)
            tagged += tg
            CE.GRANULARITY["comp+state"] = lambda t, r: (t["comp"], r["state"])
            learned += CE.walk_forward(tg, d["days"], dict(gran="comp+state", k=30, theta=0.05, hl=None, min_n=10), "2025-03-01")
        diag = {}
        for per, lo, hi in (("2025", CC.BURN, cut), ("holdout", cut, "9999")):
            diag[per] = {COMP_NAMES[c]: {L: W.r_stats([t for t in tagged if t["comp"] == c and t["regime"] == L and lo <= t["date"] < hi])
                                         for L in W.LABELS} for c in COMP_NAMES}
        rep["diagnostic"][mode] = {"states": k, "avg_persistence": round(float(np.mean(persist)), 2), "by_regime": diag}
        core_tag = [{**t, "regime": fcs[t["market"]].loc[t["date"], "regime"]} for t in core if t["date"] in fcs[t["market"]].index]
        variants[f"A-priori switching ({mode})"] = W.apriori(tagged, core_tag)
        variants[f"Learned switching ({mode})"] = learned
        if mode == "slow":
            variants["Regime sizing tilt (slow)"] = [{**t, "score": 1.25 if t["regime"] == "MEAN-REVERSION" else 0.75} for t in core_tag]
    for name, tr in variants.items():
        rep["variants"][name] = {"2025": W.r_stats([t for t in tr if t["date"] < cut]), "holdout": W.r_stats([t for t in tr if t["date"] >= cut])}
    for firm, plan in P.FIRMS:
        r = P.firm_rules(firm, plan)
        cap = r.max_contracts / len(CE.MARKETS)
        rep["prop"][r.name] = {}
        for name, tr in variants.items():
            conf = name.startswith("Regime sizing")
            rows = []
            for b in (10, 12.5, 15, 20):
                o = CP.outcomes(tr, r, ho_days, dict(base_pct=b, daily_stop=None, cushion=None, conf=conf), cap)
                rows.append({"risk_pct": b, "pass_pct": o["pass_pct"], "fail_pct": o["fail_pct"]})
            rep["prop"][r.name][name] = rows
    rep["current_regimes"] = current_regimes(data)
    return rep


def markdown(rep: dict) -> str:
    L = ["# Markov regime-switching research (tested, not adopted)", "",
         f"Generated {rep['generated']}. Same hourly data, costs, fill model and holdout (from {rep['holdout_from']}) as CHAMELEON. "
         "Re-run: `cd backend && python -m app.wizard.study`.", "",
         "## Verdict", "",
         "The hidden Markov model finds real, persistent regimes (slow model: ~0.97 probability of staying in a regime day to day), "
         "but **knowing the regime does not improve the intraday playbook out-of-sample**: which strategy works in which regime flips "
         "between 2025 and the holdout, momentum does not do better in trend regimes, and fading loses in every regime on hourly bars. "
         "The Markov regime layer is therefore not used for live signals (the WIZARD product is the overnight-liquidity breakout from docs/DAYTRADE_LAB.md). Revisit with 1-minute data (the fade playbook is the most penalised by "
         "hourly fills).", "",
         "## Model", "",
         "- Observations per session: efficiency ratio (directional vs choppy), autocorrelation of hourly returns (continuation vs "
         "reversal), range vs normal (volatility). 'fast' = the session itself; 'slow' = 20-session averages.",
         "- Gaussian HMM per asset (3 states fast, 2 slow), refit monthly on earlier sessions only; states labelled TREND / NEUTRAL / "
         "MEAN-REVERSION from their means.",
         "- Forecast for each session = yesterday's filtered state probabilities x transition matrix (no smoothing, no look-ahead).",
         "- Playbooks: TREND -> breakouts and momentum; MEAN-REVERSION -> fades; NEUTRAL -> the validated CHAMELEON core.", "",
         "## Variants (average R per trade after costs)", "", "| Variant | 2025 avg R (t, n) | Holdout avg R (t, n) |", "|---|---|---|"]
    for n, v in rep["variants"].items():
        a, b = v["2025"], v["holdout"]
        L.append(f"| {n} | {a.get('avg_r')} ({a.get('t')}, {a.get('n')}) | {b.get('avg_r')} ({b.get('t')}, {b.get('n')}) |")
    for firm, d in rep["prop"].items():
        L += ["", f"## {firm}: evaluation pass / fail % on the holdout", "", "| Variant | 10% | 12.5% | 15% | 20% |", "|---|---|---|---|---|"]
        for n, rows in d.items():
            L.append(f"| {n} | " + " | ".join(f"{x['pass_pct']:.0f} / {x['fail_pct']:.0f}" for x in rows) + " |")
    for mode, dg in rep["diagnostic"].items():
        L += ["", f"## Diagnostic ({mode} regimes, {dg['states']} states, persistence {dg['avg_persistence']}): avg R by forecast regime", "",
              "| Component | Period | " + " | ".join(W.LABELS) + " |", "|---|---|" + "---|" * len(W.LABELS)]
        for per, comps in dg["by_regime"].items():
            for c, regs in comps.items():
                L.append(f"| {c} | {per} | " + " | ".join(f"{regs[x].get('avg_r', '—')} (n {regs[x]['n']})" for x in W.LABELS) + " |")
    L += ["", "## Regime now (slow model, all data)", "", "| Market | Next session | Expected duration (days) |", "|---|---|---|"]
    for m, v in rep["current_regimes"].items():
        L.append(f"| {m} | " + ", ".join(f"{k} {100 * p:.0f}%" for k, p in v["next_session"].items()) + " | "
                 + ", ".join(f"{k} {d}" for k, d in v["expected_days"].items()) + " |")
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    rep = study(Settings().cache_dir)
    out = ROOT / "data" / "wizard"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "MARKOV_REGIME_RESEARCH.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
