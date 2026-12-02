"""NG PROP PLAN + VOLUME: does the market's aggression after the signal tell us how long to hold?

PRE-REGISTERED 2026-12-02, before any result was seen. Before costs (the trader's frame), with a one-tick-per-leg check.
  Entries: exactly the NG prop plan's (app/lab/ngplan.py): RSI 14 <= 30 / >= 70 with the close 3 standard deviations
  (20 bars) from its average and a higher-timeframe EMA within 20 ticks behind; market entry at the next minute's open;
  one position at a time; two legs; stop 10 ticks; leg 1 out at +40 ticks on a trade-through; then break-even.
  Volume measures (1-minute bars only, no bid / ask data): the base = average volume of the 20 minutes before the signal;
  RATIO = volume of a window / (base x minutes); SHARE = volume of the window's bars that closed in the trade's direction
  / volume of its bars that closed up or down (an aggression proxy).
  Part A (description, 2019-2023 only): outcomes by quintile of the signal bar's ratio, and of the ratio and share of
  the first 10 minutes after the entry.
  Part B (exit rules, thresholds share >= theta in {0.55, 0.60, 0.65} and ratio >= rho in {1.0, 1.5}):
    B0  the plan: leg 2 leaves at the next open after RSI crosses back through 50;
    B1  hold on volume: when that RSI-50 exit triggers, if the last 10 minutes have share >= theta and ratio >= rho, keep
        leg 2 until RSI reaches the opposite extreme (70 / 30), break-even or 240 minutes;
    B2  decide at TP1: if entry-to-TP1 has share >= theta and ratio >= rho, leg 2 runs to the opposite RSI extreme;
        otherwise leg 2 leaves at TP1 too (both out at the first target);
    B3  volume stop: 10 minutes after the entry, if TP1 is not hit and the share since the entry is <= 1 - theta (volume
        pushing against the trade), both legs leave at the next open;
    B4  the best B1 and the best B3 together; B5 both legs always out at TP1; B6 leg 2 always to the opposite extreme.
  Thresholds chosen on 2019-07 to 2023-12 by the t-statistic of daily P&L; judged on 2024-01 to 2026-12 (held out),
  with the prop replay of app/lab/innout_prop.py (1+1 NG, +$1,200 / 5 trades a day, evaluations started 2024-2026).
  Added after the first run (no effect on the choice): a coin-flip baseline in the prop replay (the same trades and
  sizes per day, each trade's sign random, the same day rules).

    cd backend && DATA_MODE=live python -m app.lab.ngvolume       # writes data/lab/ngvolume_results.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout as IO, innout2 as I2, innout_prop as IP

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
SYM, TK, W = "NG", 0.001, 240
CUT = "2024-01-01"
THETAS, RHOS = (0.55, 0.60, 0.65), (1.0, 1.5)


class Market:
    def __init__(self, m1: pd.DataFrame):
        self.S = IO.Series(m1, SYM)
        self.idx = self.S.idx
        grid = lambda a: np.round(np.asarray(a, np.float64) / TK) * TK          # exact comparisons on the tick grid
        self.O, self.C = grid(self.S.O), grid(self.S.C)
        self.H, self.L = grid(m1["h"].to_numpy()), grid(m1["l"].to_numpy())
        self.V = m1["v"].to_numpy(float) if "v" in m1 else np.ones(len(m1))
        self.R = self.S.rsi(14)
        self.dir = np.sign(self.C - self.O)
        self.base = pd.Series(self.V).rolling(20).mean().shift(1).to_numpy()        # 20 minutes before each bar
        sig = I2.SIGNALS["B 3-sigma move"]
        _, z = self.S.vol(sig["n"])
        side = np.where((z <= -3) & (self.R <= 30), 1, np.where((z >= 3) & (self.R >= 70), -1, 0))
        start = (side != 0) & (np.r_[0, side[:-1]] != side)
        j = np.flatnonzero(start)
        j = j[(j > 25) & (j + W + 2 < len(side))]
        htf = I2.htf_levels(m1).reindex(self.idx[j], method="ffill")[[f"{tf}_{ma}" for tf, ma in I2.HTF]].to_numpy(float)
        d = (self.C[j][:, None] - htf) * side[j][:, None]
        ok = ((d >= 0) & (d <= 20 * TK)).any(1)
        self.sig_j, self.sig_side = j[ok], side[j[ok]].astype(int)

    def ratio(self, a: int, b: int, base: float) -> float:
        return float(self.V[a:b + 1].sum() / (base * (b - a + 1))) if base > 0 else np.nan

    def share(self, a: int, b: int, s: int) -> float:
        d, v = self.dir[a:b + 1] * s, self.V[a:b + 1]
        tot = v[d != 0].sum()
        return float(v[d > 0].sum() / tot) if tot > 0 else 0.5


def walk(M: Market, j: int, s: int, rule: dict) -> dict:
    """One trade from the signal at bar j (decided at its close) under an exit rule."""
    e = j + 1
    fill = M.O[e]
    snap = lambda x: round(x / TK) * TK
    stop, tp1 = snap(fill - s * 10 * TK), snap(fill + s * 40 * TK)
    thr = snap(tp1 + s * TK)                                     # a trade one tick through the target
    base = M.base[j]
    kt, mode = None, rule.get("runner", "rsi50")
    leg1 = leg2 = None
    end = min(e + W - 1, len(M.O) - 2)
    held = False
    for t in range(e, end + 1):
        if kt is None:
            if (M.L[t] <= stop) if s > 0 else (M.H[t] >= stop):
                px = M.O[t] if t > e and ((M.O[t] < stop) if s > 0 else (M.O[t] > stop)) else stop
                r = (px - fill) * s / TK
                return {"j": j, "x": t, "leg1": r, "leg2": r, "tp1": False}
            if (M.H[t] >= thr) if s > 0 else (M.L[t] <= thr):
                kt, leg1 = t, 40.0
                if rule["kind"] == "both_at_tp1" or (rule["kind"] == "decide_at_tp1" and not (
                        M.share(e, t, s) >= rule["theta"] and M.ratio(e, t, base) >= rule["rho"])):
                    return {"j": j, "x": t, "leg1": 40.0, "leg2": 40.0, "tp1": True}
                if rule["kind"] in ("decide_at_tp1", "runner_extreme"):
                    mode = "extreme"
                continue
            if rule.get("vol_stop") and t == e + 9:
                if M.share(e, t, s) <= 1 - rule["vol_stop"]:
                    px = M.O[t + 1]
                    r = (px - fill) * s / TK
                    return {"j": j, "x": t + 1, "leg1": r, "leg2": r, "tp1": False, "vol_stop": True}
        else:
            if t > kt and ((M.L[t] <= fill) if s > 0 else (M.H[t] >= fill)):
                px = M.O[t] if ((M.O[t] < fill) if s > 0 else (M.O[t] > fill)) else fill
                return {"j": j, "x": t, "leg1": leg1, "leg2": (px - fill) * s / TK, "tp1": True, "held": held}
            if mode == "rsi50" and ((M.R[t] >= 50) if s > 0 else (M.R[t] <= 50)):
                if rule.get("hold") and M.share(max(e, t - 9), t, s) >= rule["theta"] and M.ratio(max(e, t - 9), t, base) >= rule["rho"]:
                    mode, held = "extreme", True
                    continue
                return {"j": j, "x": t + 1, "leg1": leg1, "leg2": (M.O[t + 1] - fill) * s / TK, "tp1": True, "held": held}
            if mode == "extreme" and ((M.R[t] >= 70) if s > 0 else (M.R[t] <= 30)):
                return {"j": j, "x": t + 1, "leg1": leg1, "leg2": (M.O[t + 1] - fill) * s / TK, "tp1": True, "held": held}
    px = M.C[end]
    r = (px - fill) * s / TK
    return {"j": j, "x": end, "leg1": leg1 if kt is not None else r, "leg2": r, "tp1": kt is not None, "held": held}


def run(M: Market, rule: dict) -> pd.DataFrame:
    rows, busy = [], -1
    for j, s in zip(M.sig_j, M.sig_side):
        if j + 1 <= busy:
            continue
        t = walk(M, int(j), int(s), rule)
        busy = t["x"]
        rows.append(t)
    tr = pd.DataFrame(rows)
    tr["t_in"] = M.idx[tr["j"] + 1]
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
    tr["ticks"] = tr["leg1"] + tr["leg2"]
    return tr


def score(tr: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    if not len(tr):
        return {"trades": 0}
    d = tr.groupby("day")["ticks"].sum().reindex(days, fill_value=0.0).to_numpy()
    sd = d.std(ddof=1)
    x = tr["ticks"] / 2
    return {"trades": int(len(tr)), "avg_ticks_per_leg": round(float(x.mean()), 3), "win_pct": round(100 * float((tr["ticks"] > 0).mean()), 1),
            "t_daily": round(float(d.mean() / (sd / math.sqrt(len(d)))), 2) if sd > 0 else None,
            "net_usd_full": round(float(tr["ticks"].sum() * 10)), "avg_minutes": round(float((tr["x"] - tr["j"]).mean()), 1)}


def describe(M: Market, tr: pd.DataFrame) -> dict:
    """Part A on the early period: outcome by volume quintile."""
    tr = tr[tr["t_in"] < CUT].copy()
    feats = {"signal bar volume ratio": [], "first 10 min volume ratio": [], "first 10 min share in the trade's direction": []}
    mfe = []
    for r in tr.itertuples():
        j, e = int(r.j), int(r.j) + 1
        side = M.sig_side[np.searchsorted(M.sig_j, j)]
        base = M.base[j]
        feats["signal bar volume ratio"].append(M.V[j] / base if base > 0 else np.nan)
        feats["first 10 min volume ratio"].append(M.ratio(e, e + 9, base))
        feats["first 10 min share in the trade's direction"].append(M.share(e, e + 9, side))
        seg = slice(e, e + 60)
        mfe.append(((M.H[seg].max() - M.O[e]) if side > 0 else (M.O[e] - M.L[seg].min())) / TK)
    tr["mfe60"] = mfe
    out = {}
    for name, vals in feats.items():
        tr["f"] = vals
        q = pd.qcut(tr["f"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])
        rows = []
        for k, g in tr.groupby(q, observed=True):
            rows.append({"quintile": int(k), "range": f"{g['f'].min():.2f}-{g['f'].max():.2f}", "trades": int(len(g)),
                         "p_tp1": round(100 * float(g["tp1"].mean()), 1), "avg_ticks_per_leg": round(float(g["ticks"].mean() / 2), 2),
                         "runner_after_tp1": round(float(g.loc[g["tp1"], "leg2"].mean()), 2) if g["tp1"].any() else None,
                         "mfe_60min": round(float(g["mfe60"].mean()), 1)})
        out[name] = rows
    return out


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    M = Market(D.market(md, SYM).m1)
    days = pd.DatetimeIndex(sorted(set((M.idx[M.sig_j] + pd.Timedelta(hours=6)).normalize())))
    alld = pd.bdate_range(days.min(), days.max())
    early, late = alld[alld < CUT], alld[alld >= CUT]
    base = run(M, {"kind": "plan"})
    res = {"baseline": {"early": score(base[base["t_in"] < CUT], early), "late": score(base[base["t_in"] >= CUT], late)},
           "describe": describe(M, base)}
    print("baseline", res["baseline"], flush=True)
    cands = {"B5 both out at TP1": {"kind": "both_at_tp1"}, "B6 runner to RSI extreme": {"kind": "runner_extreme"}}
    for th in THETAS:
        for rho in RHOS:
            cands[f"B1 hold on volume (share>={th}, ratio>={rho})"] = {"kind": "plan", "hold": True, "theta": th, "rho": rho}
            cands[f"B2 decide at TP1 (share>={th}, ratio>={rho})"] = {"kind": "decide_at_tp1", "theta": th, "rho": rho}
        cands[f"B3 volume stop (against >= {th})"] = {"kind": "plan", "vol_stop": th}
    streams, rows = {"B0 the plan": base}, {}
    for name, rule in cands.items():
        tr = run(M, rule)
        streams[name] = tr
        rows[name] = {"rule": rule, "early": score(tr[tr["t_in"] < CUT], early), "late": score(tr[tr["t_in"] >= CUT], late)}
        print(name, rows[name]["early"], rows[name]["late"], flush=True)
    pick = lambda prefix: max((n for n in rows if n.startswith(prefix)), key=lambda n: rows[n]["early"]["t_daily"] or -9)
    b1, b3 = pick("B1"), pick("B3")
    rule4 = {**rows[b1]["rule"], "vol_stop": rows[b3]["rule"]["vol_stop"]}
    tr4 = run(M, rule4)
    streams["B4 " + b1[3:] + " + " + b3[3:]] = tr4
    rows["B4 " + b1[3:] + " + " + b3[3:]] = {"rule": rule4, "early": score(tr4[tr4["t_in"] < CUT], early), "late": score(tr4[tr4["t_in"] >= CUT], late)}
    chosen = max(rows, key=lambda n: rows[n]["early"]["t_daily"] or -9)
    # prop replay (Topstep / Apex / TPT / MFF 50K) on evaluations started 2024-2026, plan day rules, 1+1 NG
    prop = {}
    for name in ("B0 the plan", chosen):
        tr = streams[name]
        alld2 = pd.DatetimeIndex(sorted(set(tr["day"]) | set(alld)))
        alld2 = alld2[alld2.dayofweek < 5]
        starts = np.flatnonzero(alld2 >= CUT)
        starts = starts[starts + IP.HORIZON < len(alld2)]
        prop[name] = {}
        for firm, plan in IP.FIRMS:
            rules = firm_rules(firm, plan)
            mod = {"loss_stop": None, "profit_cap": 1200 / rules.target, "max_trades": 5}
            P = IP.day_paths(tr, alld2, 10, mod, rules)
            P1 = IP.day_paths(tr.assign(ticks=tr["ticks"] - 2.0), alld2, 10, mod, rules)
            # coin flip: same trades per day and the same win / loss sizes, each trade's sign a fair coin (same day rules)
            rng = np.random.default_rng(3)
            Pc = IP.day_paths(tr.assign(ticks=np.abs(tr["ticks"].to_numpy()) * rng.choice([-1.0, 1.0], len(tr))), alld2, 10, mod, rules)
            prop[name][rules.name] = {"before_costs": IP.replay(P, rules, starts), "one_tick_per_leg": IP.replay(P1, rules, starts),
                                      "coin_flip": IP.replay(Pc, rules, starts)}
    res.update(rules=rows, chosen_on_2019_2023=chosen, prop=prop)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ngvolume_results.json").write_text(json.dumps(res, indent=1, default=str))
    print("chosen:", chosen, rows[chosen], "\nprop:", json.dumps(prop, default=str)[:1500])


if __name__ == "__main__":
    main()
