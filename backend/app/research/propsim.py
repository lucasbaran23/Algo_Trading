"""Prop-firm simulation of researched intraday strategies: sizing, P&L, risk metrics and historical evaluation pass rates.

    cd backend
    python -m app.research.propsim                 # full study: writes docs/PROP_BACKTEST.md and data/validation/prop_backtest.json

Steps
  1. Each strategy/market runs on real 60-minute bars (app.research.hourly); configs were locked on the first 60% of
     sessions (in-sample) and every headline number below is from the last 40% (out-of-sample) unless labelled.
  2. Sizing: each trade risks `risk_pct` of the firm's maximum drawdown. Contracts = risk $ / (stop distance x $ per
     point), in micros (1/10) when a full contract is too big, capped so all markets together stay within the firm's
     contract limit.
  3. Account replay in exit-time order across markets, with the firm's rules: trailing EOD (balance high at the close)
     or trailing intraday (open-profit highs, approximated with each trade's best excursion), daily loss limit (stop
     trading for the day), profit target, minimum days and consistency (best day <= X% of profit).
  4. Evaluation outcomes: a fresh evaluation is started on every out-of-sample trading day and run forward up to 60
     trading days -> pass %, fail %, median days to pass.
Firm rules come from backend/data/firms.json (templates, not verified against the firms' current pages).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import hourly as H

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = {   # locked on in-sample data (see docs/PROP_BACKTEST.md, "How the configs were chosen")
    "ES": dict(stop_frac=1.0, tp_mult=1.0, filt="narrow", nr=0.5), "NQ": dict(stop_frac=1.0, tp_mult=1.0, filt="narrow", nr=0.5),
    "YM": dict(stop_frac=1.0, tp_mult=1.0, filt="narrow", nr=0.5), "GC": dict(stop_frac=1.0, tp_mult=2.0, filt="narrow", nr=0.7),
    "CL": dict(stop_frac=1.0, tp_mult=2.0, filt="narrow", nr=0.7), "NG": dict(stop_frac=1.0, tp_mult=2.0, filt="narrow", nr=0.7),
}
FIRMS = [("topstep", "50K"), ("apex", "50K"), ("takeprofittrader", "50K")]
RISK_PCTS = (5, 10, 15, 20, 25)
PORTFOLIOS = {"All six": ["ES", "NQ", "YM", "GC", "CL", "NG"], "Commodities (GC CL NG)": ["GC", "CL", "NG"],
              "Indices (ES NQ YM)": ["ES", "NQ", "YM"]}


@dataclass
class Rules:
    name: str
    size: float
    target: float
    max_dd: float
    mode: str
    dll: float | None
    max_contracts: int
    consistency: float | None
    min_days: int


def firm_rules(firm: str, plan: str) -> Rules:
    f = json.loads((ROOT / "data" / "firms.json").read_text())["firms"][firm]
    p = f["plans"][plan]
    return Rules(f"{f['name']} {plan}", p["account_size"], p["profit_target"], p["max_drawdown"], p["drawdown_mode"], p["daily_loss_limit"],
                 p["max_contracts"], p["consistency_pct"], p["min_trading_days"])


# ---------------------------------------------------------------------- trades
def strategy_trades(cache_dir: Path, markets: list[str]) -> tuple[dict, dict]:
    """Per-market trade lists for the locked configs and each market's in/out-of-sample split date."""
    out, cuts = {}, {}
    for m in markets:
        S = H.sessions(H.load_bars(m, cache_dir), m)
        cuts[m] = S[int(len(S) * 0.6)].date
        tr = H.orb(H.spec(m), S, **CONFIGS[m])
        for t in tr:
            t["market"] = m
            t["t_exit"] = pd.Timestamp(t["date"]) + pd.Timedelta(hours=H.SESSIONS[m][0] + t["bar_out"] + 1)
        out[m] = tr
    return out, cuts


def size_trade(t: dict, risk_usd: float, cap_full: float) -> tuple[float, float]:
    """(P&L $, size in full-contract equivalents) for one trade risking about `risk_usd`."""
    micros = int(risk_usd // (t["risk"] / 10))
    micros = min(micros, int(round(cap_full * 10)))
    if micros <= 0:
        return 0.0, 0.0
    full, rem = divmod(micros, 10)
    return full * t["pnl"] + rem * t["pnl_micro"], micros / 10


def daily_book(trades: list[dict], risk_usd: float, cap_full: float) -> list[dict]:
    """Sized trades in exit order: [{day, t_exit, pnl, mfe_usd, size}]."""
    rows = []
    for t in sorted(trades, key=lambda x: x["t_exit"]):
        pnl, size = size_trade(t, risk_usd, cap_full)
        if size:
            rows.append({"day": t["date"], "t": t["t_exit"], "pnl": pnl, "mfe": t["mfe"] * size, "size": size, "market": t["market"]})
    return rows


# ---------------------------------------------------------------------- account replay
def replay(book: list[dict], r: Rules, days: list[str], stop_at_end: bool = True) -> dict:
    """Run one evaluation over `days` (ordered trading days). Returns outcome, day index, P&L path."""
    bal, start = r.size, r.size
    peak_eod = peak_i = start
    thr = start - r.max_dd
    day_pnls, best_day, n_days = [], 0.0, 0
    by_day: dict[str, list[dict]] = {}
    for x in book:
        by_day.setdefault(x["day"], []).append(x)
    for k, d in enumerate(days):
        today, stopped, traded = 0.0, False, False
        for x in by_day.get(d, []):
            if stopped:
                break
            if r.mode == "trailing_intraday":                  # open profit raises the threshold (locks at the start balance)
                peak_i = max(peak_i, bal + max(x["mfe"], 0))
                thr = max(thr, min(peak_i - r.max_dd, start))
            bal += x["pnl"]
            today += x["pnl"]
            traded = True
            if bal <= thr:
                return {"outcome": "FAIL", "day": k + 1, "why": "max drawdown", "pnl": bal - start}
            if r.dll and today <= -r.dll:
                stopped = True                                 # daily loss limit: done for the day
        if traded:
            n_days += 1
            day_pnls.append(today)
            best_day = max(best_day, today)
        if r.mode in ("trailing_eod",):
            peak_eod = max(peak_eod, bal)
            thr = min(max(thr, peak_eod - r.max_dd), start)    # trails the EOD high, locks at the start balance
        profit = bal - start
        cons_ok = r.consistency is None or profit <= 0 or best_day <= r.consistency / 100 * profit
        if profit >= r.target and n_days >= r.min_days and cons_ok:
            return {"outcome": "PASS", "day": k + 1, "pnl": profit}
    return {"outcome": "OPEN", "day": len(days), "pnl": bal - start}


def eval_outcomes(book: list[dict], r: Rules, all_days: list[str], horizon: int = 60) -> dict:
    res = [replay(book, r, all_days[i:i + horizon]) for i in range(0, max(1, len(all_days) - 10))]
    n = len(res)
    passed = [x for x in res if x["outcome"] == "PASS"]
    failed = [x for x in res if x["outcome"] == "FAIL"]
    return {"starts": n, "pass_pct": round(100 * len(passed) / n, 1), "fail_pct": round(100 * len(failed) / n, 1),
            "open_pct": round(100 * (n - len(passed) - len(failed)) / n, 1),
            "median_days_to_pass": float(np.median([x["day"] for x in passed])) if passed else None,
            "median_days_to_fail": float(np.median([x["day"] for x in failed])) if failed else None}


def risk_metrics(book: list[dict], days: list[str]) -> dict:
    """Continuous trading (no resets) over `days`: P&L, drawdowns, daily-loss statistics."""
    d = pd.Series(0.0, index=days)
    for x in book:
        if x["day"] in d.index:
            d[x["day"]] += x["pnl"]
    tr = np.array([x["pnl"] for x in book if x["day"] in d.index])
    eq = np.cumsum([x["pnl"] for x in book if x["day"] in d.index])
    intraday_dd = float(np.max(np.maximum.accumulate(np.r_[0, eq])[1:] - eq)) if len(eq) else 0.0
    deq = d.cumsum()
    eod_dd = float((deq.cummax().clip(lower=0) - deq).max())
    active = d[d != 0]
    streak = cur = 0
    for v in active:
        cur = cur + 1 if v < 0 else 0
        streak = max(streak, cur)
    sharpe = float(d.mean() / d.std(ddof=1) * math.sqrt(252)) if d.std(ddof=1) > 0 else 0.0
    months = d.groupby(pd.to_datetime(d.index).to_period("M")).sum()
    return {"days": len(d), "trades": int(len(tr)), "net_pnl": round(float(d.sum()), 0), "avg_trade": round(float(tr.mean()), 1) if len(tr) else 0,
            "win_pct": round(100 * float((tr > 0).mean()), 1) if len(tr) else 0,
            "profit_factor": round(float(tr[tr > 0].sum() / -tr[tr < 0].sum()), 2) if (tr < 0).any() else None,
            "max_drawdown_trade_by_trade": round(intraday_dd, 0), "max_drawdown_eod": round(eod_dd, 0),
            "worst_day": round(float(d.min()), 0), "best_day": round(float(d.max()), 0),
            "avg_day_traded": round(float(active.mean()), 0) if len(active) else 0, "green_days_pct": round(100 * float((active > 0).mean()), 1) if len(active) else 0,
            "longest_losing_streak_days": int(streak), "sharpe_daily_ann": round(sharpe, 2),
            "worst_month": round(float(months.min()), 0) if len(months) else 0, "best_month": round(float(months.max()), 0) if len(months) else 0,
            "monthly": {str(k): round(float(v), 0) for k, v in months.items()}}


# ---------------------------------------------------------------------- strategy comparison
GROUPS = {"Indices": ["ES", "NQ", "YM"], "Commodities": ["GC", "CL", "NG"]}


def _r(r: list[float]) -> dict:
    a = np.array(r, float)
    if len(a) < 3:
        return {"n": len(a)}
    return {"n": len(a), "avg_r": round(float(a.mean()), 3), "t": round(float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))), 2),
            "pf": round(float(a[a > 0].sum() / -a[a <= 0].sum()), 2) if (a <= 0).any() else None}


def compare_strategies(cache_dir: Path) -> list[dict]:
    """Every strategy family: one config per asset group chosen on pooled in-sample R-multiples, judged out-of-sample.
    Also the share of all grid configs that are profitable out-of-sample (robustness)."""
    SS = {m: H.sessions(H.load_bars(m, cache_dir), m) for g in GROUPS.values() for m in g}
    rows = []
    for key, stg in H.STRATEGIES.items():
        for g, mk in GROUPS.items():
            best, pos, tot = None, 0, 0
            for params in stg["grid"]:
                isr, oor = [], []
                for m in mk:
                    S = SS[m]
                    cut = S[int(len(S) * 0.6)].date
                    for t in stg["fn"](H.spec(m), S, **params):
                        (isr if pd.Timestamp(t["date"]) < cut else oor).append(t["pnl"] / t["risk"])
                si, so = _r(isr), _r(oor)
                tot += 1
                pos += bool(so.get("avg_r", 0) > 0)
                if si.get("n", 0) >= 60 and (best is None or si["t"] > best[1]["t"]):
                    best = (params, si, so)
            if best:
                rows.append({"strategy": key, "name": stg["name"], "cite": stg["cite"], "group": g, "params": best[0], "is": best[1], "oos": best[2],
                             "share_oos_positive": round(pos / tot, 2)})
    return rows


def coin_flip_pass(pool: list[dict], r: Rules, risk_usd: float, cap: float, days: list[str], oos_start, runs: int = 30) -> float:
    """Pass rate of the same trades with random signs: what a strategy with no edge would score under these rules."""
    rng = np.random.default_rng(7)
    rates = []
    for _ in range(runs):
        flip = []
        for t in pool:
            sgn = rng.choice((-1, 1))
            if sgn > 0:
                flip.append(t)
            else:   # mirror the trade: opposite gross move, costs paid again (pnl = gross - commission - slippage)
                sl = 2 * H.SLIP_TICKS * H.spec(t["market"]).tick_value
                flip.append({**t, "pnl": -t["pnl"] - 2 * (H.RT_FULL + sl), "pnl_micro": -t["pnl_micro"] - 2 * (H.RT_MICRO + sl / 10)})
        book = [x for x in daily_book(flip, risk_usd, cap) if pd.Timestamp(x["day"]) >= oos_start]
        rates.append(eval_outcomes(book, r, days)["pass_pct"])
    return round(float(np.mean(rates)), 1)


# ---------------------------------------------------------------------- study
def study(cache_dir: Path) -> dict:
    trades, cuts = strategy_trades(cache_dir, PORTFOLIOS["All six"])
    out = {"configs": CONFIGS, "cuts": {m: str(c.date()) for m, c in cuts.items()}, "per_market": {}, "portfolios": {},
           "strategies": compare_strategies(cache_dir)}
    oos_start = max(cuts.values())
    for m, tr in trades.items():
        is_, oos = [t for t in tr if pd.Timestamp(t["date"]) < cuts[m]], [t for t in tr if pd.Timestamp(t["date"]) >= cuts[m]]
        out["per_market"][m] = {"is": H.stats(is_), "oos": H.stats(oos), "oos_micro": H.stats(oos, "pnl_micro"),
                                "avg_risk_per_contract": round(float(np.mean([t["risk"] for t in oos])), 0) if oos else None,
                                "exits": pd.Series([t["why"] for t in oos]).value_counts().to_dict()}
    for pname, mk in PORTFOLIOS.items():
        pool = [t for m in mk for t in trades[m]]
        days = sorted({t["date"] for t in pool})
        oos_days = [d for d in days if pd.Timestamp(d) >= oos_start]
        res = {"markets": mk, "oos_from": str(oos_start.date()), "by_firm": {}}
        for firm, plan in FIRMS:
            r = firm_rules(firm, plan)
            cap = r.max_contracts / len(mk)
            rows = []
            for pct in RISK_PCTS:
                risk_usd = pct / 100 * r.max_dd
                book = daily_book(pool, risk_usd, cap)
                ob = [x for x in book if pd.Timestamp(x["day"]) >= oos_start]
                rows.append({"risk_pct": pct, "risk_usd": round(risk_usd), "avg_size_full_eq": round(float(np.mean([x["size"] for x in ob])), 2) if ob else 0,
                             **eval_outcomes(ob, r, oos_days), "continuous": risk_metrics(ob, oos_days)})
            base = coin_flip_pass(pool, r, 0.15 * r.max_dd, cap, oos_days, oos_start)
            res["by_firm"][r.name] = {"rules": r.__dict__, "rows": rows, "coin_flip_pass_pct_at_15": base}
        out["portfolios"][pname] = res
    return out


def to_markdown(st: dict) -> str:
    L = ["# Prop-firm backtest: researched intraday strategies (INTERNAL - describes the CHAMELEON core; do not publish)", "",
         "Real 60-minute futures bars (Yahoo, Jul 2024 - Nov 2026, ~580 sessions per market). Configs were locked on the first 60% of "
         f"sessions; **all numbers below are out-of-sample** (from {max(st['cuts'].values())}) unless marked IS. Costs: $4.50 per round turn "
         "per full contract ($1.50 micro) + 1 tick slippage per entry/stop/time exit. Firm rules are the templates in `backend/data/firms.json` "
         "(not verified). Re-run: `cd backend && python -m app.research.propsim`.", "",
         "## Summary: best risk per trade for each firm (out-of-sample)", "",
         "| Portfolio | Firm | Best risk/trade | Eval pass % | Fail % | No-edge pass % | Median days to pass | Net P&L | Max drawdown | Worst day | Worst month |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for pname, p in st["portfolios"].items():
        for fname, f in p["by_firm"].items():
            b = max(f["rows"], key=lambda x: x["pass_pct"])
            c = b["continuous"]
            L.append(f"| {pname} | {fname} | {b['risk_pct']}% (${b['risk_usd']}) | **{b['pass_pct']}** | {b['fail_pct']} | {f['coin_flip_pass_pct_at_15']} | "
                     f"{b['median_days_to_pass'] or '—'} | ${c['net_pnl']:,.0f} | ${c['max_drawdown_trade_by_trade']:,.0f} | ${c['worst_day']:,.0f} | ${c['worst_month']:,.0f} |")
    L += ["", "**Read this before trading it**", "",
          "- Out-of-sample is ~11 months and the evaluation windows overlap, so pass rates are estimates with wide error bars (think +/-15 points).",
          "- Hourly bars: entries/exits inside an hour are modelled conservatively (stop assumed before target in the same bar). 1-minute data "
          "(Databento backfill) would give exact fills; re-run after loading it.",
          "- The per-trade edge is modest (profit factor ~1.2-1.4). Most of the prop advantage comes from sizing: 10-20% of the drawdown per trade "
          "is the sweet spot; below that the target is rarely reached in 60 days, above it the fail rate climbs fast.",
          "- The 'best risk' column is picked from these same out-of-sample results, so treat it as a guide; 15% of the drawdown per trade "
          "is best or close to best in most rows and is the sensible default.",
          "- NQ and CL were the weakest markets out-of-sample; they stay in because removing them after seeing the results would be hindsight.",
          "- Firm rules are templates (backend/data/firms.json); check your firm's current rules, news restrictions and contract limits.",
          "- Past results do not guarantee future results. This is research, not investment advice.", "",
          "## The strategy", "",
         "**Opening-range breakout with a narrow-range filter** (Crabel 1990; Zarattini & Aziz 2023). Range = first session hour "
         "(ES/NQ/YM 9-10 ET, CL/NG 9-10, GC 8-9). Trade only when today's range is narrower than most of the last 20 days. "
         "Enter on the first break of the range high (long) or low (short); stop at the opposite side; target 1x the range "
         "(indices) or 2x (commodities); otherwise exit at the last session hour. One trade per market per day, flat every day.", "",
         "## Strategies tested (one config per asset group, chosen in-sample; R = P&L / risk)", "",
         "| Strategy | Group | Chosen config | IS avg R (t) | OOS avg R (t) | OOS PF | Grid configs OOS-positive | Verdict |",
         "|---|---|---|---|---|---|---|---|"]
    for x in st["strategies"]:
        o, i = x["oos"], x["is"]
        good = o.get("avg_r", 0) > 0 and o.get("t", 0) >= 1.4 and x["share_oos_positive"] >= 0.5
        L.append(f"| {x['name']} | {x['group']} | `{x['params']}` | {i.get('avg_r')} ({i.get('t')}) | {o.get('avg_r')} ({o.get('t')}) | {o.get('pf')} | "
                 f"{int(100 * x['share_oos_positive'])}% | {'**KEEP**' if good else 'reject'} |")
    L += ["", "Sources: " + "; ".join(sorted({f"{x['name']}: {x['cite']}" for x in st["strategies"]})), "",
         "## Per market (1 contract, out-of-sample)", "",
         "| Market | Trades | Net P&L | Avg/trade | Win % | PF | t | Max DD | Avg risk/contract | IS avg/trade (t) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for m, v in st["per_market"].items():
        o, i = v["oos"], v["is"]
        L.append(f"| {m} | {o['n']} | ${o['total']:,.0f} | ${o['avg']:,.0f} | {o['win_pct']} | {o['pf']} | {o['t']} | ${o['max_dd']:,.0f} | "
                 f"${v['avg_risk_per_contract']:,.0f} | ${i['avg']:,.0f} ({i['t']}) |")
    for pname, p in st["portfolios"].items():
        L += ["", f"## Portfolio: {pname}", ""]
        for fname, f in p["by_firm"].items():
            r = f["rules"]
            L += [f"### {fname} (target ${r['target']:,.0f}, max drawdown ${r['max_dd']:,.0f} {r['mode'].replace('_', ' ')}, "
                  f"daily loss limit {'$' + format(r['dll'], ',.0f') if r['dll'] else 'none'}, max {r['max_contracts']} contracts)", "",
                  "| Risk/trade | Avg size | Eval pass % | Fail % | Still open after 60 days % | Median days to pass | Net P&L (OOS, no resets) | Max DD | Worst day | PF | Sharpe |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
            for x in f["rows"]:
                c = x["continuous"]
                L.append(f"| {x['risk_pct']}% (${x['risk_usd']}) | {x['avg_size_full_eq']} | **{x['pass_pct']}** | {x['fail_pct']} | {x['open_pct']} | "
                         f"{x['median_days_to_pass'] or '—'} | ${c['net_pnl']:,.0f} | ${c['max_drawdown_trade_by_trade']:,.0f} | ${c['worst_day']:,.0f} | "
                         f"{c['profit_factor']} | {c['sharpe_daily_ann']} |")
            L += ["", f"No-edge baseline (same trades, random signs) at 15% risk: **{f['coin_flip_pass_pct_at_15']}%** pass.", ""]
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    st = study(Settings().cache_dir)
    p = ROOT / "data" / "validation" / "prop_backtest.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(H.dumps(st))
    (ROOT.parent / "docs" / "PROP_BACKTEST.md").write_text(to_markdown(st))
    print(to_markdown(st))


if __name__ == "__main__":
    main()
