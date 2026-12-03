"""IN-N-OUT prop-firm replay: can the In-N-Out trade plan pass a 50K evaluation, and which changes help?

PRE-REGISTERED 2026-12-02, before any replay result was seen. Before costs (the trader's request); a one-tick-per-
contract check is reported beside the chosen setting.
  Trade streams (2 legs per trade, ticks per leg from app/lab/innout2.py, 2021-01 to 2026-12):
    CL walk-forward / NG walk-forward: each half-year traded with the setting chosen on earlier data only (honest);
    CL best / NG best: the best full-sample settings (chosen with hindsight, an upper bound):
      CL "A script | market | stop 10t, TP1 40t, runner to rsi 50 | filter none",
      NG "B 3-sigma move | market | stop 10t, TP1 40t, runner to rsi 50 | filter htf s/r".
  Modifications (5 x 3 x 2 x 2 = 60): size 1 / 2 / 3 / 5 micros per leg or full size (= 10 micros per leg);
    personal daily loss stop none / 25% / 50% of the firm's drawdown; daily profit cap none / 40% of the profit
    target (helps a 50% consistency rule); at most 5 trades a day or no limit.
  Firms (50K rule templates in data/firms.json, not verified against the firms' current pages): Topstep,
    Apex (trailing intraday, approximated on closed trades with the day's high counted before its low), Take Profit
    Trader (daily loss limit $1,100 stops the day), MyFundedFutures.
  Replay: an evaluation starts on every trading day of 2021-2026 and follows the real sequence of trades for up to 60
    trading days: FAIL when closed-trade equity touches the drawdown threshold (intraday), PASS at a day's end when the
    profit target, the minimum days and the consistency rule are met, otherwise TIMEOUT.
  The modification is chosen per stream and firm on evaluations started 2021-2023 (highest pass rate) and reported on
  evaluations started 2024-2026. Baseline: a fair coin flip with the same trade count and size per trade.

    cd backend && DATA_MODE=live python -m app.lab.innout_prop     # writes data/lab/innout_prop_results.json
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout as IO, innout2 as I2

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
FIRMS = [("topstep", "50K"), ("apex", "50K"), ("takeprofittrader", "50K"), ("myfundedfutures", "50K")]
SIZES = (1, 2, 3, 5, 10)                                       # micros per leg (10 = full size)
LOSS_STOPS, PROFIT_CAPS, TRADE_CAPS = (None, 0.25, 0.5), (None, 0.4), (None, 5)
HORIZON = 60
BEST = {"CL": {"signal": "A script", "entry": "market", "stop": 10, "tp1": 40, "runner": "rsi 50", "filter": "none"},
        "NG": {"signal": "B 3-sigma move", "entry": "market", "stop": 10, "tp1": 40, "runner": "rsi 50", "filter": "htf s/r"}}


def modifications() -> list[dict]:
    return [{"size": s, "loss_stop": l, "profit_cap": p, "max_trades": m} for s, l, p, m in itertools.product(SIZES, LOSS_STOPS, PROFIT_CAPS, TRADE_CAPS)]


def trades_for(md, sym: str, picks: list[dict] | None) -> pd.DataFrame:
    """Trades (entry time, ticks per leg) of the walk-forward stream (picks) or of BEST[sym] (picks None)."""
    m1 = D.market(md, sym).m1
    S_ = IO.Series(m1, sym)
    htf = I2.htf_levels(m1)
    names = {I2.name(v): v for v in I2.grid()}
    plan = [(pd.Timestamp("2021-01-01"), pd.Timestamp("2100-01-01"), BEST[sym])] if picks is None else \
        [(pd.Timestamp(p["from"]), pd.Timestamp(picks[i + 1]["from"]) if i + 1 < len(picks) else pd.Timestamp("2100-01-01"), names[p["variant"]])
         for i, p in enumerate(picks)]
    books, rows = {}, []
    for a, z, v in plan:
        if v["signal"] not in books:
            books[v["signal"]] = I2.Book(S_, m1, htf, I2.SIGNALS[v["signal"]], IO.TICK[sym])
        b = books[v["signal"]]
        r = I2.simulate(b, v)
        sel = I2.one_position(b, r)
        t_in = S_.idx[b.j[sel] + 1 + r["e"][sel]]
        t_out = S_.idx[b.j[sel] + 1 + r["x"][sel]]
        ok = (t_in >= a) & (t_in < z)
        rows.append(pd.DataFrame({"t_in": t_in[ok], "t_out": t_out[ok], "ticks": (r["t1"][sel] + r["t2"][sel])[ok]}))
    tr = pd.concat(rows).sort_values("t_in").reset_index(drop=True)
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()          # futures trading day (18:00 ET start)
    return tr


def day_paths(tr: pd.DataFrame, days: pd.DatetimeIndex, usd_per_tick_leg: float, mod: dict, rules) -> np.ndarray:
    """Per trading day after the day rules: [realised, lowest, highest] closed-trade P&L in $."""
    out = np.zeros((len(days), 3))
    pos = {d: i for i, d in enumerate(days)}
    loss = mod["loss_stop"] * rules.max_dd if mod["loss_stop"] else np.inf
    cap = mod["profit_cap"] * rules.target if mod["profit_cap"] else np.inf
    dll = rules.dll or np.inf
    for d, g in tr.groupby("day", sort=False):
        i = pos.get(d)
        if i is None:
            continue
        cum = lo = hi = 0.0
        for n, x in enumerate(g["ticks"].to_numpy() * usd_per_tick_leg):
            if mod["max_trades"] and n >= mod["max_trades"]:
                break
            cum += x
            lo, hi = min(lo, cum), max(hi, cum)
            if cum <= -loss or cum >= cap or cum <= -dll:
                break
        out[i] = (cum, lo, hi)
    return out


def replay(P: np.ndarray, rules, starts: np.ndarray) -> dict:
    """All evaluations at once (one per start day), day by day for up to HORIZON trading days."""
    n = len(starts)
    start_bal = float(rules.size)
    bal = np.full(n, start_bal)
    thr = np.full(n, start_bal - rules.max_dd)
    peak = np.full(n, start_bal)
    best = np.zeros(n)
    days_traded = np.zeros(n, int)
    state = np.zeros(n, int)                                  # 0 running, 1 pass, -1 fail
    when = np.full(n, -1)
    for k in range(HORIZON):
        idx = starts + k
        live = (state == 0) & (idx < len(P))
        if not live.any():
            break
        ii = np.minimum(idx, len(P) - 1)
        real, lo, hi = P[ii, 0], P[ii, 1], P[ii, 2]
        if rules.mode == "trailing_intraday":
            peak = np.where(live, np.maximum(peak, bal + hi), peak)
            thr = np.where(live, np.maximum(thr, np.minimum(peak - rules.max_dd, start_bal)), thr)
        fail = live & (bal + lo <= thr)
        state[fail], when[fail] = -1, k
        live &= ~fail
        bal = np.where(live, bal + real, bal)
        traded = live & (real != 0)
        days_traded += traded
        best = np.where(traded, np.maximum(best, real), best)
        if rules.mode == "trailing_eod":
            peak = np.where(live, np.maximum(peak, bal), peak)
            thr = np.where(live, np.minimum(np.maximum(thr, peak - rules.max_dd), start_bal), thr)
        profit = bal - start_bal
        cons = (rules.consistency is None) | (profit <= 0) | (best <= (rules.consistency or 100) / 100 * profit)
        ok = live & (profit >= rules.target) & (days_traded >= rules.min_days) & cons
        state[ok], when[ok] = 1, k + 1
    passed, failed = state == 1, state == -1
    return {"n": int(n), "pass_pct": round(100 * passed.mean(), 1), "fail_pct": round(100 * failed.mean(), 1),
            "timeout_pct": round(100 * (state == 0).mean(), 1), "median_days": float(np.median(when[passed])) if passed.any() else None}


def coin_flip(tr: pd.DataFrame, days: pd.DatetimeIndex, usd: float, rules, starts: np.ndarray, mod: dict | None = None,
              draws: int = 50) -> dict:
    """Same trades per day and the same win / loss sizes in ticks, but each trade's sign is a fair coin, under the same
    day rules. One random draw is noisy (a single draw moved by +-20 points between near-identical trade lists), so
    the result is the average of `draws` draws, with the 5-95% range of their pass rates."""
    mod = mod or {"loss_stop": None, "profit_cap": None, "max_trades": None}
    a = np.abs(tr["ticks"].to_numpy())
    res = []
    for k in range(draws):
        rng = np.random.default_rng(1000 + k)
        res.append(replay(day_paths(tr.assign(ticks=a * rng.choice([-1.0, 1.0], len(a))), days, usd, mod, rules), rules, starts))
    p, f = np.array([r["pass_pct"] for r in res], float), np.array([r["fail_pct"] for r in res], float)
    return {"n": res[0]["n"], "pass_pct": round(float(p.mean()), 1), "fail_pct": round(float(f.mean()), 1),
            "pass_range_5_95": [round(float(np.percentile(p, 5)), 1), round(float(np.percentile(p, 95)), 1)], "draws": draws}


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    wf = json.loads((OUT / "innout2_results.json").read_text())
    res = {}
    for sym in ("CL", "NG"):
        streams = {f"{sym} walk-forward": trades_for(md, sym, wf[sym]["walk_forward"]["picks"]), f"{sym} best (hindsight)": trades_for(md, sym, None)}
        for sname, tr in streams.items():
            days = pd.DatetimeIndex(sorted(set(tr["day"]) | set(pd.bdate_range("2021-01-04", tr["day"].max()))))
            days = days[days.dayofweek < 5]
            early = np.flatnonzero(days < "2024-01-01")
            late = np.flatnonzero(days >= "2024-01-01")
            late = late[late + HORIZON < len(days)] if len(late) > HORIZON else late
            res[sname] = {"trades": int(len(tr)), "per_day": round(len(tr) / len(days), 1), "avg_ticks_per_leg": round(float(tr["ticks"].mean() / 2), 2),
                          "firms": {}}
            for firm, plan in FIRMS:
                rules = firm_rules(firm, plan)
                rows = []
                for mod in modifications():
                    if 2 * mod["size"] > rules.max_contracts * 10:
                        continue
                    P = day_paths(tr, days, mod["size"], mod, rules)          # micro contracts: $1 per tick per micro
                    rows.append({**mod, "risk_per_trade_usd": 2 * mod["size"] * 10, "early": replay(P, rules, early), "late": replay(P, rules, late)})
                pick = max(rows, key=lambda r: (r["early"]["pass_pct"], -r["early"]["fail_pct"]))
                base = next(r for r in rows if r["size"] == 1 and r["loss_stop"] is None and r["profit_cap"] is None and r["max_trades"] is None)
                tr1 = tr.assign(ticks=tr["ticks"] - 2.0)                   # one tick per leg against every trade
                P1 = day_paths(tr1, days, pick["size"], pick, rules)
                res[sname]["firms"][rules.name] = {
                    "chosen_on_2021_2023": {k: pick[k] for k in ("size", "loss_stop", "profit_cap", "max_trades", "risk_per_trade_usd")},
                    "chosen_early": pick["early"], "chosen_late": pick["late"], "chosen_late_minus_1_tick": replay(P1, rules, late),
                    "plain_1_micro_late": base["late"], "coin_flip_late": coin_flip(tr, days, pick["size"], rules, late, pick),
                    "best_late_in_hindsight": (lambda b: {"pass_pct": b["late"]["pass_pct"], **{k: b[k] for k in ("size", "loss_stop", "profit_cap", "max_trades")}})(
                        max(rows, key=lambda r: r["late"]["pass_pct"])),
                    "all": rows}
                f = res[sname]["firms"][rules.name]
                print(sname, rules.name, "| chosen:", f["chosen_on_2021_2023"], "| early", f["chosen_early"], "| late", f["chosen_late"],
                      "| late -1 tick", f["chosen_late_minus_1_tick"]["pass_pct"], "| coin flip", f["coin_flip_late"]["pass_pct"], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "innout_prop_results.json").write_text(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
