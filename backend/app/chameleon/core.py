"""CHAMELEON production study. PROPRIETARY: the public output contains performance only.

    cd backend
    python -m app.chameleon.core      # writes data/chameleon/{public,internal,state}.json and docs/CHAMELEON_INTERNAL.md

Production engine (internal): per-asset first-hour breakout on compressed days (configs in app.research.propsim.CONFIGS),
no trading on FOMC decision days, and a per-asset decay guard (an asset pauses for the month when its shrunk record of
all earlier trades turns negative). Sizing for prop accounts: risk per trade as % of the firm's maximum drawdown,
chosen on the 2025 period only to maximise the evaluation pass rate. All reported figures are from the holdout after the configs' split date.

Also re-runs the adaptive meta-selection research (app.chameleon.engine) so the internal report shows what was tested
and why it was not adopted (it did not beat the simpler engine on the holdout).
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..research import hourly as H, propsim as P
from . import engine as E, prop as CP

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "chameleon"
BURN = "2025-01-01"
GUARD = dict(gran="comp", k=30, theta=0.0, hl=None, min_n=8)
RISK_LEVELS = (7.5, 10, 12.5, 15, 20, 25)
# Product gate on the holdout (corrected fill model). Below it the product page stays up with the honest numbers, but no
# live orders are sent. Revalidation on 2026-11-29 (same-hour double breakouts no longer skipped) failed both products.
PRODUCT_GATE = dict(t=2.0, pf=1.15)


def product_status(summary: dict, extra_reason: str | None = None) -> dict:
    t, pf, n = summary.get("t") or 0.0, summary.get("pf") or 0.0, summary.get("n") or 0
    ok = n >= 100 and t >= PRODUCT_GATE["t"] and pf >= PRODUCT_GATE["pf"] and not extra_reason
    if ok:
        why = f"holdout passes the product gate (t {t} >= {PRODUCT_GATE['t']}, profit factor {pf} >= {PRODUCT_GATE['pf']})"
    else:
        why = extra_reason or (f"signals paused: the out-of-sample backtest no longer shows an edge (t {t}, profit factor {pf}; "
                               f"the gate is t >= {PRODUCT_GATE['t']} and profit factor >= {PRODUCT_GATE['pf']}). The page shows the corrected results.")
    return {"live": bool(ok), "reason": why, "checked": date.today().isoformat()}
DISCLAIMER = ("HYPOTHETICAL OR SIMULATED PERFORMANCE RESULTS HAVE CERTAIN LIMITATIONS. UNLIKE AN ACTUAL PERFORMANCE RECORD, SIMULATED "
              "RESULTS DO NOT REPRESENT ACTUAL TRADING. ALSO, SINCE THE TRADES HAVE NOT BEEN EXECUTED, THE RESULTS MAY HAVE UNDER- OR "
              "OVER-COMPENSATED FOR THE IMPACT, IF ANY, OF CERTAIN MARKET FACTORS, SUCH AS LACK OF LIQUIDITY. SIMULATED TRADING PROGRAMS "
              "IN GENERAL ARE ALSO SUBJECT TO THE FACT THAT THEY ARE DESIGNED WITH THE BENEFIT OF HINDSIGHT. NO REPRESENTATION IS BEING "
              "MADE THAT ANY ACCOUNT WILL OR IS LIKELY TO ACHIEVE PROFIT OR LOSSES SIMILAR TO THOSE SHOWN.")


def production_trades(cache_dir: Path, data: dict | None = None) -> tuple[list[dict], dict, dict]:
    """(selected trades from BURN on, decay-guard state per market as of the latest month, split dates)."""
    data = data or E.load_all(cache_dir)
    orbt, cuts = P.strategy_trades(cache_dir, E.MARKETS)
    fd = E.fomc_days()
    sel, state = [], {}
    for m, tr in orbt.items():
        a = H.SESSIONS[m][0]
        cs = [{**t, "t_entry": pd.Timestamp(t["date"]) + pd.Timedelta(hours=a + t["bar_in"]), "R": t["pnl"] / t["risk"],
               "comp": "core", "reg": {}} for t in tr if t["date"] not in fd]
        sel += E.walk_forward(cs, data[m]["days"], GUARD, BURN)
        r = np.array([t["R"] for t in cs])
        score = float(r.sum() / (len(r) + GUARD["k"])) if len(r) else 0.0
        state[m] = {"active": bool(len(r) >= GUARD["min_n"] and score > GUARD["theta"]), "asof": data[m]["days"][-1]}
    return sel, state, {m: str(c.date()) for m, c in cuts.items()}


def _per_market(tr: list[dict]) -> dict:
    out = {}
    for m in E.MARKETS:
        p = np.array([t["pnl"] for t in tr if t["market"] == m])
        if len(p):
            out[m] = {"trades": int(len(p)), "net_1_contract": round(float(p.sum()), 0), "win_pct": round(100 * float((p > 0).mean()), 1),
                      "pf": round(float(p[p > 0].sum() / -p[p < 0].sum()), 2) if (p < 0).any() else None}
    return out


def build_public(name: str, trades: list[dict], days: list[str], cut: str, markets: list[str] = E.MARKETS,
                 status_reason: str | None = None) -> tuple[dict, dict]:
    """Performance-only payload for a proprietary signal: holdout summary, per-market results and, per prop firm, the
    pass/fail frontier with the risk level chosen on the 2025 selection period (objective: pass rate)."""
    is_days, ho_days = [d for d in days if BURN <= d < cut], [d for d in days if d >= cut]
    ho = [t for t in trades if t["date"] >= cut]
    public = {"name": name, "generated": date.today().isoformat(), "holdout_from": cut, "holdout_to": days[-1],
              "markets": markets, "summary": {**E.r_stats(ho), "trades_per_day": round(len(ho) / max(1, len(ho_days)), 2)},
              "per_market": _per_market(ho), "firms": {}, "disclaimer": DISCLAIMER,
              "costs": "$4.50 per round turn per contract ($1.50 micro) plus 1 tick slippage per entry, stop and time exit"}
    public["status"] = product_status(public["summary"], status_reason)
    internal = {"is": E.r_stats([t for t in trades if BURN <= t["date"] < cut]), "holdout": E.r_stats(ho), "firms": {}}
    for firm, plan in P.FIRMS:
        r = P.firm_rules(firm, plan)
        cap = r.max_contracts / len(markets)
        plain = lambda b: dict(base_pct=b, daily_stop=None, cushion=None, conf=False)  # noqa: E731
        is_rows = {b: CP.outcomes(trades, r, is_days, plain(b), cap) for b in RISK_LEVELS}
        # chosen on 2025 only. Objective = pass rate (ties: fewer fails): a failed evaluation costs a reset fee, about the
        # same as another month of an unfinished one, while a pass unlocks the funded account.
        rec = max(RISK_LEVELS, key=lambda b: (is_rows[b]["pass_pct"], -is_rows[b]["fail_pct"]))
        frontier = []
        for b in RISK_LEVELS:
            o = CP.outcomes(trades, r, ho_days, plain(b), cap)
            frontier.append({"risk_pct": b, "risk_usd": round(b / 100 * r.max_dd), **{k: o[k] for k in ("pass_pct", "fail_pct", "open_pct", "median_days_to_pass")}})
        met = CP.continuous(trades, r, ho_days, plain(rec), cap)
        public["firms"][r.name] = {"rules": {"account": r.size, "profit_target": r.target, "max_drawdown": r.max_dd,
                                             "drawdown": r.mode.replace("_", " "), "daily_loss_limit": r.dll, "max_contracts": r.max_contracts},
                                   "recommended_risk_pct": rec, "recommended_risk_usd": round(rec / 100 * r.max_dd),
                                   "frontier": frontier, "metrics": met}
        internal["firms"][r.name] = {"is_frontier": {str(b): is_rows[b] for b in RISK_LEVELS}, "recommended": rec}
    return public, internal


def study(cache_dir: Path) -> tuple[dict, dict, dict]:
    data = E.load_all(cache_dir)
    trades, state, cuts = production_trades(cache_dir, data)
    cut = max(cuts.values())
    days = sorted({d for v in data.values() for d in v["days"]})
    public, internal = build_public("CHAMELEON", trades, days, cut)
    internal.update({"cuts": cuts, "state": state})
    # research record: the adaptive meta-selection that was tested and not adopted
    meta = []
    for hp in E.HP_GRID:
        s = E.run(data, hp, BURN)
        meta.append({"hp": hp, "is": E.r_stats([t for t in s if t["date"] < cut]), "holdout": E.r_stats([t for t in s if t["date"] >= cut])})
    internal["meta_selection"] = meta
    return public, internal, state


def internal_markdown(pub: dict, inn: dict) -> str:
    L = ["# CHAMELEON - internal research record (do not publish)", "",
         f"Generated {pub['generated']}. Holdout {pub['holdout_from']} to {pub['holdout_to']}.", "",
         "## Production engine", "", "First-hour breakout on compressed days, one parameter set for all six markets (app.research.propsim.CONFIGS), no FOMC-day trades, "
         "per-asset decay guard (walk-forward shrunk record > 0). Sizing = risk % of max drawdown chosen on 2025.", "",
         f"- 2025 (selection period): {inn['is']}", f"- Holdout: {inn['holdout']}", f"- Decay guard now: {inn['state']}",
         f"- **Product status: {'LIVE' if pub['status']['live'] else 'PAUSED'}** - {pub['status']['reason']}", "",
         "Revalidation 2026-11-29: the engine used to skip days on which both sides of the first-hour range broke inside the same "
         "hour. Those are whipsaw days (mostly full losses), so skipping them used hindsight. Counted with the bar-path rule, the edge "
         "disappears (unguarded holdout about -0.04R/trade). On the 2 months with 5-minute bars, the corrected hourly engine matches "
         "5-minute truth within 0.003R/trade.", "",
         "## Prop results (holdout)", ""]
    for f, v in pub["firms"].items():
        m = v["metrics"]
        L += [f"### {f} - recommended {v['recommended_risk_pct']}% (${v['recommended_risk_usd']}) per trade", "",
              "| Risk | Pass % | Fail % | Open % | Days to pass |", "|---|---|---|---|---|"]
        L += [f"| {x['risk_pct']}% | {x['pass_pct']} | {x['fail_pct']} | {x['open_pct']} | {x['median_days_to_pass'] or '—'} |" for x in v["frontier"]]
        L += ["", f"At the recommended risk: net ${m['net_pnl']:,.0f}, max DD ${m['max_drawdown']:,.0f}, worst day ${m['worst_day']:,.0f}, "
                  f"worst month ${m['worst_month']:,.0f}, PF {m['profit_factor']}, Sharpe {m['sharpe']}", ""]
    L += ["## Tested and not adopted: adaptive meta-selection", "",
          "Six components (2 breakout variants, wide-range fade, intraday momentum, gap fade, noise-area momentum) x regime cells, "
          "monthly walk-forward selection with shrinkage. Every meta-setting was positive on the holdout, but none beat the production "
          "engine on prop pass/fail at equal risk (it trades more often with a smaller edge per trade; the wide-range fade loses everywhere).", "",
          "| Meta-setting | 2025 avg R (t, n) | Holdout avg R (t, n) |", "|---|---|---|"]
    for x in sorted(inn["meta_selection"], key=lambda x: -(x["is"].get("t") or -9))[:12]:
        L.append(f"| `{x['hp']}` | {x['is'].get('avg_r')} ({x['is'].get('t')}, {x['is'].get('n')}) | "
                 f"{x['holdout'].get('avg_r')} ({x['holdout'].get('t')}, {x['holdout'].get('n')}) |")
    return "\n".join(L)


def run_and_save(cache_dir: Path) -> dict:
    pub, inn, state = study(cache_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "public.json").write_text(H.dumps(pub))
    (OUT / "internal.json").write_text(H.dumps(inn))
    (OUT / "state.json").write_text(json.dumps(state))
    (ROOT.parent / "docs" / "CHAMELEON_INTERNAL.md").write_text(internal_markdown(pub, inn))
    return pub


def load_public() -> dict | None:
    p = OUT / "public.json"
    return json.loads(p.read_text()) if p.exists() else None


def load_state() -> dict:
    p = OUT / "state.json"
    return json.loads(p.read_text()) if p.exists() else {}


def is_live(pub: dict | None) -> bool:
    """Live orders only while the published study says the product passes its gate (older files without a status count as live)."""
    return bool(pub) and bool((pub.get("status") or {"live": True}).get("live"))


def main() -> None:
    from ..config import Settings
    pub = run_and_save(Settings().cache_dir)
    print(json.dumps({k: pub[k] for k in ("summary", "per_market")}, indent=1))
    for f, v in pub["firms"].items():
        print(f, "recommended", v["recommended_risk_pct"], [(x["risk_pct"], x["pass_pct"], x["fail_pct"]) for x in v["frontier"]],
              {k: v["metrics"][k] for k in ("net_pnl", "max_drawdown", "worst_day", "worst_month", "profit_factor", "sharpe")})


if __name__ == "__main__":
    main()
