"""Day-trading lab: full research run for ES NQ YM GC CL NG with prop-firm outcomes.

    cd backend
    python -m app.lab.study                 # writes data/lab/report.json and docs/DAYTRADE_LAB.md (~2 minutes)
    python -m app.lab.study --calibrate     # also re-measures the intrabar fill model on 60 days of 5-minute bars

Method
  1. Fill model calibrated on 5-minute bars (see app.lab.sim); primary model 'ohlc', stress model 'conservative'.
  2. Strategy library (app.lab.strategies), small parameter grids; stop and target multiples are parameters.
  3. Training = sessions before the split date (Dec 2025); holdout = after. Parameters are chosen on training only.
  4. Gates fixed before the holdout:
       momentum family (CHAMELEON): per asset group, training t >= 2.5, PF >= 1.15, positive in >= 2 of 3 markets
       reversal family (WIZARD):    pooled over six markets, training t >= 2.0, PF >= 1.15, >= 4 of 6 markets positive,
                                    and >= 40% of the family's grid with training t > 1
  5. Revalidation rule (2026-11-29): a gate must pass under BOTH the OHLC model and the strict worst case. A family that
     passes only under the OHLC model has stops inside one hourly bar, so hourly data cannot decide it: it is marked
     'needs 1-min' and is never locked on hourly data. Same-hour OCO double triggers are resolved, never skipped.
  6. Holdout evaluated once for the locked candidates; every other family's holdout is shown for transparency only.
  7. Prop: risk per trade and daily stop chosen on training to maximise the evaluation pass rate; holdout reported.
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import engine as CE, prop as CP
from ..research import hourly as H, propsim as P
from . import evaluate as EV, strategies as ST

ROOT = Path(__file__).resolve().parents[2]
CUT = "2025-12-18"
TRAIN_FROM = "2024-09-01"
NAMES = {"round_touch": "Round-number reversal (Osler: take-profit clusters)", "round_break": "Round-number break (Osler: stop cascades)",
         "round_fakeout": "Round-number liquidity grab (false break)", "ma_pullback": "VWAP / 20 EMA pullback on trend days",
         "rsi_div": "RSI divergence", "sigma_fade": "Std-dev spike fade", "sigma_pivot": "Std-dev pivot bands",
         "sweep": "Liquidity sweep (PDH/PDL, overnight)", "or_fakeout": "Opening-range false breakout", "va80": "Market-profile 80% rule",
         "fvg": "Fair value gap retrace (SMC)", "order_block": "Order block retest (SMC)", "fib": "Fibonacci 50/61.8 pullback",
         "orb": "Opening-range breakout, compressed days", "on_break": "Overnight high/low breakout"}
PRODUCT_CONFIGS = {"orb": {"tp_r": 1.0, "nr": 0.7}, "on_break": {"tp_r": 1.0, "stop_frac": 0.25}}
CALIBRATION = {"cases": 16450, "stop_first_correct": 0.50, "ohlc_rule_correct": 0.795, "measured": "2026-11-29"}


def calibrate() -> dict:
    """Re-measure how often the 'ohlc' path rule and the stop-first assumption are right, using 5-minute bars."""
    import httpx
    rng = np.random.default_rng(0)
    n = ok_c = ok_o = 0
    for sym in ("ES=F", "NQ=F", "YM=F", "GC=F", "CL=F", "NG=F"):
        r = httpx.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": "60d", "interval": "5m"},
                      headers={"User-Agent": "Mozilla/5.0"}, timeout=40).json()["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        idx = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
        m5 = pd.DataFrame({"o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"]}, index=idx).dropna()
        h1 = m5.resample("60min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
        key = m5.index.floor("60min")
        for t, b in h1.iterrows():
            sub = m5[key == t]
            if len(sub) < 6 or not (b.h > b.o > b.l):
                continue
            stop, tp = b.o - rng.uniform(0.05, 1) * (b.o - b.l), b.o + rng.uniform(0.05, 1) * (b.h - b.o)
            hs = (sub.l.to_numpy() <= stop)
            ht = (sub.h.to_numpy() >= tp)
            i_s = int(np.argmax(hs)) if hs.any() else 10 ** 6
            i_t = int(np.argmax(ht)) if ht.any() else 10 ** 6
            if i_s == i_t:
                continue
            first = "stop" if i_s < i_t else "tp"
            n += 1
            ok_c += first == "stop"
            ok_o += first == ("stop" if b.c > b.o else "tp")
    return {"cases": n, "stop_first_correct": round(ok_c / n, 3), "ohlc_rule_correct": round(ok_o / n, 3), "measured": date.today().isoformat()}


def _family_scan(data: dict) -> list[dict]:
    rows = []
    for fam, grid in ST.GRIDS.items():
        scopes = list(EV.GROUPS.items()) + [("All six", EV.MARKETS)]
        for gname, mk in scopes:
            res = []
            for p in grid:
                tr = EV.trades(data, fam, p, mk)
                a, b = EV.split([t for t in tr if t["date"] >= TRAIN_FROM], CUT)
                pos = sum(1 for m in mk if (EV.rstats([t for t in a if t["market"] == m]).get("avg_r") or -1) > 0)
                res.append({"params": p, "train": EV.rstats(a), "holdout": EV.rstats(b), "mkts_pos": pos, "n_mkts": len(mk), "mk": mk})
            ok = [x for x in res if x["train"].get("n", 0) >= (80 if gname == "All six" else 60)]
            if not ok:
                continue
            best = max(ok, key=lambda x: x["train"]["t"])
            breadth = sum(1 for x in res if (x["train"].get("t") or -9) > 1) / len(res)
            tr_ = best["train"]
            wa, wb = EV.split([t for t in EV.trades(data, fam, best["params"], mk, "conservative") if t["date"] >= TRAIN_FROM], CUT)
            tw = EV.rstats(wa)

            def passes(x):
                if FAMILY_TYPE(fam) == "MOM" and gname != "All six":
                    return x.get("t", -9) >= 2.5 and (x.get("pf") or 0) >= 1.15 and best["mkts_pos"] >= 2
                if FAMILY_TYPE(fam) == "REV" and gname == "All six":
                    return x.get("t", -9) >= 2.0 and (x.get("pf") or 0) >= 1.15 and best["mkts_pos"] >= 4 and breadth >= 0.4
                return None
            g_o, g_w = passes(tr_), passes(tw)
            gate = None if g_o is None else bool(g_o and g_w)
            status = "—" if g_o is None else ("PASS" if gate else "needs 1-min" if g_o else "fail")
            rows.append({"family": fam, "name": NAMES[fam], "type": FAMILY_TYPE(fam), "scope": gname, "params": best["params"],
                         "train": tr_, "train_worst": tw, "holdout": best["holdout"], "holdout_worst": EV.rstats(wb),
                         "mkts_pos": f"{best['mkts_pos']}/{best['n_mkts']}", "breadth": round(breadth, 2), "gate": gate, "status": status})
    return rows


def FAMILY_TYPE(fam: str) -> str:  # noqa: N802
    return ST.FAMILY[fam]


def _locked(rows: list[dict]) -> dict:
    """Candidates that passed their gate on training data (decided before looking at the holdout)."""
    mom = {(r["family"], r["scope"]): r["params"] for r in rows if r["type"] == "MOM" and r["gate"]}
    rev = {(r["family"], r["scope"]): r["params"] for r in rows if r["type"] == "REV" and r["gate"]}
    return {"momentum": mom, "reversal": rev}


def _book(data, cands: dict, fd: set) -> list[dict]:
    out = []
    for (fam, scope), p in cands.items():
        mk = EV.MARKETS if scope == "All six" else EV.GROUPS[scope]
        out += [dict(t, score=1.0) for t in EV.trades(data, fam, p, mk) if t["date"] not in fd and t["date"] >= TRAIN_FROM]
    return out


def _sensitivity(data, fam: str, grid_keys: tuple[str, str], fixed: dict, groups=EV.GROUPS) -> dict:
    """Training and holdout avg R over a 2-parameter grid (shows whether the chosen point sits on a plateau)."""
    k1, k2 = grid_keys
    v1 = sorted({p[k1] for p in ST.GRIDS[fam]}, key=str)
    v2 = sorted({p[k2] for p in ST.GRIDS[fam]}, key=str)
    out = {}
    for gname, mk in groups.items():
        tab = []
        for a in v1:
            row = []
            for b in v2:
                tr = EV.trades(data, fam, {**fixed, k1: a, k2: b}, mk)
                x, y = EV.split([t for t in tr if t["date"] >= TRAIN_FROM], CUT)
                row.append({"train": EV.rstats(x).get("avg_r"), "holdout": EV.rstats(y).get("avg_r")})
            tab.append({"value": a, "cells": row})
        out[gname] = {"rows_key": k1, "cols_key": k2, "cols": v2, "table": tab}
    return out


def study(cache_dir: Path, do_calibrate: bool = False) -> dict:
    data = EV.load(cache_dir)
    fd = CE.fomc_days()
    rep = {"generated": date.today().isoformat(), "cut": CUT, "train_from": TRAIN_FROM,
           "calibration": calibrate() if do_calibrate else CALIBRATION}
    rows = _family_scan(data)
    rep["families"] = rows
    locked = _locked(rows)
    rep["locked"] = {k: [f"{f} ({s}): {p}" for (f, s), p in v.items()] for k, v in locked.items()}
    books = {}
    # procedure A: one parameter set per asset group (as gated above)
    if locked["momentum"]:
        orb = {k: v for k, v in locked["momentum"].items() if k[0] == "orb"}
        onb = {k: v for k, v in locked["momentum"].items() if k[0] == "on_break"}
        if orb:
            books["A. Opening-range breakout (per-group configs)"] = _book(data, orb, fd)
        if onb:
            books["A. Overnight high/low breakout (per-group configs)"] = _book(data, onb, fd)
    for (fam, scope), p in locked["reversal"].items():
        books[f"A. Reversal candidate: {NAMES[fam]}"] = _book(data, {(fam, scope): p}, fd)
    # revalidation: the two products keep the configs fixed before the 2026-11-29 correction (no re-selection)
    pooled = PRODUCT_CONFIGS
    books["REVALIDATION CHAMELEON: opening-range breakout, fixed config"] = _book(data, {("orb", "All six"): pooled["orb"]}, fd)
    books["REVALIDATION WIZARD: overnight-liquidity breakout, fixed config (hourly OHLC; tight stop, see stress test)"] = _book(
        data, {("on_break", "All six"): pooled["on_break"]}, fd)
    rep["final_params"] = pooled
    rep["books"] = {}
    days = sorted({d.date for m in EV.MARKETS for d in data[m][1]})
    tr_days, ho_days = [d for d in days if TRAIN_FROM <= d < CUT], [d for d in days if d >= CUT]
    for name, tr in books.items():
        a, b = EV.split(tr, CUT)
        entry = {"train": EV.rstats(a), "holdout": EV.rstats(b),
                 "holdout_by_market": {m: EV.rstats([t for t in b if t["market"] == m]).get("avg_r") for m in EV.MARKETS}, "prop": {}}
        for firm, plan in P.FIRMS:
            r = P.firm_rules(firm, plan)
            cap = r.max_contracts / len(EV.MARKETS)
            best = None
            for bp in (5, 7.5, 10, 12.5, 15, 20, 25):
                for ds in (None, 2.0):
                    ov = dict(base_pct=bp, daily_stop=ds, cushion=None, conf=False)
                    o = CP.outcomes(tr, r, tr_days, ov, cap)
                    key = (o["pass_pct"], -o["fail_pct"])
                    if best is None or key > best[0]:
                        best = (key, ov, o)
            _, ov, o = best
            h = CP.outcomes(tr, r, ho_days, ov, cap)
            c = CP.continuous(tr, r, ho_days, ov, cap)
            entry["prop"][r.name] = {"risk_pct": ov["base_pct"], "daily_stop_R": ov["daily_stop"], "train_pass": o["pass_pct"], "train_fail": o["fail_pct"],
                                     "holdout": h, "metrics": {k: c[k] for k in ("net_pnl", "max_drawdown", "worst_day", "worst_month", "profit_factor", "sharpe", "win_pct")}}
        rep["books"][name] = entry
    # stress test of the momentum candidates under the stop-first fill model
    rep["stress"] = {}
    for (fam, scope), p in {**locked["momentum"], **locked["reversal"], **{(k, "All six"): v for k, v in pooled.items()}}.items():
        mk = EV.MARKETS if scope == "All six" else EV.GROUPS[scope]
        tr = [t for t in EV.trades(data, fam, p, mk, "conservative") if t["date"] not in fd and t["date"] >= TRAIN_FROM]
        a, b = EV.split(tr, CUT)
        rep["stress"][f"{NAMES[fam]} ({scope})"] = {"train": EV.rstats(a), "holdout": EV.rstats(b)}
    rep["sensitivity"] = {"orb": _sensitivity(data, "orb", ("tp_r", "nr"), {}),
                          "on_break": _sensitivity(data, "on_break", ("tp_r", "stop_frac"), {})}
    return rep


def markdown(rep: dict) -> str:
    c = rep["calibration"]
    L = ["# Day-trading lab: research-backed intraday strategies for prop evaluations", "",
         f"Generated {rep['generated']}. Markets ES NQ YM GC CL NG, real 60-minute bars (Jul 2024 - Nov 2026). Training "
         f"{rep['train_from']} to {rep['cut']}, holdout after. Costs $4.50/round turn (+$1.50 micro) and 1 tick slippage per market/stop "
         "fill. FOMC days skipped. Re-run: `cd backend && python -m app.lab.study`.", "",
         "## Verdict (revalidation 2026-11-29)", "",
         "- **Nothing passes on the corrected hourly engine.** Two simulator faults inflated every breakout result before this date: "
         "(1) days on which both sides of an OCO breakout triggered inside the same hour were skipped. Those are whipsaw days, "
         "mostly full losses, so skipping them used hindsight. They are now resolved by the bar-path rule (worst case: the worse side). "
         "(2) a bar that opened beyond a resting target or stop never filled it. With both fixed, the hourly engine matches "
         "5-minute truth for the opening-range breakout to within 0.003R/trade on the 2 months that have 5-minute bars.",
         "- **CHAMELEON (opening-range breakout) has no edge** once whipsaw days count: about 0R/trade in training and holdout. "
         "**WIZARD (overnight high/low breakout)** passes under the OHLC model only. Its stop sits inside one hourly bar, the strict "
         "worst case loses heavily, and the 2-month 5-minute check shows about 0R/trade (OHLC bias +0.08R/trade). Both products are "
         "**paused** (no live orders) and their pages show the corrected numbers.",
         "- **Round-number breaks (Osler 2003)** looked very strong on hourly bars (t > 9) for the same reason: the stop is inside the bar. "
         "On 5-minute bars the result is slightly negative. Round-number reversals and false breaks, the VWAP/EMA pullback, the "
         "high-volatility filter (Nagel 2012) and volatility-managed sizing (Moreira and Muir 2017) did not help on hourly data either.",
         "- Closest to the gates with wide stops (hourly data is reliable for these): Fibonacci 61.8% pullback on the indices "
         "(training t about 1.9), std-dev pivot bands on the indices (t about 1.8), market-profile 80% rule pooled (t about 1.9, worst case 1.0). "
         "None is adoptable. These are the first candidates for the 1-minute study.",
         "- **Next step: 1-minute history (Databento backfill, about 2 years) and the 5-minute lab** (`python -m app.lab.study5`). "
         "That is the only data that can decide the tight-stop ideas (overnight break, round numbers, false breakouts, spike fades "
         "with order flow).", "",
         "## Fill model (calibrated)", "",
         f"On {c['cases']:,} cases where an hourly bar touched both a stop and a target, 5-minute data shows the stop really came first "
         f"{100 * c['stop_first_correct']:.0f}% of the time (so 'stop first' is a coin flip), while the OHLC path rule (up bar: low then high; "
         f"down bar: high then low) was right {100 * c['ohlc_rule_correct']:.1f}% of the time. Primary model: OHLC rule; stress model: strict worst case. "
         "The 79.5% is about the order of two levels inside one bar. It does not make results with stops inside one hourly bar reliable: "
         "measured on the same orders, those are overstated (overnight break +0.08R/trade, round-number break +0.35R/trade versus 5-minute bars). "
         "Limit orders fill only if price trades through by one tick.", "",
         "## Every strategy family (best config chosen on training; holdout shown for transparency)", "",
         "| Family | Type | Scope | Best training config | Train avg R (t, n) | Train worst case (t) | Markets + | Grid breadth | Gate | Holdout avg R (t, n) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["families"]:
        t, h, w = r["train"], r["holdout"], r.get("train_worst", {})
        L.append(f"| {r['name']} | {r['type']} | {r['scope']} | `{r['params']}` | {t.get('avg_r')} ({t.get('t')}, {t.get('n')}) | "
                 f"{w.get('avg_r')} ({w.get('t')}) | {r['mkts_pos']} | {r['breadth']} | {r.get('status', '—')} | {h.get('avg_r')} ({h.get('t')}, {h.get('n')}) |")
    L += ["", "Gate: PASS needs the gate under both the OHLC model and the strict worst case; 'needs 1-min' = passes under OHLC only "
          "(stop inside one hourly bar, undecidable on hourly data).", "",
          "## Locked candidates, product revalidation and prop outcomes (risk per trade and daily stop chosen on training)", ""]
    for name, b in rep["books"].items():
        t, h = b["train"], b["holdout"]
        L += [f"### {name}", "", f"Training {t.get('avg_r')}R/trade (t {t.get('t')}, n {t.get('n')}); holdout {h.get('avg_r')}R/trade "
                                 f"(t {h.get('t')}, n {h.get('n')}); holdout by market: " + ", ".join(f"{m} {v}" for m, v in b["holdout_by_market"].items()), "",
              "| Firm | Risk/trade | Daily stop | Train pass/fail % | **Holdout pass/fail/open %** | Days to pass | Net P&L | Max DD | Worst day | Worst month | PF |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for f, v in b["prop"].items():
            ho, m = v["holdout"], v["metrics"]
            L.append(f"| {f} | {v['risk_pct']}% | {v['daily_stop_R'] or 'none'} | {v['train_pass']:.0f} / {v['train_fail']:.0f} | "
                     f"**{ho['pass_pct']:.0f} / {ho['fail_pct']:.0f} / {ho['open_pct']:.0f}** | {ho['median_days_to_pass'] or '—'} | ${m['net_pnl']:,.0f} | "
                     f"${m['max_drawdown']:,.0f} | ${m['worst_day']:,.0f} | ${m['worst_month']:,.0f} | {m['profit_factor']} |")
        L.append("")
    L += ["## Stress test: strict worst case (stop assumed whenever it lies inside the fill bar; worse side of a same-hour OCO)", "", "| Strategy | Train avg R (t) | Holdout avg R (t) |", "|---|---|---|"]
    for k, v in rep["stress"].items():
        L.append(f"| {k} | {v['train'].get('avg_r')} ({v['train'].get('t')}) | {v['holdout'].get('avg_r')} ({v['holdout'].get('t')}) |")
    for fam, s in rep["sensitivity"].items():
        L += ["", f"## Take-profit / stop sensitivity: {NAMES[fam]} (avg R per trade, train / holdout)", ""]
        for gname, tab in s.items():
            L += [f"**{gname}** - rows: {tab['rows_key']}, columns: {tab['cols_key']} = {tab['cols']}", "",
                  "| " + tab["rows_key"] + " | " + " | ".join(str(x) for x in tab["cols"]) + " |", "|---|" + "---|" * len(tab["cols"])]
            for row in tab["table"]:
                L.append(f"| {row['value']} | " + " | ".join(f"{c['train']} / {c['holdout']}" for c in row["cells"]) + " |")
            L.append("")
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args()
    rep = study(Settings().cache_dir, a.calibrate)
    out = ROOT / "data" / "lab"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "DAYTRADE_LAB.md").write_text(markdown(rep))
    print(markdown(rep)[:6000])


if __name__ == "__main__":
    main()
