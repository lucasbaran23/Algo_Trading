"""TOP-DOWN + EARLY DIVERGENCE: the trader's method as they described it (2026-12-01): daily, 4-hour and 1-hour moving
averages for direction and support / resistance, and an RSI divergence acted on BEFORE TradingView confirms it.

PRE-REGISTERED 2026-12-01, before any historical result was seen (third rule tested for this trader, after
exhaustion.py and topdown.py). Judged before costs at the trader's request (they pass their evaluations with their
real costs included); results after costs are kept in the file too.
  Decided at the close of every 5-minute bar from 15 minutes before the regular-session open to 30 minutes before its
  close, using completed daily / 4h bars and the 1-hour bar IN PROGRESS (as a live chart shows it):
    Daily bias   LONG: daily close above the daily EMA 50 and EMA 200, EMA 50 rising; SHORT: the mirror.
    4h           pulled back against the bias: between its EMA 50 and EMA 200 (below the EMA 50 for a long).
    1h           pulled back too: the 1h price on the other side of the 1h EMA 50 (below it for a long).
    Trigger      a FORMING regular RSI divergence on the 1-hour chart in the bias direction: the 1h bar in progress
                 makes a new low below the last confirmed 1h RSI pivot low (pivots 5/5, 5-60 bars back) and below
                 every low since, this 5-minute bar is that new low, and the 1h RSI computed with the current price is
                 higher than at the pivot (mirror for shorts).
  Entry at the next minute's open; exits from the trader's fills (TP1 3.3 x and TP2 6.4 x the 1-minute ATR 14, half
  each, stop 4.5 x, 120 minutes at most); one position per market. On 2026-11-30 the trigger was present at the trader's
  NG 08:59 long and MNQ 13:20 short.
  Variants (reported, never used to choose): the divergence on the 5-minute chart instead; on both 5m and 1h; waiting
  for TradingView's confirmation (5 bars later) on the 1-hour chart; a daily / 4h / 1h moving average on the bias side
  within one 1-hour ATR; no 4h / 1h conditions; a stop beyond the divergence extreme (1 x 1-minute ATR past the 1h
  bar's new extreme) with targets at 1R and 2R.
  Gates: none / weak (t < 2) / promising (2 <= t < 3) / strong (t >= 3 and profitable in the later 30%).

    cd backend && DATA_MODE=live python -m app.lab.topdown_early   # writes data/lab/topdown_early_results.csv
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..strategylab import data as D, engine as E
from . import topdown as TD
from .exhaustion import CONTRACTS, wilder

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"
RULE = {"div_tf": "1h", "confirmed": False, "use_4h": True, "use_1h": True, "ma_near": False, "stop_mode": "atr",
        "tp1": 3.3, "tp2": 6.4, "stop": 4.5, "split": 50, "be": False, "max_hold": 120}


def _pivots(rsi: np.ndarray, lb: int = 5):
    """Indices of RSI pivot lows / highs (TradingView pivotlow / pivothigh with lb bars each side)."""
    lows, highs = [], []
    for i in range(lb, len(rsi) - lb):
        w = rsi[i - lb:i + lb + 1]
        if np.isnan(w).any():
            continue
        if rsi[i] == w.min() and (rsi[i - lb:i] > rsi[i]).all():
            lows.append(i)
        if rsi[i] == w.max() and (rsi[i - lb:i] < rsi[i]).all():
            highs.append(i)
    return lows, highs


def pivot_state(g: pd.DataFrame, lb: int = 5) -> pd.DataFrame:
    """For every bar k: the last RSI pivot low / high CONFIRMED before bar k starts, and the lowest low / highest high
    of the completed bars since that pivot (up to bar k-1)."""
    rsi, L, H = g["rsi"].to_numpy(), g["l"].to_numpy(), g["h"].to_numpy()
    lows, highs = _pivots(rsi, lb)
    n = len(g)
    out = {k: np.full(n, np.nan) for k in ("pl_i", "pl_low", "pl_rsi", "min_since", "ph_i", "ph_high", "ph_rsi", "max_since")}
    for piv, (ki, kv, kr, ks), arr, better in ((lows, ("pl_i", "pl_low", "pl_rsi", "min_since"), L, np.minimum),
                                               (highs, ("ph_i", "ph_high", "ph_rsi", "max_since"), H, np.maximum)):
        conf = {i + lb: i for i in piv}                       # bar index at which each pivot becomes known (after it closes)
        cur, ext = None, np.nan
        for k in range(n):
            if k - 1 in conf:                                 # bar k-1 completed -> the pivot it confirms is usable from k
                cur = conf[k - 1]
                ext = np.nan
                seg = arr[cur + 1:k]
                if len(seg):
                    ext = seg.min() if better is np.minimum else seg.max()
            elif cur is not None and k - 1 > cur:
                ext = arr[k - 1] if np.isnan(ext) else better(ext, arr[k - 1])
            if cur is not None:
                out[ki][k], out[kv][k], out[kr][k], out[ks][k] = cur, arr[cur], rsi[cur], ext
    return pd.DataFrame(out, index=g.index)


def _rsi_state(c: pd.Series, n: int = 14):
    d = c.diff()
    return d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()


def decisions(m1: pd.DataFrame, sym: str) -> pd.DataFrame:
    d = TD.decisions(m1, sym)                                 # 5-minute grid with completed 15m / 1h / 4h / daily values
    t = d.index
    # ---- the 1-hour bar in progress at each 5-minute close
    h1 = TD.frame(m1, "1h")
    ag, al = _rsi_state(h1["c"])
    h1 = h1.assign(ag=ag, al=al, k=np.arange(len(h1)))
    ps = pivot_state(h1)
    h1 = h1.join(ps)
    start5 = t - pd.Timedelta(minutes=5)
    hour0 = start5.floor("h")                                 # 18:00-aligned hours are whole hours
    g5 = pd.DataFrame({"hour0": hour0, "l5": d["l5"].to_numpy(), "h5": d["h5"].to_numpy(), "c5": d["c5"].to_numpy()}, index=t)
    g5["low_sofar"] = g5.groupby("hour0")["l5"].cummin()
    g5["high_sofar"] = g5.groupby("hour0")["h5"].cummax()
    cur = h1.reindex(hour0)                                   # the bar in progress (pivot state as of its start)
    prev = h1.shift(1).reindex(hour0)                         # the last completed 1h bar
    dd = g5["c5"].to_numpy() - prev["c"].to_numpy()
    agp = (prev["ag"].to_numpy() * 13 + np.clip(dd, 0, None)) / 14
    alp = (prev["al"].to_numpy() * 13 + np.clip(-dd, 0, None)) / 14
    rsi_now = 100 - 100 / (1 + agp / np.where(alp == 0, np.nan, alp))
    k = cur["k"].to_numpy()
    low_now, high_now = g5["low_sofar"].to_numpy(), g5["high_sofar"].to_numpy()
    def dist_ok(i):
        return (k - i >= 5) & (k - i <= 60)
    min_since = np.where(np.isnan(cur["min_since"].to_numpy()), np.inf, cur["min_since"].to_numpy())
    max_since = np.where(np.isnan(cur["max_since"].to_numpy()), -np.inf, cur["max_since"].to_numpy())
    d["form_bull_1h"] = (dist_ok(cur["pl_i"].to_numpy()) & (low_now < cur["pl_low"].to_numpy()) & (low_now <= min_since)
                         & (g5["l5"].to_numpy() <= low_now) & (rsi_now > cur["pl_rsi"].to_numpy()))
    d["form_bear_1h"] = (dist_ok(cur["ph_i"].to_numpy()) & (high_now > cur["ph_high"].to_numpy()) & (high_now >= max_since)
                         & (g5["h5"].to_numpy() >= high_now) & (rsi_now < cur["ph_rsi"].to_numpy()))
    d["ext_low_1h"], d["ext_high_1h"] = low_now, high_now
    d["h1_now_c"] = g5["c5"].to_numpy()
    d["h1_ema50_prev"] = prev["ema50"].to_numpy()
    tr1h = (h1["h"] - h1["l"]).rolling(14).mean()
    d["h1_atr"] = tr1h.shift(1).reindex(hour0).to_numpy()
    # ---- confirmed (TradingView) 1h divergence, seen within its last 3 bars
    ev = TD.divergence_events(TD.frame(m1, "1h"))
    for kk in (1, -1):
        e = ev[ev["dir"] == kk][["seen"]].rename(columns={"seen": f"c{kk}_t"}).sort_values(f"c{kk}_t")
        d = pd.merge_asof(d.reset_index().sort_values("t"), e, left_on="t", right_on=f"c{kk}_t", direction="backward").set_index("t")
        d[f"conf_{kk}_1h"] = (d.index - d[f"c{kk}_t"] <= 2 * pd.Timedelta(hours=1)).fillna(False)
    # ---- forming divergence on the 5-minute chart (completed 5m bars: the bar that just closed is the new extreme)
    f5 = TD.frame(m1, "5m")
    s5 = pivot_state(f5)
    L5, H5, R5 = f5["l"].to_numpy(), f5["h"].to_numpy(), f5["rsi"].to_numpy()
    kk5 = np.arange(len(f5))
    ok_l = ((kk5 - s5["pl_i"].to_numpy() >= 5) & (kk5 - s5["pl_i"].to_numpy() <= 60) & (L5 < s5["pl_low"].to_numpy())
            & (L5 <= np.where(np.isnan(s5["min_since"]), np.inf, s5["min_since"])) & (R5 > s5["pl_rsi"].to_numpy()))
    ok_h = ((kk5 - s5["ph_i"].to_numpy() >= 5) & (kk5 - s5["ph_i"].to_numpy() <= 60) & (H5 > s5["ph_high"].to_numpy())
            & (H5 >= np.where(np.isnan(s5["max_since"]), -np.inf, s5["max_since"])) & (R5 < s5["ph_rsi"].to_numpy()))
    f5s = pd.DataFrame({"form_bull_5m": ok_l, "form_bear_5m": ok_h}, index=f5["close_t"].to_numpy())
    d = d.join(f5s, how="left")
    for c in ("form_bull_5m", "form_bear_5m", "form_bull_1h", "form_bear_1h"):
        d[c] = d[c].fillna(False).astype(bool)
    return d


def signals(d: pd.DataFrame, rule: dict) -> pd.Series:
    bias_l = (d["d_c"] > d["d_ema50"]) & (d["d_c"] > d["d_ema200"]) & (d["d_ema50_slope"] > 0)
    bias_s = (d["d_c"] < d["d_ema50"]) & (d["d_c"] < d["d_ema200"]) & (d["d_ema50_slope"] < 0)
    if rule["use_4h"]:
        bias_l &= (d["h4_c"] < d["h4_ema50"]) & (d["h4_c"] > d["h4_ema200"])
        bias_s &= (d["h4_c"] > d["h4_ema50"]) & (d["h4_c"] < d["h4_ema200"])
    if rule["use_1h"]:
        bias_l &= d["h1_now_c"] < d["h1_ema50_prev"]
        bias_s &= d["h1_now_c"] > d["h1_ema50_prev"]
    if rule["ma_near"]:
        px, a = d["c5"], d["h1_atr"]
        near_l = pd.Series(False, index=d.index)
        near_s = pd.Series(False, index=d.index)
        for c in ("d_ema50", "d_ema200", "h4_ema50", "h4_ema200", "h1_ema50", "h1_sma100", "h1_ema200"):
            near_l |= (px >= d[c]) & (px - d[c] <= a)
            near_s |= (px <= d[c]) & (d[c] - px <= a)
        bias_l &= near_l
        bias_s &= near_s
    if rule["confirmed"]:
        tl, ts = d["conf_1_1h"], d["conf_-1_1h"]
    elif rule["div_tf"] == "1h":
        tl, ts = d["form_bull_1h"], d["form_bear_1h"]
    elif rule["div_tf"] == "5m":
        tl, ts = d["form_bull_5m"], d["form_bear_5m"]
    else:                                                     # "both"
        tl, ts = d["form_bull_1h"] & d["form_bull_5m"], d["form_bear_1h"] & d["form_bear_5m"]
    s = pd.Series(0, index=d.index)
    s[bias_l & tl & d["window"]] = 1
    s[bias_s & ts & d["window"]] = -1
    return s


def backtest(m1: pd.DataFrame, d: pd.DataFrame, sig: pd.Series, sym: str, contract: str, rule: dict, costs: str) -> list[dict]:
    if rule["stop_mode"] == "atr":
        return TD.backtest(m1, sig, sym, contract, rule, costs)
    # structure stop: 1 x 1-minute ATR beyond the 1h bar's new extreme, targets at 1R and 2R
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
        j = int(idx.searchsorted(t))
        if j <= busy or j >= len(C) or idx[j] - t > pd.Timedelta(minutes=5):
            continue
        k = np.searchsorted(ends, j)
        a = atr[j - 1]
        if not np.isfinite(a) or a <= 0 or k >= len(ends) or idx[ends[k]] - idx[j] > pd.Timedelta(hours=10):
            continue
        p = C[j - 1]
        stop = (d.at[t, "ext_low_1h"] - a) if side > 0 else (d.at[t, "ext_high_1h"] + a)
        risk = abs(p - stop)
        if not np.isfinite(risk) or risk <= 0 or (p - stop) * side <= 0:
            continue
        od = {"side": int(side), "kind": "market", "price": p, "stop": stop, "tp1": p + side * risk, "tp2": p + side * 2 * risk}
        tr = E.sim2(A, od, j, j, min(j + rule["max_hold"], ends[k]), tick, pv, fee if costs == "net" else 0.0, rule["split"], rule["be"],
                    1.0 if costs == "net" else 0.0)
        if not tr:
            continue
        busy = tr["x_bar"]
        out.append({"date": (idx[j] + pd.Timedelta(hours=6)).strftime("%Y-%m-%d"), "t": str(idx[j]), "side": int(side), "R": tr["R"],
                    "risk_usd": tr["risk_pts"] * pv, "tp1": tr["tp1_hit"], "tp2": tr["tp2_hit"], "exit": tr["exit"],
                    "mins": int(tr["x_bar"] - tr["e_bar"] + 1)})
    return out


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
    variants = {"RULE": RULE, "5m divergence": {**RULE, "div_tf": "5m"}, "5m and 1h divergence": {**RULE, "div_tf": "both"},
                "1h confirmed (wait)": {**RULE, "confirmed": True}, "MA within 1h ATR": {**RULE, "ma_near": True},
                "no 4h / 1h conditions": {**RULE, "use_4h": False, "use_1h": False}, "structure stop, 1R / 2R": {**RULE, "stop_mode": "structure"}}
    rows = []
    for vname, rule in variants.items():
        for contract in ("NG", "MGC", "MNQ", "MES", "MYM", "MCL"):
            und = CONTRACTS[contract][1]
            sig = signals(Dc[und], rule)
            for costs in ("gross", "net"):
                rows.append({"variant": vname, "contract": contract, "costs": costs,
                             **TD.summary(backtest(M[und], Dc[und], sig, und, contract, rule, costs), cut)})
        print("done", vname, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT / "topdown_early_results.csv", index=False)
    for und in ("NG", "GC", "NQ"):
        s = signals(Dc[und], RULE)
        day = s[(s != 0) & (s.index >= "2026-11-29 18:00")]
        print("2026-11-30", und, "signals:", [(str(t)[11:16], "LONG" if v > 0 else "SHORT") for t, v in day.items()])
    print("later 30% from", cut)


if __name__ == "__main__":
    main()
