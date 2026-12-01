"""Agentic Trader service: runs the pre-registered agent (core.py) over the Signal Lab strategies' real trades, and
serves its state, today's decisions with reasons, what it has learned, its walk-forward record and its forward paper log.

The agent never sends orders. Its decisions are paper only until the forward record passes the pre-registered verdict.

FORWARD PAPER RECORD (fixed 2026-11-30): starts with the session of 2026-12-01; every completed session is logged once
(armed strategies and the trade taken per market) and never rewritten. Verdict after at least 250 forward trades:
CONFIRMED only if the average R after costs is above 0 with t >= 2.5; REJECTED if it is at or below 0; otherwise
INCONCLUSIVE. Until then: COLLECTING. If the rules change, the record restarts under the new rules.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from ..strategylab import data as D, engine as E, templates as TP
from . import core as AG

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "data" / "agent" / "log.json"
FWD_START = "2026-12-01"
VERDICT_N, VERDICT_T = 250, 2.5
_CACHE: dict = {"key": None, "val": None, "built": 0.0, "grid": None, "grid_key": None}
_CTX: dict = {}
_LOCK = threading.Lock()
SCALE = {"vol": (0.67, "high vs low volatility"), "trend": (1.0, "an up-trend day (vs no trend)"), "gap": (1.0, "a 1-sigma gap up"),
         "prev_ret": (1.0, "a 1-sigma up day yesterday"), "ma20": (1.0, "price 1 sigma above its 20-day average"),
         "release_pre_open": (1.0, "a release before the open"), "report_today": (1.0, "a scheduled weekly report today"),
         "earnings": (1.0, "earnings season"), "form20": (0.3, "its last 20 trades 0.3R better"), "form60": (0.3, "its last 60 trades 0.3R better")}


# ---------------------------------------------------------------------- inputs
def _ctx(md, sym: str):
    mk = D.market(md, sym)
    key = (len(mk.days), mk.days.index[-1] if len(mk.days) else None)
    hit = _CTX.get(sym)
    if hit and hit[0] == key:
        return mk, hit[1]
    c = AG.context_table(sym, mk.days.iloc[60:], D.RTH[sym][0])
    _CTX[sym] = (key, c)
    return mk, c


def _inputs(md):
    keys = [(m, n) for m in D.MARKETS for n in TP.TEMPLATES]
    trades = {k: E._TRADES[k] for k in keys if k in E._TRADES}
    ctx, mks = {}, {}
    for sym in D.MARKETS:
        try:
            mks[sym], ctx[sym] = _ctx(md, sym)
        except Exception as e:  # noqa: BLE001
            log.warning("Agent: %s state unavailable: %s", sym, e)
    trades = {k: v for k, v in trades.items() if k[0] in ctx}
    return trades, ctx, mks


# ---------------------------------------------------------------------- explanations
def _reasons(m: AG.ArmModel, x: np.ndarray) -> list[dict]:
    """Which parts of today's state push this strategy's prediction up or down (coefficient x today's value)."""
    beta = m.coef()
    out = []
    for i, f in enumerate(AG.FEATURES):
        if f == "const":
            continue
        c = float(beta[i] * x[i])
        if abs(c) >= 0.005:
            out.append({"factor": AG.LABELS[f], "effect_r": round(c, 3)})
    return sorted(out, key=lambda r: -abs(r["effect_r"]))[:4]


def _learned(models: dict, armed_days: dict, ctx: dict) -> list[dict]:
    rows = []
    for key, m in sorted(models.items()):
        if m.n == 0:
            continue
        beta = m.coef()
        f20, f60 = m.form()
        neutral = AG.features(None, (f20, f60), AG.PRIMARY)
        p, se = m.predict(neutral)
        sens = []
        for i, f in enumerate(AG.FEATURES):
            if f in SCALE:
                sens.append({"factor": SCALE[f][1], "effect_r": round(float(beta[i] * SCALE[f][0]), 3)})
        sens = sorted(sens, key=lambda r: -abs(r["effect_r"]))[:3]
        sessions = {}
        c = ctx.get(key[0])
        if c is not None:
            for d in c.index:
                if d >= AG.START:
                    sessions[d[:4]] = sessions.get(d[:4], 0) + 1
        armed = {y: round(100 * n / sessions[y]) for y, n in sorted(armed_days.get(key, {}).items()) if sessions.get(y)}
        rows.append({"market": key[0], "strategy": key[1], "label": TP.TEMPLATES[key[1]]["label"], "trades_seen": m.n,
                     "form20": round(f20, 3), "form60": round(f60, 3), "pred_neutral": round(p, 3), "se": round(se, 3),
                     "sensitivities": sens, "armed_pct_by_year": armed})
    return rows


# ---------------------------------------------------------------------- today
def _today(md, models: dict, ctx: dict, mks: dict, items: dict, now: datetime) -> list[dict]:
    out = []
    for sym in D.MARKETS:
        mk = mks.get(sym)
        if mk is None:
            continue
        tc = None
        try:
            tc = E.today_context(mk, now)
        except Exception as e:  # noqa: BLE001
            log.warning("Agent: today's state for %s failed: %s", sym, e)
        if tc is not None:
            row = AG.context_table(sym, tc, D.RTH[sym][0]).iloc[0]
            session, live = tc.index[0], True
        else:
            c = ctx[sym]
            row, session, live = c.iloc[-1], c.index[-1], False
        arms = []
        for name in TP.TEMPLATES:
            m = models.get((sym, name))
            if m is None:
                continue
            x = AG.features(row, m.form(), AG.PRIMARY)
            p, se = m.predict(x)
            ok = m.n >= AG.PRIMARY.min_n and p - AG.PRIMARY.z * se > 0
            it = items.get((sym, name), {}).get("today") or {}
            arms.append({"strategy": name, "label": TP.TEMPLATES[name]["label"], "pred_r": round(p, 3), "se": round(se, 3),
                         "lower": round(p - AG.PRIMARY.z * se, 3), "armed": bool(ok), "trades_seen": m.n, "reasons": _reasons(m, x),
                         "setup": {"status": it.get("status"), "orders": it.get("orders"), "trade": it.get("trade")} if live else None})
        arms.sort(key=lambda a: -a["lower"])
        armed = [a for a in arms if a["armed"]]
        took = None
        if live:
            fills = [(a["setup"]["trade"]["t_entry"], a) for a in armed if a["setup"] and a["setup"].get("trade")]
            took = min(fills, key=lambda z: z[0])[1]["strategy"] if fills else None
        if not live:
            action = "Market closed: the state shown is the last session's. The agent decides again at the next open."
        elif took:
            action = f"Paper trade: {TP.TEMPLATES[took]['label']} (the first armed strategy to fill)."
        elif armed:
            action = "Armed: " + ", ".join(a["label"] for a in armed) + ". Waiting for one of them to set up."
        else:
            action = "Stand aside: no strategy's predicted result clears its uncertainty after costs."
        out.append({"market": sym, "session": session, "in_session": live, "state": AG.state_view(row), "armed": [a["strategy"] for a in armed],
                    "took": took, "action": action, "arms": arms})
    return out


# ---------------------------------------------------------------------- forward paper record
def _load_log() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text())
    return {"start": FWD_START, "rules": AG.PRIMARY.key(), "days": {}}


def _forward(wf: dict, ctx: dict) -> dict:
    lg = _load_log()
    if lg.get("rules") != AG.PRIMARY.key():
        return {**_fwd_summary(lg), "warning": "The agent's rules changed: the forward record must restart under the new rules."}
    complete = min(c.index[-1] for c in ctx.values()) if ctx else ""
    took = {(t["d"], t["m"]): t for t in wf["taken"]}
    added = 0
    for dec in wf["decisions"]:
        d = dec["d"]
        if d < FWD_START or d > complete or d in lg["days"] and dec["m"] in lg["days"][d]:
            continue
        t = took.get((d, dec["m"]))
        lg["days"].setdefault(d, {})[dec["m"]] = {"armed": [a[0] for a in dec["armed"]], "took": dec["took"],
                                                  "R": round(t["R"], 4) if t else None}
        added += 1
    if added:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps(lg, indent=1, sort_keys=True))
    return _fwd_summary(lg)


def _fwd_summary(lg: dict) -> dict:
    R = [v["R"] for day in lg["days"].values() for v in day.values() if v.get("R") is not None]
    n = len(R)
    avg = float(np.mean(R)) if R else None
    t = float(np.mean(R) / (np.std(R, ddof=1) / math.sqrt(n))) if n > 2 and np.std(R) > 0 else None
    if n < VERDICT_N:
        status = "COLLECTING"
    elif avg is not None and avg > 0 and (t or 0) >= VERDICT_T:
        status = "CONFIRMED"
    elif avg is not None and avg <= 0:
        status = "REJECTED"
    else:
        status = "INCONCLUSIVE"
    days = sorted(lg["days"])
    return {"start": lg["start"], "sessions": len(days), "trades": n, "avg_r": round(avg, 3) if avg is not None else None,
            "t": round(t, 2) if t is not None else None, "status": status, "needed": VERDICT_N,
            "rule": f"Verdict after {VERDICT_N} forward trades: CONFIRMED if the average R is above 0 with t >= {VERDICT_T}, REJECTED if at or below 0.",
            "recent": [{"date": d, **{m: v for m, v in lg["days"][d].items()}} for d in days[-10:]]}


# ---------------------------------------------------------------------- record
def _equity(taken: list[dict], days: list[str]) -> list:
    by: dict = {}
    for t in taken:
        by[t["d"]] = by.get(t["d"], 0.0) + t["R"]
    step = max(1, len(days) // 160)
    out, cum = [], 0.0
    for i, d in enumerate(days):
        cum += by.get(d, 0.0)
        if i % step == 0 or i == len(days) - 1:
            out.append([d, round(cum, 2)])
    return out


def _record(wf: dict, trades: dict, ctx: dict, firm: str, plan: str) -> dict:
    days, taken = wf["days"], wf["taken"]
    cut = days[int(len(days) * 0.7)] if days else None
    full = AG.score(taken, days)
    recent = AG.score([t for t in taken if t["d"] >= cut], [d for d in days if d >= cut]) if cut else {"n": 0}
    gross = AG.score(taken, days, "Rg")
    base = AG.baseline_all(trades, ctx)
    by_year = []
    for y in sorted({d[:4] for d in days}):
        yd = [d for d in days if d[:4] == y]
        s = AG.score([t for t in taken if t["d"][:4] == y], yd)
        b = AG.score([t for t in base if t["d"][:4] == y], yd)
        by_year.append({"year": y, "n": s["n"], "avg_r": s["avg_r"], "total_r": s["total_r"], "trade_days_pct": s["trade_days_pct"],
                        "all_avg_r": b["avg_r"]})
    used: dict = {}
    for t in taken:
        k = f"{t['m']} · {TP.TEMPLATES[t['s']]['label']}"
        used[k] = used.get(k, 0) + 1
    prop = E.prop_empirical([{"date": t["d"], "R": t["R"]} for t in taken], days, firm, plan) if taken else {"available": False}
    return {"from": days[0] if days else None, "to": days[-1] if days else None, "recent_from": cut, "summary": full, "recent": recent,
            "gross": gross, "verdict": AG.verdict(full, recent), "baseline_all": AG.score(base, days), "by_year": by_year,
            "equity": _equity(taken, days), "most_used": sorted(used.items(), key=lambda kv: -kv[1])[:8],
            "prop": prop.get("recommended") if prop.get("available") else None, "prop_firm": prop.get("firm")}


def _grid(trades: dict, ctx: dict, key) -> None:
    rows = []
    for z in (0, 0.5, 1, 2):
        for hl in (125, 250, 500, None):
            r = AG.walk_forward(trades, ctx, AG.Rules(z=z, half_life=hl))
            s = AG.score(r["taken"], r["days"])
            rows.append({"z": z, "half_life": hl or "none", "n": s["n"], "avg_r": s["avg_r"], "t": s["t"], "primary": z == 1 and hl == 250})
    nc = AG.walk_forward(trades, ctx, AG.Rules(context=False))
    s = AG.score(nc["taken"], nc["days"])
    rows.append({"z": 1, "half_life": 250, "context": False, "n": s["n"], "avg_r": s["avg_r"], "t": s["t"], "primary": False})
    _CACHE.update(grid=rows, grid_key=key)


# ---------------------------------------------------------------------- the view
def view(md, firm: str = "topstep", plan: str = "50K", force: bool = False) -> dict:
    b = E.basket(md)
    if b["status"] != "ready" or not E._TRADES:
        return {"status": "building", "done": b["done"], "total": b["total"]}
    with _LOCK:
        trades, ctx, mks = _inputs(md)
        key = (tuple(sorted(trades)), sum(len(v) for v in trades.values()), tuple(c.index[-1] for c in ctx.values()), firm, plan)
        if not force and _CACHE["key"] == key and time.time() - _CACHE["built"] < 600:
            base = _CACHE["val"]
        else:
            wf = AG.walk_forward(trades, ctx, AG.PRIMARY, keep_models=True)
            base = {"wf": wf, "record": _record(wf, trades, ctx, firm, plan), "learned": _learned(wf["models"], wf["armed_days"], ctx),
                    "forward": _forward(wf, ctx)}
            _CACHE.update(key=key, val=base, built=time.time())
            if _CACHE["grid_key"] != key[:3]:
                _CACHE["grid"] = None
                threading.Thread(target=_grid, args=(trades, ctx, key[:3]), daemon=True).start()
    items = {(it["market"], it["strategy"]): it for it in b["items"] if "error" not in it}
    today = _today(md, base["wf"]["models"], ctx, mks, items, datetime.now(ET))
    missing = [f"{m}:{n}" for m in D.MARKETS for n in TP.TEMPLATES if (m, n) not in trades]
    return {"status": "ready", "mode": "paper", "rules": AG.PRIMARY.key(), "rules_text": _rules_text(), "today": today,
            "learned": base["learned"], "record": base["record"], "forward": base["forward"], "robustness": _CACHE["grid"],
            "coverage": {"used": len(trades), "of": len(D.MARKETS) * len(TP.TEMPLATES), "missing": missing},
            "notes": ["Paper only: the agent never sends orders. It can only go live after its forward paper record passes the "
                      "pre-registered verdict, and the decision stays yours.",
                      "Every number is computed from the real 1-minute history after costs (micro contracts; NG full size). "
                      "Each decision uses only sessions before it.",
                      "Hypothetical results; trading futures involves substantial risk of loss."]}


def _rules_text() -> list[str]:
    r = AG.PRIMARY
    return [f"Before each session it reads every market's state: {', '.join(AG.LABELS[f] for f in AG.FEATURES[1:9])}.",
            f"For each of the {len(TP.TEMPLATES)} strategies on that market it predicts the trade result after costs from that state and "
            "from the strategy's recent form, with a model it updates after every session and that slowly forgets old sessions "
            f"(half-life {r.half_life} trades).",
            f"It arms a strategy only when the prediction stays above 0 after subtracting {r.z:g} standard error and the strategy has at "
            f"least {r.min_n} earlier trades; the first armed strategy to fill is the day's trade on that market. Otherwise it stands aside."]


def refresh(md, wait_s: float = 1800) -> str:
    """Evening update (after the Databento top-up): rebuild the strategies on the new data, then log the forward record."""
    D._MEM.clear()
    E.basket(md, refresh=True)
    t0 = time.time()
    while E.basket(md)["status"] != "ready" and time.time() - t0 < wait_s:
        time.sleep(10)
    v = view(md, force=True)
    f = v.get("forward") or {}
    return f"{v['status']}: forward {f.get('sessions')} sessions, {f.get('trades')} trades, {f.get('status')}"


def brief(md, market: str = "") -> dict:
    """A compact view for the Prop Copilot (Ask the agent): rules, record, forward status, today's decisions and what it
    learned, optionally for one market."""
    v = view(md)
    if v.get("status") != "ready":
        return {"status": "building", "note": "The agent is waiting for the strategy backtests; try again in a minute."}
    m = market.upper().strip()
    today = [t for t in v["today"] if not m or t["market"] == m]
    for t in today:
        t["arms"] = [{k: a[k] for k in ("label", "pred_r", "se", "lower", "armed", "reasons")} for a in t["arms"][:4]]
    learned = [x for x in v["learned"] if not m or x["market"] == m]
    learned = sorted(learned, key=lambda x: -x["pred_neutral"])[: (8 if m else 6)]
    r = v["record"]
    return {"mode": "paper only (never sends orders)", "how_it_works": v["rules_text"],
            "walk_forward": {"from": r["from"], "to": r["to"], "after_costs": r["summary"], "before_costs_avg_r": r["gross"]["avg_r"],
                             "recent": r["recent"], "verdict": r["verdict"], "arm_everything_baseline": r["baseline_all"],
                             "by_year": r["by_year"], "most_used": r["most_used"]},
            "robustness": v["robustness"], "forward_paper_record": {k: v["forward"][k] for k in ("start", "sessions", "trades", "avg_r", "t", "status", "rule")},
            "today": today, "learned": learned}
