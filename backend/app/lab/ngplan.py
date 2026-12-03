"""NG PROP PLAN: the In-N-Out version picked for prop rules on 2026-12-02 (docs/INNOUT.md sections 5-6), frozen as a
preset with its history, a live state, a forward paper log and the inputs WIZARD needs. Its history was re-measured the
same day after the exact-price fix (docs/INNOUT.md section 8): it is much weaker than first reported, and the forward
record is the real test. Since 2026-12-03 (before the first forward trade) it runs on roll-adjusted prices
(app/lab/rolls.py, docs/INNOUT.md section 12): the rules are unchanged, the data no longer contains the contract-roll
jumps.

THE PLAN (frozen 2026-12-02; changing it restarts the forward record)
  Signal on NG 1-minute bars: RSI 14 <= 30 with the close at least 3 standard deviations (20 bars) below its average
  -> long; RSI 14 >= 70 and 3 standard deviations above -> short; only when a 15m / 1h / 4h / daily EMA 50 or 200 is within
  20 ticks behind the entry (support below a long, resistance above a short).
  Entry at the next minute's open; two legs; stop 10 ticks; leg 1 out at +40 ticks (on a trade-through); then the stop
  goes to the entry and leg 2 leaves when RSI crosses back through 50; out after 240 minutes at most.
  Prop rules: 1+1 full-size NG (or 5+5 MNG), stop for the day at +$1,200 or after 5 trades.
FORWARD PAPER RECORD (pre-registered 2026-12-02): every trade of the plan whose trading day starts on 2026-12-03 or
  later is logged once after its day is complete, never rewritten. Verdict after at least 250 trades: CONFIRMED if the
  average per leg is above 0 ticks with t >= 2.5 (before costs, the trader's frame); TRADEABLE in addition if it is
  still above 0 with t >= 2.5 after one tick per leg; REJECTED if the average is at or below 0; otherwise INCONCLUSIVE.
  Until then COLLECTING. Paper only: no orders are sent.
"""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..research.propsim import firm_rules
from ..strategylab import data as D
from . import innout as IO, innout2 as I2, innout_prop as IP, rolls as R

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "data" / "innout" / "ng_plan_log.json"
SYM = "NG"
VARIANT = {"signal": "B 3-sigma move", "entry": "market", "stop": 10, "tp1": 40, "runner": "rsi 50", "filter": "htf s/r"}
RULES = {"size_micros_per_leg": 10, "daily_cap_usd": 1200, "max_trades_per_day": 5}
FWD_START = "2026-12-03"
VERDICT_N, VERDICT_T = 250, 2.5
KEY = f"{I2.name(VARIANT)} | 1+1 NG, cap $1,200/day, 5 trades/day"
_CACHE: dict = {"key": None, "val": None}
_LOCK = threading.Lock()


# ---------------------------------------------------------------------- history
def _market(md, tries: int = 3, pause: float = 10.0):
    """The NG minutes; the evening / start-up data update may be rewriting the files, so retry a few times."""
    err = None
    for k in range(tries):
        try:
            return D.market(md, SYM).m1
        except (ValueError, OSError) as e:
            err = e
            if k + 1 < tries:
                time.sleep(pause)
    raise RuntimeError(f"NG history is not available right now ({err}); try again in a minute.")


def _build(md) -> dict:
    m1 = _market(md)
    key = (len(m1), str(m1.index[-1]))
    m1 = R.adjusted_m1(m1, SYM)                     # contract rolls removed (docs/INNOUT.md section 12)
    with _LOCK:
        if _CACHE["key"] == key:
            return _CACHE["val"]
        S_ = IO.Series(m1, SYM)
        htf = I2.htf_levels(m1)
        b = I2.Book(S_, m1, htf, I2.SIGNALS[VARIANT["signal"]], IO.TICK[SYM])
        r = I2.simulate(b, VARIANT)
        sel = I2.one_position(b, r)
        tr = pd.DataFrame({"t_in": S_.idx[b.j[sel] + 1 + r["e"][sel]], "t_out": S_.idx[b.j[sel] + 1 + r["x"][sel]],
                           "side": b.side[sel].astype(int), "entry": b.O[sel, 0].astype(float),
                           "leg1": r["t1"][sel].round(2), "leg2": r["t2"][sel].round(2)})
        tr["ticks"] = tr["leg1"] + tr["leg2"]
        tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
        val = {"m1": m1, "S": S_, "htf": htf, "trades": tr}
        _CACHE.update(key=key, val=val)
        return val


def day_rules(tr: pd.DataFrame, usd_per_tick_leg: float) -> pd.DataFrame:
    """Keep only the trades the plan takes: at most 5 a day, none after the day reached +$1,200."""
    keep = []
    for _, g in tr.groupby("day", sort=True):
        cum = 0.0
        for n, (i, row) in enumerate(g.iterrows()):
            if n >= RULES["max_trades_per_day"] or cum >= RULES["daily_cap_usd"]:
                break
            keep.append(i)
            cum += row["ticks"] * usd_per_tick_leg
    return tr.loc[keep]


# ---------------------------------------------------------------------- live state
def _walk(S_: IO.Series, m1: pd.DataFrame, j: int, side: int) -> dict:
    """The plan's trade from the signal at bar j, followed as far as the data goes (same rules as innout2.simulate)."""
    tk = IO.TICK[SYM]
    O, H, L, C = S_.O, m1["h"].to_numpy(float), m1["l"].to_numpy(float), S_.C
    R = S_.rsi(14)
    n = S_.n
    e = j + 1
    if e >= n:
        return {"status": "entry at the next open", "side": side}
    fill = O[e]
    stop, tp1 = fill - side * 10 * tk, fill + side * 40 * tk
    out = {"side": side, "entry_t": str(S_.idx[e]), "entry": round(float(fill), 4), "stop": round(float(stop), 4), "tp1": round(float(tp1), 4),
           "leg1": None, "leg2": None}
    kt = None
    for t in range(e, min(e + I2.W, n)):
        if kt is None:
            if (L[t] <= stop) if side > 0 else (H[t] >= stop):
                px = O[t] if t > e and ((O[t] < stop) if side > 0 else (O[t] > stop)) else stop
                out.update(leg1=round((px - fill) * side / tk, 1), leg2=round((px - fill) * side / tk, 1), status="closed: stopped", exit_t=str(S_.idx[t]))
                return out
            if (H[t] >= tp1 + tk) if side > 0 else (L[t] <= tp1 - tk):
                kt = t
                out.update(leg1=40.0, stop=round(float(fill), 4))
        if kt is not None:
            if t > kt and ((L[t] <= fill) if side > 0 else (H[t] >= fill)):
                px = O[t] if ((O[t] < fill) if side > 0 else (O[t] > fill)) else fill
                out.update(leg2=round((px - fill) * side / tk, 1), status="closed: runner out at break-even", exit_t=str(S_.idx[t]))
                return out
            if (R[t] >= 50) if side > 0 else (R[t] <= 50):
                if t + 1 < n:
                    out.update(leg2=round((O[t + 1] - fill) * side / tk, 1), status="closed: runner out at RSI 50", exit_t=str(S_.idx[t + 1]))
                else:
                    out.update(status="open: runner leaves at the next open (RSI back at 50)")
                return out
    last = min(e + I2.W, n) - 1
    if e + I2.W <= n:
        px = C[last]
        out.update(leg1=out["leg1"] if kt is not None else round((px - fill) * side / tk, 1), leg2=round((px - fill) * side / tk, 1),
                   status="closed: 240 minutes", exit_t=str(S_.idx[last]))
    else:
        out.update(status="open: runner after TP1, stop at break-even" if kt is not None else "open: both legs, stop and TP1 working",
                   unrealized_ticks=round((C[-1] - fill) * side / tk, 1))
    return out


def live(md) -> dict:
    v = _build(md)
    S_, m1, htf = v["S"], v["m1"], v["htf"]
    tk = IO.TICK[SYM]
    r = S_.rsi(14)
    _, z = S_.vol(20)
    n = S_.n
    side = np.where((z <= -3) & (r <= 30), 1, np.where((z >= 3) & (r >= 70), -1, 0))
    lv = htf.reindex(S_.idx[-I2.W * 2:], method="ffill")
    cols = [f"{tf}_{ma}" for tf, ma in I2.HTF]
    def s_r_ok(i_abs: int, s: int) -> bool:
        row = lv.loc[S_.idx[i_abs], cols].to_numpy(float)
        d = (S_.C[i_abs] - row) * s
        return bool(((d >= 0) & (d <= 20 * tk)).any())
    # the latest plan trade that could still be running: signals of the last 480 minutes, one position at a time
    trade, busy = None, -1
    for j in range(max(1, n - I2.W * 2), n):
        if side[j] != 0 and side[j - 1] != side[j] and j > busy and s_r_ok(j, int(side[j])):
            t = _walk(S_, m1, j, int(side[j]))
            trade = {**t, "signal_t": str(S_.idx[j])}
            busy = (S_.idx.get_loc(pd.Timestamp(t["exit_t"])) if t.get("exit_t") else n)
    row = lv.iloc[-1][cols].to_numpy(float)
    px = float(S_.C[-1])
    near = sorted(((abs(px - x) / tk, f"{c.replace('_', ' ').upper()}", round(float(x), 4)) for c, x in zip(cols, row) if np.isfinite(x)))[:3]
    return {"bar": str(S_.idx[-1]), "close": px, "rsi14": round(float(r[-1]), 1), "z20": round(float(z[-1]), 2),
            "setup_now": {1: "LONG setup", -1: "SHORT setup", 0: "no setup"}[int(side[-1])],
            "nearest_ema_levels": [{"level": nm, "price": p, "ticks_away": round(d, 1)} for d, nm, p in near],
            "last_trade": trade}


# ---------------------------------------------------------------------- forward paper record
def _load() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text())
    return {"start": FWD_START, "plan": KEY, "trades": []}


def update(md) -> dict:
    """Evening job: log the plan's trades of completed trading days from FWD_START on (never rewritten)."""
    v = _build(md)
    lg = _load()
    if lg.get("plan") != KEY:
        return {**summary_log(lg), "warning": "The plan changed: the forward record must restart under the new plan."}
    tr = v["trades"]
    last_day = (v["S"].idx[-1] + pd.Timedelta(hours=6)).normalize()
    done = tr[(tr["day"] >= pd.Timestamp(FWD_START)) & (tr["day"] < last_day)]
    taken = day_rules(done, 1.0)
    have = {t["entry_t"] for t in lg["trades"]}
    new = [{"entry_t": str(r.t_in), "exit_t": str(r.t_out), "side": int(r.side), "entry": round(float(r.entry), 4),
            "leg1": float(r.leg1), "leg2": float(r.leg2)} for r in taken.itertuples() if str(r.t_in) not in have]
    if new:
        lg["trades"] = sorted(lg["trades"] + new, key=lambda t: t["entry_t"])
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps(lg, indent=1))
    return summary_log(lg)


def summary_log(lg: dict) -> dict:
    x = np.array([(t["leg1"] + t["leg2"]) / 2 for t in lg["trades"]], float)
    n = len(x)
    def tt(a):
        return float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))) if len(a) > 2 and a.std() > 0 else None
    avg, t0, t1 = (float(x.mean()) if n else None), tt(x), tt(x - 1.0) if n > 2 else None
    if n < VERDICT_N:
        status = "COLLECTING"
    elif avg is not None and avg <= 0:
        status = "REJECTED"
    elif (t0 or 0) >= VERDICT_T:
        status = "CONFIRMED" + (" and TRADEABLE" if (t1 or 0) >= VERDICT_T and avg - 1 > 0 else "")
    else:
        status = "INCONCLUSIVE"
    return {"start": lg["start"], "trades": n, "needed": VERDICT_N, "avg_ticks_per_leg": round(avg, 2) if avg is not None else None,
            "t": round(t0, 2) if t0 is not None else None, "status": status,
            "rule": f"After {VERDICT_N} trades: CONFIRMED if the average per leg is above 0 with t >= {VERDICT_T} (before costs); "
                    f"TRADEABLE if that still holds after one tick per leg; REJECTED if at or below 0.",
            "recent": lg["trades"][-8:]}


# ---------------------------------------------------------------------- panel and WIZARD
def view(md) -> dict:
    v = _build(md)
    tr = day_rules(v["trades"], 10.0)                         # 1+1 full NG: $10 per tick per leg
    usd = 10.0
    days = pd.DatetimeIndex(sorted(tr["day"].unique()))
    d = tr.groupby("day")["ticks"].sum() * usd
    cum = d.cumsum()
    step = max(1, len(cum) // 200)
    eq = [[str(k.date()), round(float(x))] for k, x in list(cum.items())[::step]]
    if len(cum) and eq[-1][0] != str(cum.index[-1].date()):
        eq.append([str(cum.index[-1].date()), round(float(cum.iloc[-1]))])
    per_leg = tr["ticks"] / 2
    by_year = []
    for y, g in tr.groupby(tr["day"].dt.year):
        by_year.append({"year": int(y), "trades": int(len(g)), "avg_ticks_per_leg": round(float(g["ticks"].mean() / 2), 2),
                        "net_usd_full": round(float(g["ticks"].sum() * usd)), "win_pct": round(100 * float((g["ticks"] > 0).mean()), 1)})
    prop = prop_table()
    sd = per_leg.std(ddof=1)
    return {"plan": KEY, "rules_text": [l.strip() for l in __doc__.split("THE PLAN (frozen 2026-12-02; changing it restarts the forward record)")[1]
                                       .split("FORWARD PAPER RECORD")[0].strip().split("\n")],
            "history": {"from": str(days.min().date()) if len(days) else None, "to": str(days.max().date()) if len(days) else None,
                        "trades": int(len(tr)), "per_day": round(len(tr) / max(len(pd.bdate_range(days.min(), days.max())), 1), 1) if len(days) else 0,
                        "avg_ticks_per_leg": round(float(per_leg.mean()), 2), "t": round(float(per_leg.mean() / (sd / math.sqrt(len(per_leg)))), 2) if sd > 0 else None,
                        "win_pct": round(100 * float((tr["ticks"] > 0).mean()), 1), "net_usd_full": round(float(tr["ticks"].sum() * usd)),
                        "stopped_pct": round(100 * float((tr["leg1"] <= -9.99).mean()), 1)},
            "by_year": by_year, "equity": eq, "prop": prop, "live": live(md), "forward": summary_log(_load()),
            "notes": ["Before costs (the trader's request): fills at the next minute's open and exact stop / target prices. " + cost_note(prop),
                      "Held-out years: the plan made " + held_out_note() + ".",
                      "The plan was chosen after many tests on this history; the forward record is the honest check.",
                      "Paper information only: no orders are sent; trading futures involves substantial risk of loss."]}


def _volume_results() -> dict:
    f = IO.OUT / "ngvolume_results.json"
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except (ValueError, OSError):
        return {}


def prop_table() -> dict:
    """The plan's own trades replayed under each 50K template, evaluations started 2024-2026 (app/lab/ngvolume.py)."""
    j = _volume_results().get("prop", {}).get("B0 the plan", {})
    return {k: {"pass_2024_26": f["before_costs"]["pass_pct"], "fail_2024_26": f["before_costs"]["fail_pct"],
                "minus_1_tick": f["one_tick_per_leg"]["pass_pct"], "coin_flip": (f.get("coin_flip") or {}).get("pass_pct")}
            for k, f in j.items()}


def cost_note(prop: dict) -> str:
    x = prop.get("Topstep 50K")
    if not x:
        return "One tick per leg against every trade lowers the prop pass rate a lot (run app.lab.ngvolume for the numbers)."
    s = (f"One tick per leg against every trade lowers the Topstep 50K pass rate from {x['pass_2024_26']:.0f}% to "
         f"{x['minus_1_tick']:.0f}%")
    if x.get("coin_flip") is not None:
        s += f"; random trade direction with the same sizes passes {x['coin_flip']:.0f}%"
    return s + "."


def held_out_note() -> str:
    b = _volume_results().get("baseline", {})
    e, l = b.get("early"), b.get("late")
    if not (e and l):
        return "no measured result yet (run app.lab.ngvolume)"
    return (f"{e['avg_ticks_per_leg']:+.2f} ticks per leg in 2019-2023 (t {e['t_daily']:.2f}) and {l['avg_ticks_per_leg']:+.2f} in "
            f"2024-2026 (t {l['t_daily']:.2f}, not significant)")


def wizard_inputs(md, firm: str, plan: str, days: int = 60, paths: int = 3000, seed: int = 11) -> dict:
    """WIZARD: the plan's statistics as its inputs, and a replay of the plan's real trading days under the firm."""
    v = _build(md)
    tr = v["trades"][v["trades"]["day"] >= "2021-01-01"]
    R = tr["ticks"].to_numpy() / 20.0                          # 1R = both legs stopped (2 x 10 ticks)
    wins, losses = R[R > 0], R[R <= 0]
    loss_r = float(-losses.mean()) if len(losses) else 1.0
    alld = pd.bdate_range(tr["day"].min(), tr["day"].max())
    tpd = len(tr) / len(alld)
    inputs = {"win_rate": round(100 * len(wins) / len(R), 1), "avg_win_r": round(float(wins.mean() / loss_r), 2) if len(wins) else 1.0,
              "trades_per_day": int(min(10, max(1, round(tpd)))), "cost_r": 0.0, "days": int(min(120, max(5, days)))}
    rules = firm_rules(firm, plan)
    grid = []
    for size in IP.SIZES:
        if 2 * size > rules.max_contracts * 10:
            continue
        P = IP.day_paths(tr, alld, size, {"loss_stop": None, "profit_cap": RULES["daily_cap_usd"] / rules.target, "max_trades": RULES["max_trades_per_day"]}, rules)
        rng = np.random.default_rng(seed)
        Pb = P[rng.integers(len(P), size=(paths, inputs["days"]))]  # random trading days of the real history
        res = _bootstrap(Pb, rules)
        grid.append({"micros_per_leg": size, "label": "1+1 NG (full size)" if size == 10 else f"{size}+{size} MNG",
                     "risk_per_trade_usd": 2 * size * 10, **res})
    return {"plan": KEY, "inputs": inputs, "stats": {"trades": int(len(R)), "trades_per_day": round(tpd, 2), "avg_r": round(float(R.mean()), 3),
                                                     "avg_loss_r": round(loss_r, 2)},
            "empirical": {"firm": rules.name, "days": inputs["days"], "paths": paths, "rows": grid},
            "note": "The simulator's inputs are the plan's own numbers before costs (1R = both legs stopped). The table replays random "
                    "trading days of the plan's real 2021-2026 trades with its day rules under the firm's rules. " + cost_note(prop_table())}


def _bootstrap(Pb: np.ndarray, rules) -> dict:
    paths, H = Pb.shape[:2]
    start = float(rules.size)
    bal = np.full(paths, start); thr = bal - rules.max_dd; peak = bal.copy()
    best = np.zeros(paths); nd = np.zeros(paths, int); state = np.zeros(paths, int); when = np.full(paths, -1)
    for k in range(H):
        live = state == 0
        real, lo, hi = Pb[:, k, 0], Pb[:, k, 1], Pb[:, k, 2]
        if rules.mode == "trailing_intraday":
            peak = np.where(live, np.maximum(peak, bal + hi), peak)
            thr = np.where(live, np.maximum(thr, np.minimum(peak - rules.max_dd, start)), thr)
        fail = live & (bal + lo <= thr)
        state[fail] = -1
        live &= ~fail
        bal = np.where(live, bal + real, bal)
        tr = live & (real != 0)
        nd += tr
        best = np.where(tr, np.maximum(best, real), best)
        if rules.mode == "trailing_eod":
            peak = np.where(live, np.maximum(peak, bal), peak)
            thr = np.where(live, np.minimum(np.maximum(thr, peak - rules.max_dd), start), thr)
        prof = bal - start
        cons = (rules.consistency is None) | (prof <= 0) | (best <= (rules.consistency or 100) / 100 * prof)
        ok = live & (prof >= rules.target) & (nd >= rules.min_days) & cons
        state[ok], when[ok] = 1, k + 1
    p = state == 1
    return {"pass_pct": round(100 * p.mean(), 1), "fail_pct": round(100 * (state == -1).mean(), 1), "open_pct": round(100 * (state == 0).mean(), 1),
            "median_days": float(np.median(when[p])) if p.any() else None}
