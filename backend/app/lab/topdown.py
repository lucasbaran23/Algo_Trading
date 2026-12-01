"""TOP-DOWN PULLBACK: the trader's multi-timeframe method (moving averages and RSI from the daily down to 5 minutes,
RSI divergences, higher-timeframe moving averages as support / resistance) written as exact rules and tested on
7 years of 1-minute bars.

PRE-REGISTERED 2026-12-01, before any historical result was seen. Numbers come from the trader's 2026-11-30 entries
(NG longs 08:59-09:00, MNQ short 13:20) and from their chart (EMA 50, EMA 200, SMA 100, RSI 14, TradingView RSI
divergence with pivots 5/5 and a 5-60 bar range). Bars are aligned to the 18:00 ET session start; a decision uses
only completed bars.
  Decided at the close of every 5-minute bar from 15 minutes before the regular-session open to 30 minutes before
  its close:
    Daily bias   LONG: daily close above the daily EMA 50 and EMA 200 with the EMA 50 rising (vs 5 days earlier);
                 SHORT: below both with the EMA 50 falling.
    4-hour pullback against the bias: LONG: 4h close below the 4h EMA 50 but above the 4h EMA 200;
                 SHORT: above the 4h EMA 50 but below the 4h EMA 200.
    Trigger (lower timeframes stretched against the daily trend): 15-minute RSI 14 <= 36 and 5-minute RSI 14 <= 36
                 for a long; >= 64 and >= 64 for a short (the loosest levels that include the trader's entries).
  Entry: market at the next minute's open. Exits from the trader's fills: two contracts, TP1 3.3 x and TP2 6.4 x the
  1-minute ATR 14, stop 4.5 x, out after 120 minutes or at the regular-session close; one position per market.
  Costs per contract and round trip from the trader's statements (NG $4.22, MNG/MGC/MCL $1.92, MNQ/MES/MYM $1.22)
  plus 1 tick on the entry and on stop / time exits. Markets: NG (as NG and MNG), GC (MGC), NQ (MNQ) and, never traded
  by the trader, ES / YM / CL (micros).
  Variants (reported, never used to choose):
    divergence trigger  instead of the RSI levels, a confirmed regular RSI divergence in the bias direction on the 5- or
                        15-minute chart, seen within its last 3 bars;
    MA support          instead of the RSI levels, the 5-minute bar tested a 15-minute or 1-hour EMA 50 / SMA 100 /
                        EMA 200 and closed back on the bias side of it (low <= MA < close for a long);
    RSI 30/70; no 4-hour condition; wider stop (7 x ATR).
  Gates: none / weak (t < 2) / promising (2 <= t < 3) / strong (t >= 3 and profitable in the later 30%). This is the
  second rule tested on this history for the same trader (after app/lab/exhaustion.py): read t-values accordingly.

    cd backend && DATA_MODE=live python -m app.lab.topdown        # writes data/lab/topdown_results.csv
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..strategylab import data as D, engine as E
from .exhaustion import CONTRACTS, wilder

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
ORIGIN = pd.Timestamp("2019-07-07 18:00")
RULE = {"rsi_lo": 36, "rsi_hi": 64, "trigger": "rsi", "use_4h": True, "tp1": 3.3, "tp2": 6.4, "stop": 4.5, "split": 50,
        "be": False, "max_hold": 120}
FRAMES = {"5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "D": "24h"}      # 24h bins from 18:00 = the trading day
STEP = {"5m": pd.Timedelta(minutes=5), "15m": pd.Timedelta(minutes=15), "1h": pd.Timedelta(hours=1), "4h": pd.Timedelta(hours=4),
        "D": pd.Timedelta(days=1)}


def _rsi(c: pd.Series, n: int = 14) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def frame(m1: pd.DataFrame, tf: str) -> pd.DataFrame:
    g = m1.resample(FRAMES[tf], label="left", closed="left", origin=ORIGIN).agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
    c = g["c"]
    g["ema50"], g["ema200"], g["sma100"] = c.ewm(span=50, adjust=False).mean(), c.ewm(span=200, adjust=False).mean(), c.rolling(100).mean()
    g["rsi"] = _rsi(c)
    g["ema50_slope"] = g["ema50"] - g["ema50"].shift(5)
    g["close_t"] = g.index + STEP[tf]                                   # the time the bar is complete
    return g


def divergence_events(g: pd.DataFrame, lb: int = 5, lo: int = 5, hi: int = 60) -> pd.DataFrame:
    """TradingView-style regular RSI divergences; `seen` = close time of the bar that confirms the RSI pivot."""
    o, L, H = g["rsi"].to_numpy(), g["l"].to_numpy(), g["h"].to_numpy()
    ct = g["close_t"].to_numpy()
    rows, pl, ph = [], None, None
    for i in range(lb, len(o) - lb):
        w = o[i - lb:i + lb + 1]
        if np.isnan(w).any():
            continue
        if o[i] == w.min() and (o[i - lb:i] > o[i]).all():
            if pl is not None and lo <= i - pl <= hi and o[i] > o[pl] and L[i] < L[pl]:
                rows.append((ct[i + lb], 1))
            pl = i
        if o[i] == w.max() and (o[i - lb:i] < o[i]).all():
            if ph is not None and lo <= i - ph <= hi and o[i] < o[ph] and H[i] > H[ph]:
                rows.append((ct[i + lb], -1))
            ph = i
    return pd.DataFrame(rows, columns=["seen", "dir"])


def _asof(left: pd.DataFrame, right: pd.DataFrame, cols: list[str], tag: str) -> pd.DataFrame:
    r = right[["close_t"] + cols].rename(columns={c: f"{tag}_{c}" for c in cols}).rename(columns={"close_t": f"{tag}_t"})
    return pd.merge_asof(left.sort_values("t"), r.sort_values(f"{tag}_t"), left_on="t", right_on=f"{tag}_t", direction="backward")


def decisions(m1: pd.DataFrame, sym: str) -> pd.DataFrame:
    """One row per completed 5-minute bar with everything the trader could see at its close."""
    F = {tf: frame(m1, tf) for tf in FRAMES}
    d = F["5m"].reset_index().rename(columns={"index": "start", "ts": "start"})
    d["t"] = d["close_t"]
    d = d.rename(columns={"rsi": "rsi5", "o": "o5", "h": "h5", "l": "l5", "c": "c5"})[["t", "o5", "h5", "l5", "c5", "rsi5"]]
    d = _asof(d, F["15m"], ["rsi", "ema50", "sma100", "ema200"], "m15")
    d = _asof(d, F["1h"], ["ema50", "sma100", "ema200"], "h1")
    d = _asof(d, F["4h"], ["c", "ema50", "ema200"], "h4")
    d = _asof(d, F["D"], ["c", "ema50", "ema200", "ema50_slope"], "d")
    for tf in ("5m", "15m"):
        ev = divergence_events(F[tf])
        for k in (1, -1):
            e = ev[ev["dir"] == k][["seen"]].assign(**{f"div{k}_{tf}": 1}).rename(columns={"seen": f"div{k}_{tf}_t"}).sort_values(f"div{k}_{tf}_t")
            d = pd.merge_asof(d.sort_values("t"), e, left_on="t", right_on=f"div{k}_{tf}_t", direction="backward")
            d[f"div{k}_{tf}"] = (d["t"] - d[f"div{k}_{tf}_t"] <= 2 * STEP[tf]).fillna(False)   # seen within its last 3 bars
    a, b = (D._minutes(x) for x in D.RTH[sym])
    mins = d["t"].dt.hour * 60 + d["t"].dt.minute
    d["window"] = (mins >= a - 15) & (mins < b - 30) & (d["t"].dt.dayofweek < 5)
    return d.set_index("t")


def signals(d: pd.DataFrame, rule: dict) -> pd.Series:
    bias_l = (d["d_c"] > d["d_ema50"]) & (d["d_c"] > d["d_ema200"]) & (d["d_ema50_slope"] > 0)
    bias_s = (d["d_c"] < d["d_ema50"]) & (d["d_c"] < d["d_ema200"]) & (d["d_ema50_slope"] < 0)
    if rule["use_4h"]:
        bias_l &= (d["h4_c"] < d["h4_ema50"]) & (d["h4_c"] > d["h4_ema200"])
        bias_s &= (d["h4_c"] > d["h4_ema50"]) & (d["h4_c"] < d["h4_ema200"])
    if rule["trigger"] == "rsi":
        tl = (d["m15_rsi"] <= rule["rsi_lo"]) & (d["rsi5"] <= rule["rsi_lo"])
        ts = (d["m15_rsi"] >= rule["rsi_hi"]) & (d["rsi5"] >= rule["rsi_hi"])
    elif rule["trigger"] == "divergence":
        tl, ts = d["div1_5m"] | d["div1_15m"], d["div-1_5m"] | d["div-1_15m"]
    else:                                                                # "ma": tested a 15m / 1h MA and closed back
        tl = pd.Series(False, index=d.index)
        ts = pd.Series(False, index=d.index)
        for c in ("m15_ema50", "m15_sma100", "m15_ema200", "h1_ema50", "h1_sma100", "h1_ema200"):
            tl |= (d["l5"] <= d[c]) & (d["c5"] > d[c])
            ts |= (d["h5"] >= d[c]) & (d["c5"] < d[c])
    s = pd.Series(0, index=d.index)
    s[bias_l & tl & d["window"]] = 1
    s[bias_s & ts & d["window"]] = -1
    return s


def backtest(m1: pd.DataFrame, sig: pd.Series, sym: str, contract: str, rule: dict, costs: str = "net") -> list[dict]:
    _, _, pv, tick, fee = CONTRACTS[contract]
    A = (m1["o"].to_numpy(float), m1["h"].to_numpy(float), m1["l"].to_numpy(float), m1["c"].to_numpy(float))
    C = A[3]
    pc = np.r_[C[0], C[:-1]]
    atr = wilder(np.maximum(A[1] - A[2], np.maximum(abs(A[1] - pc), abs(A[2] - pc))), 14)
    idx = m1.index
    b = D._minutes(D.RTH[sym][1])
    mins = idx.hour * 60 + idx.minute
    ends = np.where((mins == b - 1) & (idx.dayofweek < 5))[0]
    out, busy = [], -1
    for t, side in sig[sig != 0].items():
        j = int(idx.searchsorted(t))                                     # the minute that starts at the decision time
        if j <= busy or j >= len(C) or idx[j] - t > pd.Timedelta(minutes=5):
            continue
        a = atr[j - 1]
        k = np.searchsorted(ends, j)
        if not np.isfinite(a) or a <= 0 or k >= len(ends) or idx[ends[k]] - idx[j] > pd.Timedelta(hours=10):
            continue
        p = C[j - 1]
        od = {"side": int(side), "kind": "market", "price": p, "stop": p - side * rule["stop"] * a, "tp1": p + side * rule["tp1"] * a,
              "tp2": p + side * rule["tp2"] * a}
        tr = E.sim2(A, od, j, j, min(j + rule["max_hold"], ends[k]), tick, pv, fee if costs == "net" else 0.0, rule["split"], rule["be"],
                    1.0 if costs == "net" else 0.0)
        if not tr:
            continue
        busy = tr["x_bar"]
        gday = (idx[j] + pd.Timedelta(hours=6)).strftime("%Y-%m-%d")
        out.append({"date": gday, "t": str(idx[j]), "side": int(side), "R": tr["R"], "risk_usd": tr["risk_pts"] * pv, "tp1": tr["tp1_hit"],
                    "tp2": tr["tp2_hit"], "exit": tr["exit"], "mins": int(tr["x_bar"] - tr["e_bar"] + 1)})
    return out


def summary(tr: list[dict], cut: str) -> dict:
    conv = lambda xs: [{**t, "tp1_hit": t["tp1"], "tp2_hit": t["tp2"], "tp2": 1, "minutes": t["mins"]} for t in xs]
    full, late, early = E.stats(conv(tr)), E.stats(conv([t for t in tr if t["date"] >= cut])), E.stats(conv([t for t in tr if t["date"] < cut]))
    return {"n": full.get("n", 0), "avg_r": full.get("avg_r"), "t": full.get("t"), "p_win": full.get("p_profit"), "pf": full.get("pf"),
            "early_avg_r": early.get("avg_r"), "late_avg_r": late.get("avg_r"), "late_n": late.get("n", 0),
            "trades_per_month": round(len(tr) / 89, 1), "verdict": E.badge(full, late)["level"] if tr else "insufficient"}


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    M, Dc = {}, {}
    for und in ("NG", "GC", "NQ", "ES", "YM", "CL"):
        M[und] = D.market(md, und).m1
        Dc[und] = decisions(M[und], und)
        print(und, "decision bars:", len(Dc[und]), flush=True)
    days = sorted({(t + pd.Timedelta(hours=6)).strftime("%Y-%m-%d") for t in Dc["NG"].index})
    cut = days[int(len(days) * 0.7)]
    variants = {"RULE": RULE, "divergence trigger": {**RULE, "trigger": "divergence"}, "MA support": {**RULE, "trigger": "ma"},
                "RSI 30/70": {**RULE, "rsi_lo": 30, "rsi_hi": 70}, "no 4-hour condition": {**RULE, "use_4h": False},
                "wider stop 7 ATR": {**RULE, "stop": 7.0}}
    rows = []
    for vname, rule in variants.items():
        for contract in ("NG", "MNG", "MGC", "MNQ", "MES", "MYM", "MCL"):
            und = CONTRACTS[contract][1]
            sig = signals(Dc[und], rule)
            for costs in ("net", "gross"):
                rows.append({"variant": vname, "contract": contract, "costs": costs, **summary(backtest(M[und], sig, und, contract, rule, costs), cut)})
        print("done", vname, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT / "topdown_results.csv", index=False)
    for und in ("NG", "GC", "NQ"):
        s = signals(Dc[und], RULE)
        day = s[(s != 0) & (s.index >= "2026-11-29 18:00")]
        print("2026-11-30", und, "signals:", [(str(t)[11:16], "LONG" if v > 0 else "SHORT") for t, v in day.items()])
    print("later 30% from", cut)


if __name__ == "__main__":
    main()
