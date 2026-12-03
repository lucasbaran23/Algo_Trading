"""NG PROP PLAN with fixed targets: stop 15 ticks, contract 1 out at +20, contract 2 out at +40 (the trader's rule,
2026-12-03).

PRE-REGISTERED 2026-12-03, before any result was seen. Before costs (the trader's frame), with a one-tick-per-leg check.
  Setups: exactly the NG prop plan's signals (app/lab/ngplan.py), one position at a time, 1+1 full-size NG.
  THE TRADER'S RULE: two contracts, both with a stop 15 ticks from the fill; contract 1 leaves at +20 ticks, contract 2
  at +40 ticks (targets fill on a trade-through by one tick); contract 2 keeps the 15-tick stop after contract 1 is
  out; 240 minutes at most (then out at the close); stop first when stop and target share a minute.
  Two entries: PLAN (the next minute's open after the signal) and CONFIRM (the first candle in the trade's direction
  within 10 minutes, filled at the next open; app/lab/ngconfirm.py).
  Also reported: the same with contract 2's stop moved to the entry once contract 1 is out (break-even), and the NG
  plan itself (stop 10, +40, runner to RSI 50) as the reference.
  No choice is made from the results: the rule is the trader's. Reported on 2019-2023 and 2024-2026 separately, with a
  neighbourhood (stop 10 / 15 / 20 x first target 15 / 20 / 25 x second target 30 / 40 / 50, the trader's management)
  to show whether 15 / 20 / 40 sits on a plateau or a lucky point. Prop replay (50K templates, +$1,200 / 5 trades a
  day, evaluations started 2024-2026) at 1+1 NG and 5+5 MNG, with one tick per leg against and a coin flip (the same
  trades and sizes per day, random sign; average of 50 random draws).
  Added after the first run (no effect on the rule): the coin flip became a 50-draw average (one draw proved too
  noisy), and the 1+1 NG prop replay was also run on evaluations started 2019-2023.

    cd backend && DATA_MODE=live python -m app.lab.ngfixed       # writes data/lab/ngfixed_results.json
    (add --reuse-grid to keep the neighbourhood table of an earlier run and redo the rest)
  Since 2026-12-03 on roll-adjusted prices (app/lab/rolls.py; docs/INNOUT.md section 12).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout_prop as IP, rolls as R
from . import ngconfirm as NC
from .ngvolume import Market, SYM, TK, W

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
CUT = "2024-01-01"
RULE = {"stop": 15, "tp1": 20, "tp2": 40}


def snap(x: float) -> float:
    return round(x / TK) * TK


def trade(M: Market, j: int, e: int, fill: float, s: int, stop_t: float, tp1_t: float, tp2_t: float, be: bool) -> dict:
    """Two contracts from the fill (on from bar e). Ticks per contract; levels on the tick grid; stop first in a bar."""
    stop, tp1, tp2 = snap(fill - s * stop_t * TK), snap(fill + s * tp1_t * TK), snap(fill + s * tp2_t * TK)
    thr1, thr2 = snap(tp1 + s * TK), snap(tp2 + s * TK)
    hit = lambda t, lvl: (M.L[t] <= lvl) if s > 0 else (M.H[t] >= lvl)          # price at or beyond a stop level
    through = lambda t, lvl: (M.H[t] >= lvl) if s > 0 else (M.L[t] <= lvl)      # trade-through of a target
    gap = lambda t, lvl: M.O[t] if ((M.O[t] < lvl) if s > 0 else (M.O[t] > lvl)) else lvl
    end = min(e + W - 1, len(M.O) - 2)
    kt, leg1 = None, None
    for t in range(e, end + 1):
        if kt is None:
            if hit(t, stop):
                r = (gap(t, stop) - fill) * s / TK
                return {"j": j, "e": e, "x": t, "leg1": r, "leg2": r, "tp1": False, "tp2": False}
            if through(t, thr1):
                kt, leg1 = t, tp1_t
                if through(t, thr2):                                             # both targets in the same minute
                    return {"j": j, "e": e, "x": t, "leg1": leg1, "leg2": tp2_t, "tp1": True, "tp2": True}
        else:
            s2 = fill if be else stop
            if hit(t, s2):
                return {"j": j, "e": e, "x": t, "leg1": leg1, "leg2": (gap(t, s2) - fill) * s / TK, "tp1": True, "tp2": False}
            if through(t, thr2):
                return {"j": j, "e": e, "x": t, "leg1": leg1, "leg2": tp2_t, "tp1": True, "tp2": True}
    r = (M.C[end] - fill) * s / TK
    return {"j": j, "e": e, "x": end, "leg1": leg1 if kt is not None else r, "leg2": r, "tp1": kt is not None, "tp2": False}


def run(M: Market, entry: str, stop_t: float, tp1_t: float, tp2_t: float, be: bool) -> pd.DataFrame:
    rows, busy = [], -1
    v = {"entry": "plan"} if entry == "plan" else {"entry": "confirm", "stop": "fixed", "target": "40 ticks"}
    for j, s in zip(M.sig_j, M.sig_side):
        if j + 1 <= busy:
            continue
        st = NC.setup(M, int(j), int(s), v)
        if st is None:
            continue
        t = trade(M, int(j), st["e"], st["fill"], int(s), stop_t, tp1_t, tp2_t, be)
        busy = t["x"]
        rows.append(t)
    tr = pd.DataFrame(rows)
    tr["t_in"] = M.idx[tr["e"]]
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
    tr["ticks"] = tr["leg1"] + tr["leg2"]
    tr["R"] = tr["ticks"] / (2 * stop_t)
    return tr


def score(tr: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    out = NC.score(tr.assign(stop_t=tr["ticks"] * 0 + 1), days)            # reuse; stop fields are dropped below
    for k in ("stop_ticks_median", "stop_ticks_p90", "risk_usd_full_median", "t_daily_R"):
        out.pop(k, None)
    out["t"] = out.pop("t_daily_usd")
    out["avg_R"] = round(float(tr["R"].mean()), 3)
    out["second_target_pct"] = round(100 * float(tr["tp2"].mean()), 1)
    out["both_stopped_pct"] = round(100 * float((~tr["tp1"] & (tr["ticks"] < 0)).mean()), 1)
    out["avg_minutes"] = round(float((tr["x"] - tr["e"]).mean() + 1), 1)
    return out


def main(reuse_grid: bool = False) -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    M = Market(R.adjusted_m1(D.market(md, SYM).m1, SYM))
    days = pd.DatetimeIndex(sorted(set((M.idx[M.sig_j] + pd.Timedelta(hours=6)).normalize())))
    alld = pd.bdate_range(days.min(), days.max())
    early, late = alld[alld < CUT], alld[alld >= CUT]
    both = lambda tr: {"early": score(tr[tr["t_in"] < CUT], early), "late": score(tr[tr["t_in"] >= CUT], late), "all": score(tr, alld)}
    streams, rows = {}, {}
    ref = NC.run(M, {"entry": "plan"})
    ref["tp2"] = False
    ref["R"] = ref["ticks"] / 20
    streams["the NG plan (stop 10, +40, runner to RSI 50)"] = ref
    rows["the NG plan (stop 10, +40, runner to RSI 50)"] = both(ref)
    for entry in ("plan", "confirm"):
        for be in (False, True):
            n = f"{'next open' if entry == 'plan' else 'green candle'} entry, stop 15, +20 / +40{', break-even after +20' if be else ''}"
            tr = run(M, entry, RULE["stop"], RULE["tp1"], RULE["tp2"], be)
            streams[n], rows[n] = tr, both(tr)
            print(n, rows[n]["early"], rows[n]["late"], flush=True)
    grid = {}
    prev = OUT / "ngfixed_results.json"
    if reuse_grid and prev.exists():                          # the neighbourhood does not depend on the prop replay
        grid = json.loads(prev.read_text())["neighbourhood"]
    for entry in (("plan", "confirm") if not grid else ()):
        for st in (10, 15, 20):
            for a in (15, 20, 25):
                for b in (30, 40, 50):
                    tr = run(M, entry, st, a, b, False)
                    e_, l_ = score(tr[tr["t_in"] < CUT], early), score(tr[tr["t_in"] >= CUT], late)
                    grid[f"{entry}|{st}|{a}|{b}"] = {"early_avg": e_["avg_ticks_per_leg"], "early_t": e_["t"],
                                                     "late_avg": l_["avg_ticks_per_leg"], "late_t": l_["t"]}
        print("grid done", entry, flush=True)
    prop, prop_early = {}, {}
    for n, tr in streams.items():
        alld2 = pd.DatetimeIndex(sorted(set(tr["day"]) | set(alld)))
        alld2 = alld2[alld2.dayofweek < 5]
        starts = np.flatnonzero(alld2 >= CUT)
        starts = starts[starts + IP.HORIZON < len(alld2)]
        st_early = np.flatnonzero(alld2 < CUT)                     # evaluations started 2019-2023 (the earlier years)
        prop_early[n] = {}
        for firm, plan in IP.FIRMS:
            rules = firm_rules(firm, plan)
            mod = {"loss_stop": None, "profit_cap": 1200 / rules.target, "max_trades": 5}
            P = IP.day_paths(tr, alld2, 10, mod, rules)
            P1 = IP.day_paths(tr.assign(ticks=tr["ticks"] - 2.0), alld2, 10, mod, rules)
            prop_early[n][rules.name] = {"before_costs": IP.replay(P, rules, st_early), "one_tick_per_leg": IP.replay(P1, rules, st_early),
                                         "coin_flip": IP.coin_flip(tr, alld2, 10, rules, st_early, mod)}
        prop[n] = {}
        for label, usd in (("1+1 NG", 10), ("5+5 MNG", 5)):
            prop[n][label] = {}
            for firm, plan in IP.FIRMS:
                rules = firm_rules(firm, plan)
                mod = {"loss_stop": None, "profit_cap": 1200 / rules.target, "max_trades": 5}
                P = IP.day_paths(tr, alld2, usd, mod, rules)
                P1 = IP.day_paths(tr.assign(ticks=tr["ticks"] - 2.0), alld2, usd, mod, rules)
                prop[n][label][rules.name] = {"before_costs": IP.replay(P, rules, starts), "one_tick_per_leg": IP.replay(P1, rules, starts),
                                              "coin_flip": IP.coin_flip(tr, alld2, usd, rules, starts, mod)}
    by_year = {}
    for n, tr in streams.items():
        by_year[n] = [{"year": int(y), "trades": int(len(g)), "avg_ticks_per_leg": round(float(g["ticks"].mean() / 2), 2),
                       "net_usd_full": round(float(g["ticks"].sum() * 10))} for y, g in tr.groupby(tr["t_in"].dt.year)]
    res = {"rule": RULE, "rows": rows, "by_year": by_year, "neighbourhood": grid, "prop": prop, "prop_1plus1_ng_started_2019_2023": prop_early}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ngfixed_results.json").write_text(json.dumps(res, indent=1, default=str))
    for n, p in prop.items():
        for label, f in p.items():
            x = f["Topstep 50K"]
            print("prop", n, label, x["before_costs"]["pass_pct"], x["before_costs"]["fail_pct"], x["one_tick_per_leg"]["pass_pct"], x["coin_flip"]["pass_pct"])


if __name__ == "__main__":
    import sys
    main(reuse_grid="--reuse-grid" in sys.argv)
