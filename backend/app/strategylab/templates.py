"""Strategy templates for the Signal Lab. Every template is a set of exact rules with editable parameters.

A generator receives one session (its context row, the chart bars of the chosen timeframe and the bar positions of
that session) and returns order specs. It may only use bars that have CLOSED before the order goes live (an order
decided on bar j is live from the close of bar j). Distances use the daily average range (`atr_d`, prior 20 sessions)
so a parameter means the same thing on every market.
Order spec: side (+1 long / -1 short), kind (market | stop | limit), price, stop, tp1, tp2 (or None), t_start (first
minute the order is live), t_expire (last minute an unfilled order may fill), group (orders in one group cancel each
other: the first fill wins), j (decision bar, for the features).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def P(key, label, kind, default, lo=None, hi=None, step=None, choices=None, help=""):
    return {"key": key, "label": label, "type": kind, "default": default, "min": lo, "max": hi, "step": step,
            "choices": choices, "help": help}


COMMON_EXITS = [P("tp1_r", "TP1 (R)", "float", 1.0, 0.25, 5, 0.25, help="first target in multiples of the risk"),
                P("tp2_r", "TP2 (R, 0 = none)", "float", 2.0, 0, 10, 0.25, help="second target; 0 = one target only"),
                P("split", "Size at TP1 (%)", "float", 50, 10, 100, 10, help="share of the position closed at TP1"),
                P("be_after_tp1", "Stop to break-even after TP1", "bool", True)]


class Ctx:
    """What a generator may look at for one session."""

    def __init__(self, day, drow, g, A, pos, P_, tf, all_pos=None):
        self.day, self.d, self.g, self.A, self.pos, self.P, self.tf, self.all_pos = day, drow, g, A, pos, P_, tf, all_pos

    def t_after(self, j):                                  # first minute after bar j closed
        return self.g.index[j] + pd.Timedelta(minutes=self.tf)

    def until(self, minutes):                              # clock limit for new entries (minutes after the open)
        return min(self.d["t0"] + pd.Timedelta(minutes=minutes), self.d["t1"] - pd.Timedelta(minutes=15))

    @property
    def atr(self):
        return float(self.d["atr"])


def _targets(e, stop, side, p, extra_tp2=None):
    risk = abs(e - stop)
    tp1 = e + side * p["tp1_r"] * risk
    tp2 = extra_tp2 if extra_tp2 is not None else (e + side * p["tp2_r"] * risk if p.get("tp2_r", 0) > 0 else None)
    if tp2 is not None and (tp2 - tp1) * side <= 0:
        tp2 = None
    return tp1, tp2


def _ok(e, stop, side):
    return e is not None and stop is not None and (e - stop) * side > 0


# ---------------------------------------------------------------------- 1. gap fill
def gen_gap(c: Ctx, p):
    gz, gap = c.d["gap_z"], c.d["gap"]
    if not (p["min_gap"] <= abs(gz) <= p["max_gap"]):
        return []
    side = -1 if gap > 0 else 1                                  # fade toward the prior close
    if p["entry"] == "open":
        j, e, t = None, c.d["o"], c.d["t0"]
    else:                                                         # first bar must close in the fade direction
        j = c.P[0]
        if (c.A["c"][j] - c.A["o"][j]) * side <= 0 or len(c.P) < 3:
            return []
        e, t = c.A["c"][j], c.t_after(j)
    dist = (c.d["prev_c"] - e) * side
    if dist <= 0:
        return []
    stop = e - side * max(p["stop_gap"] * abs(gap), 0.05 * c.atr)
    tp1, tp2 = e + side * p["tp1_fill"] * dist, e + side * p["tp2_fill"] * dist if p["tp2_fill"] > 0 else None
    if tp2 is not None and (tp2 - tp1) * side <= 0:
        tp2 = None
    return [dict(side=side, kind="market", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=t, t_expire=t, j=j if j is not None else c.P[0])]


# ---------------------------------------------------------------------- 2. opening-range breakout
def _or(c: Ctx, minutes):
    k = max(1, minutes // c.tf)
    if len(c.P) <= k + 2:
        return None
    w = c.P[:k]
    return float(c.A["h"][w].max()), float(c.A["l"][w].min()), w[-1]


def gen_orb(c: Ctx, p):
    o = _or(c, p["or_minutes"])
    if o is None:
        return []
    hi, lo, j = o
    rng = hi - lo
    if rng <= 0 or not (p["min_range"] * c.atr <= rng <= p["max_range"] * c.atr):
        return []
    out = []
    for side in (1, -1):
        if p["direction"] == "with_trend" and c.d["trend"] != side:
            continue
        e = hi if side > 0 else lo
        stop = {"opposite": lo if side > 0 else hi, "mid": (hi + lo) / 2, "atr": e - side * p["stop_atr"] * c.atr}[p["stop_mode"]]
        if not _ok(e, stop, side):
            continue
        tp1, tp2 = _targets(e, stop, side, p)
        out.append(dict(side=side, kind="stop", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j),
                        t_expire=c.until(p["entry_until"]), group="orb", j=j))
    return out


# ---------------------------------------------------------------------- 3. false breakout
def _levels(c: Ctx, p):
    if p["level"] == "opening_range":
        o = _or(c, p["or_minutes"])
        return (o[0], o[1], np.searchsorted(c.P, o[2]) + 1) if o else None
    if p["level"] == "prior_day":
        prev = c.d["prev_c"]
        if not np.isfinite(prev):
            return None
        hi, lo = c.d.get("prev_h"), c.d.get("prev_l")
        return (hi, lo, 0) if hi and lo and np.isfinite(hi) and np.isfinite(lo) else None
    hi, lo = c.d["on_h"], c.d["on_l"]
    return (hi, lo, 0) if np.isfinite(hi) and np.isfinite(lo) and hi > lo else None


def gen_fakeout(c: Ctx, p):
    lv = _levels(c, p)
    if lv is None:
        return []
    hi, lo, k0 = lv
    lim = c.until(p["entry_until"])
    A = c.A
    for j in c.P[k0:-2]:
        if c.g.index[j] >= lim:
            break
        side = 0
        if A["h"][j] > hi and A["c"][j] < hi and A["h"][j] - hi <= p["max_poke"] * c.atr and (not p["rsi_confirm"] or A["rsi7"][j] >= 70):
            side, ext, opp = -1, A["h"][j], lo
        elif A["l"][j] < lo and A["c"][j] > lo and lo - A["l"][j] <= p["max_poke"] * c.atr and (not p["rsi_confirm"] or A["rsi7"][j] <= 30):
            side, ext, opp = 1, A["l"][j], hi
        if not side:
            continue
        e = A["c"][j]                                             # decided at the close; fills at the next open
        stop = ext - side * p["stop_buffer"] * c.atr
        if not _ok(e, stop, side):
            continue
        tp1, tp2 = _targets(e, stop, side, p, extra_tp2=opp if p["tp2_mode"] == "opposite_level" else None)
        return [dict(side=side, kind="market", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j), t_expire=c.t_after(j), j=j)]
    return []


# ---------------------------------------------------------------------- 4. RSI divergence
def gen_rsidiv(c: Ctx, p):
    A, lb = c.A, int(p["lookback"])
    r = A["rsi14"] if p["rsi_len"] == 14 else A["rsi7"]
    lim = c.until(p["entry_until"])
    for k, j in enumerate(c.P[:-2]):
        if k < lb or c.g.index[j] >= lim:
            continue
        w = c.P[k - lb:k]
        side = 0
        band = {"any": 0.0, "vwap_1sd": 1.0, "vwap_2sd": 2.0}[p["zone"]]
        if A["h"][j] >= A["h"][w].max():
            k0 = w[int(np.argmax(A["h"][w]))]
            if r[j] <= r[k0] - p["min_gap"] and A["c"][j] >= A["vwap"][j] + band * A["vwap_sd"][j]:
                side, ext = -1, A["h"][j]
        elif A["l"][j] <= A["l"][w].min():
            k0 = w[int(np.argmin(A["l"][w]))]
            if r[j] >= r[k0] + p["min_gap"] and A["c"][j] <= A["vwap"][j] - band * A["vwap_sd"][j]:
                side, ext = 1, A["l"][j]
        if not side:
            continue
        e = A["c"][j]                                             # decided at the close; fills at the next open
        stop = ext - side * p["stop_buffer"] * c.atr
        if not _ok(e, stop, side):
            continue
        tp1, tp2 = _targets(e, stop, side, p, extra_tp2=A["vwap"][j] if p["tp2_mode"] == "vwap" and (A["vwap"][j] - e) * side > 0 else None)
        return [dict(side=side, kind="market", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j), t_expire=c.t_after(j), j=j)]
    return []


# ---------------------------------------------------------------------- 5. standard-deviation spike -> mean reversion
def gen_sigma(c: Ctx, p):
    A = c.A
    lim = c.until(p["entry_until"])
    for k, j in enumerate(c.P[:-2]):
        if k < p["min_bars"] or c.g.index[j] >= lim or A["vwap_sd"][j] <= 0:
            continue
        up, dn = A["vwap"][j] + p["k"] * A["vwap_sd"][j], A["vwap"][j] - p["k"] * A["vwap_sd"][j]
        side = 0
        if (A["h"][j] > up and (A["c"][j] < up if p["confirm"] else A["c"][j] > up)) and A["rsi14"][j] >= p["rsi_extreme"]:
            side, ext = -1, A["h"][c.P[max(0, k - 2)]:j + 1].max()
        elif (A["l"][j] < dn and (A["c"][j] > dn if p["confirm"] else A["c"][j] < dn)) and A["rsi14"][j] <= 100 - p["rsi_extreme"]:
            side, ext = 1, A["l"][c.P[max(0, k - 2)]:j + 1].min()
        if not side:
            continue
        e = A["c"][j]                                             # decided at the close; fills at the next open
        vw = A["vwap"][j]
        stop = ext - side * p["stop_buffer"] * c.atr
        if not _ok(e, stop, side) or (vw - e) * side <= 0:
            continue
        tp1 = e + side * (0.5 * abs(vw - e) if p["tp1_mode"] == "half_to_vwap" else p["tp1_r"] * abs(e - stop))
        tp2 = vw if p["tp2_mode"] == "vwap" else (e + side * p["tp2_r"] * abs(e - stop) if p["tp2_r"] > 0 else None)
        if tp2 is not None and (tp2 - tp1) * side <= 0:
            tp2 = None
        return [dict(side=side, kind="market", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j), t_expire=c.t_after(j), j=j)]
    return []


# ---------------------------------------------------------------------- 6. supply / demand zones
def gen_zone(c: Ctx, p):
    if c.all_pos is None:
        return []
    days = sorted(d for d in c.all_pos if d < c.day)[-int(p["sessions_back"]):]
    if not days:
        return []
    idx = np.concatenate([c.all_pos[d] for d in days])
    H, L = c.A["h"][idx], c.A["l"][idx]
    s = int(p["swing_bars"])
    o0 = c.A["o"][c.P[0]]
    sup = [H[i] for i in range(s, len(H) - s) if H[i] == H[i - s:i + s + 1].max() and H[i] > o0]
    dem = [L[i] for i in range(s, len(L) - s) if L[i] == L[i - s:i + s + 1].min() and L[i] < o0]
    out, w = [], p["zone_width"] * c.atr
    t0, lim = c.d["t0"], c.until(p["entry_until"])
    if sup:
        lvl = min(sup)                                            # nearest supply above the open
        e, stop = lvl - w, lvl + p["stop_buffer"] * c.atr
        tp1, tp2 = _targets(e, stop, -1, p)
        out.append(dict(side=-1, kind="limit", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=t0, t_expire=lim, group="zone", j=c.P[0]))
    if dem:
        lvl = max(dem)
        e, stop = lvl + w, lvl - p["stop_buffer"] * c.atr
        tp1, tp2 = _targets(e, stop, 1, p)
        out.append(dict(side=1, kind="limit", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=t0, t_expire=lim, group="zone", j=c.P[0]))
    return [o for o in out if _ok(o["price"], o["stop"], o["side"]) and (o["price"] - o0) * o["side"] < 0]


# ---------------------------------------------------------------------- 7. trend pullback to VWAP / EMA20
def gen_pullback(c: Ctx, p):
    A = c.A
    lim = c.until(p["entry_until"])
    for k, j in enumerate(c.P[:-3]):
        if k < 2 or c.g.index[j] >= lim:
            continue
        if p["trend_source"] == "daily":
            side = int(c.d["trend"])
        else:
            side = 1 if (A["c"][j] > A["vwap"][j] and A["ema20"][j] > A["ema50"][j]) else -1 if (A["c"][j] < A["vwap"][j] and A["ema20"][j] < A["ema50"][j]) else 0
        if not side:
            continue
        ma = A["vwap"][j] if p["ma"] == "vwap" else A["ema20"][j]
        if (A["c"][j] - ma) * side < p["min_stretch"] * c.atr:
            continue
        e, stop = ma, ma - side * p["stop_atr"] * c.atr
        ext = A["h"][c.P[0]:j + 1].max() if side > 0 else A["l"][c.P[0]:j + 1].min()
        tp1, tp2 = _targets(e, stop, side, p, extra_tp2=ext if p["tp2_mode"] == "day_extreme" else None)
        if (tp1 - e) * side <= 0:
            continue
        return [dict(side=side, kind="limit", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j), t_expire=lim, j=j)]
    return []


# ---------------------------------------------------------------------- 8. release breakout (news-driven)
def gen_release(c: Ctx, p):
    times = [x for x in str(c.d.get("release_time") or "").split(",") if x]
    if not c.d.get("release") or not times:
        return []
    inside = [pd.Timestamp(f"{c.day} {x}") for x in times if pd.Timestamp(f"{c.day} {x}") >= c.d["t0"]]
    if not inside:
        return []                                                # pre-open releases only: the session opens after the move
    T = inside[0]
    ks = [j for j in c.P if T <= c.g.index[j] < T + pd.Timedelta(minutes=max(p["range_minutes"], c.tf))]
    if not ks:
        return []
    hi, lo = float(c.A["h"][ks].max()), float(c.A["l"][ks].min())
    j = ks[-1]
    out = []
    for side in (1, -1):
        e = hi if side > 0 else lo
        stop = (lo if side > 0 else hi) if p["stop_mode"] == "opposite" else (hi + lo) / 2
        if not _ok(e, stop, side):
            continue
        tp1, tp2 = _targets(e, stop, side, p)
        out.append(dict(side=side, kind="stop", price=e, stop=stop, tp1=tp1, tp2=tp2, t_start=c.t_after(j),
                        t_expire=c.t_after(j) + pd.Timedelta(minutes=p["expiry_minutes"]), group="rel", j=j))
    return out


TEMPLATES = {
    "gap_fill": {"label": "Gap fill (fade the opening gap)", "gen": gen_gap, "tf": 5,
                 "about": "Session opens away from the prior close; trade back toward it. TP1/TP2 are shares of the gap filled.",
                 "params": [P("min_gap", "Min gap (daily sigma)", "float", 0.25, 0, 5, 0.05), P("max_gap", "Max gap (daily sigma)", "float", 1.5, 0.1, 10, 0.1),
                            P("entry", "Entry", "choice", "open", choices=["open", "first_bar_confirm"]),
                            P("stop_gap", "Stop (x gap beyond entry)", "float", 1.0, 0.2, 5, 0.1),
                            P("tp1_fill", "TP1 (share of gap filled)", "float", 0.5, 0.1, 1, 0.05), P("tp2_fill", "TP2 (share, 0 = none)", "float", 1.0, 0, 1.5, 0.05),
                            P("split", "Size at TP1 (%)", "float", 50, 10, 100, 10), P("be_after_tp1", "Stop to break-even after TP1", "bool", True)]},
    "orb": {"label": "Opening-range breakout", "gen": gen_orb, "tf": 5,
            "about": "Stop orders at the high and low of the first minutes (one cancels the other).",
            "params": [P("or_minutes", "Opening range (minutes)", "choice", 15, choices=[5, 15, 30, 60]),
                       P("stop_mode", "Stop", "choice", "opposite", choices=["opposite", "mid", "atr"]), P("stop_atr", "Stop if atr (x daily range)", "float", 0.1, 0.02, 1, 0.01),
                       P("min_range", "Min range (x daily range)", "float", 0.0, 0, 2, 0.05), P("max_range", "Max range (x daily range)", "float", 1.0, 0.05, 3, 0.05),
                       P("direction", "Direction", "choice", "both", choices=["both", "with_trend"]),
                       P("entry_until", "Entries until (min after open)", "int", 120, 15, 390, 15)] + COMMON_EXITS},
    "false_breakout": {"label": "False breakout (liquidity grab)", "gen": gen_fakeout, "tf": 5,
                       "about": "A bar pokes beyond a level and closes back inside: trade the other way with a stop beyond the poke.",
                       "params": [P("level", "Level", "choice", "opening_range", choices=["opening_range", "prior_day", "overnight"]),
                                  P("or_minutes", "Opening range (minutes)", "choice", 15, choices=[5, 15, 30, 60]),
                                  P("max_poke", "Max poke (x daily range)", "float", 0.15, 0.01, 1, 0.01), P("rsi_confirm", "RSI(7) extreme required", "bool", True),
                                  P("stop_buffer", "Stop beyond poke (x daily range)", "float", 0.03, 0, 0.5, 0.01),
                                  P("tp2_mode", "TP2", "choice", "opposite_level", choices=["opposite_level", "r_multiple"]),
                                  P("entry_until", "Entries until (min after open)", "int", 240, 15, 390, 15)] + COMMON_EXITS},
    "rsi_divergence": {"label": "RSI divergence", "gen": gen_rsidiv, "tf": 5,
                       "about": "Price makes a new high (low) over the lookback while RSI is lower (higher) than at the previous extreme.",
                       "params": [P("rsi_len", "RSI length", "choice", 14, choices=[7, 14]), P("lookback", "Lookback (bars)", "int", 20, 5, 100, 1),
                                  P("min_gap", "Min RSI divergence (points)", "float", 3, 0, 30, 0.5),
                                  P("zone", "Only outside VWAP band", "choice", "vwap_1sd", choices=["any", "vwap_1sd", "vwap_2sd"]),
                                  P("stop_buffer", "Stop beyond extreme (x daily range)", "float", 0.03, 0, 0.5, 0.01),
                                  P("tp2_mode", "TP2", "choice", "vwap", choices=["vwap", "r_multiple"]),
                                  P("entry_until", "Entries until (min after open)", "int", 300, 15, 390, 15)] + COMMON_EXITS},
    "sigma_reversion": {"label": "Std-dev spike, mean reversion to VWAP", "gen": gen_sigma, "tf": 5,
                        "about": "Price stretches k standard deviations from VWAP with an RSI extreme: fade back toward VWAP.",
                        "params": [P("k", "Band (VWAP sigmas)", "float", 2.0, 0.5, 4, 0.25), P("rsi_extreme", "RSI(14) extreme", "float", 70, 55, 95, 1),
                                   P("confirm", "Wait for a close back inside", "bool", True), P("min_bars", "Skip first bars", "int", 3, 0, 30, 1),
                                   P("stop_buffer", "Stop beyond extreme (x daily range)", "float", 0.05, 0, 0.5, 0.01),
                                   P("tp1_mode", "TP1", "choice", "half_to_vwap", choices=["half_to_vwap", "r_multiple"]),
                                   P("tp2_mode", "TP2", "choice", "vwap", choices=["vwap", "r_multiple"]),
                                   P("entry_until", "Entries until (min after open)", "int", 300, 15, 390, 15)] + COMMON_EXITS},
    "sd_zone": {"label": "Supply / demand zone retest", "gen": gen_zone, "tf": 15,
                "about": "Nearest swing high above / swing low below the open from recent sessions: limit order at the zone, stop beyond it.",
                "params": [P("sessions_back", "Sessions to scan", "int", 5, 1, 20, 1), P("swing_bars", "Swing width (bars each side)", "int", 3, 1, 10, 1),
                           P("zone_width", "Zone width (x daily range)", "float", 0.05, 0, 0.5, 0.01),
                           P("stop_buffer", "Stop beyond level (x daily range)", "float", 0.05, 0.01, 0.5, 0.01),
                           P("entry_until", "Entries until (min after open)", "int", 360, 15, 390, 15)] + COMMON_EXITS},
    "trend_pullback": {"label": "Trend pullback to VWAP / EMA20", "gen": gen_pullback, "tf": 5,
                       "about": "On a trend day, after price stretches away from VWAP / EMA20, a limit order back at it.",
                       "params": [P("ma", "Pull back to", "choice", "vwap", choices=["vwap", "ema20"]), P("trend_source", "Trend from", "choice", "intraday", choices=["intraday", "daily"]),
                                  P("min_stretch", "Min stretch (x daily range)", "float", 0.2, 0, 2, 0.05),
                                  P("stop_atr", "Stop beyond MA (x daily range)", "float", 0.1, 0.02, 1, 0.01),
                                  P("tp2_mode", "TP2", "choice", "day_extreme", choices=["day_extreme", "r_multiple"]),
                                  P("entry_until", "Entries until (min after open)", "int", 300, 15, 390, 15)] + COMMON_EXITS},
    "release_breakout": {"label": "News release breakout", "gen": gen_release, "tf": 1,
                         "about": "On a release day (inside the session), stop orders at the high and low of the first minutes after the release.",
                         "params": [P("range_minutes", "Range after release (min)", "choice", 5, choices=[1, 5, 15]),
                                    P("stop_mode", "Stop", "choice", "opposite", choices=["opposite", "mid"]),
                                    P("expiry_minutes", "Orders live for (min)", "int", 60, 5, 240, 5)] + COMMON_EXITS},
}

FILTERS = [P("vol_regime", "Volatility regime", "choice", "any", choices=["any", "low", "normal", "high"],
             help="daily volatility percentile over the last year: low < 33%, high > 67%"),
           P("trend_filter", "Daily trend", "choice", "any", choices=["any", "with", "against"], help="trade direction vs the 20/50-day trend"),
           P("release_filter", "Release days", "choice", "any", choices=["any", "only", "avoid"]),
           P("earnings_filter", "Earnings-season window", "choice", "any", choices=["any", "only", "avoid"]),
           P("gap_min", "Min |gap| (daily sigma)", "float", 0.0, 0, 10, 0.05), P("gap_max", "Max |gap| (daily sigma)", "float", 10.0, 0, 10, 0.05),
           P("weekdays", "Weekdays", "choice", "all", choices=["all", "mon-thu", "tue-thu", "fri"]),
           P("ml_min_prob", "ML filter: min probability (0 = off)", "float", 0.0, 0, 0.9, 0.05,
             help="keep only trades whose walk-forward model probability of reaching TP1 is at least this")]


RUNNER_EXITS = [P("tp1_pts", "TP1 in points (0 = use the setting above)", "float", 0, 0, 5000, 0.25,
                  help="take the first part off a fixed number of points from the fill (dollars = points x point value)"),
                P("runner", "Rest of the position after TP1", "choice", "target", choices=["target", "trail", "close"],
                  help="target = exit at TP2; trail = trailing stop; close = no target, held to the session close"),
                P("trail_r", "Trailing distance (R)", "float", 1.0, 0.25, 5, 0.25,
                  help="trailing runner: stop follows the best price since TP1 at this many R")]
for _t in TEMPLATES.values():
    _t["params"] = _t["params"] + RUNNER_EXITS


def defaults(name: str) -> dict:
    return {x["key"]: x["default"] for x in TEMPLATES[name]["params"]}


def filter_defaults() -> dict:
    return {x["key"]: x["default"] for x in FILTERS}


def schema() -> dict:
    return {"templates": {k: {"label": v["label"], "about": v["about"], "tf": v["tf"], "params": v["params"]} for k, v in TEMPLATES.items()},
            "filters": FILTERS, "timeframes": [1, 2, 3, 5, 15, 30, 60]}


def clean_params(name: str, given: dict | None) -> dict:
    """Defaults overlaid with the user's values, each validated against its schema (unknown keys are ignored)."""
    out = defaults(name)
    for spec in TEMPLATES[name]["params"]:
        _set(out, spec, (given or {}).get(spec["key"]))
    return out


def clean_filters(given: dict | None) -> dict:
    out = filter_defaults()
    for spec in FILTERS:
        _set(out, spec, (given or {}).get(spec["key"]))
    return out


def _set(out, spec, v):
    if v is None:
        return
    k = spec["key"]
    if spec["type"] == "choice":
        ch = spec["choices"]
        v = type(ch[0])(v) if not isinstance(ch[0], str) else str(v)
        if v not in ch:
            raise ValueError(f"{spec['label']}: choose one of {ch}")
    elif spec["type"] == "bool":
        v = v in (True, "true", "1", 1, "on")
    else:
        v = float(v) if spec["type"] == "float" else int(float(v))
        if (spec["min"] is not None and v < spec["min"]) or (spec["max"] is not None and v > spec["max"]):
            raise ValueError(f"{spec['label']}: between {spec['min']} and {spec['max']}")
    out[k] = v
