"""Day-trading strategy library (hourly bars, regular session, flat every day). Each function returns orders built only
from information available when the order is placed (bar closes up to the decision bar, prior-day/overnight context).

Families (REV = reversal / liquidity, MOM = momentum)
  REV rsi_div      RSI divergence at a fresh swing extreme
  REV sigma_fade   standard-deviation spike from the open, faded (optionally after a reversal bar)
  REV sigma_pivot  statistical pivots: limit orders at prior close +/- k daily sigma, target the pivot
  REV sweep        liquidity sweep / false breakout of prior-day or overnight high/low (Turtle Soup, SMC liquidity grab)
  REV or_fakeout   false breakout of the first-hour range
  REV va80         market-profile 80% rule: open outside yesterday's value area, re-enter, target the other side
  MOM fvg          fair-value-gap retrace after a displacement that breaks structure (SMC)
  MOM order_block  order-block retest after a break of structure (SMC)
  MOM fib          Fibonacci 50/61.8% pullback in the direction of a strong move from the open
  MOM orb          opening-range breakout on compressed days (the CHAMELEON core) and plain
  MOM on_break     break of the overnight high/low after the first hour (run toward liquidity)
"""
from __future__ import annotations

import numpy as np

from .sim import Order

FAMILY = {"rsi_div": "REV", "sigma_fade": "REV", "sigma_pivot": "REV", "sweep": "REV", "or_fakeout": "REV", "va80": "REV",
          "fvg": "MOM", "order_block": "MOM", "fib": "MOM", "orb": "MOM", "on_break": "MOM"}


def _arr(g):
    return (g["o"].to_numpy(float), g["h"].to_numpy(float), g["l"].to_numpy(float), g["c"].to_numpy(float), g["rsi"].to_numpy(float))


def _ok(d):
    return not d.ctx.get("roll_like") and d.ctx["sd_d"] > 0 and d.ctx["atr_h"] > 0


def _tp(entry, stop, side, tp_r):
    return entry + side * tp_r * abs(entry - stop) if tp_r else None


def rsi_div(g, days, tick, lb=12, tp_r=2.0, confirm=True, os_=40):
    O, H, L, C, R = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        buf = 0.1 * d.ctx["atr_h"]
        for j in d.pos[1:-1]:
            for side in (1, -1):
                ext = L if side > 0 else H
                w = slice(j - lb, j)
                if j - lb < 0:
                    continue
                if side > 0 and not (L[j] < L[w].min() and R[j] < os_):
                    continue
                if side < 0 and not (H[j] > H[w].max() and R[j] > 100 - os_):
                    continue
                k = (j - lb) + int(np.argmin(L[w]) if side > 0 else np.argmax(H[w]))
                if j - k < 3 or (R[j] - R[k]) * side <= 2:          # momentum not confirming the new extreme
                    continue
                if confirm and (C[j] - (H[j] + L[j]) / 2) * side <= 0:
                    continue
                stop = ext[j] - side * buf
                e = O[j + 1]
                if (e - stop) * side <= 0:
                    continue
                out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, _tp(e, stop, side, tp_r), "rsi_div")))
                break
            else:
                continue
            break
    return out


def sigma_fade(g, days, tick, k=1.5, confirm=True, tp="open"):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        o0, sd = O[d.pos[0]], d.ctx["sd_d"]
        for j in d.pos[:-1]:
            z = (C[j] - o0) / sd
            if abs(z) < k:
                continue
            side = -1 if z > 0 else 1
            if confirm and (C[j] - O[j]) * side <= 0:               # the spike bar itself must close against the move
                continue
            hi_lo = H[d.pos[0]:j + 1].max() if side < 0 else L[d.pos[0]:j + 1].min()
            stop = hi_lo - side * 0.1 * d.ctx["atr_h"]
            e = O[j + 1]
            if (e - stop) * side <= 0:
                break
            t = o0 if tp == "open" else _tp(e, stop, side, tp)
            if t is not None and (t - e) * side <= 0:
                break
            out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "sigma_fade")))
            break
    return out


def sigma_pivot(g, days, tick, k=1.5, stop_ext=0.75, tp="pivot"):
    out = []
    for d in days:
        if not _ok(d):
            continue
        p, sd = d.ctx["pdc"], d.ctx["sd_d"]
        for side in (1, -1):
            lvl = p - side * k * sd
            stop = lvl - side * stop_ext * sd
            t = p if tp == "pivot" else lvl + side * 0.5 * k * sd
            out.append((d, Order(side, "limit", lvl, d.pos[0], d.pos[-1], stop, t, "sigma_pivot")))
    return out


def sweep(g, days, tick, pools="both", tp_r=2.0, entry="market"):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        hi_pools = [x for x, use in ((d.ctx["pdh"], pools in ("pd", "both")), (d.ctx["onh"], pools in ("on", "both"))) if use and np.isfinite(x)]
        lo_pools = [x for x, use in ((d.ctx["pdl"], pools in ("pd", "both")), (d.ctx["onl"], pools in ("on", "both"))) if use and np.isfinite(x)]
        if not hi_pools or not lo_pools:
            continue
        ph, pl = max(hi_pools), min(lo_pools)                     # the outermost liquidity on each side
        buf = 0.1 * d.ctx["atr_h"]
        for j in d.pos[:-1]:
            side = -1 if (H[j] > ph and C[j] < ph) else 1 if (L[j] < pl and C[j] > pl) else 0
            if not side:
                continue
            stop = (H[j] + buf) if side < 0 else (L[j] - buf)
            if entry == "market":
                e = O[j + 1]
                if (e - stop) * side <= 0:
                    break
                t = (pl if side < 0 else ph) if tp_r == "opposite" else _tp(e, stop, side, tp_r)
                out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "sweep")))
            else:                                                 # retest of the swept level from the other side
                lvl = ph if side < 0 else pl
                t = (pl if side < 0 else ph) if tp_r == "opposite" else _tp(lvl, stop, side, tp_r)
                out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, t, "sweep")))
            break
    return out


def or_fakeout(g, days, tick, tp="mid", wide_only=False):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d) or (wide_only and d.ctx["or_pct"] < 0.5):
            continue
        j0 = d.pos[0]
        hi, lo = H[j0], L[j0]
        if hi <= lo:
            continue
        for j in d.pos[1:-1]:
            side = -1 if (H[j] > hi and C[j] < hi) else 1 if (L[j] < lo and C[j] > lo) else 0
            if not side:
                if C[j] > hi or C[j] < lo:                        # a real breakout (closed outside): no fakeout today
                    break
                continue
            stop = (H[j] if side < 0 else L[j]) - side * 0.1 * d.ctx["atr_h"]
            e = O[j + 1]
            if (e - stop) * side <= 0:
                break
            t = (hi + lo) / 2 if tp == "mid" else (lo if side < 0 else hi) if tp == "opposite" else _tp(e, stop, side, tp)
            if (t - e) * side <= 0:
                break
            out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "or_fakeout")))
            break
    return out


def va80(g, days, tick, confirm=1, tp="opposite", stop_mode="extreme"):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        vah, val, poc = d.ctx["vah"], d.ctx["val"], d.ctx["poc"]
        o0 = O[d.pos[0]]
        if val < o0 < vah or vah <= val:
            continue
        side = -1 if o0 >= vah else 1
        inside = 0
        for j in d.pos[:-1]:
            inside = inside + 1 if val < C[j] < vah else 0
            if inside >= confirm:
                ext = H[d.pos[0]:j + 1].max() if side < 0 else L[d.pos[0]:j + 1].min()
                stop = ext - side * 0.1 * d.ctx["atr_h"] if stop_mode == "extreme" else (vah if side < 0 else val) - side * 0.5 * d.ctx["atr_h"]
                e = O[j + 1]
                t = (val if side < 0 else vah) if tp == "opposite" else poc
                if (e - stop) * side <= 0 or (t - e) * side <= 0:
                    break
                out.append((d, Order(side, "market", e, j + 1, d.pos[-1], stop, t, "va80")))
                break
    return out


def fvg(g, days, tick, disp=1.25, entry="mid", tp_r=2.0, bos=True, nbos=10):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        atr = d.ctx["atr_h"]
        for j in d.pos[1:-1]:
            a, m = j - 2, j - 1
            if a < nbos:
                continue
            for side in (1, -1):
                gap = (L[j] > H[a]) if side > 0 else (H[j] < L[a])
                if not gap or (H[m] - L[m]) < disp * atr or (C[m] - O[m]) * side <= 0:
                    continue
                if bos and not ((C[m] > H[a - nbos:a].max()) if side > 0 else (C[m] < L[a - nbos:a].min())):
                    continue
                top, bot = (L[j], H[a]) if side > 0 else (H[j], L[a])
                lvl = top if entry == "top" else (top + bot) / 2
                stop = (L[m] if side > 0 else H[m]) - side * 0.1 * atr
                if (lvl - stop) * side <= 0:
                    continue
                out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, _tp(lvl, stop, side, tp_r), "fvg")))
                break
            else:
                continue
            break
    return out


def order_block(g, days, tick, nbos=10, entry="top", tp_r=2.0):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        atr = d.ctx["atr_h"]
        for j in d.pos[:-1]:
            if j < nbos + 6:
                continue
            for side in (1, -1):
                brk = (C[j] > H[j - nbos:j].max()) if side > 0 else (C[j] < L[j - nbos:j].min())
                if not brk:
                    continue
                ob = next((k for k in range(j - 1, j - 6, -1) if (C[k] - O[k]) * side < 0), None)   # last opposite candle
                if ob is None:
                    continue
                top, bot = (H[ob], L[ob]) if side > 0 else (L[ob], H[ob])
                lvl = top if entry == "top" else (top + bot) / 2
                stop = bot - side * 0.1 * atr
                if (lvl - stop) * side <= 0 or (C[j] - lvl) * side <= 0:
                    continue
                out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, _tp(lvl, stop, side, tp_r), "order_block")))
                break
            else:
                continue
            break
    return out


def fib(g, days, tick, imp=0.75, level=0.618, stop_lvl=1.0, tp="ext0"):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d):
            continue
        o0, sd = O[d.pos[0]], d.ctx["sd_d"]
        for j in d.pos[:-1]:
            mv = C[j] - o0
            if abs(mv) < imp * sd:
                continue
            side = 1 if mv > 0 else -1
            ext = H[d.pos[0]:j + 1].max() if side > 0 else L[d.pos[0]:j + 1].min()
            base = L[d.pos[0]:j + 1].min() if side > 0 else H[d.pos[0]:j + 1].max()
            leg = ext - base
            lvl = ext - side * level * abs(leg)
            stop = ext - side * stop_lvl * abs(leg) - side * 0.05 * d.ctx["atr_h"]
            t = ext if tp == "ext0" else ext + side * 0.272 * abs(leg)
            if (lvl - stop) * side <= 0 or (C[j] - lvl) * side <= 0:
                break
            out.append((d, Order(side, "limit", lvl, j + 1, d.pos[-1], stop, t, "fib")))
            break
    return out


def orb(g, days, tick, tp_r=1.0, nr=1.0):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d) or d.ctx["or_pct"] > nr:
            continue
        j0 = d.pos[0]
        hi, lo = H[j0], L[j0]
        if hi <= lo:
            continue
        for side in (1, -1):                                       # OCO: both stops; the simulator fills the first
            lvl = hi if side > 0 else lo
            stop = lo if side > 0 else hi
            out.append((d, Order(side, "stop", lvl, j0 + 1, d.pos[-1], stop, _tp(lvl, stop, side, tp_r), "orb")))
    return out


def on_break(g, days, tick, tp_r=2.0, stop_frac=0.5):
    O, H, L, C, _ = _arr(g)
    out = []
    for d in days:
        if not _ok(d) or not np.isfinite(d.ctx["onh"]):
            continue
        j0 = d.pos[0]
        if not (d.ctx["onl"] < C[j0] < d.ctx["onh"]):
            continue
        rng_on = d.ctx["onh"] - d.ctx["onl"]
        for side in (1, -1):
            lvl = d.ctx["onh"] if side > 0 else d.ctx["onl"]
            stop = lvl - side * stop_frac * rng_on
            out.append((d, Order(side, "stop", lvl, j0 + 1, d.pos[-1], stop, _tp(lvl, stop, side, tp_r), "on_break")))
    return out


GRIDS = {
    "rsi_div": [dict(lb=lb, tp_r=t, confirm=c) for lb in (8, 16) for t in (1.0, 1.5, 2.0, 3.0) for c in (False, True)],
    "sigma_fade": [dict(k=k, confirm=c, tp=t) for k in (1.0, 1.5, 2.0) for c in (False, True) for t in ("open", 1.0, 2.0)],
    "sigma_pivot": [dict(k=k, stop_ext=s, tp=t) for k in (1.0, 1.5, 2.0) for s in (0.5, 1.0) for t in ("pivot", "half")],
    "sweep": [dict(pools=p, tp_r=t, entry=e) for p in ("pd", "on", "both") for t in (1.0, 2.0, "opposite") for e in ("market", "retest")],
    "or_fakeout": [dict(tp=t, wide_only=w) for t in ("mid", "opposite", 1.0, 2.0) for w in (False, True)],
    "va80": [dict(confirm=c, tp=t, stop_mode=s) for c in (1, 2) for t in ("opposite", "poc") for s in ("extreme", "edge")],
    "fvg": [dict(disp=dp, entry=e, tp_r=t, bos=b) for dp in (1.0, 1.5) for e in ("top", "mid") for t in (1.5, 2.0, 3.0) for b in (False, True)],
    "order_block": [dict(nbos=n, entry=e, tp_r=t) for n in (10, 20) for e in ("top", "mid") for t in (1.5, 2.0, 3.0)],
    "fib": [dict(imp=i, level=lv, stop_lvl=s, tp=t) for i in (0.5, 1.0) for lv in (0.5, 0.618) for s in (0.786, 1.0) for t in ("ext0", "ext1272")],
    "orb": [dict(tp_r=t, nr=n) for t in (1.0, 2.0, None) for n in (0.5, 0.7, 1.0)],
    "on_break": [dict(tp_r=t, stop_frac=s) for t in (1.0, 2.0, None) for s in (0.25, 0.5)],
}
FUNCS = {"rsi_div": rsi_div, "sigma_fade": sigma_fade, "sigma_pivot": sigma_pivot, "sweep": sweep, "or_fakeout": or_fakeout,
         "va80": va80, "fvg": fvg, "order_block": order_block, "fib": fib, "orb": orb, "on_break": on_break}
