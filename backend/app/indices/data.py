"""Dow 30 + index data: daily closes (2 years) and today's 5-minute prices.

Live: Yahoo spark endpoint (max 20 symbols per call, so batches) for the 30 members and the cash
indices ^DJI, ^GSPC, ^NDX plus the volatility indices ^VIX (S&P 500), ^VXN (Nasdaq-100), ^VXD (Dow).
SIM: a factor model (market + sector + stock-specific moves) so every screen works offline; the Dow
is then exactly sum(prices) / divisor.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

DOW_PATH = Path(__file__).resolve().parents[2] / "data" / "dow30.json"
INDEX_SYMS = {"DJI": "^DJI", "SPX": "^GSPC", "NDX": "^NDX", "VIX": "^VIX", "VXN": "^VXN", "VXD": "^VXD"}
SPARK = "https://query1.finance.yahoo.com/v8/finance/spark"
SIM_DIVISOR = 0.16268
SIM_PRICES = {"AAPL": 230, "AMGN": 300, "AMZN": 210, "AXP": 290, "BA": 170, "CAT": 380, "CRM": 320, "CSCO": 60, "CVX": 155,
              "DIS": 110, "GS": 590, "HD": 410, "HON": 230, "IBM": 230, "JNJ": 155, "JPM": 240, "KO": 63, "MCD": 295, "MMM": 130,
              "MRK": 100, "MSFT": 420, "NKE": 75, "NVDA": 140, "PG": 170, "SHW": 380, "TRV": 260, "UNH": 590, "V": 310, "VZ": 42,
              "WMT": 90}
_MEM: dict = {}


def members() -> list[dict]:
    return json.loads(DOW_PATH.read_text())["members"]


def _spark(symbols: list[str], rng: str, interval: str) -> dict:
    import httpx
    out = {}
    for i in range(0, len(symbols), 20):
        r = httpx.get(SPARK, params={"symbols": ",".join(symbols[i:i + 20]), "range": rng, "interval": interval},
                      headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        out.update(r.json())
    return out


def _frame(sp: dict, daily: bool) -> pd.DataFrame:
    cols = {}
    for sym, d in sp.items():
        ts, cl = d.get("timestamp") or [], d.get("close") or []
        if not ts:
            continue
        idx = pd.to_datetime(ts, unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
        if daily:
            idx = idx.normalize()
        s = pd.Series(cl, index=idx, dtype=float)
        cols[sym] = s[~s.index.duplicated(keep="last")]
    return pd.DataFrame(cols).sort_index()


def _rename(df: pd.DataFrame) -> pd.DataFrame:
    back = {v: k for k, v in INDEX_SYMS.items()}
    return df.rename(columns=back)


def live_daily(cache_dir: Path) -> pd.DataFrame:
    f = Path(cache_dir) / "dow30_daily.csv"
    if f.exists() and time.time() - f.stat().st_mtime < 6 * 3600:
        return pd.read_csv(f, index_col=0, parse_dates=True)
    syms = [m["ticker"] for m in members()] + list(INDEX_SYMS.values())
    df = _rename(_frame(_spark(syms, "2y", "1d"), daily=True))
    f.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(f)
    return df


def live_intraday() -> dict:
    """Today's 5-minute closes and the previous close for every member and index (cached 2 minutes)."""
    hit = _MEM.get("intra")
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    syms = [m["ticker"] for m in members()] + list(INDEX_SYMS.values())
    sp = _spark(syms, "1d", "5m")
    back = {v: k for k, v in INDEX_SYMS.items()}
    out = {}
    for sym, d in sp.items():
        cl = [c for c in (d.get("close") or []) if c is not None]
        if not cl:
            continue
        out[back.get(sym, sym)] = {"last": float(cl[-1]), "prev_close": float(d.get("chartPreviousClose") or d.get("previousClose") or cl[0]),
                                   "series": [float(c) for c in cl], "time": int((d.get("timestamp") or [0])[-1])}
    _MEM["intra"] = (time.time(), out)
    return out


# ---------------------------------------------------------------------- simulator
def sim_daily(seed: int = 42, days: int = 504) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 303)
    mem = members()
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days)
    sectors = sorted({m["sector"] for m in mem})
    mkt = rng.normal(0.0003, 0.009, days)
    tech_tilt = rng.normal(0, 0.006, days)                              # growth vs value rotation factor
    sec = {s: rng.normal(0, 0.006, days) for s in sectors}
    cols = {}
    for m in mem:
        beta = 1.25 if m["sector"] == "Technology" else 0.7 if m["sector"] in ("Consumer Staples", "Health Care") else 1.0
        tilt = 1.0 if m["sector"] == "Technology" else -0.35 if m["sector"] in ("Financials", "Energy", "Industrials") else 0.0
        r = beta * mkt + tilt * tech_tilt + sec[m["sector"]] + rng.normal(0, 0.011, days)
        cols[m["ticker"]] = SIM_PRICES.get(m["ticker"], 100) * np.exp(np.cumsum(r) - np.cumsum(r)[-1])
    df = pd.DataFrame(cols, index=idx)
    df["DJI"] = df[[m["ticker"] for m in mem]].sum(axis=1) / SIM_DIVISOR
    spx_r = 1.0 * mkt + 0.35 * tech_tilt + rng.normal(0, 0.002, days)
    ndx_r = 1.2 * mkt + 1.0 * tech_tilt + rng.normal(0, 0.003, days)
    df["SPX"] = 6800 * np.exp(np.cumsum(spx_r) - np.cumsum(spx_r)[-1])
    df["NDX"] = 25000 * np.exp(np.cumsum(ndx_r) - np.cumsum(ndx_r)[-1])
    rv = pd.Series(mkt).rolling(20, min_periods=5).std().bfill().to_numpy() * np.sqrt(252) * 100
    df["VIX"] = np.clip(rv * 1.15 + 2 + rng.normal(0, 0.8, days), 9, 80)
    df["VXN"] = df["VIX"] * 1.22 + rng.normal(0, 0.5, days)
    df["VXD"] = df["VIX"] * 0.92 + rng.normal(0, 0.4, days)
    return df


def sim_intraday(daily: pd.DataFrame, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed + int(time.time() // 120))
    out = {}
    last = daily.iloc[-1]
    prev = daily.iloc[-2]
    for col in daily.columns:
        steps = 78
        path = prev[col] * np.exp(np.cumsum(rng.normal(0, 0.0012, steps)))
        path = path * (last[col] / path[-1])                           # end at the latest daily close
        out[col] = {"last": float(path[-1]), "prev_close": float(prev[col]), "series": [float(x) for x in path], "time": int(time.time())}
    return out


def load(md) -> tuple[pd.DataFrame, dict, str]:
    """(daily closes, today's intraday snapshot, source label)."""
    if md.settings.live:
        try:
            daily = live_daily(md.settings.cache_dir)
            try:
                intra = live_intraday()
            except Exception:  # noqa: BLE001
                intra = {}
            return daily, intra, "LIVE (Yahoo, delayed)"
        except Exception:  # noqa: BLE001
            pass
    hit = _MEM.get("sim")
    if hit is None:
        hit = _MEM["sim"] = sim_daily(md.settings.sim_seed)
    return hit, sim_intraday(hit, md.settings.sim_seed), "SIM"
