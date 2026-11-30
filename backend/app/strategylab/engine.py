"""Signal Lab engine: backtest an editable template on real 1-minute history and report the honest numbers.

Fills: orders are decided on the chart timeframe and filled on 1-MINUTE bars (OHLC path rule: up bar open->low->high,
down bar open->high->low; a limit fills only if price trades through it by one tick; a stop or target beyond a bar's
open fills at the open / at the target; the rest of an entry bar after a mid-bar fill is resolved worst-case: if the
stop lies in that bar it is assumed hit and targets in that bar do not count).
Two targets: `split`% of the position closes at TP1, the rest at TP2 (stop moved to the entry after TP1 if chosen);
anything open is closed at the session's last minute. TP1 may be a fixed distance in points from the fill instead.
Runner (the part left after TP1): 'target' = TP2, 'close' = no target, held to the session close behind its stop,
'trail' = the stop follows the best price since TP1 at `trail_r` x the initial risk; it moves only at the close of
each 1-minute bar (using that bar's extreme) and only in the trade's favour, so no bar sees its own future.
Costs per contract: micro contracts for ES NQ YM GC CL ($1.50 per round turn), NG full size ($4.50), plus 1 tick of
slippage on market/stop entries and on stop/time exits. R = result per contract / initial risk per contract.
Everything is computed from the data: no number is typed in.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..risk import passplan, playbook
from . import data as D, templates as TP

ET = ZoneInfo("America/New_York")
log = logging.getLogger(__name__)
HOLDOUT_SHARE = 0.3
_BASKET: dict = {"status": "idle", "items": [], "done": 0, "total": 0, "built": None}
_TRADES: dict = {}       # (market, template) -> compact trades of the default settings (filled by the basket build)
_REGIME: dict = {}       # market -> {session date: volatility regime known before the open}
_LOCK = threading.Lock()


# ---------------------------------------------------------------------- fills
def sim2(A, od: dict, i0: int, i_exp: int, i_end: int, tick: float, pv: float, fee: float, split: float, be: bool,
         slip_mult: float = 1.0, runner: str = "target", trail_r: float = 1.0, tp1_pts: float = 0.0) -> dict | None:
    O, H, L, C = A
    side, kind, px = od["side"], od["kind"], od["price"]
    stop0, tp1, tp2 = od["stop"], od["tp1"], od["tp2"]
    if runner != "target":
        tp2 = None
    frac1 = 1.0 if tp2 is None and runner == "target" else min(max(split / 100, 0.0), 1.0)
    e = eb = None
    at_open = False
    for j in range(i0, i_end + 1):
        if j > i_exp:
            return None
        if kind == "market":
            e, at_open = O[j], True
        elif kind == "stop":
            if (O[j] - px) * side >= 0:
                e, at_open = O[j], True
            elif (H[j] >= px) if side > 0 else (L[j] <= px):
                e = px
        else:
            if (O[j] - px) * side <= 0:
                e, at_open = O[j], True
            elif (L[j] <= px - tick) if side > 0 else (H[j] >= px + tick):
                e = px
        if e is not None:
            eb = j
            break
    if e is None:
        return None
    if tp1_pts > 0:                                          # TP1 a fixed distance from the actual fill
        tp1 = e + side * tp1_pts
        if tp2 is not None and (tp2 - tp1) * side <= 0:
            tp2, frac1 = None, 1.0
    risk = max(abs(e - stop0), 4 * tick)
    parts, stop, rem, t1 = [], stop0, 1.0, False
    mfe = 0.0
    best = None                                              # best price since TP1 (trailing runner)

    def close(price, why, j, share):
        nonlocal rem
        slip = ((0 if kind == "limit" else 1) + (1 if why in ("stop", "time") else 0)) * slip_mult
        r = ((price - e) * side * pv - fee - slip * tick * pv) / (risk * pv)
        parts.append((share, r, why, j))
        rem -= share

    start = eb
    if not at_open:                                          # worst case inside the fill bar
        if L[eb] <= stop <= H[eb]:
            close(stop, "stop", eb, rem)
        start = eb + 1
    j = start
    while rem > 1e-9 and j <= i_end:
        o, h, l, c = O[j], H[j], L[j], C[j]
        if (o - stop) * side <= 0:                            # gap through the stop
            close(o, "stop", j, rem)
            break
        if not t1 and (o - tp1) * side >= 0:
            close(tp1, "tp1", j, frac1)
            t1 = True
            if be:
                stop = e
        if t1 and rem > 1e-9 and tp2 is not None and (o - tp2) * side >= 0:
            close(tp2, "tp2", j, rem)
            break
        pts = [o, l, h, c] if c >= o else [o, h, l, c]
        for a, b in zip(pts[:-1], pts[1:]):
            lo_, hi_ = min(a, b), max(a, b)
            mfe = max(mfe, (hi_ - e) * side if side > 0 else (e - lo_))
            ev = []
            if lo_ <= stop <= hi_:
                ev.append((abs(stop - a), "stop"))
            if not t1 and lo_ <= tp1 <= hi_:
                ev.append((abs(tp1 - a), "tp1"))
            if tp2 is not None and lo_ <= tp2 <= hi_:
                ev.append((abs(tp2 - a), "tp2"))
            for _, w in sorted(ev):
                if rem <= 1e-9:
                    break
                if w == "stop":
                    close(stop, "stop", j, rem)
                elif w == "tp1" and not t1:
                    close(tp1, "tp1", j, frac1)
                    t1 = True
                    if be and rem > 1e-9:
                        stop = e
                        if lo_ <= stop <= hi_ and (b - a) * side < 0:   # back through break-even on the same leg
                            close(stop, "stop", j, rem)
                elif w == "tp2" and t1:
                    close(tp2, "tp2", j, rem)
            if rem <= 1e-9:
                break
        if runner == "trail" and t1 and rem > 1e-9:          # move the trailing stop at the bar's close
            ext = h if side > 0 else l
            best = ext if best is None else (max(best, ext) if side > 0 else min(best, ext))
            new = best - side * trail_r * risk
            if (new - stop) * side > 0:
                stop = new
        j += 1
    if rem > 1e-9:
        close(C[i_end], "time", i_end, rem)
    R = sum(s * r for s, r, _, _ in parts)
    return {"entry": float(e), "e_bar": int(eb), "x_bar": int(max(p[3] for p in parts)), "R": float(R), "risk_pts": float(risk),
            "tp1_hit": any(w == "tp1" for _, _, w, _ in parts), "tp2_hit": any(w == "tp2" for _, _, w, _ in parts),
            "stopped_first": parts[0][2] == "stop", "exit": parts[-1][2], "mfe_r": float(mfe / risk)}


# ---------------------------------------------------------------------- backtest
def _arrays(g):
    return {k: g[k].to_numpy(float) for k in ("o", "h", "l", "c", "rsi14", "rsi7", "ema20", "ema50", "atr", "vwap", "vwap_sd")}


def _day_ok(d, f) -> bool:
    if not (np.isfinite(d["atr"]) and d["atr"] > 0 and np.isfinite(d["sigma_pts"]) and np.isfinite(d["prev_c"])):
        return False
    vp = d["vol_pct"] if np.isfinite(d["vol_pct"]) else 0.5
    reg = "low" if vp < 1 / 3 else "high" if vp > 2 / 3 else "normal"
    if f["vol_regime"] != "any" and reg != f["vol_regime"]:
        return False
    if f["release_filter"] == "only" and not d["release"] or f["release_filter"] == "avoid" and d["release"]:
        return False
    if f["earnings_filter"] == "only" and not d["earnings"] or f["earnings_filter"] == "avoid" and d["earnings"]:
        return False
    gz = abs(d["gap_z"]) if np.isfinite(d["gap_z"]) else 0.0
    if not (f["gap_min"] <= gz <= f["gap_max"]):
        return False
    wd = d["weekday"]
    return {"all": True, "mon-thu": wd <= 3, "tue-thu": 1 <= wd <= 3, "fri": wd == 4}[f["weekdays"]]


def regime(d) -> str:
    vp = d["vol_pct"] if np.isfinite(d["vol_pct"]) else 0.5
    return "low" if vp < 1 / 3 else "high" if vp > 2 / 3 else "normal"


def generate(mk: D.Market, name: str, tf: int, p: dict, f: dict, days: list[str] | None = None, partial_today=None):
    """Orders per session: [(day, order), ...] after the day-level and trade-level filters."""
    g, pos = D.bars(mk, tf)
    A = _arrays(g)
    gen = TP.TEMPLATES[name]["gen"]
    out = []
    rows = mk.days if partial_today is None else partial_today
    for day, d in rows.iterrows():
        if days is not None and day not in days:
            continue
        if day not in pos or not _day_ok(d, f):
            continue
        P_ = pos[day]
        if partial_today is not None:
            P_ = P_[g.index[P_] < partial_today.attrs["now"]]
            if not len(P_):
                continue
        orders = gen(TP.Ctx(day, d, g, A, pos, P_, tf, pos), p)
        for od in orders:
            if f["trend_filter"] == "with" and d["trend"] != od["side"] or f["trend_filter"] == "against" and d["trend"] != -od["side"]:
                continue
            j = od["j"]
            sd = A["vwap_sd"][j]
            od["feat"] = {"vol_pct": float(d["vol_pct"]) if np.isfinite(d["vol_pct"]) else 0.5,
                          "gap_side": float(d["gap_z"] * od["side"]) if np.isfinite(d["gap_z"]) else 0.0,
                          "trend_align": float(d["trend"] * od["side"]), "ma20_side": float(d["dist_ma20"] * od["side"]) if np.isfinite(d["dist_ma20"]) else 0.0,
                          "prev_ret_side": float(d["prev_ret"] * od["side"]) if np.isfinite(d["prev_ret"]) else 0.0,
                          "release": float(bool(d["release"])), "earnings": float(bool(d["earnings"])),
                          "minute": float((od["t_start"] - d["t0"]).total_seconds() / 60), "rsi_side": float((A["rsi14"][j] - 50) * od["side"]),
                          "vwap_side": float((A["c"][j] - A["vwap"][j]) / sd * od["side"]) if sd > 0 else 0.0,
                          "risk_atr": float(abs(od["price"] - od["stop"]) / d["atr"]), "weekday": float(d["weekday"])}
            _apply_exits(od, p)
            out.append((day, od))
    return out


def _apply_exits(od: dict, p: dict) -> None:
    """Shown targets follow the exit settings: TP1 in points (from the planned entry; the simulation measures it from
    the actual fill) and no TP2 when the runner trails or is held to the close."""
    if p.get("tp1_pts", 0) > 0:
        od["tp1"] = od["price"] + od["side"] * p["tp1_pts"]
        if od["tp2"] is not None and (od["tp2"] - od["tp1"]) * od["side"] <= 0:
            od["tp2"] = None
    if p.get("runner", "target") != "target":
        od["tp2"] = None


COSTS = {"micro": None, "mini": "mini", "slippage_only": "slip", "none": "none"}


def simulate(mk: D.Market, orders, p: dict, upto=None, costs: str = "micro") -> list[dict]:
    """costs: 'micro' (the contracts traded; NG full size), 'mini' (full-size contract fees per unit of exposure),
    'slippage_only' (no commissions), 'none' (no commissions, no slippage: the market's raw result)."""
    m1 = mk.m1
    A = (m1["o"].to_numpy(float), m1["h"].to_numpy(float), m1["l"].to_numpy(float), m1["c"].to_numpy(float))
    ct = playbook.contract(mk.sym)
    tick, pv, fee = ct["tick"], ct["point_value"], ct["fee_rt"]
    slip_mult = 1.0
    if costs == "mini" and mk.sym not in playbook.FULL:
        fee = 4.50 / 10                                           # a full contract's fee per micro-sized unit of exposure
    elif costs == "slippage_only":
        fee = 0.0
    elif costs == "none":
        fee, slip_mult = 0.0, 0.0
    by_day: dict = {}
    for day, od in orders:
        by_day.setdefault(day, []).append(od)
    trades = []
    idx = m1.index
    for day, ods in by_day.items():
        d = mk.days.loc[day] if day in mk.days.index else None
        t_last = d["t1"] if d is not None else ods[0].get("t_last")
        res = []
        for od in ods:
            i0 = int(idx.searchsorted(od["t_start"]))
            i_exp = int(idx.searchsorted(od["t_expire"], side="right") - 1)
            i_end = int(idx.searchsorted(t_last, side="right") - 1)
            if upto is not None:
                i_end = min(i_end, int(idx.searchsorted(upto, side="right") - 1))
            if i0 > i_end:
                continue
            t = sim2(A, od, i0, i_exp, i_end, tick, pv, fee, p.get("split", 50), p.get("be_after_tp1", True), slip_mult,
                     p.get("runner", "target"), p.get("trail_r", 1.0), p.get("tp1_pts", 0.0))
            if t:
                res.append((od, t))
        if not res:
            continue
        res.sort(key=lambda x: (x[1]["e_bar"], x[1]["R"]))       # one trade per day: first fill (same minute: the worse)
        od, t = res[0]
        trades.append({"date": day, "side": od["side"], "kind": od["kind"], "price": od["price"], "stop": od["stop"], "tp1": od["tp1"],
                       "tp2": od["tp2"], "t_entry": str(idx[t["e_bar"]]), "t_exit": str(idx[t["x_bar"]] + pd.Timedelta(minutes=1)),
                       "minutes": int(t["x_bar"] - t["e_bar"] + 1), **t, "feat": od["feat"]})
    trades.sort(key=lambda x: x["t_entry"])
    return trades


# ---------------------------------------------------------------------- statistics
def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    z = 1.96
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (round(100 * max(0, c - h), 1), round(100 * min(1, c + h), 1))


def stats(tr: list[dict]) -> dict:
    n = len(tr)
    if n == 0:
        return {"n": 0}
    R = np.array([t["R"] for t in tr])
    k1 = sum(t["tp1_hit"] for t in tr)
    with2 = [t for t in tr if t["tp2"] is not None]
    k2 = sum(t["tp2_hit"] for t in with2)
    kp = int((R > 0).sum())
    cum = np.cumsum(R)
    dd = float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max())
    by_day = pd.Series(R, index=[t["date"] for t in tr]).groupby(level=0).sum()
    streak = cur = 0
    for r in R:
        cur = cur + 1 if r <= 0 else 0
        streak = max(streak, cur)
    sd = R.std(ddof=1) if n > 1 else 0.0
    neg = -R[R <= 0].sum()
    return {"n": n, "p_tp1": round(100 * k1 / n, 1), "p_tp1_ci": wilson(k1, n),
            "p_tp2": round(100 * k2 / len(with2), 1) if with2 else None, "p_tp2_ci": wilson(k2, len(with2)) if with2 else None,
            "p_profit": round(100 * kp / n, 1), "p_profit_ci": wilson(kp, n), "avg_r": round(float(R.mean()), 3),
            "median_r": round(float(np.median(R)), 3), "pf": round(float(R[R > 0].sum() / neg), 2) if neg > 0 else None,
            "t": round(float(R.mean() / (sd / math.sqrt(n))), 2) if sd > 0 else None, "total_r": round(float(R.sum()), 1),
            "max_dd_r": round(dd, 1), "worst_day_r": round(float(by_day.min()), 2), "max_losing_streak": int(streak),
            "avg_minutes": int(np.mean([t["minutes"] for t in tr]))}


def badge(full: dict, ho: dict) -> dict:
    if not full.get("n") or full["n"] < 30:
        return {"level": "insufficient", "text": "Fewer than 30 trades: no conclusion possible."}
    if (full.get("avg_r") or 0) <= 0 or (ho.get("avg_r") or 0) <= 0:
        return {"level": "none", "text": "No edge: the average trade loses after costs in the full sample or in the later (held-out) part."}
    if (full.get("t") or 0) < 2:
        return {"level": "weak", "text": "Positive in both parts but not statistically significant (t < 2): could be luck."}
    if (full.get("t") or 0) < 3 or (ho.get("pf") or 0) < 1.1:
        return {"level": "promising", "text": "t >= 2 and positive later. If you tried many settings, luck alone often reaches t 2-3: "
                                              "treat as unproven until it holds forward."}
    return {"level": "strong", "text": "t >= 3 and profitable later. Still a backtest: confirm forward with small size."}


def breakdown(tr: list[dict], key) -> list[dict]:
    groups: dict = {}
    for t in tr:
        groups.setdefault(key(t), []).append(t)
    out = []
    for k, v in sorted(groups.items(), key=lambda kv: str(kv[0])):
        s = stats(v)
        out.append({"group": k, "n": s["n"], "p_tp1": s.get("p_tp1"), "avg_r": s.get("avg_r"), "pf": s.get("pf")})
    return out


def equity(tr: list[dict], points: int = 120) -> list:
    if not tr:
        return []
    cum = np.cumsum([t["R"] for t in tr])
    ix = np.unique(np.linspace(0, len(cum) - 1, min(points, len(cum))).astype(int))
    return [[tr[i]["date"], round(float(cum[i]), 2)] for i in ix]


# ---------------------------------------------------------------------- machine learning (walk-forward probability of a profitable trade)
FEATS = ["vol_pct", "gap_side", "trend_align", "ma20_side", "prev_ret_side", "release", "earnings", "minute", "rsi_side", "vwap_side",
         "risk_atr", "weekday"]


def _model():
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=500))


def ml_panel(tr: list[dict], min_prob: float, today: list[dict] | None = None) -> dict:
    """Walk-forward logistic model of P(trade is profitable), trained only on earlier years."""
    import warnings
    warnings.filterwarnings("ignore", module="sklearn")
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    if len(tr) < 150:
        return {"available": False, "why": "Needs at least 150 trades to train and test a model."}
    from sklearn.metrics import brier_score_loss, roc_auc_score
    X = np.array([[t["feat"][k] for k in FEATS] for t in tr], float)
    y = np.array([t["R"] > 0 for t in tr], int)
    yr = np.array([t["date"][:4] for t in tr])
    p = np.full(len(tr), np.nan)
    years = sorted(set(yr))
    for k, Y in enumerate(years):
        tr_m = yr < Y
        if tr_m.sum() < 150 or len(set(y[tr_m])) < 2:
            continue
        mdl = _model().fit(X[tr_m], y[tr_m])
        p[yr == Y] = mdl.predict_proba(X[yr == Y])[:, 1]
    oos = np.isfinite(p)
    if oos.sum() < 50 or len(set(y[oos])) < 2:
        return {"available": False, "why": "Not enough out-of-sample trades (models are trained on earlier years only)."}
    auc = float(roc_auc_score(y[oos], p[oos]))
    brier = float(brier_score_loss(y[oos], p[oos]))
    base = float(y[oos].mean())
    bins = np.clip((p[oos] * 5).astype(int), 0, 4)
    calib = [{"pred": f"{20 * b}-{20 * b + 20}%", "n": int((bins == b).sum()),
              "actual_pct": round(100 * float(y[oos][bins == b].mean()), 1) if (bins == b).any() else None} for b in range(5)]
    oos_tr = [t for t, ok in zip(tr, oos) if ok]
    filt = [t for t, ok, pp in zip(tr, oos, p) if ok and pp >= min_prob] if min_prob > 0 else []
    out = {"available": True, "oos_trades": int(oos.sum()), "auc": round(auc, 3), "brier": round(brier, 4), "base_rate": round(100 * base, 1),
           "brier_baseline": round(base * (1 - base), 4), "calibration": calib, "oos_all": stats(oos_tr),
           "oos_filtered": stats(filt) if min_prob > 0 else None, "min_prob": min_prob,
           "verdict": ("The model ranks trades better than chance (AUC > 0.55)." if auc > 0.55 else
                       "The model barely separates winners from losers (AUC <= 0.55): treat its probability as a weak hint.")}
    if today:
        mdl = _model().fit(X, y)
        out["today"] = [round(100 * float(mdl.predict_proba(np.array([[o["feat"][k] for k in FEATS]], float))[0, 1]), 1) for o in today]
    return out


# ---------------------------------------------------------------------- prop replay from the strategy's real trades
def prop_empirical(tr: list[dict], days: list[str], firm: str, plan: str, horizon: int = 60, paths: int = 2000, seed: int = 11) -> dict:
    r = firm_rules(firm, plan)
    by = {d: [] for d in days}
    for t in tr:
        if t["date"] in by:
            by[t["date"]].append(t["R"])
    pool = list(by.values())
    if not pool or not any(pool):
        return {"available": False}
    rng = np.random.default_rng(seed)
    picks = rng.integers(len(pool), size=(paths, horizon))
    rows = []
    for rp in passplan.RISK_PCTS:
        risk = rp / 100 * r.max_dd
        start, dd = float(r.size), float(r.max_dd)
        res = {"pass": 0, "fail": 0, "days": []}
        for k in range(paths):
            bal, thr, peak, best, n_days = start, start - dd, start, -1e18, 0
            out = None
            for i, di in enumerate(picks[k]):
                today = 0.0
                for x in pool[di]:
                    if r.dll and today <= -r.dll or bal - start >= r.target:
                        break
                    bal += x * risk
                    today += x * risk
                    if r.mode == "trailing_intraday":
                        peak = max(peak, bal)
                        thr = max(thr, min(peak - dd, start))
                    if bal <= thr:
                        out = "fail"
                        break
                if out:
                    break
                if pool[di]:
                    n_days += 1
                    best = max(best, today)
                if r.mode == "trailing_eod":
                    peak = max(peak, bal)
                    thr = min(max(thr, peak - dd), start)
                profit = bal - start
                cons = not r.consistency or profit <= 0 or best <= r.consistency / 100 * profit
                if profit >= r.target and n_days >= r.min_days and cons:
                    out = "pass"
                    res["days"].append(i + 1)
                    break
            if out:
                res[out] += 1
        rows.append({"risk_pct": rp, "risk_usd": round(risk), "pass_pct": round(100 * res["pass"] / paths, 1),
                     "fail_pct": round(100 * res["fail"] / paths, 1), "median_days": float(np.median(res["days"])) if res["days"] else None})
    best = max(rows, key=lambda x: (x["pass_pct"], -x["fail_pct"]))
    return {"available": True, "firm": r.name, "horizon_days": horizon, "rows": rows, "recommended": best,
            "basis": f"{len(days)} sessions of the strategy's real trades (random days with replacement)"}


# ---------------------------------------------------------------------- today
def today_context(mk: D.Market, now: datetime):
    """A context row for the current (possibly unfinished) session, built only from data available now."""
    day = now.strftime("%Y-%m-%d")
    m1 = mk.m1
    a, b = (D._minutes(x) for x in D.RTH[mk.sym])
    t0 = pd.Timestamp(f"{day}") + pd.Timedelta(minutes=a)
    if day in mk.days.index or pd.Timestamp(now.replace(tzinfo=None)) < t0 or t0 not in m1.index:
        return None
    hist = mk.days[mk.days.index < day]
    if len(hist) < 60:
        return None
    last = hist.iloc[-1]
    c = hist["c"]
    r = np.log(c).diff()
    sd = float(r.tail(20).std())
    row = {"o": float(m1.loc[t0, "o"]), "prev_c": float(last["c"]), "prev_h": float(last["h"]), "prev_l": float(last["l"]),
           "t0": t0, "t1": pd.Timestamp(f"{day}") + pd.Timedelta(minutes=b - 1), "sd": sd, "sigma_pts": sd * float(last["c"]),
           "atr": float((hist["h"] - hist["l"]).tail(20).mean()), "ma20": float(c.tail(20).mean()), "ma50": float(c.tail(50).mean())}
    vols = r.rolling(20).std().dropna()
    row["vol_pct"] = float((vols.tail(251)[:-1] < sd).mean()) if len(vols) > 60 else 0.5
    row["trend"] = 1 if row["prev_c"] > row["ma20"] > row["ma50"] else -1 if row["prev_c"] < row["ma20"] < row["ma50"] else 0
    row["dist_ma20"] = (row["prev_c"] - row["ma20"]) / row["sigma_pts"]
    row["prev_ret"] = float(r.iloc[-1]) / sd if sd > 0 else 0.0
    row["gap"] = row["o"] - row["prev_c"]
    row["gap_z"] = row["gap"] / row["sigma_pts"]
    on = m1.loc[last["t1"] + pd.Timedelta(minutes=1):t0 - pd.Timedelta(minutes=1)]
    row["on_h"], row["on_l"] = (float(on["h"].max()), float(on["l"].min())) if len(on) else (np.nan, np.nan)
    rel, rel_t = False, ""
    for t in D.RELEASE_MINUTES[mk.sym]:
        T = pd.Timestamp(f"{day} {t}")
        if T in m1.index and T <= pd.Timestamp(now.replace(tzinfo=None)):
            past = m1["v"][(m1.index.hour == T.hour) & (m1.index.minute == T.minute) & (m1.index < T)].tail(20)
            if len(past) >= 10 and m1.loc[T, "v"] >= 4 * past.median():
                rel, rel_t = True, ",".join(x for x in (rel_t, t) if x)
    row.update(release=rel, release_time=rel_t, weekday=t0.dayofweek)
    q_end = (t0 - pd.offsets.QuarterBegin(startingMonth=1)).normalize() - pd.Timedelta(days=1)
    row["earnings"] = 10 <= (t0.normalize() - q_end).days <= 40
    df = pd.DataFrame([row], index=[day])
    df.attrs["now"] = pd.Timestamp(now.replace(tzinfo=None)).floor("min")
    return df


def today_setup(mk: D.Market, name: str, tf: int, p: dict, f: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(ET)
    if getattr(mk, "md", None) is not None:
        D.refresh_recent(mk)
    ctx = today_context(mk, now)
    if ctx is None:
        return {"status": "no_session", "text": "No regular session in progress for this market right now."}
    d = ctx.iloc[0]
    if not _day_ok(d, f):
        return {"status": "filtered", "text": "Today's conditions are excluded by your filters.", "context": _ctx_view(d)}
    mk.tf_cache.pop(tf, None)                                    # rebuild the chart bars so they include today
    orders = generate(mk, name, tf, p, f, partial_today=ctx)
    if not orders:
        return {"status": "waiting", "text": "No setup yet today under these rules.", "context": _ctx_view(d)}
    upto = ctx.attrs["now"]
    ods = [od for _, od in orders]
    for od in ods:
        od["t_last"] = d["t1"]
    tr = simulate(mk, orders, p, upto=upto)
    st = []
    ct = playbook.contract(mk.sym)
    for od in ods:
        risk_pts = abs(od["price"] - od["stop"])
        st.append({"side": "LONG" if od["side"] > 0 else "SHORT", "order": od["kind"], "entry": od["price"], "stop": od["stop"],
                   "tp1": od["tp1"], "tp2": od["tp2"], "live_from": str(od["t_start"]), "expires": str(od["t_expire"]),
                   "risk_pts": risk_pts, "risk_per_contract": round(risk_pts * ct["point_value"], 2), "feat": od["feat"]})
    if tr:
        t = tr[0]
        status = "closed" if t["x_bar"] < int(mk.m1.index.searchsorted(upto)) - 1 and t["exit"] != "time" else "active"
        return {"status": status, "orders": st, "trade": {k: t[k] for k in ("t_entry", "entry", "R", "tp1_hit", "tp2_hit", "exit")},
                "context": _ctx_view(d)}
    expired = all(pd.Timestamp(od["t_expire"]) < upto for od in ods)
    return {"status": "expired" if expired else "pending", "orders": st, "context": _ctx_view(d)}


def _ctx_view(d) -> dict:
    return {"gap_z": round(float(d["gap_z"]), 2), "vol_regime": regime(d), "trend": int(d["trend"]), "release": bool(d["release"]),
            "release_time": d.get("release_time", ""), "earnings_window": bool(d["earnings"]), "atr": round(float(d["atr"]), 4)}


# ---------------------------------------------------------------------- one full run
def run(md, sym: str, name: str, tf: int | None = None, params: dict | None = None, filters: dict | None = None,
        firm: str = "topstep", plan: str = "50K", mk: D.Market | None = None, with_today: bool = True, keep: dict | None = None) -> dict:
    if name not in TP.TEMPLATES:
        raise ValueError(f"Unknown strategy {name}")
    tf = int(tf or TP.TEMPLATES[name]["tf"])
    if tf not in D.TIMEFRAMES:
        raise ValueError(f"Timeframe must be one of {D.TIMEFRAMES}")
    p, f = TP.clean_params(name, params), TP.clean_filters(filters)
    mk = mk or D.market(md, sym)
    orders = generate(mk, name, tf, p, f)
    tr = simulate(mk, orders, p)
    gross = simulate(mk, orders, p, costs="none")
    slip_only = simulate(mk, orders, p, costs="slippage_only")
    if keep is not None:                                         # compact trades for the portfolio backtest
        ct = playbook.contract(sym)
        g_by = {t["date"]: t["R"] for t in gross}
        keep[(sym, name)] = [{"d": t["date"], "R": t["R"], "Rg": g_by.get(t["date"], t["R"]), "usd": t["risk_pts"] * ct["point_value"],
                              "t": t["t_entry"]} for t in tr]
    days = list(mk.days.index[mk.days.index >= (mk.days.index[60] if len(mk.days) > 60 else mk.days.index[0])])
    cut = days[int(len(days) * (1 - HOLDOUT_SHARE))] if days else None
    a, b = [t for t in tr if t["date"] < cut], [t for t in tr if t["date"] >= cut]
    full, ho = stats(tr), stats(b)
    today = today_setup(mk, name, tf, p, f) if with_today else None
    today_orders = today.get("orders") if today else None
    ml = ml_panel(tr, f["ml_min_prob"], today_orders)
    like = None
    if today and today.get("context"):
        cx = today["context"]
        sel = [t for t in tr if regime(mk.days.loc[t["date"]]) == cx["vol_regime"] and int(mk.days.loc[t["date"], "trend"]) == cx["trend"]
               and bool(mk.days.loc[t["date"], "release"]) == cx["release"]]
        like = {"rule": f"{cx['vol_regime']} volatility, daily trend {cx['trend']:+d}, release day {'yes' if cx['release'] else 'no'}", **stats(sel)}
    prop_trades = tr if f["ml_min_prob"] <= 0 else [t for t, keep in zip(tr, _ml_keep(tr, f["ml_min_prob"])) if keep]
    prop = prop_empirical([t for t in prop_trades if t["date"] >= cut], [d for d in days if d >= cut], firm, plan)
    return {"market": sym, "strategy": name, "label": TP.TEMPLATES[name]["label"], "timeframe": tf, "params": p, "filters": f,
            "contract": playbook.contract(sym), "data": {"source": mk.src, "from": days[0] if days else None, "to": days[-1] if days else None,
                                                         "sessions": len(days), "holdout_from": cut},
            "summary": full, "train": stats(a), "holdout": ho, "badge": badge(full, ho),
            "costs": _cost_view(tr, gross, slip_only, playbook.contract(sym)),
            "by_year": breakdown(tr, lambda t: t["date"][:4]),
            "by_regime": breakdown(tr, lambda t: regime(mk.days.loc[t["date"]])),
            "by_trend": breakdown(tr, lambda t: {1: "with trend", -1: "against trend", 0: "no trend"}[int(t["feat"]["trend_align"])]),
            "by_release": breakdown(tr, lambda t: "release day" if t["feat"]["release"] else "no release"),
            "by_side": breakdown(tr, lambda t: "long" if t["side"] > 0 else "short"),
            "days_like_today": like, "equity": equity(tr), "ml": ml, "prop": prop, "today": today,
            "recent": [{k: t[k] for k in ("date", "side", "t_entry", "entry", "stop", "tp1", "tp2", "exit", "R", "tp1_hit", "tp2_hit")} for t in tr[-15:]],
            "notes": ["Hypothetical results from historical data; trading futures involves substantial risk of loss.",
                      "Every setting you try is another test: with many tries, some will look good by luck. Prefer settings "
                      "that also hold in the held-out (later) part and across regimes."]}


def _cost_view(net: list[dict], gross: list[dict], slip: list[dict], ct: dict) -> dict:
    """The same trades before costs, with slippage only, and with full costs (what the account really gets)."""
    g, s_, n = stats(gross), stats(slip), stats(net)
    risk_usd = float(np.mean([t["risk_pts"] * ct["point_value"] for t in net])) if net else None
    per_r = round((g.get("avg_r") or 0) - (n.get("avg_r") or 0), 3) if n.get("n") else None
    usd = lambda trs: float(np.mean([t["R"] * t["risk_pts"] * ct["point_value"] for t in trs])) if trs else 0.0
    per_usd = usd(gross) - usd(net) if net and gross else None   # each trade's own dollars, per contract
    return {"gross": {k: g.get(k) for k in ("avg_r", "t", "pf", "p_profit")}, "slippage_only": {k: s_.get(k) for k in ("avg_r", "pf")},
            "net": {k: n.get(k) for k in ("avg_r", "t", "pf", "p_profit")}, "cost_per_trade_r": per_r,
            "avg_risk_usd": round(risk_usd, 2) if risk_usd else None,
            "cost_per_trade_usd": round(per_usd, 2) if per_usd is not None else None,
            "assumed": f"{ct['name']}: ${ct['fee_rt']:.2f} fees per round turn + 1 tick slippage on market/stop entries and on stop/time exits"}


def _ml_keep(tr: list[dict], min_prob: float) -> list[bool]:
    """Walk-forward keep flags for the ML filter (trades in years without a model are dropped)."""
    if len(tr) < 150:
        return [False] * len(tr)
    X = np.array([[t["feat"][k] for k in FEATS] for t in tr], float)
    y = np.array([t["R"] > 0 for t in tr], int)
    yr = np.array([t["date"][:4] for t in tr])
    keep = np.zeros(len(tr), bool)
    for Y in sorted(set(yr)):
        m = yr < Y
        if m.sum() < 150 or len(set(y[m])) < 2:
            continue
        keep[yr == Y] = _model().fit(X[m], y[m]).predict_proba(X[yr == Y])[:, 1] >= min_prob
    return list(keep)


# ---------------------------------------------------------------------- exit optimisation (training part only)
def optimise(md, sym: str, name: str, tf: int | None = None, params: dict | None = None, filters: dict | None = None,
             mk: D.Market | None = None) -> dict:
    tf = int(tf or TP.TEMPLATES[name]["tf"])
    p0, f = TP.clean_params(name, params), TP.clean_filters(filters)
    mk = mk or D.market(md, sym)
    keys = {x["key"] for x in TP.TEMPLATES[name]["params"]}
    stop_key = next((k for k in ("stop_buffer", "stop_atr", "stop_gap") if k in keys), None)
    grid_stop = [p0[stop_key] * m for m in (0.5, 1.0, 2.0)] if stop_key else [None]
    grid_tp1 = [0.75, 1.0, 1.5] if "tp1_r" in keys else [None]
    # what happens to the rest after TP1: one target only, TP2 at 2R, a 1R trailing stop, or held to the close
    grid_exit = ([{"tp2_r": 0.0, "runner": "target"}, {"tp2_r": 2.0, "runner": "target"}] if "tp2_r" in keys else [{"runner": "target"}]) \
        + [{"runner": "trail", "trail_r": 1.0}, {"runner": "close"}]
    days = list(mk.days.index[60:])
    cut = days[int(len(days) * (1 - HOLDOUT_SHARE))]
    rows = []
    for s_, t1, ex in [(a, b, c) for a in grid_stop for b in grid_tp1 for c in grid_exit]:
        p = dict(p0)
        if s_ is not None:
            p[stop_key] = s_
        if t1 is not None:
            p["tp1_r"] = t1
        p.update(ex)
        tr = simulate(mk, generate(mk, name, tf, p, f), p)
        a = [t for t in tr if t["date"] < cut]
        b = [t for t in tr if t["date"] >= cut]
        shown = [k for k in (stop_key, "tp1_r", "tp2_r", "runner", "trail_r") if k and k in p and (k != "trail_r" or p["runner"] == "trail")]
        rows.append({"params": {k: p[k] for k in shown}, "train": stats(a), "holdout": stats(b)})
    ok = [r for r in rows if r["train"].get("n", 0) >= 40]
    best = max(ok, key=lambda r: r["train"]["avg_r"]) if ok else None
    same = lambda a, b: a == b if isinstance(a, str) or isinstance(b, str) else abs(float(a) - float(b)) < 1e-9
    cur = next((r for r in rows if all(same(r["params"][k], p0[k]) for k in r["params"])), None)
    return {"market": sym, "strategy": name, "timeframe": tf, "combos_tested": len(rows), "holdout_from": cut,
            "chosen_on_training": best, "your_setting": cur,
            "table": sorted(rows, key=lambda r: -(r["train"].get("avg_r") or -9))[:10],
            "note": f"{len(rows)} combinations were tried on the training part only (before {cut}); the held-out column shows how the "
                    "chosen one did afterwards. A large drop means the improvement was mostly fitting noise."}


# ---------------------------------------------------------------------- today's basket (default settings, every market)
def basket(md, refresh: bool = False) -> dict:
    with _LOCK:
        stale = _BASKET["built"] is None or time.time() - _BASKET["built"] > 300
        if (refresh or stale) and _BASKET["status"] != "building":
            _BASKET.update(status="building", done=0, total=len(D.MARKETS) * len(TP.TEMPLATES))
            threading.Thread(target=_build_basket, args=(md,), daemon=True).start()
        return {k: _BASKET[k] for k in ("status", "items", "done", "total", "built")}


def _build_basket(md, retries: int = 3, pause: float = 20.0) -> None:
    items = []
    for sym in D.MARKETS:
        mk, err = None, None
        for attempt in range(retries):                       # the daily data update may be rewriting this market's files
            try:
                mk = D.market(md, sym)
                break
            except Exception as e:  # noqa: BLE001
                err = e
                log.warning("Signal basket: %s data failed to load (attempt %d/%d): %s", sym, attempt + 1, retries, e)
                if attempt + 1 < retries:
                    time.sleep(pause)
        if mk is None:
            items += [{"market": sym, "strategy": name, "error": f"market data failed to load: {err}"} for name in TP.TEMPLATES]
            _BASKET["done"] += len(TP.TEMPLATES)
            continue
        _REGIME[sym] = {d: regime(mk.days.loc[d]) for d in mk.days.index[60:]}
        for name in TP.TEMPLATES:
            try:
                r = run(md, sym, name, mk=mk, keep=_TRADES)
                td = r.get("today") or {}
                items.append({"market": sym, "strategy": name, "label": r["label"], "timeframe": r["timeframe"], "badge": r["badge"],
                              "summary": {k: r["summary"].get(k) for k in ("n", "p_tp1", "p_tp1_ci", "p_profit", "avg_r", "pf", "t")},
                              "holdout_avg_r": r["holdout"].get("avg_r"), "today": {k: td.get(k) for k in ("status", "orders", "trade", "text")},
                              "ml_today": (r["ml"].get("today") if r["ml"].get("available") else None)})
            except Exception as e:  # noqa: BLE001
                items.append({"market": sym, "strategy": name, "error": str(e)})
            _BASKET["done"] += 1
    _BASKET.update(items=items, status="ready", built=time.time())


# ---------------------------------------------------------------------- gap fill probabilities
GAP_BUCKETS = [(0.0, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 99.0)]


def gap_stats(mk: D.Market, now: datetime | None = None) -> dict:
    """How often the session's opening gap was filled (price trades back to the prior close), by size and direction,
    by 10:30 / 12:00 / the close, measured on every session in the history (futures regular session vs prior close;
    for ES/NQ/YM this tracks the cash-index gap closely)."""
    m1 = mk.m1
    rows = []
    for day, d in mk.days.iterrows():
        if not (np.isfinite(d["gap_z"]) and np.isfinite(d["prev_c"])) or d["gap"] == 0:
            continue
        w = m1.loc[d["t0"]:d["t1"]]
        if not len(w):
            continue
        up = d["gap"] > 0
        hit = (w["l"] <= d["prev_c"]) if up else (w["h"] >= d["prev_c"])
        t_fill = w.index[hit.to_numpy().argmax()] if hit.any() else None
        rows.append({"date": day, "up": up, "z": abs(float(d["gap_z"])), "fill": t_fill,
                     "mins": (t_fill - d["t0"]).total_seconds() / 60 if t_fill is not None else None})
    df = pd.DataFrame(rows)
    out = []
    for lo, hi in GAP_BUCKETS:
        for up in (True, False):
            s = df[(df["z"] >= lo) & (df["z"] < hi) & (df["up"] == up)]
            n = len(s)
            if not n:
                continue
            def by(clock):
                k = int(sum(1 for f, dd in zip(s["fill"], s["date"]) if f is not None and f <= pd.Timestamp(f"{dd} {clock}")))
                return {"pct": round(100 * k / n, 1), "ci": wilson(k, n)}
            k_all = int(s["fill"].notna().sum())
            out.append({"bucket": f"{lo:g}-{hi:g}" if hi < 99 else f"{lo:g}+", "direction": "gap up" if up else "gap down", "n": n,
                        "by_1030": by("10:30"), "by_1200": by("12:00"),
                        "by_close": {"pct": round(100 * k_all / n, 1), "ci": wilson(k_all, n)},
                        "median_minutes": float(s["mins"].median()) if k_all else None})
    today = None
    ctx = today_context(mk, now or datetime.now(ET))
    if ctx is not None:
        d = ctx.iloc[0]
        z = abs(float(d["gap_z"]))
        b = next((f"{lo:g}-{hi:g}" if hi < 99 else f"{lo:g}+" for lo, hi in GAP_BUCKETS if lo <= z < hi), None)
        row = next((r for r in out if r["bucket"] == b and r["direction"] == ("gap up" if d["gap"] > 0 else "gap down")), None)
        today = {"gap_pts": round(float(d["gap"]), 4), "gap_sigma": round(float(d["gap_z"]), 2), "prior_close": float(d["prev_c"]),
                 "open": float(d["o"]), "bucket": b, "history": row}
    return {"market": mk.sym, "sessions": int(len(df)), "from": df["date"].min() if len(df) else None, "to": df["date"].max() if len(df) else None,
            "table": out, "today": today}


# ---------------------------------------------------------------------- portfolio of strategies
PF_RULES = {
    "wf_positive": "Each year, the strategies whose earlier trades averaged above 0R after costs (at least 50 trades)",
    "wf_t1": "Each year, the strategies with earlier t >= 1 (at least 50 trades)",
    "wf_regime": "Each year, strategy x volatility-regime cells that averaged above 0R before (at least 30 trades); "
                 "each trades only on days of its regime",
    "wf_top5": "Each year, the 5 strategies with the highest earlier t (t > 0, at least 50 trades)",
    "all": "Every strategy on every market, every year (no selection)",
    "custom": "Your own list, every year. If you picked it from the full-history scoreboard, it is NOT out of sample",
}
PF_LABELS = {"wf_positive": "Walk-forward: average > 0 so far", "wf_t1": "Walk-forward: t >= 1 so far",
             "wf_regime": "Walk-forward: strategy x volatility regime", "wf_top5": "Walk-forward: top 5 by t so far",
             "all": "All 48, no selection", "custom": "Pick your own"}
PF_FIRST_YEAR = 2021                    # years before this only feed the selection


def _t(x) -> float | None:
    x = np.asarray(x, float)
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))) if len(x) > 2 and x.std() > 0 else None


def _pf_prior(key, before, rg=None):
    R = [t["R"] for t in _TRADES[key] if t["d"] < before and (rg is None or _REGIME.get(key[0], {}).get(t["d"]) == rg)]
    return len(R), (float(np.mean(R)) if R else 0.0), _t(R)


def _pf_select(rule: str, start: str, custom: list | None) -> list:
    keys = sorted(_TRADES)
    if rule == "all":
        return [(k, None) for k in keys]
    if rule == "custom":
        return [(k, None) for k in keys if f"{k[0]}:{k[1]}" in set(custom or [])]
    out = []
    if rule in ("wf_positive", "wf_t1"):
        for k in keys:
            n, a, t = _pf_prior(k, start)
            if n >= 50 and (a > 0 if rule == "wf_positive" else (t or -9) >= 1):
                out.append((k, None))
    elif rule == "wf_regime":
        for k in keys:
            for rg in ("low", "normal", "high"):
                n, a, _ = _pf_prior(k, start, rg)
                if n >= 30 and a > 0:
                    out.append((k, rg))
    elif rule == "wf_top5":
        sc = [((_pf_prior(k, start)), k) for k in keys]
        sc = [(t, k) for (n, a, t), k in sc if n >= 50 and t is not None and t > 0]
        out = [(k, None) for _, k in sorted(sc, reverse=True)[:5]]
    return out


def _pf_metrics(trades: list[dict], days: list[str], key: str = "R") -> dict:
    if not trades:
        return {"n": 0}
    by: dict = {}
    for t in trades:
        by[t["d"]] = by.get(t["d"], 0.0) + t[key]
    daily = np.array([by.get(d, 0.0) for d in days])
    active = np.array([by[d] for d in days if d in by])
    cum = np.cumsum(daily)
    R = np.array([t[key] for t in trades])
    sd = daily.std(ddof=1)
    return {"n": int(len(R)), "avg_r": round(float(R.mean()), 3), "t_trade": round(_t(R) or 0, 2), "per_day_r": round(float(daily.mean()), 3),
            "t_daily": round(float(daily.mean() / (sd / math.sqrt(len(daily)))), 2) if sd > 0 else None,
            "sharpe": round(float(daily.mean() / sd * math.sqrt(252)), 2) if sd > 0 else None,
            "p_day_up": round(100 * float((active > 0).mean()), 1) if len(active) else None,
            "max_dd_r": round(float((np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max()), 1), "total_r": round(float(daily.sum()), 1),
            "trades_per_day": round(len(R) / max(len(active), 1), 1)}


def portfolio(md, rule: str = "wf_positive", custom: list | None = None, firm: str = "topstep", plan: str = "50K") -> dict:
    """The default-setting strategies combined as one portfolio. Members are chosen each calendar year from earlier
    trades only (walk-forward), so every year shown from PF_FIRST_YEAR on is out of sample. Each trade risks the same
    1R unit; a portfolio day is the sum of its trades."""
    if rule not in PF_RULES:
        raise ValueError(f"Unknown portfolio rule {rule}")
    b = basket(md)
    if b["status"] != "ready" or not _TRADES:
        return {"status": "building", "done": b["done"], "total": b["total"]}
    days = sorted(set().union(*[set(v) for v in _REGIME.values()]))
    y_last = int(days[-1][:4])
    periods = [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(PF_FIRST_YEAR, y_last + 1)]
    oos = [d for d in days if d >= periods[0][0]]
    trades, by_year = [], []
    for start, end in periods:
        sel = _pf_select(rule, start, custom)
        tr = [{**t, "m": f"{k[0]}:{k[1]}"} for k, rg in sel for t in _TRADES[k]
              if start <= t["d"] < end and (rg is None or _REGIME.get(k[0], {}).get(t["d"]) == rg)]
        trades += tr
        m = _pf_metrics(tr, [d for d in oos if start <= d < end])
        by_year.append({"year": start[:4], "members": len(sel), "n": m.get("n", 0), "avg_r": m.get("avg_r"), "total_r": m.get("total_r")})
    trades.sort(key=lambda t: (t["d"], t["t"]))
    net, gross = _pf_metrics(trades, oos), _pf_metrics(trades, oos, "Rg")
    last = oos[int(len(oos) * 0.7)] if oos else None                 # the most recent 30% of the out-of-sample days
    late = _pf_metrics([t for t in trades if t["d"] >= last], [d for d in oos if d >= last]) if last else {"n": 0}
    # prop replay over the out-of-sample days: (a) risk per trade split by the average trades per day, (b) contracts
    per_day = max(net.get("trades_per_day") or 1, 1)
    pr_r = prop_empirical([{"date": t["d"], "R": t["R"] / per_day} for t in trades], oos, firm, plan) if trades else {"available": False}
    rules = firm_rules(firm, plan)
    unit = passplan.RISK_PCTS[0] / 100 * rules.max_dd                # dollars of the first risk row: row k = k contracts
    pr_c = prop_empirical([{"date": t["d"], "R": t["R"] * t["usd"] / unit} for t in trades], oos, firm, plan) if trades else {"available": False}
    contracts = [{"contracts": round(r["risk_pct"] / passplan.RISK_PCTS[0]), **{k: r[k] for k in ("pass_pct", "fail_pct", "median_days")}}
                 for r in pr_c.get("rows", []) if round(r["risk_pct"] / passplan.RISK_PCTS[0]) <= 5]
    daily_usd = {}
    for t in trades:
        daily_usd[t["d"]] = daily_usd.get(t["d"], 0.0) + t["R"] * t["usd"]
    eq, cum = [], 0.0
    by: dict = {}
    for t in trades:
        by[t["d"]] = by.get(t["d"], 0.0) + t["R"]
    step = max(1, len(oos) // 160)
    for i, d in enumerate(oos):
        cum += by.get(d, 0.0)
        if i % step == 0 or i == len(oos) - 1:
            eq.append([d, round(cum, 2)])
    now_sel = _pf_select(rule, "9999-12-31", custom)
    today = {(it["market"], it["strategy"]): it for it in b["items"] if "error" not in it}
    current = []
    for k, rg in now_sel:
        n, a, t = _pf_prior(k, "9999-12-31", rg)
        it = today.get(k, {})
        current.append({"market": k[0], "strategy": k[1], "label": it.get("label", k[1]), "regime": rg, "n": n, "avg_r": round(a, 3),
                        "t": round(t, 2) if t is not None else None, "today": it.get("today")})
    pos_late = (late.get("avg_r") or 0) > 0
    t_d = net.get("t_daily") or 0
    if not net.get("n"):
        verdict = {"level": "insufficient", "text": "No trades under this rule."}
    elif (net.get("avg_r") or 0) <= 0 or not pos_late:
        verdict = {"level": "none", "text": "No edge: the portfolio loses after costs out of sample (all years from "
                                            f"{PF_FIRST_YEAR}, or the most recent 30% of them)."}
    elif t_d < 2:
        verdict = {"level": "weak", "text": "Positive out of sample but t < 2: could be luck."}
    elif t_d < 3:
        verdict = {"level": "promising", "text": "t >= 2 out of sample and positive recently. Confirm forward with small size."}
    else:
        verdict = {"level": "strong", "text": "t >= 3 out of sample and positive recently. Still a backtest: confirm forward with small size."}
    missing = [f"{m}:{n}" for m in D.MARKETS for n in TP.TEMPLATES if (m, n) not in _TRADES]
    return {"status": "ready", "rule": rule, "rule_text": PF_RULES[rule], "oos_from": oos[0] if oos else None, "oos_to": oos[-1] if oos else None,
            "coverage": {"used": len(D.MARKETS) * len(TP.TEMPLATES) - len(missing), "of": len(D.MARKETS) * len(TP.TEMPLATES), "missing": missing},
            "summary": net, "gross": gross, "recent": late, "recent_from": last, "badge": verdict, "by_year": by_year, "equity": eq,
            "prop": {"firm": rules.name, "split_risk": pr_r.get("recommended") if pr_r.get("available") else None, "contracts": contracts,
                     "day_sd_usd_1c": round(float(np.std(list(daily_usd.values()))), 0) if daily_usd else None},
            "current": current, "corr": _pf_corr(),
            "notes": ["Each year's members are chosen only from trades before that year, so the results from "
                      f"{PF_FIRST_YEAR} are out of sample for the selection; the strategies' own settings are the defaults.",
                      "A portfolio's average trade is the average of its members' trades: combining losing strategies gives a "
                      "smoother loss, not a profit. Combining helps when the members are each slightly profitable and not "
                      "moving together.",
                      "One contract per strategy is the minimum: many strategies at once add up their risk on the same account."]}


_CORR: dict = {}


def _pf_corr() -> dict:
    """How much the strategies move together (daily results, 0 on days without a trade), from the full history."""
    key = (len(_TRADES), sum(len(v) for v in _TRADES.values()))
    if _CORR.get("key") == key:
        return _CORR["val"]
    days = sorted(set().union(*[set(v) for v in _REGIME.values()]))
    cols = sorted(_TRADES)
    M = pd.DataFrame({f"{k[0]}:{k[1]}": pd.Series({t["d"]: t["R"] for t in _TRADES[k]}, dtype=float) for k in cols}).reindex(days).fillna(0.0)
    M = M.loc[:, M.std() > 0]
    C = M.corr().to_numpy()
    names = list(M.columns)
    iu = np.triu_indices_from(C, 1)
    grp = {"same strategy on ES / NQ / YM": [], "same market, different strategies": [], "different market and strategy": []}
    for i, j in zip(*iu):
        (mi, si), (mj, sj) = names[i].split(":"), names[j].split(":")
        if si == sj and {mi, mj} <= {"ES", "NQ", "YM"}:
            grp["same strategy on ES / NQ / YM"].append(C[i, j])
        elif mi == mj:
            grp["same market, different strategies"].append(C[i, j])
        elif si != sj:
            grp["different market and strategy"].append(C[i, j])
    ev = np.clip(np.linalg.eigvalsh(np.nan_to_num(C)), 0, None)
    val = {"strategies": len(names), "effective_independent": round(float(ev.sum() ** 2 / (ev ** 2).sum()), 1) if len(ev) else None,
           "groups": [{"group": g, "avg_corr": round(float(np.mean(v)), 3)} for g, v in grp.items() if v]}
    _CORR.update(key=key, val=val)
    return val
