"""Bracket planner: the stop and target for a trader's own limit (or market) order, sized under the prop rules, with
what past sessions say about that exact order.

Not a signal: the trader picks the market, the side and the entry price. The planner then
  1. puts the stop just outside the market's normal 15-minute swing (CHAMELEON's minimum stop: the 80th percentile
     of the 15-minute high-low ranges of the regular session, last 20 sessions). Tighter stops are mostly noise;
  2. puts the target at 2x the stop (2R), shortened to 1.5R or 1R when, at this time of day, most filled orders
     would still be open at the close-out (the session rarely travels that far in the time left). No target length
     showed an edge in the research (docs/PREMIA.md, docs/MARKET_STRATEGIES.md): the pick is about reachability and
     the win rate a target needs, not a better expectancy;
  3. sizes it so that a stop-out costs the chosen share of the smaller of the drawdown and daily-loss buffers (the
     account's own rules and commissions) and runs the account's pre-trade check;
  4. replays the same order at the same time of day on the past sessions (about a year), every distance scaled to
     that day's noise (the stop, the target and the limit's distance from the market), and reports how often the
     limit filled before the close-out and, once filled, how often the target came first, the stop came first or
     neither did, with the average result in R after costs and 95% ranges. With no edge the average is about minus
     the costs;
  5. warns about release lockouts before the close-out, a side against the daily trend, a limit that rarely fills,
     the time left and the account's limits.

Fills (docs/RESEARCH_STANDARD.md and the "Fills" standard), in whole ticks (exact comparisons):
  - the entry limit and the target fill only when price trades one tick through them (a touch may not fill); a limit
    at or through the market fills at once, at the market (at most one tick worse);
  - a market entry fills one tick worse than the open of its bar; the stop triggers on a touch and fills one tick
    worse (at the bar's open if it gapped through); the close-out exit is a market order, one tick worse;
  - a bar that reaches both the stop and the target counts as a stop; in the bar that fills the entry limit only the
    stop is checked (the order of prices inside a bar is unknown: worst case);
  - limits still unfilled 15 minutes before the close-out are cancelled;
  - R = P&L per contract / stop distance; commissions are the account's (round turn = 2 x per side).
History: 1-minute bars, roll-adjusted (rolls.adjusted_m1), without the sessions the data audit leaves out
(audit.excluded_sessions), only sessions before the one being planned. Simulated bars are refused.
"""
from __future__ import annotations

import math
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import playbook as PB

ET = ZoneInfo("America/New_York")
K = 1380                                   # minutes in a session: 18:00 to 17:00 the next day
TARGETS = (1.0, 1.5, 2.0, 3.0)
AUTO_R = (2.0, 1.5, 1.0)                   # the auto target: the first of these most filled orders resolve before the close-out
CUT = 15                                   # unfilled limits are cancelled this many minutes before the close-out
FLAT_DEFAULT = "16:10"                     # most futures prop firms: flat by 16:10 New York (Topstep 3:10 pm CT)
MIN_STOP_TICKS = 4
NOISE_SESSIONS = 20
MIN_SESSIONS = 40
REFRESH_S = 600
_HIST: dict = {}
_BUSY: set = set()
_LOCK = threading.Lock()


# ------------------------------------------------------------------------------------------------ prices and clock
def _inv(tick: float) -> int | None:
    inv = round(1 / tick)
    return inv if inv and abs(inv * tick - 1) < 1e-9 else None


def to_ticks(px, tick: float):
    """Prices as whole numbers of ticks (64-bit), so that a touch exactly at a level compares equal."""
    inv = _inv(tick)
    a = np.asarray(px, np.float64)
    return np.round(a * inv) if inv else np.round(a / tick)


def on_grid(px: float, tick: float) -> float:
    """Nearest price on the tick grid (NG 4.5709999 -> 4.571)."""
    inv = _inv(tick)
    n = float(to_ticks(px, tick))
    return n / inv if inv else round(n * tick, 10)


def ticks_up(dist: float, tick: float) -> int:
    """Whole ticks needed to cover `dist` (at least 1)."""
    return max(1, int(math.ceil(round(dist / tick, 6))))


def session_col(minute_of_day):
    """Column of a New York minute in the session grid (0 = 18:00, 1379 = 16:59)."""
    return (minute_of_day - 1080) % 1440


def _hm(s: str) -> int:
    h, m = (int(x) for x in str(s).split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"Bad time {s!r} (HH:MM)")
    return h * 60 + m


def _next_weekday(d: date) -> date:
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def clock(now: datetime, flat: str) -> dict:
    """The session the order is planned for and where it starts: an open session before the close-out starts now;
    otherwise (weekend, the 17:00-18:00 halt, past the close-out) the plan is for the next session from its 18:00 open."""
    f = _hm(flat)
    if f > 1020:
        raise ValueError("The close-out time must be at or before 17:00 New York.")
    m, wd = now.hour * 60 + now.minute, now.weekday()
    closed = wd == 5 or (wd == 6 and m < 1080) or (wd == 4 and m >= 1020) or (1020 <= m < 1080)
    past = (not closed) and f <= m < 1020
    if closed or past:
        sess = _next_weekday(now.date())
        start = datetime(sess.year, sess.month, sess.day, 18, 0, tzinfo=ET) - timedelta(days=1)
        note = ("Market closed: the odds are for an order placed at the next session's open (18:00)." if closed else
                f"Past the close-out ({flat}): the odds are for an order placed at the next session's open (18:00).")
        k0 = 0
    else:
        sess = (now.replace(tzinfo=None) + timedelta(hours=6)).date()
        start, note, k0 = now, None, int(session_col(m))
    flat_dt = datetime(sess.year, sess.month, sess.day, f // 60, f % 60, tzinfo=ET)
    kF = int(session_col(f))
    return {"session": sess, "start": start, "flat": flat_dt, "k0": k0, "kF": kF, "minutes_left": kF - k0, "note": note}


# ------------------------------------------------------------------------------------------------ history
def grids(m1: pd.DataFrame, tick: float):
    """Session grids from 1-minute bars with bar-open New York stamps (columns o h l c): the sessions and
    (sessions x 1380) arrays of open, high, low, close in ticks (NaN where no bar)."""
    idx = pd.DatetimeIndex(m1.index)
    sess = (idx + pd.Timedelta(hours=6)).normalize()
    col = np.asarray(session_col(np.asarray(idx.hour) * 60 + np.asarray(idx.minute)))
    keep = (col < K) & np.asarray(sess.dayofweek < 5)
    sess, col = sess[keep], col[keep]
    days = pd.DatetimeIndex(np.unique(sess))
    row = days.searchsorted(sess)
    out = []
    for c in "ohlc":
        z = np.full((len(days), K), np.nan)
        z[row, col] = to_ticks(m1[c].to_numpy(np.float64)[keep], tick)
        out.append(z)
    return days, out


def bucket_ranges(H: np.ndarray, L: np.ndarray, sym: str) -> np.ndarray:
    """(sessions x buckets): the high-low range of each clock-aligned 15-minute bucket of the regular session."""
    a, b = (_hm(x) for x in PB.RTH[sym])
    mods = np.arange(a, b)
    keys = mods // 15
    out = np.full((H.shape[0], len(np.unique(keys))), np.nan)
    for j, bk in enumerate(np.unique(keys)):
        cols = session_col(mods[keys == bk])
        hh, ll = H[:, cols], L[:, cols]
        ok = np.isfinite(hh).any(1)
        with np.errstate(all="ignore"):
            out[ok, j] = np.nanmax(hh[ok], 1) - np.nanmin(ll[ok], 1)
    return out


def _p80(rng: np.ndarray, pick: np.ndarray) -> float:
    v = rng[pick].ravel()
    v = v[np.isfinite(v)]
    return float(np.percentile(v, 80)) if len(v) >= 50 else float("nan")


def noise_units(rng: np.ndarray, good: np.ndarray, sessions: int = NOISE_SESSIONS) -> np.ndarray:
    """Each session's noise measure (in ticks) from the `sessions` good sessions before it: CHAMELEON's minimum stop
    as it stood that morning."""
    out = np.full(rng.shape[0], np.nan)
    gi = np.flatnonzero(good)
    for pos in range(sessions, len(gi)):
        out[gi[pos]] = _p80(rng, gi[pos - sessions:pos])
    return out


def history(md, sym: str) -> dict:
    """The market's past sessions as tick grids, each session's noise measure and the sessions research leaves out.
    Built once, then refreshed in the background every few minutes (the request never waits for a reload)."""
    hit = _HIST.get(sym)
    if hit is None:
        return _build(md, sym)
    if time.time() - hit[1] > REFRESH_S:
        with _LOCK:
            busy = sym in _BUSY
            _BUSY.add(sym)
        if not busy:
            threading.Thread(target=_rebuild, args=(md, sym), name=f"bracket-{sym}", daemon=True).start()
    return hit[0]


def _rebuild(md, sym: str) -> None:
    try:
        _build(md, sym)
    except Exception:  # noqa: BLE001  (keep serving the previous history)
        pass
    finally:
        with _LOCK:
            _BUSY.discard(sym)


def _build(md, sym: str) -> dict:
    from .. import universe
    from ..data import audit as AU, intraday
    from ..lab import rolls as R
    bars, src = intraday.bars(md, sym)
    tick = float(universe.get(sym).tick_size)
    out = {"source": src, "real": intraday.is_real(src) and len(bars) > 0, "bars": bars, "tick": tick}
    if out["real"]:
        df = bars[bars["res"] == 1] if "res" in bars else bars
        m1 = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"], "v": df["volume"]})
        m1.index = m1.index - pd.Timedelta(minutes=1)                 # stored stamps are bar closes
        m1 = m1[~m1.index.duplicated(keep="last")].sort_index()
        excluded, adjusted = set(), False
        try:
            m1 = R.adjusted_m1(m1, sym)
            adjusted = True
            excluded = {pd.Timestamp(d) for d in AU.excluded_set(m1, sym)}
        except Exception:  # noqa: BLE001  (no roll calendar: unadjusted bars, nothing left out)
            pass
        days, (O, H, L, C) = grids(m1, tick)
        last = m1.index[-1]
        last_sess = (last + pd.Timedelta(hours=6)).normalize()
        complete = (days < last_sess) | ((days == last_sess) & (session_col(last.hour * 60 + last.minute) >= K - 2))
        good = np.array([d not in excluded for d in days], bool)
        rng = bucket_ranges(H, L, sym)
        out.update({"days": days, "O": O, "H": H, "L": L, "C": C, "good": good, "complete": np.asarray(complete, bool),
                    "rng": rng, "units": noise_units(rng, good), "excluded": int((~good).sum()), "roll_adjusted": adjusted})
    _HIST[sym] = (out, time.time())
    return out


# ------------------------------------------------------------------------------------------------ the replay
def replay(O, H, L, C, k0: int, kF: int, side: int, off, stop, tgt, market: bool, cut: int = CUT) -> dict:
    """One bracket order replayed on every row (past session) of the tick grids.

    k0: the column the order is placed at; kF: the close-out column (exits before it); side +1 buy / -1 sell.
    off, stop, tgt: whole ticks per row (scaled to each session's noise): the limit rests `off` ticks below (buy) /
    above (sell) the open of the first bar at or after k0 (off <= 0: at or through the market, filled there at most
    one tick worse); market=True fills one tick worse than that open. Per-row results: valid (a bar within 5 minutes
    of k0), filled, minutes to fill, outcome (1 target first, -1 stop first, 0 open at the close-out), r_gross (P&L /
    stop distance before commissions), ambiguous (stop and target in the same bar, counted as a stop)."""
    n, width = H.shape
    cols = np.arange(width)[None, :]
    rows = np.arange(n)
    off, stop, tgt = (np.broadcast_to(np.asarray(x, np.float64), (n,)).copy() for x in (off, stop, tgt))
    win = O[:, k0:max(k0, min(k0 + 5, kF))]
    has = np.isfinite(win)
    first = np.where(has.any(1), has.argmax(1) + k0, -1) if win.shape[1] else np.full(n, -1)
    valid = first >= 0
    p0 = np.where(valid, O[rows, np.maximum(first, 0)], np.nan)
    if market:
        kf = np.where(valid, first, -1)
        entry = p0 + side
        tgt_from = kf
    else:
        lim = p0 - side * off
        mkt = off <= 0
        thr = (L <= (lim - 1)[:, None]) if side > 0 else (H >= (lim + 1)[:, None])
        hit = thr & (cols >= k0) & (cols <= kF - cut)
        kf = np.where(valid & mkt, first, np.where(valid & hit.any(1), hit.argmax(1), -1))
        entry = np.where(mkt, p0 + side * np.minimum(1, -off), lim)
        tgt_from = np.where(mkt, kf, kf + 1)            # the fill bar's far side may have come before the fill
    filled = kf >= 0
    stop_px, tgt_px = entry - side * stop, entry + side * tgt
    after = (cols >= kf[:, None]) & (cols < kF) & filled[:, None]
    big = width + 10
    s_hit = (L <= stop_px[:, None]) if side > 0 else (H >= stop_px[:, None])
    t_hit = (H >= (tgt_px + 1)[:, None]) if side > 0 else (L <= (tgt_px - 1)[:, None])
    ks = np.where(s_hit & after, cols, big).min(1)
    kt = np.where(t_hit & after & (cols >= tgt_from[:, None]), cols, big).min(1)
    is_stop = filled & (ks < big) & (ks <= kt)
    is_tgt = filled & (kt < big) & (kt < ks)
    o_ks = O[rows, np.minimum(ks, width - 1)]
    stop_fill = (np.fmin(stop_px, o_ks) if side > 0 else np.fmax(stop_px, o_ks)) - side
    kl = np.where(np.isfinite(C) & after, cols, -1).max(1)
    close_px = np.where(kl >= 0, C[rows, np.maximum(kl, 0)], np.nan)
    exit_px = np.where(is_stop, stop_fill, np.where(is_tgt, tgt_px, close_px - side))
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.where(filled, side * (exit_px - entry) / stop, np.nan)
    filled = filled & np.isfinite(r)
    return {"valid": valid, "filled": filled, "minutes_to_fill": np.where(filled, kf - k0, -1),
            "outcome": np.where(is_tgt, 1, np.where(is_stop, -1, 0)), "r_gross": np.where(filled, r, np.nan),
            "ambiguous": filled & (ks < big) & (ks == kt)}


def _wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def summarise(res: dict, stop_rows: np.ndarray, tick_value: float, commission_rt: float) -> dict:
    """Outcome frequencies of the filled orders, the average result after commissions with its 95% range, and the
    no-edge reference (minus the commissions and one tick of slippage on the way in and out)."""
    f = res["filled"]
    n = int(f.sum())
    out = {"filled": n}
    if n == 0:
        return out
    oc = res["outcome"][f]
    comm = commission_rt / (stop_rows[f] * tick_value)
    r = res["r_gross"][f] - comm
    k_t = int((oc == 1).sum())
    mean = float(r.mean())
    se = float(r.std(ddof=1)) / math.sqrt(n) if n > 1 else float("nan")
    out.update({"target_first_pct": round(100 * k_t / n, 1), "target_first_95": _wilson(k_t, n),
                "stop_first_pct": round(100 * float((oc == -1).mean()), 1),
                "open_at_closeout_pct": round(100 * float((oc == 0).mean()), 1),
                "avg_r": round(mean, 3),
                "avg_r_95": [round(mean - 1.96 * se, 3), round(mean + 1.96 * se, 3)] if n > 1 else None,
                "no_edge_avg_r": round(-float((comm + 2 / stop_rows[f]).mean()), 3),
                "ambiguous_pct": round(100 * float(res["ambiguous"][f].mean()), 1)})
    return out


def breakeven_win_pct(r_mult: float, stop_ticks: int, commission_r: float, entry_slip_ticks: int) -> float:
    """The share of trades that must reach the target for a break-even if every trade ended at the target or the
    stop: wins R - entry slippage - commissions, losses 1 + entry slippage + 1 tick on the stop + commissions."""
    e = entry_slip_ticks / stop_ticks
    win = r_mult - e - commission_r
    loss = 1 + e + 1 / stop_ticks + commission_r
    return round(100 * loss / (win + loss), 1)


# ------------------------------------------------------------------------------------------------ the plan
def plan(md, account, symbol: str, side: str, price: float | None = None, risk_pct: float = 20.0,
         flat: str = FLAT_DEFAULT, stop_ticks: int | None = None, target_ticks: int | None = None,
         prices: dict | None = None, now: datetime | None = None) -> dict:
    """The bracket for one order. price=None: a market order; otherwise a limit at `price`. stop_ticks /
    target_ticks override the automatic picks (the odds are then for the trader's own bracket)."""
    from .. import universe
    c = universe.get(symbol)
    sym = c.data_symbol
    if sym not in PB.RTH:
        raise ValueError(f"No bracket planner for {symbol} (markets: {', '.join(PB.MARKETS)} and their micros).")
    side = side.upper()
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    s = 1 if side == "BUY" else -1
    tick, tv = float(c.tick_size), float(c.tick_value)
    now = now or datetime.now(ET)
    now = now.replace(tzinfo=ET) if now.tzinfo is None else now.astimezone(ET)
    clk = clock(now, flat)
    h = history(md, sym)
    if not h["real"]:
        raise ValueError("The bracket planner needs real 1-minute history; the app is running on simulated bars.")
    px = dict(prices or {})
    last = on_grid(float(px.get(sym) or h["bars"]["close"].iloc[-1]), tick)
    px[sym] = px.get(sym) or last
    nz = PB.noise(h["bars"], sym)
    unit = nz.get("m15_p80")
    if not unit or not np.isfinite(unit):
        raise ValueError("Not enough recent regular-session bars to measure the market's noise.")
    noise_ticks = max(MIN_STOP_TICKS, ticks_up(unit, tick))
    auto_stop = stop_ticks is None
    st = noise_ticks if auto_stop else int(stop_ticks)
    if st < 1:
        raise ValueError("The stop must be at least 1 tick.")
    if price is None:
        order_type, off_t, marketable = "MARKET", 0, True
        fill_px = on_grid(last + s * tick, tick)
    else:
        order_type = "LIMIT"
        lim = on_grid(float(price), tick)
        off_t = int(round(s * (last - lim) / tick))          # ticks below (buy) / above (sell) the market
        marketable = off_t <= 0
        fill_px = on_grid(last + s * min(1, -off_t) * tick, tick) if marketable else lim
    warnings, notes = [], []
    if not auto_stop and st < noise_ticks:
        warnings.append(f"Your stop ({st} ticks) sits inside the normal 15-minute swing ({noise_ticks} ticks, "
                        f"{noise_ticks * tick:g} points): most stop-outs that close are noise.")

    # ---- replay on the past sessions, every distance scaled to that session's noise
    k0, kF = clk["k0"], clk["kF"]
    planned = pd.Timestamp(clk["session"])
    before = (h["days"] < planned) & h["good"] & h["complete"]
    unit_now = _p80(h["rng"], np.flatnonzero(before)[-NOISE_SESSIONS:])
    rows = before & np.isfinite(h["units"])
    lam = h["units"][rows] / unit_now if np.isfinite(unit_now) and unit_now > 0 else np.ones(int(rows.sum()))
    O, H, L, C = (h[k][rows] for k in "OHLC")
    comm_rt = 2 * float(account.rules.commission_per_side)
    off_rows = np.where(off_t > 0, np.maximum(1, np.round(off_t * lam)), np.minimum(0, np.round(off_t * lam)))
    stop_rows = np.maximum(1, np.round(st * lam))
    entry_slip = 1 if marketable else 0

    def run(tgt_ticks: int, nominal: float | None = None) -> tuple[dict, dict]:
        res = replay(O, H, L, C, k0, kF, s, off_rows, stop_rows, np.maximum(1, np.round(tgt_ticks * lam)),
                     market=price is None)
        r_mult = tgt_ticks / st
        sm = summarise(res, stop_rows, tv, comm_rt)
        sm.update({"r": round(r_mult, 2), "r_nominal": nominal, "target_ticks": int(tgt_ticks),
                   "target_usd_per_contract": round(tgt_ticks * tv, 2),
                   "breakeven_win_pct": breakeven_win_pct(r_mult, st, comm_rt / (st * tv), entry_slip)})
        return res, sm

    days_used = h["days"][rows]
    hist = {"sessions": int(rows.sum()), "source": h["source"], "roll_adjusted": h.get("roll_adjusted", False),
            "left_out_by_audit": h.get("excluded", 0),
            "from": str(days_used[0].date()) if len(days_used) else None,
            "to": str(days_used[-1].date()) if len(days_used) else None}
    table, chosen = [], None
    cand = {r: max(1, int(math.floor(r * st + 0.5))) for r in TARGETS}
    if rows.sum() >= 5 and kF - k0 > 0:
        runs = {r: run(t, r) for r, t in cand.items()}
        table = [runs[r][1] for r in TARGETS]
        base = runs[TARGETS[0]][0]
        fills = base["filled"][base["valid"]]
        hist.update({"evaluated": int(base["valid"].sum()),
                     "fill_pct": round(100 * float(fills.mean()), 1) if len(fills) else None,
                     "fill_median_min": float(np.median(base["minutes_to_fill"][base["filled"]])) if fills.any() else None})
        if target_ticks is None:
            ok = [r for r in AUTO_R if runs[r][1].get("open_at_closeout_pct", 100) <= 50]
            if not fills.any():                         # nothing filled: nothing to shorten the target on
                ok = [AUTO_R[0]]
            pick = ok[0] if ok else AUTO_R[-1]
            tt, chosen = cand[pick], runs[pick][1]
            if not ok:
                warnings.append(f"Even a 1R target: {chosen.get('open_at_closeout_pct', 100):g}% of the filled orders were "
                                f"still open at the close-out ({flat}). Little room left in this session.")
            elif pick < AUTO_R[0]:
                notes.append(f"Target shortened to {pick:g}R: with a 2R target most filled orders would still be open "
                             f"at the close-out ({flat}) at this time of day.")
        else:
            tt = int(target_ticks)
            chosen = next((x for x in table if x["target_ticks"] == tt), None) or run(tt)[1]
        if rows.sum() < MIN_SESSIONS:
            warnings.append(f"Only {int(rows.sum())} past sessions: the ranges are wide.")
        if order_type == "LIMIT" and not marketable and len(fills) and fills.mean() < 0.3:
            warnings.append(f"This limit filled in only {100 * fills.mean():.0f}% of past sessions before the close-out "
                            f"(the same distance from the market, scaled to each day's noise).")
    else:
        tt = int(target_ticks) if target_ticks is not None else cand[AUTO_R[0]]
        warnings.append("No time left before the close-out: no odds computed." if kF - k0 <= 0 else
                        "Not enough past sessions to replay this order.")
    if tt < 1:
        raise ValueError("The target must be at least 1 tick.")
    if 0 < kF - k0 <= CUT:
        warnings.append(f"Less than {CUT} minutes before the close-out ({flat}): a resting limit is cancelled in the replay.")
    elif CUT < kF - k0 <= 60:
        warnings.append(f"{kF - k0} minutes before the close-out ({flat}): little time for the target.")

    # ---- size and the account's check
    size = account.risk_size(symbol, st, risk_pct, px)
    qty = max(1, int(size["contracts"]))
    check = account.pre_trade_check(symbol, s * qty, st, px)
    risk_ct = float(size["risk_per_contract"])
    if size["contracts"] == 0:
        warnings.append(f"At {risk_pct:g}% of the buffer (${size['risk_budget']:,.0f}) this stop allows 0 contracts: "
                        f"1 contract risks ${risk_ct:,.0f}.")
    if size["capped_by_max_contracts"]:
        notes.append("Size capped by the account's maximum contracts.")

    # ---- context: the daily trend, volatility and releases before the close-out
    rg = PB.regime(md.daily[sym])
    if (rg.get("label") == "Uptrend" and s < 0) or (rg.get("label") == "Downtrend" and s > 0):
        warnings.append(f"{'Short' if s < 0 else 'Long'} against the daily {rg['label'].lower()} (a weak tilt in our "
                        "research, not an edge either way).")
    if rg.get("vol_state") == "High volatility":
        notes.append("Volatility is in the top fifth of the last year: the noise stop is wider, so the same dollar risk "
                     "buys fewer contracts.")
    if order_type == "LIMIT" and marketable:
        notes.append("The limit is at or through the market: it fills at once, at about the current price.")
    events = []
    try:
        calendar = PB.events_for(sym, clk["start"])
    except Exception:  # noqa: BLE001
        calendar = []
        warnings.append("The release calendar is unavailable: check CHAMELEON's lockouts before you trade.")
    for e in calendar:
        t = datetime.fromisoformat(f"{e['day']}T{e['time']}").replace(tzinfo=ET)
        if t + timedelta(minutes=PB.LOCKOUT[1]) >= clk["start"] and t - timedelta(minutes=PB.LOCKOUT[0]) <= clk["flat"]:
            events.append(e)
            day = f" ({e['day']})" if e["day"] != clk["flat"].date().isoformat() else ""
            warnings.append(f"{e['name']} at {e['time']}{day}: CHAMELEON lockout {e['lockout_from']}-{e['lockout_to']}. "
                            "A resting order can fill or stop out inside it.")
    notes.append("Frequencies of the same order at the same time of day in past sessions, every distance scaled to that "
                 "day's noise: a description of the past, not a forecast. The average result is the fair comparison: "
                 "with no edge it is about minus the costs.")
    stop_px = on_grid(fill_px - s * st * tick, tick)
    tgt_px = on_grid(fill_px + s * tt * tick, tick)
    return {"symbol": c.symbol, "data_symbol": sym, "side": side, "order_type": order_type, "last": last,
            "limit": None if price is None else on_grid(float(price), tick),
            "limit_offset_ticks": None if price is None else off_t,
            "marketable": bool(marketable and price is not None), "expected_fill": fill_px, "tick": tick,
            "stop": {"price": stop_px, "ticks": st, "points": round(st * tick, 10), "usd_per_contract": round(st * tv, 2),
                     "auto": auto_stop, "noise_ticks": noise_ticks, "noise_points": round(float(unit), 6),
                     "basis": "Just outside the normal 15-minute swing (80th percentile of the regular session's 15-minute "
                              "ranges, last 20 sessions; CHAMELEON's minimum stop)."},
            "target": {"price": tgt_px, "ticks": tt, "r": round(tt / st, 2), "usd_per_contract": round(tt * tv, 2),
                       "auto": target_ticks is None,
                       "basis": "2x the stop, shortened to 1.5x or 1x when most filled orders would still be open at the "
                                "close-out."},
            "size": {"contracts": qty, "risk_pct": risk_pct, "risk_budget": round(float(size["risk_budget"]), 2),
                     "risk_per_contract": round(risk_ct, 2), "risk_total": round(risk_ct * qty, 2),
                     "capped_by_max_contracts": bool(size["capped_by_max_contracts"]),
                     "commission_round_turn": comm_rt},
            "check": check, "history": hist, "chosen": chosen, "targets": table,
            "context": {"regime": rg.get("label"), "bias": rg.get("bias"), "vol_state": rg.get("vol_state"),
                        "events": events, "flat_time": flat, "session": clk["session"].isoformat(),
                        "minutes_to_closeout": clk["minutes_left"], "clock_note": clk["note"]},
            "warnings": warnings, "notes": notes, "generated": now.strftime("%Y-%m-%d %H:%M ET")}
