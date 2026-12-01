"""EXHAUSTION REVERSAL: the trader's 2026-11-30 playbook turned into exact rules and tested on 7 years of 1-minute bars.

PRE-REGISTERED 2026-12-01, before any historical result was seen. Every number comes from the trader's own fills.
  Decided on each closed 1-minute bar from 15 minutes before the regular-session open to 30 minutes before its close
  (indicators as on the trader's chart: RSI 14, ATR 14 (Wilder), volume MA 14; VWAP anchored at the 18:00 ET Globex open):
    LONG  when RSI14 <= 35, close at least 5 ATR below VWAP, down at least 4 ATR over the last 60 minutes, and the bar's
          volume at least 1.5x its 14-bar average (a flush into a low on climax volume).
    SHORT mirror: RSI14 >= 65, at least 5 ATR above VWAP, up at least 4 ATR in 60 minutes, volume >= 1.5x.
  Entry: market at the next minute's open. Two contracts: TP1 = 3.3 ATR, TP2 = 6.4 ATR (the trader's scale-out),
  stop = 4.5 ATR (the most heat the trader's winners took), no break-even move, out after 120 minutes at most or at the
  regular-session close. One position per market at a time.
  Costs per contract and round trip from the trader's statements: NG $4.22, MNG/MGC/MCL $1.92, MNQ/MES/MYM $1.22, plus
  1 tick on the market entry and on stop/time exits.
  Markets: the trader's (NG as NG and as MNG, GC as MGC, NQ as MNQ) and three it never used (ES, YM, CL as micros).
  Gates as in the Signal Lab: none / weak (t < 2) / promising (2 <= t < 3) / strong (t >= 3 and profitable in the
  later 30%). Variants (reported, never used to choose): no volume condition, RSI 30/70, 4 ATR from VWAP, break-even
  after TP1, a single target at 3.3 ATR.

    cd backend && DATA_MODE=live python -m app.lab.exhaustion     # writes data/lab/exhaustion_results.csv
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..strategylab import data as D, engine as E

OUT = Path(__file__).resolve().parents[2] / "data" / "lab"

CONTRACTS = {  # traded as: (name, underlying, point value, tick, fee per round trip)
    "NG": ("NG", "NG", 10000, 0.001, 4.22), "MNG": ("MNG", "NG", 1000, 0.001, 1.92), "MGC": ("MGC", "GC", 10, 0.1, 1.92),
    "MNQ": ("MNQ", "NQ", 2, 0.25, 1.22), "MES": ("MES", "ES", 5, 0.25, 1.22), "MYM": ("MYM", "YM", 0.5, 1.0, 1.22),
    "MCL": ("MCL", "CL", 100, 0.01, 1.92)}
RULE = {"rsi_lo": 35, "rsi_hi": 65, "vwap_atr": 5.0, "move_atr": 4.0, "move_bars": 60, "vol_x": 1.5,
        "tp1": 3.3, "tp2": 6.4, "stop": 4.5, "be": False, "split": 50, "max_hold": 120}


def wilder(x, n):
    return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def prepare(m1: pd.DataFrame, sym: str) -> pd.DataFrame:
    g = m1.copy()
    c = g["c"].to_numpy(float)
    d = np.diff(c, prepend=c[0])
    up, dn = wilder(np.clip(d, 0, None), 14), wilder(np.clip(-d, 0, None), 14)
    g["rsi"] = 100 - 100 / (1 + up / np.where(dn == 0, np.nan, dn))
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(g["h"] - g["l"], np.maximum(abs(g["h"] - pc), abs(g["l"] - pc)))
    g["atr"] = wilder(tr.to_numpy(float), 14)
    g["vma"] = g["v"].rolling(14).mean()
    idx = g.index
    gday = (idx + pd.Timedelta(hours=6)).normalize()           # 18:00 ET starts the next trading day
    tp = (g["h"] + g["l"] + g["c"]) / 3
    v = g["v"].clip(lower=0)
    g["vwap"] = (tp * v).groupby(gday).cumsum() / v.groupby(gday).cumsum().replace(0, np.nan)
    g["move"] = g["c"] - g["c"].shift(RULE["move_bars"])
    g["gday"] = gday.strftime("%Y-%m-%d")
    a, b = (D._minutes(x) for x in D.RTH[sym])
    mins = idx.hour * 60 + idx.minute
    g["window"] = (mins >= a - 15) & (mins < b - 30) & (idx.dayofweek < 5)
    g["rth_end"] = mins == b - 1
    return g


def signals(g: pd.DataFrame, rule: dict) -> pd.Series:
    atr = g["atr"]
    vol_ok = (g["v"] >= rule["vol_x"] * g["vma"]) if rule["vol_x"] else True
    lng = (g["rsi"] <= rule["rsi_lo"]) & (g["vwap"] - g["c"] >= rule["vwap_atr"] * atr) & (g["move"] <= -rule["move_atr"] * atr) & vol_ok
    sht = (g["rsi"] >= rule["rsi_hi"]) & (g["c"] - g["vwap"] >= rule["vwap_atr"] * atr) & (g["move"] >= rule["move_atr"] * atr) & vol_ok
    s = pd.Series(0, index=g.index)
    s[lng & g["window"]] = 1
    s[sht & g["window"]] = -1
    return s


def backtest(g: pd.DataFrame, sig: pd.Series, contract: str, rule: dict, costs: str = "net") -> list[dict]:
    name, und, pv, tick, fee = CONTRACTS[contract]
    A = (g["o"].to_numpy(float), g["h"].to_numpy(float), g["l"].to_numpy(float), g["c"].to_numpy(float))
    C, ATR = A[3], g["atr"].to_numpy(float)
    ends = np.where(g["rth_end"].to_numpy())[0]
    idx = g.index
    out, busy = [], -1
    slip = 1.0 if costs == "net" else 0.0
    f = fee if costs == "net" else 0.0
    for j in np.where(sig.to_numpy() != 0)[0]:
        if j <= busy or j + 1 >= len(C) or not np.isfinite(ATR[j]) or ATR[j] <= 0:
            continue
        k = np.searchsorted(ends, j)
        if k >= len(ends) or (idx[ends[k]] - idx[j]) > pd.Timedelta(hours=10):
            continue
        side = int(sig.iat[j])
        a = ATR[j]
        od = {"side": side, "kind": "market", "price": C[j], "stop": C[j] - side * rule["stop"] * a,
              "tp1": C[j] + side * rule["tp1"] * a, "tp2": (C[j] + side * rule["tp2"] * a) if rule["tp2"] else None}
        i_end = min(j + rule["max_hold"], ends[k])
        t = E.sim2(A, od, j + 1, j + 1, i_end, tick, pv, f, rule["split"], rule["be"], slip)
        if not t:
            continue
        busy = t["x_bar"]
        out.append({"date": g["gday"].iat[j], "t": str(idx[j + 1]), "side": side, "R": t["R"], "risk_usd": t["risk_pts"] * pv,
                    "tp1": t["tp1_hit"], "tp2": t["tp2_hit"], "exit": t["exit"], "mins": int(t["x_bar"] - t["e_bar"] + 1)})
    return out


def summary(tr: list[dict], cut: str) -> dict:
    full = E.stats([{**t, "tp1_hit": t["tp1"], "tp2_hit": t["tp2"], "tp2": 1, "minutes": t["mins"]} for t in tr])
    late = E.stats([{**t, "tp1_hit": t["tp1"], "tp2_hit": t["tp2"], "tp2": 1, "minutes": t["mins"]} for t in tr if t["date"] >= cut])
    early = E.stats([{**t, "tp1_hit": t["tp1"], "tp2_hit": t["tp2"], "tp2": 1, "minutes": t["mins"]} for t in tr if t["date"] < cut])
    return {"n": full.get("n", 0), "avg_r": full.get("avg_r"), "t": full.get("t"), "p_win": full.get("p_profit"), "pf": full.get("pf"),
            "early_avg_r": early.get("avg_r"), "late_avg_r": late.get("avg_r"), "late_n": late.get("n", 0),
            "avg_risk_usd": round(float(np.mean([t["risk_usd"] for t in tr])), 1) if tr else None,
            "max_dd_r": full.get("max_dd_r"), "verdict": E.badge(full, late)["level"] if tr else "insufficient"}


def main() -> None:
    from ..config import settings
    from ..data.store import MarketData
    md = MarketData(settings); md.load()
    res, allt = {}, {}
    G = {}
    for und in ("NG", "GC", "NQ", "ES", "YM", "CL"):
        mk = D.market(md, und)
        G[und] = prepare(mk.m1, und)
        print(und, "minutes:", len(G[und]), G[und].index[0], "->", G[und].index[-1], flush=True)
    days = sorted(set().union(*[set(g["gday"]) for g in G.values()]))
    cut = days[int(len(days) * 0.7)]
    variants = {"RULE": RULE, "no volume condition": {**RULE, "vol_x": 0}, "RSI 30/70": {**RULE, "rsi_lo": 30, "rsi_hi": 70},
                "4 ATR from VWAP": {**RULE, "vwap_atr": 4.0}, "break-even after TP1": {**RULE, "be": True},
                "single target 3.3 ATR": {**RULE, "tp2": 0, "split": 100}}
    for vname, rule in variants.items():
        for contract in ("NG", "MNG", "MGC", "MNQ", "MES", "MYM", "MCL"):
            und = CONTRACTS[contract][1]
            sig = signals(G[und], rule)
            for costs in ("net", "gross"):
                tr = backtest(G[und], sig, contract, rule, costs)
                res[(vname, contract, costs)] = summary(tr, cut)
                if vname == "RULE":
                    allt[(contract, costs)] = tr
        print("done", vname, flush=True)
    rows = [{"variant": v, "contract": c, "costs": k, **s} for (v, c, k), s in res.items()]
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT / "exhaustion_results.csv", index=False)
    # reproduction: what the rule did on the trader's day
    for und in ("NG", "GC", "NQ"):
        g = G[und]
        s = signals(g, RULE)
        day = s[(s != 0) & (g["gday"] == "2026-11-30")]
        print("2026-11-30", und, "signals at:", [(str(t)[11:16], "LONG" if v > 0 else "SHORT") for t, v in day.items()][:30])
    print("cut (later 30% from):", cut)


if __name__ == "__main__":
    main()
