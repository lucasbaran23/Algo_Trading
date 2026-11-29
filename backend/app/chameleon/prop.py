"""Prop-firm replay with dynamic sizing and day-trader risk overlays (used for CHAMELEON and its baseline).

Event-driven: trades are entered in entry-time order; any trade that has exited before a new entry is settled first,
so the size of each new trade sees the balance, the drawdown threshold and the day's P&L at that moment.
Overlays
  base_pct     risk per trade as % of the firm's maximum drawdown
  daily_stop   no new entries once the day's realised loss reaches daily_stop x the base risk (None = off)
  cushion      size x clip((balance - threshold) / max_dd / cushion, 0.25, 1): smaller when close to the breach line
  conf         size x clip(score / median score, 0.5, 1.5): larger when the selected cell has a stronger record
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..research.propsim import Rules


def _size(t: dict, risk_usd: float, cap_full: float) -> tuple[float, float, float]:
    micros = min(int(risk_usd // (t["risk"] / 10)), int(round(cap_full * 10)))
    if micros <= 0:
        return 0.0, 0.0, 0.0
    full, rem = divmod(micros, 10)
    return full * t["pnl"] + rem * t["pnl_micro"], micros / 10, t["mfe"] * micros / 10


def replay(trades: list[dict], r: Rules, days: list[str], ov: dict, cap_full: float, med_score: float = 1.0) -> dict:
    start = r.size
    bal, thr, peak_eod, peak_i = start, start - r.max_dd, start, start
    base = ov["base_pct"] / 100 * r.max_dd
    dayset = set(days)
    by_day: dict[str, list[dict]] = {}
    for t in trades:
        if t["date"] in dayset:
            by_day.setdefault(t["date"], []).append(t)
    n_days, best_day = 0, 0.0
    for k, d in enumerate(days):
        today, open_, traded = 0.0, [], False
        for t in sorted(by_day.get(d, []), key=lambda x: x["t_entry"]):
            # settle what has exited before this entry
            for o in sorted([o for o in open_ if o["t_exit"] <= t["t_entry"]], key=lambda o: o["t_exit"]):
                open_.remove(o)
                bal, today, peak_i, thr, failed = _settle(o, bal, today, peak_i, thr, r, start)
                if failed:
                    return {"outcome": "FAIL", "day": k + 1}
            if ov.get("daily_stop") and today <= -ov["daily_stop"] * base:
                continue
            f = 1.0
            if ov.get("cushion"):
                f *= float(np.clip((bal - thr) / r.max_dd / ov["cushion"], 0.25, 1.0))
            if ov.get("conf") and med_score > 0:
                f *= float(np.clip(t.get("score", med_score) / med_score, 0.5, 1.5))
            pnl, size, mfe = _size(t, base * f, cap_full)
            if size:
                open_.append({**t, "pnl_s": pnl, "mfe_s": mfe})
                traded = True
        for o in sorted(open_, key=lambda o: o["t_exit"]):
            bal, today, peak_i, thr, failed = _settle(o, bal, today, peak_i, thr, r, start)
            if failed:
                return {"outcome": "FAIL", "day": k + 1}
        if traded:
            n_days += 1
            best_day = max(best_day, today)
        if r.mode == "trailing_eod":
            peak_eod = max(peak_eod, bal)
            thr = min(max(thr, peak_eod - r.max_dd), start)
        profit = bal - start
        cons_ok = r.consistency is None or profit <= 0 or best_day <= r.consistency / 100 * profit
        if profit >= r.target and n_days >= r.min_days and cons_ok:
            return {"outcome": "PASS", "day": k + 1}
    return {"outcome": "OPEN", "day": len(days)}


def _settle(o, bal, today, peak_i, thr, r: Rules, start):
    if r.mode == "trailing_intraday":
        peak_i = max(peak_i, bal + max(o["mfe_s"], 0))
        thr = max(thr, min(peak_i - r.max_dd, start))
    bal += o["pnl_s"]
    today += o["pnl_s"]
    return bal, today, peak_i, thr, bal <= thr


def outcomes(trades: list[dict], r: Rules, days: list[str], ov: dict, cap_full: float, horizon: int = 60) -> dict:
    scores = [t["score"] for t in trades if t.get("score") is not None]
    med = float(np.median(scores)) if scores else 1.0
    res = [replay(trades, r, days[i:i + horizon], ov, cap_full, med) for i in range(0, max(1, len(days) - 10))]
    n = len(res)
    p = [x for x in res if x["outcome"] == "PASS"]
    f = [x for x in res if x["outcome"] == "FAIL"]
    return {"starts": n, "pass_pct": round(100 * len(p) / n, 1), "fail_pct": round(100 * len(f) / n, 1),
            "open_pct": round(100 * (n - len(p) - len(f)) / n, 1),
            "median_days_to_pass": float(np.median([x["day"] for x in p])) if p else None}


def continuous(trades: list[dict], r: Rules, days: list[str], ov: dict, cap_full: float) -> dict:
    """No resets: one long run at the overlay's sizing (cushion measured against a static threshold)."""
    base = ov["base_pct"] / 100 * r.max_dd
    scores = [t["score"] for t in trades if t.get("score") is not None]
    med = float(np.median(scores)) if scores else 1.0
    dayset = set(days)
    pnl_by_day = pd.Series(0.0, index=days)
    seq = []
    today_by: dict[str, float] = {}
    for t in sorted([t for t in trades if t["date"] in dayset], key=lambda x: x["t_entry"]):
        if ov.get("daily_stop") and today_by.get(t["date"], 0.0) <= -ov["daily_stop"] * base:
            continue
        f = float(np.clip(t.get("score", med) / med, 0.5, 1.5)) if ov.get("conf") and med > 0 else 1.0
        pnl, size, _ = _size(t, base * f, cap_full)
        if not size:
            continue
        today_by[t["date"]] = today_by.get(t["date"], 0.0) + pnl
        pnl_by_day[t["date"]] += pnl
        seq.append(pnl)
    a = np.array(seq)
    eq = np.cumsum(a)
    dd = float(np.max(np.maximum.accumulate(np.r_[0, eq])[1:] - eq)) if len(eq) else 0.0
    act = pnl_by_day[pnl_by_day != 0]
    months = pnl_by_day.groupby(pd.to_datetime(pnl_by_day.index).to_period("M")).sum()
    sd = pnl_by_day.std(ddof=1)
    return {"trades": int(len(a)), "net_pnl": round(float(a.sum()), 0), "win_pct": round(100 * float((a > 0).mean()), 1) if len(a) else 0,
            "profit_factor": round(float(a[a > 0].sum() / -a[a < 0].sum()), 2) if (a < 0).any() else None,
            "max_drawdown": round(dd, 0), "worst_day": round(float(pnl_by_day.min()), 0), "best_day": round(float(pnl_by_day.max()), 0),
            "green_days_pct": round(100 * float((act > 0).mean()), 1) if len(act) else 0,
            "worst_month": round(float(months.min()), 0), "best_month": round(float(months.max()), 0),
            "sharpe": round(float(pnl_by_day.mean() / sd * np.sqrt(252)), 2) if sd > 0 else 0.0,
            "monthly": {str(k): round(float(v), 0) for k, v in months.items()}}


OVERLAY_GRID = [dict(base_pct=b, daily_stop=d, cushion=c, conf=cf) for b in (5, 7.5, 10, 12.5, 15, 20) for d in (None, 1.0, 2.0)
                for c in (None, 0.5) for cf in (False, True)]
