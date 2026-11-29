"""WIZARD production study. PROPRIETARY: the public output contains performance only.

    cd backend
    python -m app.wizard.product      # writes data/wizard/{public,internal,state}.json

Engine (internal): after the first session hour, if price is still inside the overnight range, stop orders above the
overnight high and below the overnight low (one cancels the other); stop 25% of the overnight range back, target 1R,
flat at the session end; one parameter set for all six markets (chosen on training, docs/DAYTRADE_LAB.md); no FOMC-day
trades; per-asset decay guard. Public figures use the conservative stop-first fill model.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import core as CC, engine as CE
from ..lab import evaluate as EV
from ..research import hourly as H

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "wizard"
PARAMS = dict(tp_r=1.0, stop_frac=0.25)


def production_trades(cache_dir: Path) -> tuple[list[dict], dict, list[str]]:
    data = EV.load(cache_dir)
    fd = CE.fomc_days()
    sel, state, days_all = [], {}, set()
    for m in EV.MARKETS:
        days = [d.date for d in data[m][1]]
        days_all.update(days)
        cs = [{**t, "comp": "core", "reg": {}} for t in EV.trades(data, "on_break", PARAMS, [m], "conservative") if t["date"] not in fd]
        sel += CE.walk_forward(cs, days, CC.GUARD, CC.BURN)
        r = np.array([t["R"] for t in cs])
        score = float(r.sum() / (len(r) + CC.GUARD["k"])) if len(r) else 0.0
        state[m] = {"active": bool(len(r) >= CC.GUARD["min_n"] and score > CC.GUARD["theta"]), "asof": days[-1]}
    return sel, state, sorted(days_all)


def run_and_save(cache_dir: Path) -> dict:
    wiz, state, days = production_trades(cache_dir)
    cut = CC.load_public()["holdout_from"] if CC.load_public() else "2025-12-18"
    pub, inn = CC.build_public("WIZARD", wiz, days, cut)
    cham, _, _ = CC.production_trades(cache_dir)
    both, _ = CC.build_public("CHAMELEON + WIZARD", [dict(t) for t in cham] + [dict(t) for t in wiz], days, cut)
    d = lambda x: pd.Series({t2["date"]: 0.0 for t2 in x}).add(pd.Series([t2["R"] for t2 in x], index=[t2["date"] for t2 in x]).groupby(level=0).sum(), fill_value=0)  # noqa: E731
    j = pd.concat([d(cham), d(wiz)], axis=1).fillna(0)
    pub["with_chameleon"] = {"daily_correlation": round(float(j.corr().iloc[0, 1]), 2), "summary": both["summary"], "firms": both["firms"]}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "public.json").write_text(H.dumps(pub))
    (OUT / "internal.json").write_text(H.dumps({**inn, "state": state, "params": PARAMS}))
    (OUT / "state.json").write_text(json.dumps(state))
    return pub


def load_public() -> dict | None:
    p = OUT / "public.json"
    return json.loads(p.read_text()) if p.exists() else None


def load_state() -> dict:
    p = OUT / "state.json"
    return json.loads(p.read_text()) if p.exists() else {}


def main() -> None:
    from ..config import Settings
    pub = run_and_save(Settings().cache_dir)
    print(json.dumps(pub["summary"]), json.dumps(pub["per_market"]))
    for f, v in pub["firms"].items():
        print(f, v["recommended_risk_pct"], [(x["risk_pct"], x["pass_pct"], x["fail_pct"]) for x in v["frontier"]],
              {k: v["metrics"][k] for k in ("net_pnl", "max_drawdown", "worst_day", "worst_month", "profit_factor")})
    w = pub["with_chameleon"]
    print("corr", w["daily_correlation"], w["summary"])
    for f, v in w["firms"].items():
        print("  BOTH", f, v["recommended_risk_pct"], [(x["risk_pct"], x["pass_pct"], x["fail_pct"]) for x in v["frontier"]],
              {k: v["metrics"][k] for k in ("net_pnl", "max_drawdown", "worst_day", "worst_month", "profit_factor")})


if __name__ == "__main__":
    main()
