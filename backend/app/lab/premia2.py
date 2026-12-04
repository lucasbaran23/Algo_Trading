"""PREMIA-2: a second batch of documented, prop-compatible strategies (results: docs/PREMIA2.md).

PRE-REGISTERED 2026-12-04, after PREMIA's nine results were seen (none passed its gates) and before any result of
these three rules was seen on this data (commit "Pre-register PREMIA-2" holds this text before the first run).
Data, fills, costs, R units, the flat-by-16:00 rule, the training and holdout periods, the gates and the prop replay
are exactly PREMIA's (app/lab/premia.py). Nothing is tuned.

WHAT WAS SEEN BEFORE THIS WAS WRITTEN: PREMIA's results (docs/PREMIA.md), among them S3 (noise-area momentum) on
ES NQ YM: training t 1.99, holdout t 0.53. T3 applies S3's unchanged rule to GC CL NG, where it was never run. The
reverse of S4 (fading the day's move into the close) made money in PREMIA's holdout; both of its periods have been
seen, so it is not tested here: only a forward record could test it.

STRATEGIES (source; markets)
 T1 FOMC-cycle even weeks (Cieslak, Morse & Vissing-Jorgensen 2019, J. Finance 74(5); ES NQ YM). Day 0 = the session
    of a scheduled FOMC announcement. A session's cycle day = the number of sessions (ES calendar) since the latest
    scheduled announcement whose day -1 is not after it, so the cycle restarts on day -1 of the next meeting. Long
    18:00 -> price before 16:00 on cycle days -1..3, 9..13, 19..23 and 29..33 (weeks 0, 2, 4 and 6). Unscheduled
    meetings (2020-03-03, 2020-03-15) start no cycle; sessions before the first meeting inside the data are not
    traded.
 T2 Daily index reversal (Baltussen, van Bekkum & Da 2019, J. Financial Economics 132(1): index serial dependence
    turned negative as indexing grew; ES NQ YM). Direction = minus the sign of the previous session's change (its
    price before 16:00 minus that of the session before it; both sessions traded, each at most 4 days after the one
    before). Held 18:00 -> price before 16:00.
 T3 Noise-area momentum on commodities (S3's rule, Zarattini, Aziz & Barbon 2024; GC CL NG). Each market's day
    session: open O = price at 08:20 (GC) / 09:00 (CL NG), close = price before 13:30 (GC) / 14:30 (CL NG), the
    settlement times. Checks at O + 30, 60, ... minutes while at least 30 minutes before the close. Sigma (previous
    14 sessions with data), boundaries from max/min(O, previous close), VWAP from the open, exits, the re-entry wait
    and the FOMC skip exactly as S3.

GATES, PORTFOLIO, PROP REPLAY: as PREMIA. Snooping counts every trial so far: Hansen's SPA over the twelve training
series (PREMIA's nine and these three); deflated Sharpe of each against the twelve.

    cd backend && DATA_MODE=live python -m app.lab.premia2     # -> data/lab/premia2_results.json, docs/PREMIA2.md
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import premia as P

OUT_JSON = P.OUT_JSON.parent / "premia2_results.json"
OUT_MD = P.OUT_MD.parent / "PREMIA2.md"
DAY = {"GC": (500, 810), "CL": (540, 870), "NG": (540, 870), "ES": (570, 960), "NQ": (570, 960), "YM": (570, 960)}
UNSCHEDULED = {"2020-03-03", "2020-03-16"}
EVEN_WEEKS = ((-1, 3), (9, 13), (19, 23), (29, 33))
STRATS = {
    "T1": ("FOMC-cycle even weeks", "Cieslak, Morse & Vissing-Jorgensen (2019)", P.IDX),
    "T2": ("Daily index reversal", "Baltussen, van Bekkum & Da (2019)", P.IDX),
    "T3": ("Noise-area momentum, commodities", "Zarattini, Aziz & Barbon (2024), S3's rule", ["GC", "CL", "NG"]),
}


# ------------------------------------------------------------------------------------------------ T1
def fomc_cycle_day(cal: pd.DatetimeIndex, scheduled) -> pd.Series:
    """Cycle day of each session: sessions since the latest scheduled announcement whose day -1 is not after it."""
    cal = pd.DatetimeIndex(cal).sort_values()
    days = sorted(pd.Timestamp(d) for d in scheduled)
    pos = np.array([cal.searchsorted(d) for d in days if cal[0] <= d <= cal[-1] and d in cal], dtype=int)
    k = np.arange(len(cal))
    out = np.full(len(cal), np.nan)
    if len(pos):
        j = np.searchsorted(pos - 1, k, side="right") - 1         # latest meeting whose day -1 is at or before k
        has = j >= 0
        out[has] = k[has] - pos[j[has]]
    return pd.Series(out, index=cal)


def even_week(day: pd.Series) -> pd.Series:
    d = day.to_numpy()
    ok = np.zeros(len(d), bool)
    for a, b in EVEN_WEEKS:
        ok |= (d >= a) & (d <= b)
    return pd.Series(ok, index=day.index)


def t1(mk: P.Mkt, cal: pd.DatetimeIndex, scheduled) -> pd.DataFrame:
    ev = even_week(fomc_cycle_day(cal, scheduled)).reindex(mk.days, fill_value=False)
    f = P._frame(mk, e=mk.at(1080), x=mk.before(960))
    f["lo"], f["hi"] = mk.window(1080, 960)
    f = f[mk.ok & ev & f["e"].notna() & f["x"].notna()]
    return P.trades(mk, f.index, 1.0, f["e"], f["x"], f["lo"], f["hi"])


# ------------------------------------------------------------------------------------------------ T2
def t2(mk: P.Mkt) -> pd.DataFrame:
    c = mk.close16
    days = pd.Series(mk.days, index=mk.days)
    near1 = (days - days.shift(1)).dt.days <= 4
    near2 = (days.shift(1) - days.shift(2)).dt.days <= 4
    prev_ok = mk.ok.shift(1, fill_value=False) & mk.ok.shift(2, fill_value=False) & near1 & near2
    chg = c.shift(1) - c.shift(2)
    side = -np.sign(chg)
    f = P._frame(mk, e=mk.at(1080), x=mk.before(960), side=side)
    f["lo"], f["hi"] = mk.window(1080, 960)
    f = f[mk.ok & prev_ok & f["e"].notna() & f["x"].notna() & f["side"].notna() & (f["side"] != 0)]
    return P.trades(mk, f.index, f["side"].to_numpy(float), f["e"], f["x"], f["lo"], f["hi"])


# ------------------------------------------------------------------------------------------------ T3
def day_arrays(mk: P.Mkt, start: int, end: int):
    """Each session's bars from `start` to `end` (minutes) as (sessions, end - start) arrays (NaN where no bar)."""
    n = end - start
    sel = (mk.mod >= start) & (mk.mod < end)
    s = mk.sess[sel]
    days = pd.DatetimeIndex(np.unique(s))
    row = days.searchsorted(pd.DatetimeIndex(s))
    col = mk.mod[sel] - start
    out = []
    for a in (mk.O, mk.H, mk.L, mk.C, mk.V):
        z = np.full((len(days), n), np.nan)
        z[row, col] = a[sel]
        out.append(z)
    return days, out


def noise_area(mk: P.Mkt, fomc: set, start: int, end: int) -> pd.DataFrame:
    """S3's rule on the day session [start, end); with (570, 960) it is S3 itself."""
    days, (O, H, L, C, V) = day_arrays(mk, start, end)
    n = end - start
    checks = list(range(30, n - 30 + 1, 30))
    o0 = P._first_valid(O[:, :5])
    close = P._last_valid(C[:, n - 5:n])
    pb = {m: P._last_valid(C[:, m - 5:m]) for m in checks}
    fo = {m: P._first_valid(O[:, m:m + 5]) for m in checks}
    tpv = np.nan_to_num((H + L + C) / 3 * V)
    vv = np.nan_to_num(V)
    ctpv, cv = np.cumsum(tpv, 1), np.cumsum(vv, 1)
    vwap = {m: np.where(cv[:, m - 1] > 0, ctpv[:, m - 1] / np.where(cv[:, m - 1] > 0, cv[:, m - 1], 1), np.nan) for m in checks}
    ok = mk.ok.reindex(days, fill_value=False).to_numpy() & np.isfinite(o0)
    sig = {}
    for m in checks:
        mv = pd.Series(np.abs(pb[m] / o0 - 1), index=days)
        good = ok & np.isfinite(mv.to_numpy())
        sig[m] = mv[good].rolling(14, min_periods=14).mean().shift(1).reindex(days).to_numpy()
    prev_close = pd.Series(close, index=days).shift(1).to_numpy()
    gap = np.r_[99, (days[1:] - days[:-1]).days]
    prev_good = np.r_[False, ok[:-1]] & (gap <= 4)
    is_fomc = np.asarray([d.strftime("%Y-%m-%d") in fomc for d in days])
    rows = []
    for i in range(len(days)):
        if not (ok[i] and prev_good[i] and np.isfinite(prev_close[i]) and not is_fomc[i]
                and all(np.isfinite(sig[m][i]) for m in checks)):
            continue
        up_b, dn_b = max(o0[i], prev_close[i]), min(o0[i], prev_close[i])
        pos, ent_px, ent_m = 0, np.nan, -1

        def close_trade(px_raw, m_out):
            seg_l, seg_h = L[i, ent_m:m_out], H[i, ent_m:m_out]
            lo = float(np.nanmin(np.r_[seg_l[np.isfinite(seg_l)], ent_px, px_raw]))
            hi = float(np.nanmax(np.r_[seg_h[np.isfinite(seg_h)], ent_px, px_raw]))
            rows.append((days[i], pos, ent_px, px_raw, lo, hi))

        for m in checks:
            p, f = pb[m][i], fo[m][i]
            if not (np.isfinite(p) and np.isfinite(f)):
                continue
            ub, lb = up_b * (1 + sig[m][i]), dn_b * (1 - sig[m][i])
            vw = vwap[m][i]
            out_dir = 0
            if pos == 1 and p < (max(ub, vw) if np.isfinite(vw) else ub):
                close_trade(f, m); out_dir, pos = 1, 0
            elif pos == -1 and p > (min(lb, vw) if np.isfinite(vw) else lb):
                close_trade(f, m); out_dir, pos = -1, 0
            if pos == 0:
                if p > ub and out_dir != 1:
                    pos, ent_px, ent_m = 1, f, m
                elif p < lb and out_dir != -1:
                    pos, ent_px, ent_m = -1, f, m
        if pos != 0:
            if np.isfinite(close[i]):
                close_trade(close[i], n)
            else:
                close_trade(P._last_valid(C[i:i + 1, ent_m:n])[0], n)
    if not rows:
        return pd.DataFrame(columns=P.COLS)
    r = pd.DataFrame(rows, columns=["s", "side", "e", "x", "lo", "hi"])
    return P.trades(mk, r["s"], r["side"].to_numpy(float), r["e"], r["x"], r["lo"], r["hi"])


def t3(mk: P.Mkt, fomc: set) -> pd.DataFrame:
    return noise_area(mk, fomc, *DAY[mk.sym])


# ------------------------------------------------------------------------------------------------ run
def scheduled_fomc(fomc: set) -> set:
    return {d for d in fomc if d not in UNSCHEDULED}


def run_rules(mk: dict, fomc: set, cal: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    sch = scheduled_fomc(fomc)
    fns = {"T1": lambda m: t1(m, cal, sch), "T2": t2, "T3": lambda m: t3(m, fomc)}
    out = {}
    for key, (_, _, mkts) in STRATS.items():
        parts = [fns[key](mk[s]) for s in mkts]
        parts = [p for p in parts if len(p)]
        tr = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=P.COLS)
        out[key] = tr.sort_values(["session", "market"]).reset_index(drop=True)
    return out


def evaluate(res: dict[str, pd.DataFrame], cal: pd.DatetimeIndex, earlier: dict[str, pd.DataFrame]) -> dict:
    from . import search as SR
    rep = {}
    for key, (name, src, mkts) in STRATS.items():
        tr = res[key]
        a, b = P._period(tr, *P.TRAIN), P._period(tr, *P.HOLD)
        st_a, st_b = P.stats(a, mkts), P.stats(b, mkts)
        rep[key] = {"name": name, "source": src, "markets": mkts, "train": st_a, "holdout": st_b,
                    "gate_train": P.gate_train(st_a, mkts), "gate_holdout": P.gate_hold(st_b)}
        rep[key]["profitable"] = rep[key]["gate_train"]["pass"] and rep[key]["gate_holdout"]["pass"]
    cal_tr = cal[(cal >= P.TRAIN[0]) & (cal <= P.TRAIN[1])]
    allres = {**earlier, **res}
    X = P.daily_matrix({k: P._period(v, *P.TRAIN) for k, v in allres.items()}, cal_tr)
    sr_trials = (X.mean() / X.std(ddof=1)).to_numpy()
    for key in STRATS:
        rep[key]["deflated_sharpe_train"] = SR.deflated_sharpe(X[key].to_numpy(), sr_trials)
    return {"strategies": rep, "spa_train": SR.spa_test(X.to_numpy(), B=2000),
            "correlation_train": X[list(STRATS)].corr().round(2).to_dict()}


def earlier_trades() -> dict[str, pd.DataFrame]:
    """PREMIA's trade lists (P7 is rebuilt from its members, as PREMIA builds it)."""
    out = {k: pd.read_csv(P.OUT_JSON.parent / f"premia_trades_{k}.csv.gz", parse_dates=["session"])
           for k in P.STRATS if k != "P7"}
    out["P7"] = (pd.concat([out[k] for k in P.P7_MEMBERS], ignore_index=True)
                 .sort_values(["session", "market"]).reset_index(drop=True))
    return out


def main() -> None:
    from datetime import datetime, timezone
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    mk, fomc, cal = P.load(md)
    cal = cal[cal <= P.HOLD[1]]
    res = {k: v[v["session"] <= P.HOLD[1]].reset_index(drop=True) for k, v in run_rules(mk, fomc, cal).items()}
    for k, tr in res.items():
        print(k, STRATS[k][0], "trades", len(tr), flush=True)
    out = evaluate(res, cal, earlier_trades())
    out["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out["excluded_sessions"] = {s: m.excluded_counts for s, m in mk.items()}
    passed = [k for k, v in out["strategies"].items() if v["gate_train"]["pass"]]
    out["passed_training"] = passed
    if passed:
        out["prop"] = {k: P.prop_replay(res[k], cal) for k in passed}
        port = pd.concat([res[k] for k in passed], ignore_index=True)
        mk_all = sorted(set(port["market"]))
        out["portfolio"] = {"members": passed, "train": P.stats(P._period(port, *P.TRAIN), mk_all),
                            "holdout": P.stats(P._period(port, *P.HOLD), mk_all)}
        out["portfolio"]["gate_holdout"] = P.gate_hold(out["portfolio"]["holdout"])
        if len(passed) > 1:
            out["prop"]["portfolio"] = P.prop_replay(port, cal)
    for k, v in out["strategies"].items():
        print(k, v["name"], "train", {x: v["train"].get(x) for x in ("trades", "t", "pf", "R_per_year", "markets_positive")},
              "->", "PASS" if v["gate_train"]["pass"] else "fail", "| holdout",
              {x: v["holdout"].get(x) for x in ("trades", "t", "pf", "R_per_year")}, "->",
              "PASS" if v["gate_holdout"]["pass"] else "fail", flush=True)
    OUT_JSON.write_text(json.dumps(out, indent=1, default=str))
    for k, tr in res.items():
        tr.to_csv(OUT_JSON.parent / f"premia_trades_{k}.csv.gz", index=False, compression="gzip")
    print("written", OUT_JSON)
    report()


SOURCES = [
    "- T1: Cieslak, Morse & Vissing-Jorgensen (2019), *Stock Returns over the FOMC Cycle*, Journal of Finance 74(5), "
    "2201-2248 ([SSRN](https://papers.ssrn.com/abstract=2687614)).",
    "- T2: Baltussen, van Bekkum & Da (2019), *Indexing and Stock Market Serial Dependence Around the World*, Journal of "
    "Financial Economics 132(1), 26-48 ([paper](https://www3.nd.edu/~zda/Indexing.pdf)).",
    "- T3: Zarattini, Aziz & Barbon (2024), *Beat the Market: An Effective Intraday Momentum Strategy for the S&P500 ETF "
    "(SPY)* ([summary](https://concretumgroup.com/beat-the-market-an-effective-intraday-momentum-strategy-for-sp500-etf-spy/)), "
    "applied unchanged to gold, crude oil and natural gas.",
    "- Not tested: the pre-FOMC drift (Lucca & Moench 2015), reported gone after 2015 by Kurov, Wolfe & Gilbert (2021) "
    "([paper](https://www.skidmore.edu/economics/documents/KurovWolfeGilbert-TheDisappearingPre-FOMC-Announce-Drift-200914.pdf)) "
    "and too rare for the 100-trade holdout gate; the 5-minute opening-range breakout (Zarattini & Aziz 2023), whose "
    "variants already failed in the Signal Lab and whose independent replication nets to zero after costs "
    "([MQL5](https://www.mql5.com/en/blogs/post/776235)).",
]


def report() -> None:
    out = json.loads(OUT_JSON.read_text())
    notes_md = P.OUT_MD.parent / "PREMIA2_NOTES.md"
    md = P.to_markdown(out, title="# PREMIA-2: a second batch of documented strategies", module="premia2",
                       tag="PREMIA-2", sources=SOURCES, notes=notes_md.read_text() if notes_md.exists() else None)
    OUT_MD.write_text(md)
    print("written", OUT_MD)


if __name__ == "__main__":
    import sys
    report() if "--report" in sys.argv else main()
