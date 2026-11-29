"""CHAMELEON and WIZARD re-tested on the purchased Databento history, exactly as defined, fills on 1-minute bars.

    cd backend
    python -m app.lab.revalidate        # writes data/lab/products_db.json and docs/PRODUCTS_REVALIDATION.md (internal)

Rules (unchanged, fixed before this run):
  CHAMELEON  first session hour sets the range; on compressed days (range in the lower 70% of the last 20 sessions)
             OCO stop orders at its high and low; stop at the opposite side; target 1R; flat at the session end.
  WIZARD     after the first hour, with price still inside the overnight range: OCO stop orders at the overnight high
             and low; stop 25% of the overnight range back; target 1R; flat at the session end.
  Both: FOMC days skipped; one trade per market per day (first fill; a same-minute double fill takes the bar-path side).
Orders are generated from hourly bars aggregated from Databento 1-minute bars (the products' own timeframe) and every
order is filled on the 1-minute bars. Unit: R at MICRO costs ($1.50 per round turn + 1 tick per market/stop fill).
Split as in the original research: training 2024-09-01 to 2025-12-17, holdout from 2025-12-18.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import engine as CE
from ..research import hourly as H
from . import data as D, evaluate as EV, search as S, sim, strategies as ST

ROOT = Path(__file__).resolve().parents[2]
CUT, TRAIN_FROM = "2025-12-18", "2024-09-01"
PRODUCTS = {"CHAMELEON": ("orb", {"tp_r": 1.0, "nr": 0.7}), "WIZARD": ("on_break", {"tp_r": 1.0, "stop_frac": 0.25})}


def hourly_from_minutes(g1: pd.DataFrame) -> pd.DataFrame:
    return g1.resample("60min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()


def product_trades(name: str, g1s: dict, mode: str = "ohlc", fill: str = "1m") -> list[dict]:
    fam, params = PRODUCTS[name]
    fd = CE.fomc_days()
    out = []
    orig = H.load_bars
    try:
        for m in EV.MARKETS:
            gH = hourly_from_minutes(g1s[m])
            H.load_bars = lambda sym, cache_dir, refresh_s=0, _g=gH: _g.copy()       # noqa: E731
            g, days = D.build(m, None)
            g1 = g1s[m]
            sp = H.spec(m)
            A1 = tuple(g1[k].to_numpy(float) for k in ("o", "h", "l", "c"))
            AH = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
            by = {}
            for d, od in ST.FUNCS[fam](g, days, sp.tick, **params):
                if d.date in fd or d.date < TRAIN_FROM:
                    continue
                if fill == "1m":
                    i0 = g1.index.searchsorted(g.index[od.start])
                    i1 = g1.index.searchsorted(g.index[od.end] + pd.Timedelta(hours=1)) - 1
                    if i1 <= i0:
                        continue
                    o1 = sim.Order(od.side, od.kind, od.level, int(i0), int(i1), od.stop, od.tp, name)
                    t = sim.run_np(*A1, o1, sp.tick, sp.pv, mode)
                    if t:
                        t["tk"] = S._tie_key(t, *A1)
                        t["_idx"] = g1.index
                else:
                    t = sim.run_np(*AH, od, sp.tick, sp.pv, mode)
                    if t:
                        t["tk"] = S._tie_key(t, *AH)
                        t["_idx"] = g.index
                if t:
                    by.setdefault(d.date, []).append(t)
            step = pd.Timedelta(minutes=1) if fill == "1m" else pd.Timedelta(hours=1)
            for day, c in by.items():
                c.sort(key=lambda x: x["e_bar"])
                tie = [x for x in c if x["e_bar"] == c[0]["e_bar"]]
                t = (min(tie, key=lambda x: x["tk"]) if mode == "ohlc" else min(tie, key=lambda x: x["pnl_micro"] / x["risk"])) if len(tie) > 1 else c[0]
                idx = t.pop("_idx")
                t.update(market=m, date=day, R=t["pnl_micro"] / (t["risk"] / 10), score=1.0,
                         gross=(t["exit"] - t["entry"]) * t["side"] * sp.pv,
                         t_entry=idx[t["e_bar"]], t_exit=idx[t["x_bar"]] + step)
                out.append(t)
    finally:
        H.load_bars = orig
    return out


def _st(tr: list[dict]) -> dict:
    return S.tstats(np.array([t["R"] for t in tr], float))


def run(md) -> dict:
    from .events import load_minutes
    g1s = load_minutes(md)
    days = sorted({str(d) for d in pd.Index(g1s["ES"].index.date).unique() if d.weekday() < 5})
    ho_days = [d for d in days if d >= CUT]
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "products": {}}
    for name in PRODUCTS:
        tr = product_trades(name, g1s)
        worst = product_trades(name, g1s, "conservative")
        hourly = product_trades(name, g1s, fill="60m")
        a, b = EV.split(tr, CUT)
        rep["products"][name] = {
            "all": _st(tr), "train": _st(a), "holdout": _st(b), "worst_case_all": _st(worst), "hourly_fills_all": _st(hourly),
            "holdout_by_market": {m: _st([t for t in b if t["market"] == m]) for m in EV.MARKETS},
            "prop_holdout": S.prop_frontier(b, ho_days),
        }
    return rep


def markdown(rep: dict) -> str:
    L = ["# CHAMELEON and WIZARD on the purchased Databento history (internal)", "",
         f"Generated {rep['generated']}. Exact product rules, orders from hourly bars built from Databento 1-minute data, every order filled "
         "on the 1-minute bars, R at micro costs. Training 2024-09-01 to 2025-12-17, holdout from 2025-12-18.", "",
         "| Product | All (n, avg R, t, PF) | Training | Holdout | Worst-case fills (all) | Same orders, hourly fills (all) |", "|---|---|---|---|---|---|"]
    f = lambda s: f"{s.get('n')}, {s.get('avg_r')}, {s.get('t')}, {s.get('pf')}"  # noqa: E731
    for n, p in rep["products"].items():
        L.append(f"| {n} | {f(p['all'])} | {f(p['train'])} | {f(p['holdout'])} | {f(p['worst_case_all'])} | {f(p['hourly_fills_all'])} |")
    for n, p in rep["products"].items():
        L += ["", f"## {n}: holdout by market", "", "| Market | n | Avg R | t | PF | Win % |", "|---|---|---|---|---|---|"]
        L += [f"| {m} | {s.get('n')} | {s.get('avg_r')} | {s.get('t')} | {s.get('pf')} | {s.get('win_pct')} |" for m, s in p["holdout_by_market"].items()]
        L += ["", f"## {n}: prop replay on the holdout (new evaluation every day, 60 days each)", ""]
        for firm, rows in p["prop_holdout"].items():
            L += [f"**{firm}**", "", "| Risk | Pass % | Fail % | Open % | No-edge pass % | No-edge fail % |", "|---|---|---|---|---|---|"]
            L += [f"| {x['risk_pct']}% | {x['pass_pct']} | {x['fail_pct']} | {x['open_pct']} | {x['no_edge_pass_pct']} | {x['no_edge_fail_pct']} |" for x in rows]
            L.append("")
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    md = MarketData(Settings())
    md.load()
    rep = run(md)
    (ROOT / "data" / "lab").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "lab" / "products_db.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "PRODUCTS_REVALIDATION.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
