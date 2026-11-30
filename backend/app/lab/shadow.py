"""Shadow test of the two ES/NQ trend leads from docs/ML_STUDY.md (forward record; never sent to users).

    cd backend
    python -m app.lab.shadow            # update the log now (the terminal also runs it after the evening Databento top-up)

PRE-REGISTERED (fixed 2026-11-30, before any forward day was seen)
  Leads (the two best out-of-sample series of the ML study, neither significant): ES ridge model trained on all six
  markets, NQ ridge model trained on NQ only; both hold to 5 minutes before the close and trade when |prediction| is in the
  top 20% of the training predictions; decisions at 60, 120 and 210 minutes after the open; stop 1.5 sigma; micro costs.
  Models are retrained at the start of each quarter on all earlier data, exactly as in the study.
  Forward record starts 2026-12-01. Every trading day is logged, with or without a trade.
  Verdict after at least 250 forward trades (both markets together): CONFIRMED only if the average R is above 0 with t >= 2.5;
  REJECTED if the average R is at or below 0; otherwise still inconclusive. Until then: COLLECTING.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import evaluate as EV, fivemin as F, ml as ML

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "data" / "shadow" / "log.json"
START = "2026-12-01"
LEADS = {"ES": ("ridge", "pooled", "close", 0.8), "NQ": ("ridge", "per_market", "close", 0.8)}
VERDICT_N, VERDICT_T = 250, 2.5


def load_log() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text())
    return {"start": START, "leads": {m: list(v) for m, v in LEADS.items()}, "days": {}}


def _minutes(md, markets) -> dict:
    from ..data import intraday
    out = {}
    for m in markets:
        df, _ = intraday.bars(md, m, sessions=5000)
        if "res" in df:
            df = df[df["res"] == 1]
        g = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"]})
        g.index = g.index - pd.Timedelta(minutes=1)
        out[m] = g[~g.index.duplicated(keep="last")].sort_index()
    return out


def decide(feat: pd.DataFrame, day: str, m: str) -> pd.DataFrame:
    """The lead's selected decisions for one market on one day (model as of the start of that day's quarter)."""
    model, pool, hz, q = LEADS[m]
    y = f"y_{hz}"
    qs = pd.Period(day, "Q").start_time
    base = feat[np.isfinite(feat[y])]
    if pool == "per_market":
        base = base[base["market"] == m]
    tr = base[base["date"] < str((qs - pd.Timedelta(days=1)).date())]
    te = feat[(feat["market"] == m) & (feat["date"] == day)]
    if len(tr) < 500 or not len(te):
        return te.iloc[0:0]
    p_tr, p_te = ML._fit_predict(model, tr, te, y)
    thr = np.quantile(np.abs(p_tr), q)
    keep = np.abs(p_te) >= thr
    sel = te[keep].copy()
    sel["pred"] = p_te[keep]
    return sel


def update(md, today: str | None = None) -> dict:
    today = today or datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    log = load_log()
    g1s = _minutes(md, EV.MARKETS)
    feats = []
    for m in EV.MARKETS:
        g5, days, _ = F.build(md, m)
        feats.append(ML.features(m, g5, days, g1s[m]))
    feat = pd.concat(feats, ignore_index=True)
    new_days = sorted(d for d in feat["date"].unique() if START <= d < today and d not in log["days"])
    for day in new_days:
        entry = {}
        for m in LEADS:
            sel = decide(feat, day, m)
            hz = LEADS[m][2]
            tr = ML.simulate(sel, g1s, hz) if len(sel) else []
            entry[m] = {"decisions": int(((feat["market"] == m) & (feat["date"] == day)).sum()), "selected": int(len(sel)),
                        "trades": [{"t_entry": str(t["t_entry"]), "t_exit": str(t["t_exit"]), "side": t["side"], "entry": t["entry"],
                                    "exit": t["exit"], "why": t["why"], "R": round(float(t["R"]), 4)} for t in tr]}
        log["days"][day] = entry
    log["updated"] = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M ET")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(log, indent=1))
    return summary(log)


def summary(log: dict | None = None) -> dict:
    log = log or load_log()
    rows = [(d, m, t["R"]) for d, e in log["days"].items() for m, x in e.items() for t in x["trades"]]
    r = np.array([x[2] for x in rows], float)
    n = len(r)
    t = float(r.mean() / (r.std(ddof=1) / math.sqrt(n))) if n > 2 and r.std(ddof=1) > 0 else None
    if n < VERDICT_N:
        verdict = "COLLECTING"
    elif r.mean() > 0 and (t or 0) >= VERDICT_T:
        verdict = "CONFIRMED"
    elif r.mean() <= 0:
        verdict = "REJECTED"
    else:
        verdict = "INCONCLUSIVE"
    by = {m: {"trades": int(sum(1 for x in rows if x[1] == m)),
              "avg_r": round(float(np.mean([x[2] for x in rows if x[1] == m])), 4) if any(x[1] == m for x in rows) else None}
          for m in LEADS}
    return {"start": log.get("start", START), "updated": log.get("updated"), "days_logged": len(log["days"]), "trades": n,
            "avg_r": round(float(r.mean()), 4) if n else None, "t": round(t, 2) if t is not None else None,
            "by_market": by, "verdict": verdict, "rule": f"verdict after {VERDICT_N} trades: confirmed only if avg R > 0 with t >= {VERDICT_T}",
            "recent": [{"date": d, "market": m, "R": rr} for d, m, rr in rows[-10:]]}


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    md = MarketData(Settings())
    md.load()
    print(json.dumps(update(md), indent=1))


if __name__ == "__main__":
    main()
