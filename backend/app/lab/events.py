"""Scheduled-event study on 1-minute bars (Databento): EIA crude, EIA natural gas, CPI, payrolls, FOMC.

    cd backend
    python -m app.lab.events            # writes data/lab/events.json and docs/EVENT_STUDY.md

PRE-REGISTERED PROTOCOL (fixed 2026-11-29 before the first run; any later change must be stated in the report)
  Events (release time T, New York time) and the markets traded:
    eia_crude  EIA Weekly Petroleum Status Report (Wed 10:30, holiday rule in app.econ.calendar)   CL
    eia_gas    EIA Natural Gas Storage Report (Thu 10:30, holiday rule)                            NG
    cpi        Consumer Price Index, 08:30 (FRED / BLS dates in data/econ_calendar.json)            ES NQ YM GC
    nfp        Employment Situation, 08:30 (same source)                                            ES NQ YM GC
    fomc       FOMC statement, 14:00 (Federal Reserve calendar)                                     ES NQ YM GC
  Rules (one trade per market per event; p0 = price at T; the reaction = the first k minutes after T):
    cont  enter at minute T+k in the direction of the reaction; stop at p0 (the move fully reversed); no target;
          exit h minutes later
    fade  enter at T+k against the reaction; stop 2 ticks beyond the reaction's extreme; target p0; exit h minutes later
    k in {1, 5, 15} minutes, h in {30, 60, 120} minutes, never past 16:00 ET
    plus one pre-event rule (Lucca and Moench 2015): long ES NQ YM at 09:30 on FOMC days, exit 13:55, stop 0.5 daily ATR
  That is 5 x 3 x 3 x 2 + 1 = 91 variants; all count in the snooping test.
  Costs: micro contracts ($1.50 per round turn + 1 tick per market/stop fill) plus 1 EXTRA tick on every entry and on
    every stop exit, for the fast markets around releases. Unit: R at micro costs. Fills: lab simulator on 1-minute
    bars; the worst-case model is reported for every variant.
  Statistics at the event level (all markets traded on one event = one observation), because ES, NQ and YM react to
    the same number together.
  A variant shows an edge only if ALL of these hold:
    E1 >= 25 events; E2 event-level t >= 2.0 and profit factor >= 1.15; E3 worst-case average R > 0;
    E4 positive before and after 2025-12-18, with the later part at t >= 1.0; and
    E5 (family-wide) Hansen SPA over all 91 variants p <= 0.05.
  Schedule check (not a filter): each release minute's volume against the same minute on ordinary days.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..chameleon import engine as CE
from ..research import hourly as H
from . import evaluate as EV, search as S, sim

ROOT = Path(__file__).resolve().parents[2]
CUT = "2025-12-18"
EVENTS = {"eia_crude": ["CL"], "eia_gas": ["NG"], "cpi": ["ES", "NQ", "YM", "GC"], "nfp": ["ES", "NQ", "YM", "GC"],
          "fomc": ["ES", "NQ", "YM", "GC"]}
NAMES = {"eia_crude": "EIA crude inventories (CL)", "eia_gas": "EIA natural gas storage (NG)", "cpi": "CPI (indices + gold)",
         "nfp": "Payrolls (indices + gold)", "fomc": "FOMC statement (indices + gold)", "fomc_pre": "Pre-FOMC drift (indices)"}
KS, HS, KINDS = (1, 5, 15), (30, 60, 120), ("cont", "fade")
VARIANTS = [(e, k, h, kd) for e in EVENTS for k in KS for h in HS for kd in KINDS] + [("fomc_pre", 0, 0, "drift")]
GATES = {"events": 25, "t": 2.0, "pf": 1.15, "holdout_t": 1.0, "spa_p": 0.05}


# ---------------------------------------------------------------------- schedule
def event_times(d0: date, d1: date) -> dict[str, list[pd.Timestamp]]:
    from ..econ import calendar as EC
    out = {k: [] for k in EVENTS}
    d = d0
    while d <= d1:
        for e in EC.weekly(d):
            if e["name"].startswith("EIA Weekly Petroleum"):
                out["eia_crude"].append(pd.Timestamp(f"{d} {e['time']}"))
            elif e["name"].startswith("EIA Natural Gas Storage"):
                out["eia_gas"].append(pd.Timestamp(f"{d} {e['time']}"))
        d += timedelta(days=1)
    js = json.loads((ROOT / "data" / "econ_calendar.json").read_text())
    for key in ("cpi", "nfp"):
        out[key] = [pd.Timestamp(f"{x} 08:30") for x in js.get(f"{key}_history", []) if d0.isoformat() <= x <= d1.isoformat()]
    out["fomc"] = [pd.Timestamp(f"{x} 14:00") for x in sorted(CE.fomc_days()) if d0.isoformat() <= x <= d1.isoformat()]
    return out


def load_minutes(md) -> dict[str, pd.DataFrame]:
    """1-minute bars with bar-START timestamps (New York time) and volume."""
    from ..data import intraday
    out = {}
    for m in EV.MARKETS:
        df, _ = intraday.bars(md, m, sessions=5000)
        if "res" in df:
            df = df[df["res"] == 1]
        g = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"]})
        g.index = g.index - pd.Timedelta(minutes=1)
        out[m] = g[~g.index.duplicated(keep="last")].sort_index()
    return out


def schedule_check(g: pd.DataFrame, times: list[pd.Timestamp], all_event_minutes: set) -> dict:
    """Share of scheduled releases whose release minute traded >= 3x the usual volume of that clock minute, and the
    median volume jump from the minute before the release to the release minute (alignment check)."""
    v = g["v"]
    jumps = [v[T] / max(v[T - pd.Timedelta(minutes=1)], 1.0) for T in times
             if T in v.index and T - pd.Timedelta(minutes=1) in v.index]
    tod = (v.index.hour * 60 + v.index.minute).to_numpy()
    ok, n = 0, 0
    for T in times:
        if T not in v.index:
            continue
        lo, hi = v.index.searchsorted(T - pd.Timedelta(days=45)), v.index.searchsorted(T)
        sl = slice(lo, hi)
        same = v.iloc[sl][tod[sl] == T.hour * 60 + T.minute]
        same = same[[x not in all_event_minutes for x in same.index]]
        if len(same) < 10:
            continue
        n += 1
        ok += v[T] >= 3 * max(float(same.median()), 1.0)
    return {"checked": n, "confirmed_pct": round(100 * ok / n, 1) if n else None,
            "median_jump_vs_prior_minute": round(float(np.median(jumps)), 1) if jumps else None}


# ---------------------------------------------------------------------- trades
def _adj(t: dict, tick: float, pv: float) -> float:
    """Micro R after the extra event slippage (1 tick on entry, 1 more on a stop exit)."""
    extra = (1 + (t["why"] == "stop")) * tick * pv / 10
    return (t["pnl_micro"] - extra) / (t["risk"] / 10)


def event_trades(g: pd.DataFrame, sym: str, T: pd.Timestamp, k: int, h: int, kind: str, mode: str, daily_atr: float | None = None) -> dict | None:
    sp = H.spec(sym)
    idx = g.index
    A = (g["o"].to_numpy(float), g["h"].to_numpy(float), g["l"].to_numpy(float), g["c"].to_numpy(float))
    O, Hh, L, C = A
    day_end = idx.searchsorted(T.normalize() + pd.Timedelta(hours=16)) - 1
    if kind == "drift":                                        # pre-FOMC: 09:30 -> 13:55, long
        i0 = idx.searchsorted(T.normalize() + pd.Timedelta(hours=9, minutes=30))
        i1 = idx.searchsorted(T.normalize() + pd.Timedelta(hours=13, minutes=55)) - 1
        if i0 >= len(idx) or idx[i0] != T.normalize() + pd.Timedelta(hours=9, minutes=30) or i1 <= i0 or not daily_atr:
            return None
        e = O[i0]
        od = sim.Order(1, "market", e, int(i0), int(i1), e - 0.5 * daily_atr, None, "fomc_pre")
    else:
        iT = idx.searchsorted(T)
        if iT >= len(idx) or idx[iT] != T:
            return None
        j = iT + k - 1
        if j + 1 >= len(idx) or idx[j] != T + pd.Timedelta(minutes=k - 1):
            return None
        p0 = O[iT]
        move = C[j] - p0
        if abs(move) < sp.tick:
            return None
        s = 1 if move > 0 else -1
        ext = Hh[iT:j + 1].max() if s > 0 else L[iT:j + 1].min()
        end = min(idx.searchsorted(T + pd.Timedelta(minutes=k + h)) - 1, day_end)
        if end <= j + 1:
            return None
        e = O[j + 1]
        if kind == "cont":
            if (e - p0) * s <= 0:
                return None
            od = sim.Order(s, "market", e, int(j + 1), int(end), p0, None, "cont")
        else:
            stop = ext + s * 2 * sp.tick
            if (stop - e) * s <= 0 or (e - p0) * s <= 0:
                return None
            od = sim.Order(-s, "market", e, int(j + 1), int(end), stop, p0, "fade")
    t = sim.run_np(*A, od, sp.tick, sp.pv, mode)
    if not t:
        return None
    t["R"] = _adj(t, sp.tick, sp.pv)
    t.update(market=sym, date=str(T.date()), t_entry=idx[t["e_bar"]], t_exit=idx[t["x_bar"]] + pd.Timedelta(minutes=1), score=1.0,
             gross=(t["exit"] - t["entry"]) * t["side"] * sp.pv)
    t["pnl_micro"] = t["R"] * t["risk"] / 10                     # keep the prop replay consistent with the extra slippage
    t["pnl"] = t["pnl_micro"] * 10
    return t


def _daily_atr(md, sym: str, day: str) -> float | None:
    d = md.daily[sym]
    dd = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    past = d[dd < day].tail(20)
    return float((past["high"] - past["low"]).mean()) if len(past) >= 10 and "high" in d else None


def _event_level(trades: list[dict]) -> pd.Series:
    if not trades:
        return pd.Series(dtype=float)
    return pd.DataFrame(trades).groupby("date")["R"].mean()


def _stats(trades: list[dict], worst: list[dict]) -> dict:
    ev = _event_level(trades)
    r = np.array([t["R"] for t in trades])
    tr, ho = ev[ev.index < CUT], ev[ev.index >= CUT]

    def tt(x):
        return round(float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))), 2) if len(x) > 2 and x.std(ddof=1) > 0 else None
    neg = -r[r <= 0].sum() if len(r) else 0
    return {"trades": int(len(r)), "events": int(len(ev)), "avg_r": round(float(r.mean()), 4) if len(r) else None,
            "event_t": tt(ev), "pf": round(float(r[r > 0].sum() / neg), 3) if neg > 0 else None,
            "win_pct": round(100 * float((r > 0).mean()), 1) if len(r) else None,
            "worst_avg_r": round(float(np.mean([t["R"] for t in worst])), 4) if worst else None,
            "train": {"events": int(len(tr)), "avg_r": round(float(tr.mean()), 4) if len(tr) else None, "t": tt(tr)},
            "holdout": {"events": int(len(ho)), "avg_r": round(float(ho.mean()), 4) if len(ho) else None, "t": tt(ho)}}


def _passes(s: dict) -> bool:
    return bool(s["events"] >= GATES["events"] and (s["event_t"] or 0) >= GATES["t"] and (s["pf"] or 0) >= GATES["pf"]
                and (s["worst_avg_r"] or -1) > 0 and (s["train"]["avg_r"] or -1) > 0 and (s["holdout"]["avg_r"] or -1) > 0
                and (s["holdout"]["t"] or 0) >= GATES["holdout_t"])


def run(md, g1: dict | None = None, B: int = 2000) -> dict:
    g1 = g1 or load_minutes(md)
    d0 = max(min(g.index[0] for g in g1.values()).date() + timedelta(days=1), date(2024, 7, 8))
    d1 = max(g.index[-1] for g in g1.values()).date()
    times = event_times(d0, d1)
    all_minutes = {T for v in times.values() for T in v}
    rep = {"generated": date.today().isoformat(), "protocol": __doc__, "gates": GATES, "from": str(d0), "to": str(d1),
           "events": {k: len(v) for k, v in times.items()},
           "schedule_check": {k: schedule_check(g1[EVENTS[k][0]], v, all_minutes) for k, v in times.items()}}
    books, rows = {}, []
    for v in VARIANTS:
        ev, k, h, kind = v
        tl, wl = [], []
        if ev == "fomc_pre":
            for T in times["fomc"]:
                for m in ("ES", "NQ", "YM"):
                    atr = _daily_atr(md, m, str(T.date()))
                    a = event_trades(g1[m], m, T, 0, 0, "drift", "ohlc", atr)
                    b = event_trades(g1[m], m, T, 0, 0, "drift", "conservative", atr)
                    tl += [a] if a else []
                    wl += [b] if b else []
        else:
            for T in times[ev]:
                for m in EVENTS[ev]:
                    a = event_trades(g1[m], m, T, k, h, kind, "ohlc")
                    b = event_trades(g1[m], m, T, k, h, kind, "conservative")
                    tl += [a] if a else []
                    wl += [b] if b else []
        books[v] = tl
        st = _stats(tl, wl)
        rows.append({"variant": v, "name": f"{NAMES[ev]}: {kind}" + (f", react {k}m, hold {h}m" if k else ""), **st, "pass": _passes(st)})
    # family-wide snooping test on event-level returns
    dates = sorted({t["date"] for tl in books.values() for t in tl})
    X = np.zeros((len(dates), len(VARIANTS)), np.float32)
    pos = {d: i for i, d in enumerate(dates)}
    for j, v in enumerate(VARIANTS):
        for d, r in _event_level(books[v]).items():
            X[pos[d], j] = r
    keep = (X != 0).sum(0) >= 10
    rep["spa"] = S.spa_test(X[:, keep], B=B, mean_block=1.0)
    rep["variants"] = rows
    passing = [r for r in rows if r["pass"]]
    rep["edge_found"] = bool(passing) and rep["spa"]["p_spa_c"] <= GATES["spa_p"]
    rep["descriptive"] = describe(g1, times)
    if passing:
        best = max(passing, key=lambda r: r["event_t"])
        tr = books[best["variant"]]
        days = sorted({str(d) for d in pd.Index(g1["ES"].index.date).unique() if d.weekday() < 5})
        rep["prop_best"] = {"variant": best["name"], "frontier": S.prop_frontier(tr, [d for d in days if d >= dates[0]])}
    return rep


def describe(g1: dict, times: dict) -> dict:
    """How often the first k minutes' direction is still in place 60 minutes later, and the typical first move."""
    out = {}
    for ev, ts in times.items():
        m = EVENTS[ev][0]
        g = g1[m]
        idx = g.index
        O, C = g["o"].to_numpy(float), g["c"].to_numpy(float)
        day = pd.Index(idx.date)
        rng = g.groupby(day).agg(hi=("h", "max"), lo=("l", "min"))
        prev_range = (rng["hi"] - rng["lo"]).rolling(20, min_periods=10).mean().shift(1)     # average daily range, prior days
        row = {}
        for k in KS:
            same, mv, n = 0, [], 0
            for T in ts:
                iT = idx.searchsorted(T)
                if iT >= len(idx) or idx[iT] != T:
                    continue
                j = iT + k - 1
                j2 = idx.searchsorted(T + pd.Timedelta(minutes=k + 60)) - 1
                if j2 <= j or j >= len(idx):
                    continue
                move = C[j] - O[iT]
                if move == 0:
                    continue
                n += 1
                same += np.sign(C[j2] - C[j]) == np.sign(move)
                dr = prev_range.get(T.date(), np.nan)
                if np.isfinite(dr) and dr > 0:
                    mv.append(abs(move) / dr)
            row[f"{k}m"] = {"events": n, "continued_60m_pct": round(100 * same / n, 1) if n else None,
                            "median_first_move_x_daily_range": round(float(np.median(mv)), 3) if mv else None}
        out[f"{ev} ({m})"] = row
    return out


def markdown(rep: dict) -> str:
    L = ["# Scheduled-event study (1-minute bars, micro costs)", "",
         f"Generated {rep['generated']}. {rep['from']} to {rep['to']}. Events: " + ", ".join(f"{NAMES[k]} {v}" for k, v in rep["events"].items()) + ".",
         "Protocol and gates fixed before the run (module docstring of `app/lab/events.py`). Unit: R at micro costs, with 1 extra tick "
         "of slippage on every entry and stop exit.", "",
         f"## Result: {'EDGE FOUND' if rep['edge_found'] else 'NO EDGE FOUND'}", "",
         f"Family-wide Hansen SPA over all {len(rep['variants'])} variants (event-level R): p = {rep['spa']['p_spa_c']} "
         f"(needed <= {GATES['spa_p']}). Variants passing every per-variant gate: {sum(r['pass'] for r in rep['variants'])}.", "",
         "Schedule check: share of releases whose release minute traded >= 3x a normal day's volume at that minute, and the median "
         "volume jump from the minute before (a jump at exactly T confirms the dates and the minute alignment): " +
         ", ".join(f"{k} {v['confirmed_pct']}% of {v['checked']} (jump x{v['median_jump_vs_prior_minute']})" for k, v in rep["schedule_check"].items()), "",
         "Data note: on 3-5% of days per market (mostly holidays, plus a few roll days) Databento's most-traded-contract series is "
         "thin; they are included.", "",
         "## Every variant (sorted by event-level t)", "",
         "| Variant | Events | Trades | Avg R | Event t | PF | Win % | Worst-case avg R | Before cut (avg, t) | After cut (avg, t) | Pass |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rep["variants"], key=lambda r: -(r["event_t"] or -9)):
        L.append(f"| {r['name']} | {r['events']} | {r['trades']} | {r['avg_r']} | {r['event_t']} | {r['pf']} | {r['win_pct']} | {r['worst_avg_r']} | "
                 f"{r['train']['avg_r']}, {r['train']['t']} | {r['holdout']['avg_r']}, {r['holdout']['t']} | {'PASS' if r['pass'] else '—'} |")
    L += ["", "## What the market does after each release (descriptive, no costs)", "",
          "| Event (market) | Reaction window | Events | First move continued 60 min later | Median first move (x daily range) |", "|---|---|---|---|---|"]
    for ev, row in rep["descriptive"].items():
        for k, x in row.items():
            L.append(f"| {ev} | first {k} | {x['events']} | {x['continued_60m_pct']}% | {x['median_first_move_x_daily_range']} |")
    if rep.get("prop_best"):
        L += ["", f"## Prop replay of the best passing variant: {rep['prop_best']['variant']}", ""]
        for f, rows in rep["prop_best"]["frontier"].items():
            L += [f"**{f}**", "", "| Risk | Pass % | Fail % | Open % | No-edge pass % |", "|---|---|---|---|---|"]
            L += [f"| {x['risk_pct']}% | {x['pass_pct']} | {x['fail_pct']} | {x['open_pct']} | {x['no_edge_pass_pct']} |" for x in rows]
    L += ["", f"SPA detail: {rep['spa']}", ""]
    return "\n".join(L)


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    argparse.ArgumentParser().parse_args()
    md = MarketData(Settings())
    md.load()
    rep = run(md)
    rep["variants"] = [{**r, "variant": list(r["variant"])} for r in rep["variants"]]
    (ROOT / "data" / "lab").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "lab" / "events.json").write_text(H.dumps(rep))
    (ROOT.parent / "docs" / "EVENT_STUDY.md").write_text(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
