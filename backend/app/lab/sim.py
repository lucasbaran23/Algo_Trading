"""Order simulator on hourly bars with an intrabar path model.

Path models
  'ohlc'          up bar: open -> low -> high -> close; down bar: open -> high -> low -> close. Calibrated on 16,450
                  5-minute-resolved cases across ES NQ YM GC CL NG: right 79.5% of the time.
  'conservative'  after entry, the adverse extreme always comes first (right only ~50% of the time; stress test).
Orders: market (next bar open), limit (filled only if price trades THROUGH the level by one tick; cancelled if the
target trades first), stop (fills at the level, or the open if the bar gaps through). One position per order; exit at
stop, target, or the close of the session's last bar.
Costs: $4.50 per round turn per full contract ($1.50 micro) + 1 tick slippage on market/stop entries and on stop and
time exits; limit entries and targets have no slippage.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..research.hourly import RT_FULL, RT_MICRO, SLIP_TICKS


@dataclass
class Order:
    side: int
    kind: str                 # market | limit | stop
    level: float              # ignored for market
    start: int                # first bar position (continuous series) where the order is live
    end: int                  # last bar position of the session (time exit at its close)
    stop: float
    tp: float | None
    tag: str = ""
    expiry: int | None = None # last bar position at which an unfilled entry order is still live (None = until `end`)


def _path(o, h, l, c, mode: str, side: int) -> list[float]:
    if mode == "conservative":
        return [o, l, h, c] if side > 0 else [o, h, l, c]
    return [o, l, h, c] if c >= o else [o, h, l, c]


def run(g: pd.DataFrame, od: Order, tick: float, pv: float, mode: str = "ohlc") -> dict | None:
    O, Hh, L, C = (g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    return run_np(O, Hh, L, C, od, tick, pv, mode)


def run_np(O, Hh, L, C, od: Order, tick: float, pv: float, mode: str = "ohlc") -> dict | None:
    """run() on pre-extracted price arrays (for large searches)."""
    side, filled, entry, e_bar = od.side, False, None, None
    mfe = 0.0
    for j in range(od.start, od.end + 1):
        if not filled and od.expiry is not None and j > od.expiry:
            return None
        if filled and j > e_bar:
            # The bar opens beyond a resting order: the stop fills at the open (a gap through it), the target limit at
            # least at its price. Without this a bar entirely beyond the target (or stop) would never trigger it.
            if (O[j] - od.stop) * side <= 0:
                return _fill(od, entry, O[j], "stop", e_bar, j, tick, pv, mfe)
            if od.tp is not None and (O[j] - od.tp) * side >= 0:
                return _fill(od, entry, od.tp, "target", e_bar, j, tick, pv, mfe)
        pts = _path(O[j], Hh[j], L[j], C[j], mode, side)
        for a, b in zip(pts[:-1], pts[1:]):
            if not filled:
                if od.kind == "market":
                    filled, entry, e_bar, x0 = True, O[j], j, O[j]
                elif od.kind == "limit":
                    if od.tp is not None and (b - od.tp) * side >= 0 and (a - od.level) * side > 0:
                        return None                                   # target traded before the limit filled: cancel
                    through = od.level - side * tick
                    if (a - through) * side <= 0:                     # opened through the level: fill at the open
                        filled, entry, e_bar, x0 = True, min(a, od.level) if side > 0 else max(a, od.level), j, a
                    elif (b - through) * side <= 0:
                        filled, entry, e_bar, x0 = True, od.level, j, od.level
                else:  # stop entry
                    if (a - od.level) * side >= 0:
                        filled, entry, e_bar, x0 = True, a, j, a
                    elif (b - od.level) * side >= 0:
                        filled, entry, e_bar, x0 = True, od.level, j, od.level
                if not filled:
                    continue
                a = x0
                # Worst case for a fill inside the bar: the rest of the bar's path after the fill is unknown, so if the
                # stop lies anywhere in this bar's range it is assumed hit. A target in the fill bar counts only for a
                # stop entry (price must pass the entry on its way to that extreme, so the target trades after the
                # fill); for a limit entry the extreme may have come first, so it is resolved from the next bar on.
                if mode == "conservative" and not (od.kind == "market" and x0 == O[j]):
                    if L[j] <= od.stop <= Hh[j]:
                        return _fill(od, entry, od.stop, "stop", e_bar, j, tick, pv, 0.0)
                    if od.kind == "stop" and od.tp is not None and L[j] <= od.tp <= Hh[j]:
                        return _fill(od, entry, od.tp, "target", e_bar, j, tick, pv, abs(od.tp - entry))
                    if j == od.end:
                        return _fill(od, entry, C[j], "time", e_bar, j, tick, pv, 0.0)
                    break                                              # no stop in this bar: resolve from the next bar on
            # position open: walk the rest of this segment
            lo, hi = min(a, b), max(a, b)
            mfe = max(mfe, (hi - entry) if side > 0 else (entry - lo))
            hit_stop = lo <= od.stop <= hi
            hit_tp = od.tp is not None and lo <= od.tp <= hi
            if hit_stop and hit_tp:                                   # both on one monotonic leg: the nearer one first
                first = "stop" if abs(od.stop - a) <= abs(od.tp - a) else "tp"
            else:
                first = "stop" if hit_stop else "tp" if hit_tp else None
            if first == "stop":
                return _fill(od, entry, od.stop, "stop", e_bar, j, tick, pv, mfe)
            if first == "tp":
                return _fill(od, entry, od.tp, "target", e_bar, j, tick, pv, mfe)
    if not filled:
        return None
    return _fill(od, entry, C[od.end], "time", e_bar, od.end, tick, pv, mfe)


def _fill(od: Order, entry, exit_, why, e_bar, x_bar, tick, pv, mfe) -> dict:
    gross = (exit_ - entry) * od.side * pv
    n_slip = (0 if od.kind == "limit" else 1) + (0 if why == "target" else 1)
    slip = n_slip * SLIP_TICKS * tick * pv
    risk = max(abs(entry - od.stop) * pv, 4 * tick * pv)
    return {"side": od.side, "entry": float(entry), "exit": float(exit_), "why": why, "e_bar": int(e_bar), "x_bar": int(x_bar),
            "pnl": gross - RT_FULL - slip, "pnl_micro": gross / 10 - RT_MICRO - slip / 10, "risk": risk, "mfe": mfe * pv, "tag": od.tag}
