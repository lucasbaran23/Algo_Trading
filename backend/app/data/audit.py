"""DATA AUDIT of the research history: the 1-minute bars every study reads (2026-12-04).

Run:  cd backend && DATA_MODE=live python -m app.data.audit      -> data/lab/data_audit.json + docs/DATA_AUDIT.md

The bars are checked as the studies load them (intraday.bars -> strategylab.data.load_minutes: the Databento archive +
the recent live store, cleaned by intraday.clean, bar-OPEN New York stamps), per market (ES NQ YM GC CL NG):
  structure  minute-aligned stamps, strictly increasing, L <= O,C <= H, prices > 0, no NaN, every price on the tick grid
  sessions   no bar inside the daily halt (17:00-17:59 New York) or on the weekend; sessions open at 18:00; sources per year
  coverage   sessions per year, weekdays without a session other than full exchange closures, gaps of more than 30
             minutes inside a session, thin sessions (holiday half days are expected)
  clock      the opening minute's and a weekly release's volume jump land on that exact minute (not one minute or one
             hour off), in winter and in summer time
  bad_ticks  one-minute spikes and jumps between consecutive minutes, split into scheduled events (releases, opens,
             16:20 earnings, rolls) and the rest, which are listed
  rolls      contracts per year as the cycle expects, flip-flops of Databento's volume ranking, sessions still on the
             expiring contract after the volume moved on (lag sessions), no jump left in the roll-adjusted series
  vendor     daily returns against Yahoo's daily history (another vendor, other roll days) away from the rolls
Each check is OK, WARN (explained, handled, not an error in the research series) or FAIL (fix before research).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "data" / "lab" / "data_audit.json"
OUT_MD = ROOT.parent / "docs" / "DATA_AUDIT.md"
MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
TICK = {"NG": 0.001, "CL": 0.01, "GC": 0.1, "ES": 0.25, "NQ": 0.25, "YM": 1.0}
OPEN_MINUTE = {"ES": "09:30", "NQ": "09:30", "YM": "09:30", "GC": "08:30", "CL": "09:00", "NG": "09:00"}
RELEASE = {"ES": (3, "08:30"), "NQ": (3, "08:30"), "YM": (3, "08:30"), "GC": (3, "08:30"),   # jobless claims, Thursday
           "CL": (2, "10:30"), "NG": (3, "10:30")}                                            # EIA crude Wed, gas Thu
CYCLE = {"NG": 12, "CL": 12, "GC": 6, "ES": 4, "NQ": 4, "YM": 4}                              # contracts per year
EVENT_MINUTES = {"08:30", "08:31", "09:00", "09:30", "09:31", "10:00", "10:30", "10:31", "13:30", "14:00", "14:01",
                 "14:30", "16:20", "16:21", "18:00", "18:01"}


# ------------------------------------------------------------------------------------------------ helpers
def _min_of_day(idx) -> np.ndarray:
    ix = pd.DatetimeIndex(idx)
    return np.asarray(ix.hour * 60 + ix.minute)


def _epoch_min(idx) -> np.ndarray:
    """Minutes since 1970, whatever the index's unit (pandas 3 parses CSV stamps as microseconds)."""
    return np.asarray(pd.DatetimeIndex(idx).as_unit("s").asi8 // 60)


def _session(idx) -> pd.DatetimeIndex:
    return (pd.DatetimeIndex(idx) + pd.Timedelta(hours=6)).normalize()


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _is_dst(days) -> np.ndarray:
    d = pd.DatetimeIndex(days).normalize() + pd.Timedelta(hours=12)
    return np.asarray([x.dst() != pd.Timedelta(0) for x in d.tz_localize("America/New_York")], bool)


def _ex(idx, k=6) -> list[str]:
    return [str(x) for x in list(idx)[:k]]


def _closures(years) -> set:
    """Weekdays CME Globex is closed all day: New Year, Good Friday, Christmas (and the observed weekday)."""
    from dateutil.easter import easter
    out = set()
    for y in years:
        for d in (pd.Timestamp(y, 1, 1), pd.Timestamp(y, 12, 25)):
            out.add(d)
            if d.dayofweek == 5:
                out.add(d - pd.Timedelta(days=1))
            if d.dayofweek == 6:
                out.add(d + pd.Timedelta(days=1))
        out.add(pd.Timestamp(easter(y)) - pd.Timedelta(days=2))
    return out


# ------------------------------------------------------------------------------------------------ loading
def load(md, sym: str) -> tuple[pd.DataFrame, dict]:
    """(the bars as the studies read them, with the source column; what intraday.clean removed from the raw history)."""
    from . import intraday
    raw = intraday.full_history(md, sym)
    raw = raw[(raw["res"] == 1)] if "res" in raw else raw
    ix = pd.DatetimeIndex(raw.index)
    op = ix - pd.Timedelta(minutes=1)
    m = _min_of_day(op)
    t = float(intraday.universe.get(sym).tick_size)
    off = np.zeros(len(raw), bool)
    for c in ("open", "high", "low", "close"):
        a = raw[c].to_numpy(np.float64)
        off |= np.abs(a / t - np.round(a / t)) > 1e-6
    removed = {"not_whole_bar": int(((ix.second != 0) | (ix.microsecond != 0)).sum()),
               "in_daily_halt": int(((m >= 17 * 60) & (m < 18 * 60) & (np.asarray(op.dayofweek) < 5)).sum()),
               "off_tick_grid_rounded": int(off.sum()),
               "off_grid_sources": {str(k): int(v) for k, v in pd.Series(raw["src"].to_numpy()[off]).value_counts().items()}
               if "src" in raw else {}}
    df, _ = intraday.bars(md, sym, sessions=5000)
    df = df[df["res"] == 1] if "res" in df else df
    g = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"],
                      "src": df["src"] if "src" in df else "YH"})
    g.index = g.index - pd.Timedelta(minutes=1)                  # stored stamps are bar closes
    g = g[~g.index.duplicated(keep="last")].sort_index()
    return g, removed


# ------------------------------------------------------------------------------------------------ checks
def structure(g: pd.DataFrame, sym: str, removed: dict) -> dict:
    idx = g.index
    off = (idx.second != 0) | (idx.microsecond != 0)
    O, H, L, C = (g[c].to_numpy(np.float64) for c in "ohlc")
    nan = np.isnan(O) | np.isnan(H) | np.isnan(L) | np.isnan(C)
    bad = ((H < np.maximum(O, C) - 1e-9) | (L > np.minimum(O, C) + 1e-9) | (H < L - 1e-9)) & ~nan
    nonpos = (np.fmin(np.fmin(O, H), np.fmin(L, C)) <= 0) & ~nan
    t = TICK[sym]
    grid = np.zeros(len(g), bool)
    for a in (O, H, L, C):
        with np.errstate(invalid="ignore"):
            grid |= np.abs(a / t - np.round(a / t)) > 1e-6
    res = {"bars": int(len(g)), "from": str(idx[0]), "to": str(idx[-1]),
           "not_minute_aligned": int(off.sum()), "duplicates": int(idx.duplicated().sum()),
           "increasing": bool(idx.is_monotonic_increasing), "ohlc_inconsistent": int(bad.sum()),
           "ohlc_examples": _ex(idx[bad]), "nan": int(nan.sum()), "non_positive": int(nonpos.sum()),
           "off_tick_grid": int(grid.sum()), "off_grid_examples": _ex(idx[grid]),
           "zero_volume_bars": int((g["v"].to_numpy(np.float64) <= 0).sum()),
           "removed_while_loading": removed}
    fail = res["not_minute_aligned"] or res["ohlc_inconsistent"] or res["nan"] or res["non_positive"] \
        or res["off_tick_grid"] or res["duplicates"] or not res["increasing"]
    res["status"] = "FAIL" if fail else "OK"
    return res


def sessions(g: pd.DataFrame) -> dict:
    idx = g.index
    m, dow = _min_of_day(idx), np.asarray(idx.dayofweek)
    in_halt = (m >= 17 * 60) & (m < 18 * 60) & (dow < 5)
    weekend = (dow == 5) | ((dow == 6) & (m < 18 * 60)) | ((dow == 4) & (m >= 17 * 60))
    s = _session(idx)
    first = pd.Series(idx, index=s).groupby(level=0).min()
    fm = _min_of_day(pd.DatetimeIndex(first.values))
    late = first[fm != 18 * 60]
    late_min = _epoch_min(pd.DatetimeIndex(late.values)) - _epoch_min(late.index - pd.Timedelta(hours=6))
    by_year = g.groupby([g.index.year, g["src"]]).size().unstack(fill_value=0)
    res = {"bars_in_daily_halt": int(in_halt.sum()), "halt_examples": _ex(idx[in_halt]),
           "bars_on_weekend": int(weekend.sum()), "weekend_examples": _ex(idx[weekend]),
           "sessions": int(len(first)),
           "sessions_opening_late": int(len(late)),
           "sessions_opening_over_10min_late": [f"{d.date()} first bar {v}" for d, v, lm in
                                                zip(late.index, late.values, late_min) if lm > 10],
           "source_bars_by_year": {int(y): {str(k): int(v) for k, v in r.items()} for y, r in by_year.iterrows()}}
    res["status"] = "FAIL" if res["bars_in_daily_halt"] or res["bars_on_weekend"] else \
        ("WARN" if res["sessions_opening_over_10min_late"] else "OK")
    return res


def coverage(g: pd.DataFrame) -> dict:
    idx = g.index
    s = _session(idx)
    n = pd.Series(1, index=s).groupby(level=0).size()
    full = float(n.median())
    allw = pd.bdate_range(n.index.min(), n.index.max())
    missing = allw.difference(n.index)
    closed = _closures(range(n.index.min().year, n.index.max().year + 1))
    unexpected = [str(d.date()) for d in missing if d not in closed]
    t = _epoch_min(idx)
    same = np.asarray(s[1:] == s[:-1])
    gap = np.diff(t)
    big = np.flatnonzero(same & (gap > 30))
    end_ = idx[1:][big]
    start_ = idx[:-1][big]
    us = (_min_of_day(end_) >= 9 * 60 + 30) & (_min_of_day(start_) < 16 * 60) & (np.asarray(end_.normalize() == start_.normalize()))
    thin = n[n < 0.5 * full]
    res = {"sessions_per_year": {int(y): int(c) for y, c in n.groupby(n.index.year).size().items()},
           "median_bars_per_session": full,
           "weekdays_without_session": int(len(missing)), "unexpected_missing_weekdays": unexpected,
           "gaps_over_30min_in_session": int(len(big)),
           "gaps_touching_09_30_16_00": int(us.sum()),
           "gaps": [f"{idx[k]} -> {idx[k + 1]} ({gap[k]} min)" for k in big[np.argsort(-gap[big])][:12]],
           "thin_sessions": int(len(thin)),
           "thin_examples": [f"{d.date()} ({c} bars)" for d, c in list(thin.items())[:20]]}
    res["status"] = "FAIL" if len(unexpected) > 2 else ("WARN" if len(big) or unexpected else "OK")
    return res


def _offsets(g: pd.DataFrame, minute: int, dow: int | None) -> dict:
    """On each day, the minute (offset from `minute`, -5..+5) whose volume jumps most against the median of the five
    minutes before it. A clock that is right puts the mode at 0 in winter and in summer time."""
    idx = g.index
    m = _min_of_day(idx)
    sel = (m >= minute - 10) & (m <= minute + 5) & np.asarray(idx.dayofweek < 5)
    if dow is not None:
        sel &= np.asarray(idx.dayofweek == dow)
    sub = g[sel]
    piv = pd.DataFrame({"d": sub.index.normalize(), "m": _min_of_day(sub.index), "v": sub["v"].to_numpy(float)})
    vol = piv.pivot_table(index="d", columns="m", values="v", aggfunc="sum").reindex(
        columns=range(minute - 10, minute + 6)).fillna(0.0)
    V = vol.to_numpy()
    if not len(V):
        return {"days": 0}
    base = np.stack([np.median(V[:, k - 5:k], axis=1) for k in range(5, V.shape[1])], axis=1)
    jump = V[:, 5:] / np.maximum(base, 1.0)
    peak = jump.argmax(axis=1) - 5
    keep = V[:, 10] > 0
    dst = _is_dst(vol.index)
    out = {"days": int(keep.sum())}
    for name, msk in (("all", keep), ("winter_time", keep & ~dst), ("summer_time", keep & dst)):
        if msk.sum() < 10:
            out[name] = None
            continue
        cnt = pd.Series(peak[msk]).value_counts(normalize=True)
        out[name] = {"share_at_0": round(100 * float(cnt.get(0, 0.0)), 1),
                     "share_at_-1": round(100 * float(cnt.get(-1, 0.0)), 1),
                     "share_at_+1": round(100 * float(cnt.get(1, 0.0)), 1),
                     "mode_offset": int(cnt.idxmax())}
    out["median_jump_at_0"] = round(float(np.median(jump[keep, 5])), 1)
    return out


def clock(g: pd.DataFrame, sym: str) -> dict:
    op = _offsets(g, _hm(OPEN_MINUTE[sym]), None)
    dow, t = RELEASE[sym]
    rel = _offsets(g, _hm(t), dow)
    res = {"event_1": f"daily {OPEN_MINUTE[sym]}", "result_1": op,
           "event_2": f"{['Mon', 'Tue', 'Wed', 'Thu', 'Fri'][dow]} {t} release", "result_2": rel}
    modes = [r[k]["mode_offset"] for r in (op, rel) for k in ("winter_time", "summer_time") if r.get(k)]
    res["status"] = "OK" if modes and all(x == 0 for x in modes) else "FAIL"
    return res


def bad_ticks(g: pd.DataFrame, sym: str, roll_times: list) -> dict:
    t = TICK[sym]
    idx = g.index
    O, H, L, C = (g[c].to_numpy(np.float64) for c in "ohlc")
    s = _session(idx)
    rng = pd.Series(H - L).groupby(np.asarray(s)).transform("median").to_numpy()
    rng = np.maximum(rng, t)
    nb_hi = np.maximum.reduce([C[:-2], O[2:], C[1:-1], O[1:-1]])
    nb_lo = np.minimum.reduce([C[:-2], O[2:], C[1:-1], O[1:-1]])
    up, dn = H[1:-1] - nb_hi, nb_lo - L[1:-1]
    ext = np.maximum(up, dn)
    flag = (ext > 25 * rng[1:-1]) & (ext > 20 * t)
    k = np.flatnonzero(flag) + 1
    hm = np.asarray(idx.strftime("%H:%M"))
    ev = np.isin(hm, list(EVENT_MINUTES))
    em = _epoch_min(idx)
    cons = np.flatnonzero((np.diff(em) <= 5) & np.asarray(s[1:] == s[:-1])) + 1
    d = np.abs(O[cons] - C[cons - 1])
    mv = pd.Series(np.abs(np.diff(C))).groupby(np.asarray(s[1:])).transform("median").to_numpy()
    mv = np.maximum(mv[cons - 1], t)
    jk = cons[(d > 40 * mv) & (d > 30 * t)]
    rt = _epoch_min(pd.DatetimeIndex(roll_times)) if len(roll_times) else np.array([], np.int64)
    near_roll = np.array([bool(len(rt)) and np.abs(rt - em[i]).min() <= 60 for i in jk], bool)
    jk_ev = (ev[jk] | ev[jk - 1]) if len(jk) else np.zeros(0, bool)

    def desc(i):
        return f"{idx[i]} {'high' if up[i - 1] > dn[i - 1] else 'low'} {ext[i - 1] / t:.0f} ticks beyond its neighbours"
    other_sp = k[~ev[k]]
    other_j = jk[~near_roll & ~jk_ev] if len(jk) else jk
    res = {"one_minute_spikes": int(len(k)), "spikes_at_events": int(ev[k].sum()),
           "spikes_elsewhere": [desc(i) for i in other_sp[np.argsort(-ext[other_sp - 1])][:10]],
           "jumps_between_minutes": int(len(jk)), "jumps_at_rolls": int(near_roll.sum()),
           "jumps_at_events": int((jk_ev & ~near_roll).sum()) if len(jk) else 0,
           "jumps_elsewhere": [f"{idx[i - 1]} close {C[i - 1]:g} -> {idx[i]} open {O[i]:g}" for i in other_j[:10]]}
    res["status"] = "WARN" if len(other_sp) or len(other_j) else "OK"
    return res


def rolls_check(g: pd.DataFrame, sym: str) -> dict:
    from ..lab import rolls as R
    per = R.periods(sym)
    tr = R.transitions(sym)
    first = pd.DatetimeIndex([pd.Timestamp(t["first"]) for t in tr])
    years = pd.Series(1, index=first).groupby(first.year).size()
    y0, y1 = g.index[0].year + 1, g.index[-1].year - 1                     # complete years only
    off_cycle = {int(y): int(c) for y, c in years.items() if y0 <= y <= y1 and abs(int(c) - CYCLE[sym]) > 1}
    moved_to = {t["inst"] for t in tr}
    seen, flips = [str(per[0]["s"])], []
    for p in per[1:]:
        if str(p["s"]) in seen:
            flips.append(f"{p['d0']}: back to an older contract for a day")
        seen.append(str(p["s"]))
    del moved_to
    m1 = g[["o", "h", "l", "c", "v"]]
    adj, info = R.adjusted_liquid(m1, sym)
    ks = np.asarray(info["roll_pos"], int)
    A_O, A_C = adj["o"].to_numpy(np.float64), adj["c"].to_numpy(np.float64)
    resid = np.abs(A_O[ks] - A_C[ks - 1]) / TICK[sym] if len(ks) else np.array([0.0])
    kinds = np.asarray(info.get("kind", ["databento"] * len(ks)))
    jumps = np.abs(np.asarray(info["jump"])) / TICK[sym] if len(info["jump"]) else np.array([0.0])
    lag = R.lag_sessions(m1, sym)
    sw = info.get("switches", [])
    res = {"contract_moves": len(tr), "moves_per_year": {int(y): int(c) for y, c in years.items()},
           "expected_per_year": CYCLE[sym], "years_off_cycle": off_cycle, "flip_backs": flips,
           "median_jump_ticks": round(float(np.median(jumps)), 1), "largest_jump_ticks": round(float(jumps.max()), 1),
           "max_residual_at_databento_switches_ticks": round(float(resid[kinds == "databento"].max()), 3)
           if (kinds == "databento").any() else 0.0,
           "liquid_switches_from_next_contract_bars": len(sw),
           "lag_sessions_left_out": len(lag), "lag_sessions_examples": [str(d.date()) for d in lag[:12]]}
    if sw:
        res["liquid_sessions_earlier_than_databento"] = int(sum(s_["sessions_earlier"] for s_ in sw))
        res["liquid_crossed_at_window_start"] = [s_["session"] for s_ in sw if s_["crossed_at_window_start"]]
    bad = off_cycle or res["max_residual_at_databento_switches_ticks"] > 0
    res["status"] = "FAIL" if bad else ("WARN" if flips or lag else "OK")
    return res


SETTLE = {"ES": "15:59", "NQ": "15:59", "YM": "15:59", "GC": "13:29", "CL": "14:29", "NG": "14:29"}


def vendor(md, g: pd.DataFrame, sym: str) -> dict:
    """Daily log returns of our bars (session close and settlement minute) against Yahoo's daily closes, away from our
    rolls (Yahoo rolls on other days: its roll-like days outside ours are counted, not compared)."""
    from ..lab import rolls as R
    y = md.daily.get(sym) if hasattr(md, "daily") else None
    if y is None or not len(y):
        return {"status": "WARN", "note": "no Yahoo daily history loaded"}
    yc = y.set_index(pd.DatetimeIndex(pd.to_datetime(y["date"])).normalize())["close"] if "date" in y else y["close"]
    yc = yc[~yc.index.duplicated(keep="last")].astype(float)
    s = _session(g.index)
    last = g["c"].groupby(np.asarray(s)).last()
    st = g[_min_of_day(g.index) == _hm(SETTLE[sym])]["c"]
    st.index = _session(st.index)
    rt = pd.DatetimeIndex([_session([x])[0] for x in R.roll_times(sym)])
    out = {}
    for name, ours in (("session_close", last), ("settlement_minute", st)):
        df = pd.concat({"ours": np.log(ours), "yahoo": np.log(yc)}, axis=1, join="inner").dropna()
        r = df.diff().dropna()
        r = r[(r.index.to_series().diff().dt.days <= 4).to_numpy()]
        near = np.zeros(len(r), bool)
        for x in rt:
            near |= np.abs((r.index - x).days) <= 3
        dev = (r["yahoo"] - r["ours"]).abs()
        yj = dev > np.maximum(8 * dev.median(), 0.02)
        rr = r[~near & ~yj.to_numpy()]
        diff = (rr["ours"] - rr["yahoo"]).abs()
        out[name] = {"days": int(len(rr)), "correlation": round(float(rr.corr().iloc[0, 1]), 4),
                     "median_abs_diff_bp": round(float(1e4 * diff.median()), 1),
                     "days_diff_over_1pct": int((diff > 0.01).sum()),
                     "yahoo_roll_like_days_left_out": int(yj[~near].sum()),
                     "worst": [f"{d.date()} ours {100 * a:+.2f}% yahoo {100 * b:+.2f}%" for d, a, b in
                               rr.loc[diff.sort_values(ascending=False).index[:5]].itertuples()]}
    best = max(v.get("correlation", 0) for v in out.values())
    out["status"] = "OK" if best >= 0.97 else ("WARN" if best >= 0.9 else "FAIL")
    return out


# ------------------------------------------------------------------------------------------------ for research
def excluded_sessions(m1: pd.DataFrame, sym: str, thin: float = 0.5, gap_min: int = 30) -> dict[str, list]:
    """Sessions research leaves out (no trade, no P&L), by reason:
      lag   the series still holds the expiring contract after the volume moved on (rolls.lag_sessions)
      gap   a hole of more than `gap_min` minutes inside the session (source gaps, the 2025-11-28 CME outage)
      thin  fewer than `thin` x the median bars per session (holiday half days, broken days)
    m1: 1-minute bars with bar-open stamps (columns o h l c v)."""
    from ..lab import rolls as R
    if not len(m1):
        return {"lag": [], "gap": [], "thin": []}
    s = _session(m1.index)
    n = pd.Series(1, index=s).groupby(level=0).size()
    t = _epoch_min(m1.index)
    same = np.asarray(s[1:] == s[:-1])
    big = np.flatnonzero(same & (np.diff(t) > gap_min))
    gap_days = sorted(set(s[1:][big]))
    return {"lag": list(R.lag_sessions(m1, sym)), "gap": list(gap_days),
            "thin": list(n.index[n < thin * float(n.median())])}


def excluded_set(m1: pd.DataFrame, sym: str) -> set:
    ex = excluded_sessions(m1, sym)
    return set(ex["lag"]) | set(ex["gap"]) | set(ex["thin"])


# ------------------------------------------------------------------------------------------------ run
def audit_market(md, sym: str) -> dict:
    from ..lab import rolls as R
    g, removed = load(md, sym)
    res = {"structure": structure(g, sym, removed), "sessions": sessions(g), "coverage": coverage(g),
           "clock": clock(g, sym), "bad_ticks": bad_ticks(g, sym, R.roll_times(sym)), "rolls": rolls_check(g, sym),
           "vendor": vendor(md, g, sym)}
    res["status"] = "FAIL" if any(v["status"] == "FAIL" for v in res.values()) else \
        ("WARN" if any(v["status"] == "WARN" for v in res.values()) else "OK")
    return res


CHECKS = ("structure", "sessions", "coverage", "clock", "bad_ticks", "rolls", "vendor")


def to_markdown(rep: dict, notes: str = "") -> str:
    L = ["# Data audit of the research history", "",
         f"Generated {rep['generated']} by `python -m app.data.audit` (the module docstring lists every check). The bars "
         "are checked as the studies load them. OK = passes; WARN = explained and handled, not an error in the research "
         "series; FAIL = must be fixed before research.", "",
         "| Check | " + " | ".join(MARKETS) + " |", "|---|" + "---|" * len(MARKETS)]
    for chk in CHECKS:
        L.append(f"| {chk} | " + " | ".join(rep["markets"][m][chk]["status"] for m in MARKETS) + " |")
    L.append("| **market** | " + " | ".join(f"**{rep['markets'][m]['status']}**" for m in MARKETS) + " |")
    if notes:
        L += ["", notes]
    L += ["", "## Details per market", ""]
    for m in MARKETS:
        L += [f"### {m}", "", "```json", json.dumps(rep["markets"][m], indent=1, default=str), "```", ""]
    return "\n".join(L)


def main() -> None:
    from datetime import datetime, timezone
    from ..config import settings
    from .store import MarketData
    md = MarketData(settings); md.load()
    rep = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "markets": {}}
    for sym in MARKETS:
        rep["markets"][sym] = audit_market(md, sym)
        r = rep["markets"][sym]
        print(sym, r["status"], {k: v["status"] for k, v in r.items() if isinstance(v, dict)}, flush=True)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(rep, indent=1, default=str))
    notes_f = ROOT.parent / "docs" / "DATA_AUDIT_NOTES.md"
    OUT_MD.write_text(to_markdown(rep, notes_f.read_text() if notes_f.exists() else ""))
    print("written", OUT_JSON, OUT_MD)


if __name__ == "__main__":
    main()
