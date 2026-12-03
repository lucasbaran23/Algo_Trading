"""NG PROP PLAN + CONFIRMATION ENTRY: wait for the first candle in the trade's direction, stop at 2x / 3x the biggest
candle against it (the trader's idea, 2026-12-03).

PRE-REGISTERED 2026-12-03, before any result was seen. Before costs (the trader's frame), with a one-tick-per-leg check.
  Setups: exactly the NG prop plan's signals (app/lab/ngplan.py: RSI 14 <= 30 / >= 70, close 3 standard deviations
  from its 20-bar average, a higher-timeframe EMA 50 / 200 within 20 ticks behind), one position at a time.
  CONFIRMATION ENTRY: for a long, the first 1-minute candle that closes above its open (a green candle), counting the
  signal bar itself and the next 10 minutes; for a short, the first red candle. No such candle in that time: no trade.
  The order goes in at that candle's close and fills at the next minute's open (what a market order at the close
  gets); the "at the close price" version is reported as a check.
  CANDLE STOP: for a long, the biggest red candle from 19 bars before the signal up to the confirming candle; for a
  short, the biggest green one. Size = its high - low (RANGE) or |close - open| (BODY). Stop = fill - k x size
  (k = 2 or 3), at least 1 tick, on the tick grid.
  EXITS as the plan: two legs; leg 1 out at the first target on a trade-through; then the stop goes to the entry and
  leg 2 leaves at the next open after RSI crosses back through 50; 240 minutes at most; stop first when stop and
  target share a minute. First target: 40 ticks (the plan) or 1R (= the stop distance).
  Variants: 2 sizes x 2 multiples x 2 targets = 8. Also reported, not chosen from: P0 the plan (next open after the
  signal, stop 10 ticks), E1 the confirmation entry with the plan's 10-tick stop and 40-tick target.
  Choice on 2019-07 to 2023-12 by the t-statistic of daily P&L in R (1R = both legs stopped), judged on 2024-01 to
  2026-12 (held out). Prop replay (50K templates, +$1,200 / 5 trades a day, evaluations started 2024-2026) at 1+1 NG and
  5+5 MNG, with one tick per leg against and a coin flip (same trades and sizes per day, random sign; average of 50
  random draws, changed from one draw on 2026-12-03 because one draw proved too noisy).

    cd backend && DATA_MODE=live python -m app.lab.ngconfirm       # writes data/lab/ngconfirm_results.json
  Since 2026-12-03 on roll-adjusted prices (app/lab/rolls.py; docs/INNOUT.md section 12).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout_prop as IP, rolls as R
from .ngvolume import Market, SYM, TK, W

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
CUT = "2024-01-01"
WAIT, LOOKBACK = 10, 19
SIZES, MULTS, TARGETS = ("range", "body"), (2, 3), ("40 ticks", "1R")


def snap(x: float) -> float:
    return round(x / TK) * TK


def confirm(M: Market, j: int, s: int) -> int | None:
    """The first candle in the trade's direction from the signal bar j to j + WAIT (its index), or None."""
    for c in range(j, min(j + WAIT, len(M.O) - 3) + 1):
        if (M.C[c] - M.O[c]) * s > TK / 2:
            return c
    return None


def candle_size(M: Market, j: int, c: int, s: int, size: str) -> float:
    """Biggest candle against the trade from LOOKBACK bars before the signal to the confirming candle (price units)."""
    a = max(0, j - LOOKBACK)
    body = (M.C[a:c + 1] - M.O[a:c + 1]) * s
    against = body < -TK / 2
    if not against.any():
        return 0.0
    x = (M.H[a:c + 1] - M.L[a:c + 1]) if size == "range" else -body
    return float(x[against].max())


def trade(M: Market, j: int, e: int, fill: float, s: int, stop_t: float, tp1_t: float) -> dict:
    """Two legs from the fill (the position is on from bar e). Ticks per leg; stop / target levels on the tick grid."""
    stop, tp1 = snap(fill - s * stop_t * TK), snap(fill + s * tp1_t * TK)
    thr = snap(tp1 + s * TK)
    kt = None
    leg1 = None
    end = min(e + W - 1, len(M.O) - 2)
    for t in range(e, end + 1):
        if kt is None:
            if (M.L[t] <= stop) if s > 0 else (M.H[t] >= stop):
                px = M.O[t] if ((M.O[t] < stop) if s > 0 else (M.O[t] > stop)) else stop
                r = (px - fill) * s / TK
                return {"j": j, "e": e, "x": t, "leg1": r, "leg2": r, "tp1": False, "stop_t": stop_t}
            if (M.H[t] >= thr) if s > 0 else (M.L[t] <= thr):
                kt, leg1 = t, (tp1 - fill) * s / TK
        else:
            if t > kt and ((M.L[t] <= fill) if s > 0 else (M.H[t] >= fill)):
                px = M.O[t] if ((M.O[t] < fill) if s > 0 else (M.O[t] > fill)) else fill
                return {"j": j, "e": e, "x": t, "leg1": leg1, "leg2": (px - fill) * s / TK, "tp1": True, "stop_t": stop_t}
            if (M.R[t] >= 50) if s > 0 else (M.R[t] <= 50):
                return {"j": j, "e": e, "x": t + 1, "leg1": leg1, "leg2": (M.O[t + 1] - fill) * s / TK, "tp1": True, "stop_t": stop_t}
    r = (M.C[end] - fill) * s / TK
    return {"j": j, "e": e, "x": end, "leg1": leg1 if kt is not None else r, "leg2": r, "tp1": kt is not None, "stop_t": stop_t}


def setup(M: Market, j: int, s: int, v: dict) -> dict | None:
    """Entry bar, fill and stop / target in ticks for one signal under a variant; None when no trade."""
    if v["entry"] == "plan":
        return {"e": j + 1, "fill": M.O[j + 1], "stop_t": 10.0, "tp1_t": 40.0, "c": j}
    c = confirm(M, j, s)
    if c is None:
        return None
    fill = M.C[c] if v.get("at_close") else M.O[c + 1]
    if v["stop"] == "fixed":
        stop_t = 10.0
    else:
        stop_t = max(1.0, round(v["mult"] * candle_size(M, j, c, s, v["stop"]) / TK))
    tp1_t = 40.0 if v["target"] == "40 ticks" else stop_t
    return {"e": c + 1, "fill": fill, "stop_t": stop_t, "tp1_t": tp1_t, "c": c}


def run(M: Market, v: dict) -> pd.DataFrame:
    rows, busy, seen = [], -1, 0
    for j, s in zip(M.sig_j, M.sig_side):
        if j + 1 <= busy:
            continue
        seen += 1
        st = setup(M, int(j), int(s), v)
        if st is None:
            continue
        t = trade(M, int(j), st["e"], st["fill"], int(s), st["stop_t"], st["tp1_t"])
        t["side"] = int(s)
        busy = t["x"]
        rows.append(t)
    tr = pd.DataFrame(rows)
    tr["t_in"] = M.idx[tr["e"]]
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
    tr["ticks"] = tr["leg1"] + tr["leg2"]
    tr["R"] = tr["ticks"] / (2 * tr["stop_t"])
    tr.attrs["setups"] = seen
    return tr


def score(tr: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    if not len(tr):
        return {"trades": 0}
    dR = tr.groupby("day")["R"].sum().reindex(days, fill_value=0.0).to_numpy()
    dU = tr.groupby("day")["ticks"].sum().reindex(days, fill_value=0.0).to_numpy() * 10
    t = lambda d: round(float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))), 2) if d.std(ddof=1) > 0 else None
    return {"trades": int(len(tr)), "avg_ticks_per_leg": round(float(tr["ticks"].mean() / 2), 2), "avg_R": round(float(tr["R"].mean()), 3),
            "win_pct": round(100 * float((tr["ticks"] > 0).mean()), 1), "first_target_pct": round(100 * float(tr["tp1"].mean()), 1),
            "t_daily_R": t(dR), "t_daily_usd": t(dU), "net_usd_full": round(float(tr["ticks"].sum() * 10)),
            "stop_ticks_median": float(tr["stop_t"].median()), "stop_ticks_p90": float(tr["stop_t"].quantile(0.9)),
            "risk_usd_full_median": round(float(tr["stop_t"].median() * 20))}


def name(v: dict) -> str:
    if v["entry"] == "plan":
        return "P0 the plan (next open, stop 10, target 40)"
    if v["stop"] == "fixed":
        return "E1 confirmation entry, stop 10, target 40"
    return f"C {v['mult']}x biggest candle {v['stop']}, target {v['target']}"


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    M = Market(R.adjusted_m1(D.market(md, SYM).m1, SYM))
    days = pd.DatetimeIndex(sorted(set((M.idx[M.sig_j] + pd.Timedelta(hours=6)).normalize())))
    alld = pd.bdate_range(days.min(), days.max())
    early, late = alld[alld < CUT], alld[alld >= CUT]
    variants = [{"entry": "plan"}, {"entry": "confirm", "stop": "fixed", "target": "40 ticks"}]
    variants += [{"entry": "confirm", "stop": sz, "mult": k, "target": tg} for sz in SIZES for k in MULTS for tg in TARGETS]
    rows, streams = {}, {}
    for v in variants:
        tr = run(M, v)
        n = name(v)
        streams[n] = tr
        rows[n] = {"variant": v, "setups": tr.attrs["setups"], "confirmed_pct": round(100 * len(tr) / max(tr.attrs["setups"], 1), 1),
                   "early": score(tr[tr["t_in"] < CUT], early), "late": score(tr[tr["t_in"] >= CUT], late)}
        print(n, rows[n]["confirmed_pct"], rows[n]["early"], rows[n]["late"], flush=True)
    cand = [n for n in rows if n.startswith("C ")]
    chosen = max(cand, key=lambda n: rows[n]["early"]["t_daily_R"] or -9)
    v = dict(rows[chosen]["variant"], at_close=True)
    trc = run(M, v)
    close_check = {"early": score(trc[trc["t_in"] < CUT], early), "late": score(trc[trc["t_in"] >= CUT], late)}
    # by stop size (the chosen variant, all years): do wide stops behave differently?
    tr = streams[chosen]
    q = pd.qcut(tr["stop_t"].rank(method="first"), 4, labels=[1, 2, 3, 4])
    by_stop = [{"quartile": int(k), "stop_ticks": f"{g['stop_t'].min():.0f}-{g['stop_t'].max():.0f}", "trades": int(len(g)),
                "avg_R": round(float(g["R"].mean()), 3), "avg_ticks_per_leg": round(float(g["ticks"].mean() / 2), 2),
                "first_target_pct": round(100 * float(g["tp1"].mean()), 1)} for k, g in tr.groupby(q, observed=True)]
    prop = {}
    for n in ("P0 the plan (next open, stop 10, target 40)", "E1 confirmation entry, stop 10, target 40", chosen):
        tr = streams[n]
        alld2 = pd.DatetimeIndex(sorted(set(tr["day"]) | set(alld)))
        alld2 = alld2[alld2.dayofweek < 5]
        starts = np.flatnonzero(alld2 >= CUT)
        starts = starts[starts + IP.HORIZON < len(alld2)]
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
    res = {"rules": rows, "chosen_on_2019_2023": chosen, "chosen_fill_at_close": close_check, "chosen_by_stop_size": by_stop, "prop": prop}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ngconfirm_results.json").write_text(json.dumps(res, indent=1, default=str))
    print("chosen:", chosen, "\nat close:", close_check, "\nby stop:", by_stop)
    for n, p in prop.items():
        for label, f in p.items():
            x = f["Topstep 50K"]
            print("prop", n, label, x["before_costs"]["pass_pct"], x["before_costs"]["fail_pct"], x["one_tick_per_leg"]["pass_pct"], x["coin_flip"]["pass_pct"])


if __name__ == "__main__":
    main()
