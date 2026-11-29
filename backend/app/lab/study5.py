"""5-minute packages: full study with the standard gates and prop-firm replay (docs/RESEARCH_STANDARD.md).

    cd backend
    python -m app.lab.study5          # writes data/lab/report5.json and docs/DAYTRADE_LAB_5M.md

Needs long 1-minute history in the intraday store (Databento backfill: python -m app.tools.backfill ES --years 2.4).
With only Yahoo's ~60 days the run is labelled SCREEN ONLY: too few sessions to validate anything.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np

from ..chameleon import engine as CE, prop as CP
from ..research import hourly as H, propsim as P
from . import evaluate as EV, fivemin as F, sim

ROOT = Path(__file__).resolve().parents[2]
CUT = "2025-12-18"
MIN_SESSIONS = 250


def run(data: dict, fam: str, p: dict, mk: list[str], mode: str = "ohlc") -> list[dict]:
    fd = CE.fomc_days()
    out = []
    for m in mk:
        g, days = data[m]
        sp = H.spec(m)
        for d, od in F.FUNCS[fam](g, days, sp.tick, **p):
            if d.date in fd:
                continue
            t = sim.run(g, od, sp.tick, sp.pv, mode)
            if t:
                t.update(market=m, date=d.date, R=t["pnl"] / t["risk"], family=fam, score=1.0,
                         t_entry=g.index[t["e_bar"]], t_exit=g.index[t["x_bar"]] + np.timedelta64(5, "m"))
                out.append(t)
    return out


def study(md) -> dict:
    data, src = {}, {}
    for m in EV.MARKETS:
        g, days, s = F.build(md, m)
        data[m], src[m] = (g, days), s
    all_days = sorted({d.date for m in EV.MARKETS for d in data[m][1]})
    n = len(all_days)
    cut = CUT if all_days and all_days[0] < CUT < all_days[-1] and sum(d >= CUT for d in all_days) > 60 else all_days[int(n * 0.6)]
    rep = {"generated": date.today().isoformat(), "sessions": n, "from": all_days[0] if n else None, "to": all_days[-1] if n else None,
           "sources": src, "cut": cut, "status": "VALIDATION" if n >= MIN_SESSIONS else "SCREEN ONLY (too few sessions)", "packages": []}
    for fam, grid in F.GRIDS.items():
        rows = []
        for p in grid:
            tr = run(data, fam, p, EV.MARKETS)
            a, b = EV.split(tr, cut)
            pos = sum(1 for m in EV.MARKETS if (EV.rstats([t for t in a if t["market"] == m]).get("avg_r") or -1) > 0)
            rows.append({"params": p, "train": EV.rstats(a), "holdout": EV.rstats(b), "mkts_pos": pos, "trades": tr})
        ok = [r for r in rows if r["train"].get("n", 0) >= 30]
        breadth = sum(1 for r in rows if (r["train"].get("t") or -9) > 1) / len(rows)
        best = max(ok, key=lambda r: r["train"]["t"]) if ok else None
        entry = {"family": fam, "name": F.NAMES[fam], "configs": len(rows), "breadth": round(breadth, 2)}
        if best:
            t = best["train"]
            gate = t["t"] >= 2.0 and (t["pf"] or 0) >= 1.15 and best["mkts_pos"] >= 4 and breadth >= 0.4
            entry.update({"params": best["params"], "train": t, "holdout": best["holdout"], "mkts_pos": best["mkts_pos"],
                          "gate": gate and rep["status"] == "VALIDATION"})
            if entry["gate"]:
                ho_days = [d for d in all_days if d >= cut]
                entry["prop"] = {}
                for firm, plan in P.FIRMS:
                    r = P.firm_rules(firm, plan)
                    cap = r.max_contracts / len(EV.MARKETS)
                    entry["prop"][r.name] = [{"risk_pct": bp, **CP.outcomes(best["trades"], r, ho_days, dict(base_pct=bp, daily_stop=None, cushion=None, conf=False), cap)}
                                             for bp in (7.5, 10, 12.5, 15, 20)]
        rep["packages"].append(entry)
    return rep


def markdown(rep: dict) -> str:
    L = [f"# 5-minute packages ({rep['status']})", "",
         f"Generated {rep['generated']}. {rep['sessions']} sessions ({rep['from']} to {rep['to']}), split {rep['cut']}. Sources: "
         + ", ".join(f"{m} {s}" for m, s in rep["sources"].items()) + ".", "",
         "Gate (fixed in advance): training t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive, >= 40% of the grid with t > 1; "
         f"and at least {MIN_SESSIONS} sessions of data.", "",
         "| Package | Configs | Grid breadth | Best training config | Train avg R (t, n) | Holdout avg R (t, n) | Markets + | Gate |",
         "|---|---|---|---|---|---|---|---|"]
    for p in rep["packages"]:
        t, h = p.get("train", {}), p.get("holdout", {})
        L.append(f"| {p['name']} | {p['configs']} | {p['breadth']} | `{p.get('params')}` | {t.get('avg_r')} ({t.get('t')}, {t.get('n')}) | "
                 f"{h.get('avg_r')} ({h.get('t')}, {h.get('n')}) | {p.get('mkts_pos')}/6 | {'PASS' if p.get('gate') else 'fail'} |")
        for f, rows in (p.get("prop") or {}).items():
            L.append(f"|  ↳ {f} holdout pass/fail by risk | | | " + " · ".join(f"{x['risk_pct']}%: {x['pass_pct']:.0f}/{x['fail_pct']:.0f}" for x in rows) + " | | | | |")
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    md = MarketData(Settings())
    md.load()
    rep = study(md)
    out = ROOT / "data" / "lab"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report5.json").write_text(H.dumps({**rep, "packages": [{k: v for k, v in p.items() if k != "trades"} for p in rep["packages"]]}))
    (ROOT.parent / "docs" / "DAYTRADE_LAB_5M.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
