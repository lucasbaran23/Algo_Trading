"""PREMIA: eight documented, prop-compatible strategies on the audited 1-minute history (results: docs/PREMIA.md).

PRE-REGISTERED 2026-12-04, before any result of these rules was seen on this data (commit "Pre-register PREMIA" holds
this text before the first run). Nothing is tuned: each strategy runs exactly as written and every result is reported.

DATA   Roll-adjusted 1-minute bars (rolls.adjusted_m1 over strategylab.data.load_minutes), bar-open New York stamps,
       checked by app.data.audit (docs/DATA_AUDIT.md). Session D runs from 18:00 on the evening before to 17:00 on D.
       Sessions the audit leaves out (expiring-contract roll lag, source gaps, thin days: audit.excluded_sessions) are
       not traded, and a rule that reads the previous session's prices needs that session too.
       A price "at T" is the open of the first bar in [T, T+5 min); "before T" is the close of the last bar in
       [T-5 min, T); a missing price means no trade.
       Training: sessions 2019-07-08 to 2023-12-29. Holdout: 2024-01-02 to 2026-12-01.
FILLS  Market orders at those prices with 1 tick of slippage on every entry and every exit. No rule has a stop inside
       a bar, so the OHLC model and the strict worst case coincide.
COSTS  $1.50 per round turn per micro (MES MNQ MYM MGC MCL), $4.50 per NG contract (no micro): the trader's contracts.
UNITS  Every trade risks the same: R = net $ per contract / sigma$, sigma$ = standard deviation of the last 20
       session-to-session changes of the price before 16:00, x the contract's point value (known before the session).
PROP   Every position opens and closes inside one session, flat by 16:00 New York (the firms' close-out rule).

STRATEGIES (source; markets)
 S1 Overnight drift (Boyarchenko, Larsen & Whelan 2023, RFS; Cliff, Cooper & Gulen 2008; ES NQ YM):
    long at 18:00, out at 09:30, every session.
 S2 Overnight drift after closing selling (Boyarchenko, Larsen & Whelan 2023, inventory channel; ES NQ YM): S1 only
    after a session whose last half hour fell (price before 16:00 < price at 15:30).
 S3 Noise-area intraday momentum (Zarattini, Aziz & Barbon 2024; ES NQ YM): O = price at 09:30, C = price before 16:00
    of the previous session. For each check m = 10:00, 10:30, ..., 15:30: sigma(m) = mean over the previous 14
    sessions with data (not left out) of |price before m / O - 1|, upper = max(O, C) x (1 + sigma(m)),
    lower = min(O, C) x (1 - sigma(m)), VWAP from 09:30. At each check (p = price before m): a long exits if
    p < max(upper, VWAP), a short if p > min(lower, VWAP); then, if flat, long if p > upper, short if p < lower
    (after an exit, the same direction waits for the next check); fills at m. Flat at the close (price before
    16:00). FOMC decision days skipped.
 S4 Last-half-hour momentum (Baltussen, Da, Lammers & Martens 2021, JFE; all six): close E = 16:00 ES NQ YM, 13:30 GC,
    14:30 CL NG. Direction = sign of (price before E-30 min) - (previous session's price before E); held from E-30 min
    to the price before E. FOMC decision days skipped.
 S5 Gold overnight (Blose, Gondhalekar & Kort 2018, J. Econ. Finance; GC): long 18:00 -> 08:20.
 S6 Gold day session (same paper: negative day returns; GC): short 08:20 -> price before 13:30.
 S7 Time-series momentum (Moskowitz, Ooi & Pedersen 2012; Hurst, Ooi & Pedersen 2017; all six): w = mean of the signs
    of the 21-, 63- and 252-session changes of the price before 16:00, to the previous session; held 18:00 -> price
    before 16:00 every session (re-entered daily: the flat rule), size |w| R in the direction of w. Lookback prices
    come from every session with a price (excluded sessions too).
 S8 Turn of the month (Lakonishok & Smidt 1988; McConnell & Xu 2008; ES NQ YM): long 18:00 -> price before 16:00 on
    the last session of each month and the first three of the next.
 P7 All-premia portfolio, no selection (all six): the equal-R sum of S1, S3, S4, S5, S6, S7 and S8 (S2 is a subset of
    S1 and stays out), every trade exactly as in its own rule. Judged like a strategy (positive in 4 of 6 markets).

GATES  (docs/RESEARCH_STANDARD.md) t on the daily P&L in R summed over the strategy's markets (clustered by day; days
       with a trade), profit factor on those days.
       training: t >= 2.5, PF >= 1.15, positive in most of its markets (2 of 3, 4 of 6, 1 of 1);
       holdout: t >= 2.0, PF >= 1.15, 100+ trades.
       PROFITABLE = passes both. Holdout figures are shown for every strategy; one that failed training stays failed.
       Snooping: Hansen's SPA over the nine training series; deflated Sharpe of each against the nine.
PORTFOLIO  Equal-R sum of the single strategies (S1-S8) that pass training (none -> no portfolio), same holdout gate.
PROP REPLAY  Strategies (and P7) that pass training, and the portfolio. Contracts per trade = floor(w x k% of the
       firm's max drawdown / sigma$), k = 5, 10, 15, 20, 25, 30; a day's contracts are scaled down to the firm's limit
       (a micro = 1/10). Day paths from the minute bars: realised P&L, lowest and highest open P&L (sum of the trades' worst and
       best excursions). An evaluation starts on every session with 60 sessions ahead (innout_prop.replay), Topstep /
       Apex / Take Profit Trader / MyFundedFutures 50K. k is chosen on evaluations started in training; the holdout is
       shown at every k beside a no-edge baseline: the same days and sizes, each day's direction a fair coin (50 draws).

    cd backend && DATA_MODE=live python -m app.lab.premia      # -> data/lab/premia_results.json, docs/PREMIA.md
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "data" / "lab" / "premia_results.json"
OUT_MD = ROOT.parent / "docs" / "PREMIA.md"
MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
IDX = ["ES", "NQ", "YM"]
MICRO = {"ES": True, "NQ": True, "YM": True, "GC": True, "CL": True, "NG": False}
TRAIN = (pd.Timestamp("2019-07-08"), pd.Timestamp("2023-12-29"))
HOLD = (pd.Timestamp("2024-01-02"), pd.Timestamp("2026-12-01"))
CLOSE_E = {"ES": 960, "NQ": 960, "YM": 960, "GC": 810, "CL": 870, "NG": 870}       # minutes after midnight, New York
# FOMC decision days before the app's calendar starts (2021); 2020-03-15 was a Sunday: its session is 2020-03-16
FOMC_2019_2020 = ["2019-07-31", "2019-09-18", "2019-10-30", "2019-12-11", "2020-01-29", "2020-03-03", "2020-03-16",
                  "2020-04-29", "2020-06-10", "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16"]
STRATS = {
    "S1": ("Overnight drift", "Boyarchenko, Larsen & Whelan (2023); Cliff, Cooper & Gulen (2008)", IDX),
    "S2": ("Overnight drift after closing selling", "Boyarchenko, Larsen & Whelan (2023), inventory channel", IDX),
    "S3": ("Noise-area intraday momentum", "Zarattini, Aziz & Barbon (2024)", IDX),
    "S4": ("Last-half-hour momentum", "Baltussen, Da, Lammers & Martens (2021)", MARKETS),
    "S5": ("Gold overnight", "Blose, Gondhalekar & Kort (2018)", ["GC"]),
    "S6": ("Gold day-session short", "Blose, Gondhalekar & Kort (2018)", ["GC"]),
    "S7": ("Time-series momentum", "Moskowitz, Ooi & Pedersen (2012); Hurst, Ooi & Pedersen (2017)", MARKETS),
    "S8": ("Turn of the month", "Lakonishok & Smidt (1988); McConnell & Xu (2008)", IDX),
    "P7": ("All-premia portfolio (no selection)", "equal-R sum of S1, S3, S4, S5, S6, S7, S8", MARKETS),
}
P7_MEMBERS = ["S1", "S3", "S4", "S5", "S6", "S7", "S8"]
KS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30)
HORIZON = 60
COLS = ["session", "market", "side", "w", "entry", "exit", "net_usd", "gross_usd", "cost_usd", "mae_usd", "mfe_usd",
        "sigma_usd", "R"]


# ------------------------------------------------------------------------------------------------ one market
class Mkt:
    """One market's roll-adjusted minute bars with session keys and the per-session prices the rules read."""

    def __init__(self, sym: str, m1: pd.DataFrame, excluded=(), tick: float | None = None, pv_full: float | None = None):
        if tick is None or pv_full is None:
            from .. import universe
            c = universe.get(sym)
            tick, pv_full = float(c.tick_size), float(c.point_value)
        self.sym, self.tick = sym, float(tick)
        self.pv = float(pv_full) / (10 if MICRO.get(sym, False) else 1)
        self.cost = 1.50 if MICRO.get(sym, False) else 4.50
        self.m1 = m1
        idx = pd.DatetimeIndex(m1.index)
        self.sess = np.asarray((idx + pd.Timedelta(hours=6)).normalize())
        self.mod = np.asarray(idx.hour * 60 + idx.minute)
        self.O, self.H, self.L, self.C, self.V = (m1[k].to_numpy(np.float64) for k in "ohlcv")
        days = pd.DatetimeIndex(np.unique(self.sess))
        self.days = days[days.dayofweek < 5]
        ex = set(pd.DatetimeIndex(list(excluded))) if len(excluded) else set()
        self.ok = pd.Series([d not in ex for d in self.days], index=self.days)
        self.close16 = self.before(960).reindex(self.days)
        self.sigma_usd = self.close16.dropna().diff().rolling(20, min_periods=15).std().shift(1).reindex(self.days) * self.pv

    def _group(self, vals: np.ndarray, sel: np.ndarray, how: str) -> pd.Series:
        s = pd.Series(vals[sel]).groupby(self.sess[sel])
        out = getattr(s, how)()
        out.index = pd.DatetimeIndex(out.index)
        return out.reindex(self.days)

    def at(self, minute: int) -> pd.Series:
        """Open of the first bar in [minute, minute + 5) of each session (18:00 belongs to the session it opens)."""
        sel = (self.mod >= minute) & (self.mod < minute + 5)
        return self._group(self.O, sel, "first")

    def before(self, minute: int) -> pd.Series:
        """Close of the last bar in [minute - 5, minute) of each session."""
        sel = (self.mod >= minute - 5) & (self.mod < minute)
        return self._group(self.C, sel, "last")

    def window(self, start: int, end: int) -> tuple[pd.Series, pd.Series]:
        """Lowest low and highest high of each session's bars from `start` to `end` (minutes; start > end wraps
        through midnight, e.g. 18:00 -> 09:30)."""
        sel = ((self.mod >= start) | (self.mod < end)) if start > end else ((self.mod >= start) & (self.mod < end))
        return self._group(self.L, sel, "min"), self._group(self.H, sel, "max")

    def prev_ok(self) -> pd.Series:
        """The previous calendar session exists (at most 4 days back) and is traded."""
        prev = pd.Series(self.days, index=self.days).shift(1)
        near = (self.days - pd.DatetimeIndex(prev.fillna(self.days[0]))).days <= 4
        return pd.Series(np.asarray(near) & self.ok.shift(1, fill_value=False).to_numpy(), index=self.days) & prev.notna()

    def rth(self):
        """Each session's 09:30-15:59 minute bars as (sessions, 390) arrays (NaN where no bar)."""
        sel = (self.mod >= 570) & (self.mod < 960)
        s = self.sess[sel]
        days = pd.DatetimeIndex(np.unique(s))
        row = days.searchsorted(pd.DatetimeIndex(s))
        col = self.mod[sel] - 570
        out = []
        for a in (self.O, self.H, self.L, self.C, self.V):
            z = np.full((len(days), 390), np.nan)
            z[row, col] = a[sel]
            out.append(z)
        return days, out


def trades(mk: Mkt, sessions, side, entry_raw, exit_raw, lo_raw, hi_raw, w=1.0) -> pd.DataFrame:
    """Trade rows from raw prices (before slippage): 1 tick against us on entry and exit, the commission, the worst
    and best open P&L over the holding bars (from the entry fill), and R."""
    side = np.broadcast_to(np.asarray(side, float), np.shape(entry_raw)).astype(float)
    w = np.broadcast_to(np.asarray(w, float), np.shape(entry_raw)).astype(float)
    t = mk.tick
    ent = np.asarray(entry_raw, float) + side * t
    ext = np.asarray(exit_raw, float) - side * t
    lo, hi = np.asarray(lo_raw, float), np.asarray(hi_raw, float)
    gross = side * (ext - ent) * mk.pv
    mae = np.where(side > 0, lo - ent, ent - hi) * mk.pv
    mfe = np.where(side > 0, hi - ent, ent - lo) * mk.pv
    sig = mk.sigma_usd.reindex(pd.DatetimeIndex(sessions)).to_numpy()
    net = gross - mk.cost
    df = pd.DataFrame({"session": pd.DatetimeIndex(sessions), "market": mk.sym, "side": side, "w": w, "entry": ent,
                       "exit": ext, "net_usd": net, "gross_usd": gross, "cost_usd": mk.cost, "mae_usd": np.minimum(mae, 0),
                       "mfe_usd": np.maximum(mfe, 0), "sigma_usd": sig, "R": net / sig * w})
    return df[np.isfinite(df["R"]) & np.isfinite(df["entry"]) & np.isfinite(df["exit"])].reset_index(drop=True)


def _frame(mk: Mkt, **cols) -> pd.DataFrame:
    return pd.DataFrame(cols, index=mk.days)


# ------------------------------------------------------------------------------------------------ the rules
def s1(mk: Mkt, after_closing_selling: bool = False) -> pd.DataFrame:
    f = _frame(mk, e=mk.at(1080), x=mk.at(570))
        # 18:00 open of session D (the evening before) and 09:30 open of D
    f["lo"], f["hi"] = mk.window(1080, 570)
    use = mk.ok & f["e"].notna() & f["x"].notna()
    if after_closing_selling:
        last = mk.before(960) - mk.at(930)                       # previous session's last half hour (15:30 -> 16:00)
        use &= mk.prev_ok() & (last.shift(1) < 0)
    f = f[use]
    return trades(mk, f.index, 1.0, f["e"], f["x"], f["lo"], f["hi"])


def s2(mk: Mkt) -> pd.DataFrame:
    return s1(mk, after_closing_selling=True)


def _first_valid(a: np.ndarray) -> np.ndarray:
    ok = ~np.isnan(a)
    k = np.where(ok.any(1), ok.argmax(1), 0)
    v = a[np.arange(len(a)), k]
    return np.where(ok.any(1), v, np.nan)


def _last_valid(a: np.ndarray) -> np.ndarray:
    return _first_valid(a[:, ::-1])


def s3(mk: Mkt, fomc: set) -> pd.DataFrame:
    days, (O, H, L, C, V) = mk.rth()
    checks = list(range(30, 361, 30))                            # 10:00 ... 15:30 as offsets from 09:30
    t = mk.tick
    o930 = _first_valid(O[:, :5])
    close = _last_valid(C[:, 385:390])                           # price before 16:00
    pb = {m: _last_valid(C[:, m - 5:m]) for m in checks}
    fo = {m: _first_valid(O[:, m:m + 5]) for m in checks}
    tpv = np.nan_to_num((H + L + C) / 3 * V)
    vv = np.nan_to_num(V)
    ctpv, cv = np.cumsum(tpv, 1), np.cumsum(vv, 1)
    vwap = {m: np.where(cv[:, m - 1] > 0, ctpv[:, m - 1] / np.where(cv[:, m - 1] > 0, cv[:, m - 1], 1), np.nan) for m in checks}
    ok = mk.ok.reindex(days, fill_value=False).to_numpy() & np.isfinite(o930)
    sig = {}
    for m in checks:                                             # mean move of the previous 14 sessions with data
        mv = pd.Series(np.abs(pb[m] / o930 - 1), index=days)
        good = ok & np.isfinite(mv.to_numpy())
        sig[m] = mv[good].rolling(14, min_periods=14).mean().shift(1).reindex(days).to_numpy()
    prev_close = pd.Series(close, index=days).shift(1).to_numpy()
    gap = np.r_[99, (days[1:] - days[:-1]).days]
    prev_good = np.r_[False, ok[:-1]] & (gap <= 4)
    is_fomc = np.asarray([d.strftime("%Y-%m-%d") in fomc for d in days])
    rows = []
    for i in range(len(days)):
        if not (ok[i] and prev_good[i] and np.isfinite(prev_close[i]) and not is_fomc[i]
                and all(np.isfinite(sig[m][i]) for m in checks)):
            continue
        up_b, dn_b = max(o930[i], prev_close[i]), min(o930[i], prev_close[i])
        pos, ent_px, ent_m = 0, np.nan, -1

        def close_trade(px_raw, m_out):
            seg_l, seg_h = L[i, ent_m:m_out], H[i, ent_m:m_out]
            lo = float(np.nanmin(np.r_[seg_l[np.isfinite(seg_l)], ent_px, px_raw]))
            hi = float(np.nanmax(np.r_[seg_h[np.isfinite(seg_h)], ent_px, px_raw]))
            rows.append((days[i], pos, ent_px, px_raw, lo, hi))

        for m in checks:
            p, f = pb[m][i], fo[m][i]
            if not (np.isfinite(p) and np.isfinite(f)):
                continue
            ub, lb = up_b * (1 + sig[m][i]), dn_b * (1 - sig[m][i])
            vw = vwap[m][i]
            out_dir = 0
            if pos == 1 and p < (max(ub, vw) if np.isfinite(vw) else ub):
                close_trade(f, m); out_dir, pos = 1, 0
            elif pos == -1 and p > (min(lb, vw) if np.isfinite(vw) else lb):
                close_trade(f, m); out_dir, pos = -1, 0
            if pos == 0:
                if p > ub and out_dir != 1:
                    pos, ent_px, ent_m = 1, f, m
                elif p < lb and out_dir != -1:
                    pos, ent_px, ent_m = -1, f, m
        if pos != 0:
            if np.isfinite(close[i]):
                close_trade(close[i], 390)
            else:                                                # no closing price: out at the last bar
                last = _last_valid(C[i:i + 1, ent_m:390])[0]
                close_trade(last, 390)
    if not rows:
        return pd.DataFrame(columns=COLS)
    r = pd.DataFrame(rows, columns=["s", "side", "e", "x", "lo", "hi"])
    return trades(mk, r["s"], r["side"].to_numpy(float), r["e"], r["x"], r["lo"], r["hi"])


def s4(mk: Mkt, fomc: set) -> pd.DataFrame:
    E = CLOSE_E[mk.sym]
    f = _frame(mk, ref=mk.before(E - 30), e=mk.at(E - 30), x=mk.before(E))
    f["prevE"] = f["x"].shift(1)
    f["lo"], f["hi"] = mk.window(E - 30, E)
    d = np.sign(f["ref"] - f["prevE"])
    no_fomc = pd.Series([x.strftime("%Y-%m-%d") not in fomc for x in mk.days], index=mk.days)
    use = mk.ok & mk.prev_ok() & no_fomc & f[["e", "x", "ref", "prevE"]].notna().all(axis=1) & (d != 0)
    f, d = f[use], d[use]
    return trades(mk, f.index, d.to_numpy(float), f["e"], f["x"], f["lo"], f["hi"])


def s5(mk: Mkt) -> pd.DataFrame:
    f = _frame(mk, e=mk.at(1080), x=mk.at(500))
    f["lo"], f["hi"] = mk.window(1080, 500)
    f = f[mk.ok & f["e"].notna() & f["x"].notna()]
    return trades(mk, f.index, 1.0, f["e"], f["x"], f["lo"], f["hi"])


def s6(mk: Mkt) -> pd.DataFrame:
    f = _frame(mk, e=mk.at(500), x=mk.before(810))
    f["lo"], f["hi"] = mk.window(500, 810)
    f = f[mk.ok & f["e"].notna() & f["x"].notna()]
    return trades(mk, f.index, -1.0, f["e"], f["x"], f["lo"], f["hi"])


def tsmom_weight(close16: pd.Series) -> pd.Series:
    """w for each session from the prices before 16:00 of the sessions before it (21, 63, 252 sessions back)."""
    c = close16.dropna()
    s = sum(np.sign(c - c.shift(k)) for k in (21, 63, 252)) / 3.0
    return s.shift(1).reindex(close16.index)                     # decided before the session opens


def s7(mk: Mkt) -> pd.DataFrame:
    w = tsmom_weight(mk.close16)
    f = _frame(mk, e=mk.at(1080), x=mk.before(960), w=w)
    f["lo"], f["hi"] = mk.window(1080, 960)
    f = f[mk.ok & f["e"].notna() & f["x"].notna() & f["w"].notna() & (f["w"] != 0)]
    return trades(mk, f.index, np.sign(f["w"]).to_numpy(float), f["e"], f["x"], f["lo"], f["hi"], w=f["w"].abs().to_numpy())


def tom_sessions(calendar: pd.DatetimeIndex) -> set:
    cal = pd.DatetimeIndex(calendar).sort_values()
    ym = cal.year * 12 + cal.month
    out = set()
    for k in np.unique(ym):
        sel = cal[ym == k]
        out.add(sel[-1])                                         # last session of the month
        out.update(sel[:3])                                      # first three
    first, last = cal[0], cal[-1]
    # the first month's first sessions and the last month's last session are only certain inside the data
    return {d for d in out if not (d.year * 12 + d.month == first.year * 12 + first.month and d in cal[:3] and first.day > 3)
            and not (d.year * 12 + d.month == last.year * 12 + last.month and d == last)}


def s8(mk: Mkt, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    tom = tom_sessions(calendar)
    f = _frame(mk, e=mk.at(1080), x=mk.before(960))
    f["lo"], f["hi"] = mk.window(1080, 960)
    f = f[mk.ok & f["e"].notna() & f["x"].notna() & pd.Series([d in tom for d in mk.days], index=mk.days)]
    return trades(mk, f.index, 1.0, f["e"], f["x"], f["lo"], f["hi"])


def run_rules(mk: dict, fomc: set, calendar: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    out = {}
    for key, (_, _, mkts) in STRATS.items():
        if key == "P7":
            continue
        parts = []
        for sym in mkts:
            m = mk[sym]
            fn = {"S1": lambda: s1(m), "S2": lambda: s2(m), "S3": lambda: s3(m, fomc), "S4": lambda: s4(m, fomc),
                  "S5": lambda: s5(m), "S6": lambda: s6(m), "S7": lambda: s7(m), "S8": lambda: s8(m, calendar)}[key]
            parts.append(fn())
        tr = pd.concat([p for p in parts if len(p)], ignore_index=True) if any(len(p) for p in parts) else pd.DataFrame(columns=COLS)
        out[key] = tr.sort_values(["session", "market"]).reset_index(drop=True)
    out["P7"] = pd.concat([out[k] for k in P7_MEMBERS], ignore_index=True).sort_values(["session", "market"]).reset_index(drop=True)
    return out


# ------------------------------------------------------------------------------------------------ statistics
def _period(tr: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> pd.DataFrame:
    return tr[(tr["session"] >= a) & (tr["session"] <= b)]


def stats(tr: pd.DataFrame, markets: list[str]) -> dict:
    if not len(tr):
        return {"trades": 0, "days": 0}
    daily = tr.groupby("session")["R"].sum()
    x = daily.to_numpy()
    n = len(x)
    sd = x.std(ddof=1) if n > 1 else float("nan")
    pos, neg = x[x > 0].sum(), -x[x < 0].sum()
    eq = np.cumsum(x)
    dd = float((eq - np.maximum.accumulate(np.r_[0.0, eq])[1:]).min())
    by_m = {}
    for m in markets:
        z = tr[tr["market"] == m].groupby("session")["R"].sum().to_numpy()
        by_m[m] = {"trades": int(len(tr[tr["market"] == m])), "R": round(float(z.sum()), 1),
                   "t": round(float(z.mean() / z.std(ddof=1) * math.sqrt(len(z))), 2) if len(z) > 2 and z.std() > 0 else None}
    yrs = daily.groupby(daily.index.year).sum()
    months = daily.groupby([daily.index.year, daily.index.month]).sum()
    span_years = max((daily.index[-1] - daily.index[0]).days / 365.25, 1e-9)
    return {"trades": int(len(tr)), "days": int(n), "R_total": round(float(x.sum()), 1),
            "R_per_day": round(float(x.mean()), 4), "t": round(float(x.mean() / sd * math.sqrt(n)), 2) if sd > 0 else None,
            "pf": round(float(pos / neg), 3) if neg > 0 else None, "win_days_pct": round(100 * float((x > 0).mean()), 1),
            "R_per_year": round(float(x.sum() / span_years), 1),
            "sharpe_annual": round(float(x.sum() / span_years / (sd * math.sqrt(n / span_years))), 2) if sd > 0 else None,
            "max_dd_R": round(dd, 1), "worst_day_R": round(float(x.min()), 2), "worst_month_R": round(float(months.min()), 2),
            "markets_positive": int(sum(1 for v in by_m.values() if v["R"] > 0)), "by_market": by_m,
            "by_year": {int(k): round(float(v), 1) for k, v in yrs.items()},
            "win_trades_pct": round(100 * float((tr["R"] > 0).mean()), 1)}


def need_markets(markets: list[str]) -> int:
    return {1: 1, 3: 2, 6: 4}.get(len(markets), len(markets) // 2 + 1)


def gate_train(s: dict, markets: list[str]) -> dict:
    ok = {"t>=2.5": (s.get("t") or 0) >= 2.5, "PF>=1.15": (s.get("pf") or 0) >= 1.15,
          f"positive in >= {need_markets(markets)} of {len(markets)}": s.get("markets_positive", 0) >= need_markets(markets)}
    return {"checks": ok, "pass": all(ok.values())}


def gate_hold(s: dict) -> dict:
    ok = {"t>=2.0": (s.get("t") or 0) >= 2.0, "PF>=1.15": (s.get("pf") or 0) >= 1.15, "100+ trades": s.get("trades", 0) >= 100}
    return {"checks": ok, "pass": all(ok.values())}


def daily_matrix(res: dict[str, pd.DataFrame], cal: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame({k: tr.groupby("session")["R"].sum().reindex(cal, fill_value=0.0) for k, tr in res.items()})


# ------------------------------------------------------------------------------------------------ prop replay
def prop_days(tr: pd.DataFrame, cal: pd.DatetimeIndex, k: float, rules) -> np.ndarray:
    """Per session: gross $, costs $, sum of worst and best open P&L $ at risk k (fraction of the max drawdown)."""
    if not len(tr):
        return np.zeros((len(cal), 4))
    n = np.floor(tr["w"].to_numpy() * k * rules.max_dd / tr["sigma_usd"].to_numpy())
    full_eq = np.where(tr["market"].map(MICRO).to_numpy(), 0.1, 1.0)
    tmp = pd.DataFrame({"session": tr["session"], "n": n, "fe": n * full_eq})
    load = tmp.groupby("session")["fe"].transform("sum").to_numpy()
    scale = np.where(load > rules.max_contracts, rules.max_contracts / np.maximum(load, 1e-9), 1.0)
    n = np.floor(n * scale)
    g = pd.DataFrame({"session": tr["session"], "G": n * tr["gross_usd"].to_numpy(), "K": n * tr["cost_usd"].to_numpy(),
                      "A": n * tr["mae_usd"].to_numpy(), "F": n * tr["mfe_usd"].to_numpy()})
    d = g.groupby("session")[["G", "K", "A", "F"]].sum().reindex(cal, fill_value=0.0)
    return d.to_numpy()


def paths(D4: np.ndarray, signs: np.ndarray | None = None) -> np.ndarray:
    """[realised, lowest, highest] per session for innout_prop.replay; signs flips each day's direction (coin)."""
    G, K, A, F = D4.T
    s = np.ones(len(G)) if signs is None else signs
    real = s * G - K
    lo = np.minimum(0.0, np.where(s > 0, A, -F) - K)
    hi = np.maximum(0.0, np.where(s > 0, F, -A))
    return np.stack([real, lo, hi], 1)


def prop_replay(tr: pd.DataFrame, cal: pd.DatetimeIndex, draws: int = 50) -> dict:
    from ..research.propsim import firm_rules
    from . import innout_prop as IP
    i_tr = np.flatnonzero((cal >= TRAIN[0]) & (cal <= TRAIN[1]))
    i_ho = np.flatnonzero((cal >= HOLD[0]) & (cal <= HOLD[1]))
    starts_tr = i_tr[i_tr + HORIZON <= i_tr[-1] + 1]
    starts_ho = i_ho[i_ho + HORIZON <= len(cal)]
    out = {}
    for firm, plan in IP.FIRMS:
        rules = firm_rules(firm, plan)
        rows = {}
        for k in KS:
            D4 = prop_days(tr, cal, k, rules)
            P = paths(D4)
            rows[k] = {"train": IP.replay(P, rules, starts_tr), "holdout": IP.replay(P, rules, starts_ho),
                       "days_traded_holdout": int((np.abs(D4[i_ho, 0]) > 0).sum())}
        best_k = max(KS, key=lambda k: (rows[k]["train"]["pass_pct"], -rows[k]["train"]["fail_pct"]))
        D4 = prop_days(tr, cal, best_k, rules)
        coin = {"train": [], "holdout": []}
        for j in range(draws):
            sg = np.random.default_rng(7000 + j).choice([-1.0, 1.0], len(cal))
            P = paths(D4, sg)
            coin["train"].append(IP.replay(P, rules, starts_tr)["pass_pct"])
            coin["holdout"].append(IP.replay(P, rules, starts_ho)["pass_pct"])
        out[rules.name] = {"k_chosen_on_training": best_k,
                           "by_k": {str(k): v for k, v in rows.items()},
                           "chosen_holdout": rows[best_k]["holdout"],
                           "coin_flip_holdout_pass_pct": round(float(np.mean(coin["holdout"])), 1),
                           "coin_flip_holdout_5_95": [round(float(np.percentile(coin["holdout"], 5)), 1),
                                                      round(float(np.percentile(coin["holdout"], 95)), 1)],
                           "coin_flip_train_pass_pct": round(float(np.mean(coin["train"])), 1)}
    return out


# ------------------------------------------------------------------------------------------------ run
def load(md) -> tuple[dict, set, pd.DatetimeIndex]:
    from ..chameleon.engine import fomc_days
    from ..data import audit as AU
    from ..strategylab import data as SD
    from . import rolls as R
    mk = {}
    for sym in MARKETS:
        m1 = R.adjusted_m1(SD.load_minutes(md, sym)[0], sym)
        ex = AU.excluded_sessions(m1, sym)
        mk[sym] = Mkt(sym, m1, set(ex["lag"]) | set(ex["gap"]) | set(ex["thin"]))
        mk[sym].excluded_counts = {k: len(v) for k, v in ex.items()}
        print(sym, len(m1), "bars", {k: len(v) for k, v in ex.items()}, flush=True)
    fomc = set(fomc_days()) | set(FOMC_2019_2020)
    cal = mk["ES"].days
    return mk, fomc, cal


def evaluate(res: dict[str, pd.DataFrame], cal: pd.DatetimeIndex) -> dict:
    from . import search as SR
    rep = {}
    for key, (name, src, mkts) in STRATS.items():
        tr = res[key]
        a, b = _period(tr, *TRAIN), _period(tr, *HOLD)
        st_a, st_b = stats(a, mkts), stats(b, mkts)
        rep[key] = {"name": name, "source": src, "markets": mkts, "train": st_a, "holdout": st_b,
                    "gate_train": gate_train(st_a, mkts), "gate_holdout": gate_hold(st_b)}
        rep[key]["profitable"] = rep[key]["gate_train"]["pass"] and rep[key]["gate_holdout"]["pass"]
    cal_tr = cal[(cal >= TRAIN[0]) & (cal <= TRAIN[1])]
    X = daily_matrix({k: _period(v, *TRAIN) for k, v in res.items()}, cal_tr)
    sr_trials = (X.mean() / X.std(ddof=1)).to_numpy()
    for key in STRATS:
        rep[key]["deflated_sharpe_train"] = SR.deflated_sharpe(X[key].to_numpy(), sr_trials)
    spa = SR.spa_test(X.to_numpy(), B=2000)
    return {"strategies": rep, "spa_train": spa,
            "correlation_train": X.corr().round(2).to_dict()}


def main() -> None:
    from datetime import datetime, timezone
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    mk, fomc, cal = load(md)
    cal = cal[cal <= HOLD[1]]
    res = {k: v[v["session"] <= HOLD[1]].reset_index(drop=True) for k, v in run_rules(mk, fomc, cal).items()}
    for k, tr in res.items():
        print(k, STRATS[k][0], "trades", len(tr), flush=True)
    out = evaluate(res, cal)
    out["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out["excluded_sessions"] = {s: m.excluded_counts for s, m in mk.items()}
    passed = [k for k, v in out["strategies"].items() if v["gate_train"]["pass"]]
    out["passed_training"] = passed
    members = [k for k in passed if k != "P7"]                   # the portfolio of passers holds single strategies
    if passed:
        out["prop"] = {k: prop_replay(res[k], cal) for k in passed}
    if members:
        port = pd.concat([res[k] for k in members], ignore_index=True)
        mk_all = sorted(set(port["market"]))
        out["portfolio"] = {"members": members, "train": stats(_period(port, *TRAIN), mk_all),
                            "holdout": stats(_period(port, *HOLD), mk_all)}
        out["portfolio"]["gate_holdout"] = gate_hold(out["portfolio"]["holdout"])
        if len(members) > 1:
            out["prop"]["portfolio"] = prop_replay(port, cal)
    for k, v in out["strategies"].items():
        print(k, v["name"], "train", {x: v["train"].get(x) for x in ("trades", "t", "pf", "R_per_year", "markets_positive")},
              "->", "PASS" if v["gate_train"]["pass"] else "fail", "| holdout",
              {x: v["holdout"].get(x) for x in ("trades", "t", "pf", "R_per_year")}, "->",
              "PASS" if v["gate_holdout"]["pass"] else "fail", flush=True)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, indent=1, default=str))
    for k, tr in res.items():                                    # trade lists for the report and later checks
        tr.to_csv(OUT_JSON.parent / f"premia_trades_{k}.csv.gz", index=False, compression="gzip")
    print("written", OUT_JSON)
    report()


# ------------------------------------------------------------------------------------------------ report
def _v(x, nd: int = 2) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    return f"{x:.{nd}f}" if isinstance(x, float) else str(x)


def _gate(g: dict) -> str:
    return "pass" if g["pass"] else "fail (" + ", ".join(k for k, ok in g["checks"].items() if not ok) + ")"


def to_markdown(out: dict, title: str = "# PREMIA: documented strategies on the audited history",
                module: str = "premia", tag: str = "PREMIA", sources: list[str] | None = None,
                notes: str | None = None) -> str:
    S = out["strategies"]
    keys = list(S)
    prof = [k for k in keys if S[k]["profitable"]]
    tr_only = [k for k in keys if S[k]["gate_train"]["pass"] and not S[k]["profitable"]]
    L = [title, "",
         f"Generated {out['generated']} by `python -m app.lab.{module}` (`backend/app/lab/{module}.py`). The rules, data, "
         f"costs, gates and prop replay were written in the module docstring and committed (\"Pre-register {tag}\") "
         "before the first run. Nothing was tuned after it, and every result is shown.", "",
         "Units: **R** = net P&L of one contract (after $1.50 per micro, $4.50 per NG contract, and 1 tick of slippage on "
         "every entry and exit) divided by that market's typical daily move in dollars (the standard deviation of the "
         "last 20 daily changes, known before the session). t is computed on the daily P&L summed over the strategy's "
         "markets. Training: 2019-07-08 to 2023-12-29. Holdout: 2024-01-02 to 2026-12-01.", "",
         "## Verdict", ""]
    if prof:
        L.append("Passed every gate (training and holdout): " + ", ".join(f"**{k} {S[k]['name']}**" for k in prof) + ".")
    else:
        L.append("**No strategy passed every gate.** None of these rules is shown as a trade.")
    if tr_only:
        L.append("")
        L.append("Passed training but failed the holdout: " + ", ".join(f"{k} {S[k]['name']}" for k in tr_only) + ".")
    fails = [k for k in keys if not S[k]["gate_train"]["pass"]]
    if fails:
        L.append("")
        L.append("Failed training (failed for good, whatever the holdout shows): " + ", ".join(f"{k} {S[k]['name']}" for k in fails) + ".")
    L += ["", "Gates: training t >= 2.5, PF >= 1.15, positive in most of the strategy's markets; holdout t >= 2.0, "
          "PF >= 1.15, 100+ trades."]
    if notes:
        L += ["", notes.strip()]
    L += ["", "## Training (2019-07 to 2023)", "",
          "| | Strategy | Markets | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in keys:
        a = S[k]["train"]
        L.append(f"| {k} | {S[k]['name']} | {' '.join(S[k]['markets'])} | {a.get('trades', 0)} | {_v(a.get('t'))} | "
                 f"{_v(a.get('pf'))} | {_v(a.get('R_per_year'), 1)} | {_v(a.get('sharpe_annual'))} | "
                 f"{a.get('markets_positive', 0)} of {len(S[k]['markets'])} | {_v(a.get('max_dd_R'), 1)} | {_gate(S[k]['gate_train'])} |")
    L += ["", "## Holdout (2024 to 2026-12-01)", "",
          "| | Strategy | Trades | t | PF | R / year | Sharpe | Markets + | Max DD (R) | Gate | Profitable |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in keys:
        b = S[k]["holdout"]
        L.append(f"| {k} | {S[k]['name']} | {b.get('trades', 0)} | {_v(b.get('t'))} | {_v(b.get('pf'))} | "
                 f"{_v(b.get('R_per_year'), 1)} | {_v(b.get('sharpe_annual'))} | {b.get('markets_positive', 0)} of "
                 f"{len(S[k]['markets'])} | {_v(b.get('max_dd_R'), 1)} | {_gate(S[k]['gate_holdout'])} | "
                 f"{'yes' if S[k]['profitable'] else 'no'} |")
    years = sorted({int(y) for k in keys for part in ("train", "holdout") for y in S[k][part].get("by_year", {})})
    L += ["", "## R by year", "", "| | " + " | ".join(str(y) for y in years) + " |", "|---|" + "---|" * len(years)]
    for k in keys:
        by = {**{int(y): v for y, v in S[k]["train"].get("by_year", {}).items()},
              **{int(y): v for y, v in S[k]["holdout"].get("by_year", {}).items()}}
        L.append(f"| {k} | " + " | ".join(_v(by.get(y), 1) for y in years) + " |")
    L += ["", "2019 starts in July; 2026 ends on December 1.", "", "## R by market (training / holdout)", "",
          "| | " + " | ".join(MARKETS) + " |", "|---|" + "---|" * len(MARKETS)]
    for k in keys:
        cells = []
        for m in MARKETS:
            a = S[k]["train"].get("by_market", {}).get(m)
            b = S[k]["holdout"].get("by_market", {}).get(m)
            cells.append(f"{_v(a['R'], 1)} / {_v(b['R'], 1)}" if a and b else "")
        L.append(f"| {k} | " + " | ".join(cells) + " |")
    sp = out["spa_train"]
    L += ["", "## Data snooping (training)", "",
          f"Hansen's SPA test over the {sp['variants']} training series ({sp['days']} days, {sp['bootstrap']} bootstrap "
          f"draws): p = {sp['p_spa_c']} (White's reality check p = {sp['p_reality_check']}). A p-value under 0.05 means "
          "the best of them beats zero after allowing for the number tried.", "",
          "| | Annual Sharpe | Deflated Sharpe (probability the true Sharpe > 0 after the trials) |", "|---|---|---|"]
    for k in keys:
        d = S[k].get("deflated_sharpe_train") or {}
        L.append(f"| {k} | {_v(d.get('annual_sharpe'))} | {_v(d.get('dsr'), 3)} |")
    C = out.get("correlation_train", {})
    if C:
        L += ["", "## Correlation of daily R (training)", "", "| | " + " | ".join(keys) + " |", "|---|" + "---|" * len(keys)]
        for a in keys:
            L.append(f"| {a} | " + " | ".join(_v(C.get(b, {}).get(a)) for b in keys) + " |")
    if out.get("portfolio"):
        P = out["portfolio"]
        a, b = P["train"], P["holdout"]
        L += ["", "## Portfolio of the strategies that passed training", "",
              f"Members: {', '.join(P['members'])}, equal R per trade.", "",
              "| | Trades | t | PF | R / year | Sharpe | Max DD (R) |", "|---|---|---|---|---|---|---|",
              f"| Training | {a['trades']} | {_v(a.get('t'))} | {_v(a.get('pf'))} | {_v(a.get('R_per_year'), 1)} | "
              f"{_v(a.get('sharpe_annual'))} | {_v(a.get('max_dd_R'), 1)} |",
              f"| Holdout | {b['trades']} | {_v(b.get('t'))} | {_v(b.get('pf'))} | {_v(b.get('R_per_year'), 1)} | "
              f"{_v(b.get('sharpe_annual'))} | {_v(b.get('max_dd_R'), 1)} |", "",
              f"Holdout gate: {_gate(P['gate_holdout'])}."]
    if out.get("prop"):
        L += ["", "## Prop replay", "",
              "Evaluations of 60 sessions started on every session (50K accounts). The risk per trade k (share of the "
              "firm's maximum drawdown per typical daily move) is chosen on evaluations that start in training; the "
              "holdout is shown at that k beside a no-edge baseline (same days and sizes, each day's direction a fair "
              "coin, 50 draws)."]
        for key, firms in out["prop"].items():
            name = "Portfolio" if key == "portfolio" else f"{key} {S[key]['name']}"
            L += ["", f"### {name}", "",
                  "| Firm | k (training) | Holdout pass % | Fail % | Neither % | Median days to pass | Coin flip pass % (5-95) |",
                  "|---|---|---|---|---|---|---|"]
            for firm, r in firms.items():
                h = r["chosen_holdout"]
                lo, hi = r["coin_flip_holdout_5_95"]
                L.append(f"| {firm} | {int(round(100 * r['k_chosen_on_training']))}% | {h['pass_pct']} | {h['fail_pct']} | "
                         f"{h['timeout_pct']} | {_v(h.get('median_days'), 0)} | {r['coin_flip_holdout_pass_pct']} ({lo}-{hi}) |")
    ex = out.get("excluded_sessions", {})
    if ex:
        L += ["", "## Sessions left out (data audit)", "", "| | Roll lag | Source gap | Thin day |", "|---|---|---|---|"]
        for m, c in ex.items():
            L.append(f"| {m} | {c.get('lag', 0)} | {c.get('gap', 0)} | {c.get('thin', 0)} |")
        L += ["", "See docs/DATA_AUDIT.md. A session can be in more than one column."]
    if sources is not None:
        return "\n".join(L + ["", "## Sources", ""] + sources + [""])
    L += ["", "## Sources", "",
          "- S1, S2: Boyarchenko, Larsen & Whelan (2023), *The Overnight Drift*, Review of Financial Studies "
          "([NY Fed staff report 917](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf)); "
          "the NY Fed's 2026 note that the drift has faded "
          "([Liberty Street Economics](https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/)).",
          "- S3: Zarattini, Aziz & Barbon (2024), *Beat the Market: An Effective Intraday Momentum Strategy for the S&P500 "
          "ETF (SPY)* ([summary](https://concretumgroup.com/beat-the-market-an-effective-intraday-momentum-strategy-for-sp500-etf-spy/)).",
          "- S4: Baltussen, Da, Lammers & Martens (2021), *Hedging demand and market intraday momentum*, Journal of "
          "Financial Economics 142(1) ([paper](https://www3.nd.edu/~zda/intramom.pdf)).",
          "- S5, S6: Blose, Gondhalekar & Kort (2018), Journal of Economics and Finance 42(3) "
          "([IDEAS](https://ideas.repec.org/a/spr/jecfin/v42y2018i3d10.1007_s12197-017-9403-0.html)).",
          "- S7: Moskowitz, Ooi & Pedersen (2012), *Time series momentum*, JFE; Hurst, Ooi & Pedersen (2017), *A Century "
          "of Evidence on Trend-Following Investing*.",
          "- S8: Lakonishok & Smidt (1988), RFS; McConnell & Xu (2008), *Equity Returns at the Turn of the Month*, FAJ.", ""]
    return "\n".join(L)


NOTES_MD = ROOT.parent / "docs" / "PREMIA_NOTES.md"


def report() -> None:
    out = json.loads(OUT_JSON.read_text())
    notes = NOTES_MD.read_text() if NOTES_MD.exists() else None
    OUT_MD.write_text(to_markdown(out, notes=notes))
    print("written", OUT_MD)


if __name__ == "__main__":
    import sys
    report() if "--report" in sys.argv else main()
