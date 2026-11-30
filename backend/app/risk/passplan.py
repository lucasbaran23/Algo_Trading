"""WIZARD: the pass planner. Monte Carlo of YOUR trading statistics under the firm's exact evaluation rules.

Input: win rate, average win (in R, the loss is 1R), trades per day, costs per trade (in R), the firm and plan, and how
many trading days you give the evaluation. For every risk level (% of the firm's maximum drawdown risked per trade) and
daily stop it simulates thousands of evaluations and reports pass / fail / still-open rates and days to pass.

What it shows (and the research behind it): sizing cannot create an edge (docs/MARKET_STRATEGIES.md: walk-forward trades
did no better than random entries), but for a given edge the risk per trade decides how often you pass before you fail.
With no edge, a small risk mostly leaves the evaluation open and a large one mostly fails it.
Rules applied: profit target, maximum drawdown (end-of-day trailing, intraday trailing or static, stopping at the start
balance), daily loss limit (stops the day), your own daily stop, consistency (best day <= x% of the profit at the pass),
minimum trading days. A trader stops for the day once the target is reached. Intraday trailing is approximated at trade level (open-trade peaks are not known), so it is a
little optimistic for intraday-trailing firms.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ..research.propsim import Rules, firm_rules

ROOT = Path(__file__).resolve().parents[2]
RISK_PCTS = (2.5, 5, 7.5, 10, 12.5, 15, 20, 25, 30)
DAILY_STOPS = (None, 2.0, 3.0)


def firms() -> list[dict]:
    f = json.loads((ROOT / "data" / "firms.json").read_text())["firms"]
    out = []
    for key, v in f.items():
        for plan, p in v["plans"].items():
            if p:
                out.append({"firm": key, "plan": plan, "name": f"{v['name']} {plan}", **{k: p.get(k) for k in (
                    "account_size", "profit_target", "max_drawdown", "drawdown_mode", "daily_loss_limit", "max_contracts",
                    "consistency_pct", "min_trading_days", "verified")}})
    return out


def simulate(r: Rules, win_rate: float, avg_win_r: float, trades_per_day: int, risk_pct: float, cost_r: float = 0.05,
             daily_stop_r: float | None = None, days: int = 30, paths: int = 4000, seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    start, dd = float(r.size), float(r.max_dd)
    risk = risk_pct / 100 * dd
    bal = np.full(paths, start)
    thr = np.full(paths, start - dd)
    peak_eod, peak_i = bal.copy(), bal.copy()
    alive = np.ones(paths, bool)
    failed = np.zeros(paths, bool)
    day_pass = np.full(paths, -1)
    n_days = np.zeros(paths, int)
    best_day = np.full(paths, -np.inf)
    for d in range(days):
        today = np.zeros(paths)
        stopped = np.zeros(paths, bool)
        traded = np.zeros(paths, bool)
        for _ in range(trades_per_day):
            act = alive & ~stopped
            if not act.any():
                break
            win = rng.random(paths) < win_rate
            pnl = np.where(act, (np.where(win, avg_win_r, -1.0) - cost_r) * risk, 0.0)
            bal += pnl
            today += pnl
            traded |= act
            if r.mode == "trailing_intraday":
                peak_i = np.maximum(peak_i, bal)
                thr = np.maximum(thr, np.minimum(peak_i - dd, start))
            hit = act & (bal <= thr)
            failed |= hit
            alive &= ~hit
            if r.dll:
                stopped |= today <= -r.dll
            if daily_stop_r:
                stopped |= today <= -daily_stop_r * risk
            stopped |= (bal - start) >= r.target                   # target reached: stop for the day and lock it in
        n_days += traded & alive
        best_day = np.where(traded, np.maximum(best_day, today), best_day)
        if r.mode == "trailing_eod":
            peak_eod = np.maximum(peak_eod, bal)
            thr = np.where(alive, np.minimum(np.maximum(thr, peak_eod - dd), start), thr)
        profit = bal - start
        cons = np.ones(paths, bool) if not r.consistency else (profit <= 0) | (best_day <= r.consistency / 100 * profit)
        new = alive & (profit >= r.target) & (n_days >= r.min_days) & cons
        day_pass[new] = d + 1
        alive &= ~new
    passed = day_pass > 0
    return {"risk_pct": risk_pct, "risk_usd": round(risk), "daily_stop_r": daily_stop_r,
            "pass_pct": round(100 * passed.mean(), 1), "fail_pct": round(100 * failed.mean(), 1),
            "open_pct": round(100 * (alive & ~failed).mean(), 1),
            "median_days_to_pass": float(np.median(day_pass[passed])) if passed.any() else None}


def plan(firm: str, plan_name: str, win_rate: float, avg_win_r: float, trades_per_day: int, cost_r: float = 0.05,
         days: int = 30, paths: int = 4000) -> dict:
    r = firm_rules(firm, plan_name)
    p = win_rate / 100 if win_rate > 1 else win_rate
    ev = p * avg_win_r - (1 - p) - cost_r
    breakeven = (1 + cost_r) / (avg_win_r + 1)
    grid = {str(ds): [simulate(r, p, avg_win_r, trades_per_day, rp, cost_r, ds, days, paths) for rp in RISK_PCTS] for ds in DAILY_STOPS}
    best = max(((ds, row) for ds, rows in grid.items() for row in rows), key=lambda x: (x[1]["pass_pct"], -x[1]["fail_pct"]))
    zero = {str(ds): [simulate(r, breakeven, avg_win_r, trades_per_day, rp, cost_r, ds, days, paths) for rp in RISK_PCTS]
            for ds in (None,)}
    return {"rules": asdict(r), "inputs": {"win_rate": round(100 * p, 1), "avg_win_r": avg_win_r, "trades_per_day": trades_per_day,
                                           "cost_r": cost_r, "days": days, "paths": paths},
            "expectancy_r": round(ev, 3), "breakeven_win_rate": round(100 * breakeven, 1),
            "edge": "positive" if ev > 0.005 else "negative" if ev < -0.005 else "none",
            "grid": grid, "no_edge_reference": zero["None"],
            "recommended": {"daily_stop_r": None if best[0] == "None" else float(best[0]), **best[1]},
            "notes": _notes(ev, best[1], r)}


def _notes(ev: float, best: dict, r: Rules) -> list[str]:
    out = []
    if ev <= 0:
        out.append("With these numbers the expectancy is not positive: no risk level makes passing likely; the best a size can do "
                   "is fail more slowly. Improve the win rate or the reward-to-risk before paying for an evaluation.")
    else:
        out.append(f"Best tested setting: risk {best['risk_pct']}% of the max drawdown (${best['risk_usd']}) per trade.")
    if r.mode == "trailing_intraday":
        out.append("This firm trails the drawdown intraday (including open profits): the simulation is slightly optimistic.")
    out.append("Firm rules are templates: confirm them with your firm before relying on the numbers.")
    return out
