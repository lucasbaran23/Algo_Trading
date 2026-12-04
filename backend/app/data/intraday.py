"""Intraday (1-minute) bars: real data from CSV when available, otherwise a simulator.

Real data
  Put one file per market in backend/data/intraday/{SYMBOL}_1m.csv with columns
  timestamp,open,high,low,close,volume (e.g. exported from Databento, FirstRate Data,
  Kibot, or your broker/platform). Naive timestamps are read as INTRADAY_TZ
  (default America/New_York); timestamps with an offset/Z are converted to ET.

Simulator
  For each daily bar, a 1-minute Globex-session path (18:00 ET -> 17:00 ET) is built as a
  random walk with a realistic time-of-day volatility profile (quiet Asia, London pick-up,
  08:30 data, the U-shaped regular session), bridged to the day's open and close and
  stretched to hit exactly the day's high and low. Steps are independent, so the simulator
  contains NO intraday edge: any strategy should earn ~0 before costs on it. That makes it
  a useful null benchmark, and the research screen labels it clearly. Real edges can only
  be measured on real data.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .. import universe
from ..daytrade.calendar import session_window


def save_csv(df: pd.DataFrame, path, **kw) -> None:
    """Write a CSV atomically (a temporary file in the same folder, then a rename): a reader in another thread or
    process never sees a half-written file. Half-written stores used to make loads fall back to simulated data."""
    import os
    import tempfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    try:
        df.to_csv(tmp, **kw)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "intraday"
SESSION_MIN = 1380            # 18:00 -> 17:00 ET
_CACHE: dict[str, tuple[str, pd.DataFrame]] = {}


def _rng(seed: int, *keys: str) -> np.random.Generator:
    d = hashlib.sha256(("|".join(keys) + f"|{seed}").encode()).digest()
    return np.random.default_rng(int.from_bytes(d[:8], "little"))


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def vol_profile(sector: str, symbol: str) -> np.ndarray:
    """Relative volatility per minute of the Globex session (index 0 = 18:00 ET)."""
    t = (np.arange(SESSION_MIN) + 18 * 60) % 1440          # minute of the ET clock
    w = np.full(SESSION_MIN, 0.35)                          # Asia: quiet
    w[(t >= 3 * 60) & (t < 8 * 60 + 30)] = 0.6              # London
    w[(t >= 8 * 60 + 30) & (t < 8 * 60 + 35)] = 1.8         # 08:30 U.S. data releases
    ro, rc = (_hm(x) for x in session_window(sector, symbol))
    rth = (t >= ro) & (t < rc)
    w[rth] = 0.75
    k = np.clip((t - ro) / 30.0, 0, 1)                      # opening burst decaying over 30 min
    w[rth] += (1.3 * (1 - k))[rth]
    w[(t >= rc - 30) & (t < rc)] += 0.45                    # closing activity
    w[(t >= rc) & (t < rc + 15)] = 0.5
    return w


def _simulate(symbol: str, daily: pd.DataFrame, seed: int, sessions: int) -> pd.DataFrame:
    c = universe.get(symbol)
    tick = c.tick_size
    w = vol_profile(c.sector, symbol)
    vw = w / w.sum()
    d = daily.tail(sessions).reset_index(drop=True)
    rng = _rng(seed, "intraday", symbol)
    frames = []
    base = np.arange(SESSION_MIN)
    for r in d.itertuples():
        o, h, l, cl = float(r.open), float(r.high), float(r.low), float(r.close)
        eps = rng.standard_t(4, SESSION_MIN) / np.sqrt(2) * np.sqrt(w)
        walk = np.cumsum(eps)
        tt = (base + 1) / SESSION_MIN
        bridge = walk - tt * walk[-1]
        span = max(h - l, tick)
        path = o + (cl - o) * tt + bridge / (np.abs(bridge).max() + 1e-12) * span * 0.6
        hi_oc, lo_oc = max(o, cl), min(o, cl)
        # stretch the excursions so the session prints exactly the daily high and low
        pmax, pmin = path.max(), path.min()
        up = path > hi_oc
        if pmax > hi_oc + 1e-12:
            path[up] = hi_oc + (path[up] - hi_oc) * (h - hi_oc) / (pmax - hi_oc)
        else:
            path[int(np.argmax(path))] = h
        dn = path < lo_oc
        if pmin < lo_oc - 1e-12:
            path[dn] = lo_oc - (lo_oc - path[dn]) * (lo_oc - l) / (lo_oc - pmin)
        else:
            path[int(np.argmin(path))] = l
        path[-1] = cl
        close = np.round(np.round(path / tick) * tick, 6)
        opn = np.r_[o, close[:-1]]
        noise = np.abs(rng.normal(0, span * 0.004, SESSION_MIN)) * np.sqrt(w)
        snap = lambda a: np.round(np.round(a / tick) * tick, 6)  # noqa: E731
        high = np.clip(snap(np.maximum(opn, close) + noise), None, h)
        low = np.clip(snap(np.minimum(opn, close) - noise), l, None)
        high = np.maximum(high, np.maximum(opn, close))
        low = np.minimum(low, np.minimum(opn, close))
        # the session must print exactly the daily extremes
        high[int(np.argmax(high))] = h
        low[int(np.argmin(low))] = l
        vol = np.maximum(1, (float(r.volume) * vw * rng.lognormal(0, 0.3, SESSION_MIN))).astype(int)
        start = pd.Timestamp(r.date).normalize() - pd.Timedelta(hours=6)          # 18:00 ET the evening before
        idx = start + pd.to_timedelta(base + 1, unit="min")                          # bar close times
        frames.append(pd.DataFrame({"open": opn, "high": high, "low": low, "close": close,
                                    "volume": vol, "session": pd.Timestamp(r.date).normalize()}, index=idx))
    out = pd.concat(frames)
    out.index.name = "ts"
    return out


def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    ts = pd.to_datetime(df[cols.get("timestamp", cols.get("datetime", df.columns[0]))], utc=False)
    tz = os.getenv("INTRADAY_TZ", "America/New_York")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("America/New_York").dt.tz_localize(None)
    elif tz != "America/New_York":
        ts = ts.dt.tz_localize(tz).dt.tz_convert("America/New_York").dt.tz_localize(None)
    # .to_numpy(): the CSV's 0..n index must not be aligned against the new timestamp index
    out = pd.DataFrame({k: df[cols[k]].astype(float).to_numpy() for k in ("open", "high", "low", "close")},
                       index=pd.DatetimeIndex(ts))
    out["volume"] = df[cols["volume"]].astype(float).to_numpy() if "volume" in cols else 1.0
    out = out.sort_index()
    # Globex session date: bars after 18:00 ET belong to the next day's session
    sess = (out.index + pd.Timedelta(hours=6)).normalize()
    out["session"] = sess
    out = out[out["session"].dt.dayofweek < 5]          # Sunday-evening bars belong to Monday's session
    out.index.name = "ts"
    return out


# ---------------------------------------------------------------------- live intraday (Yahoo, delayed)
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
LIVE_SRC = "YAHOO (delayed)"


def yahoo_chart(ticker: str, interval: str, p1: int | None = None, p2: int | None = None, rng: str | None = None) -> pd.DataFrame:
    """Yahoo chart bars as a DataFrame indexed by bar-CLOSE time in naive America/New_York."""
    import httpx
    params = {"interval": interval, "includePrePost": "true"}
    if rng:
        params["range"] = rng
    else:
        params["period1"], params["period2"] = str(p1), str(p2)
    r = httpx.get(YAHOO_CHART.format(symbol=ticker), params=params, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}, timeout=25)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    ts = res.get("timestamp") or []
    if not ts:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    q = res["indicators"]["quote"][0]
    mins = int(interval.rstrip("m")) if interval.endswith("m") else 60
    idx = (pd.to_datetime(ts, unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
           + pd.Timedelta(minutes=mins))                                     # Yahoo stamps the bar open
    df = pd.DataFrame({k: pd.to_numeric(pd.Series(q.get(k)), errors="coerce").to_numpy() for k in ("open", "high", "low", "close", "volume")},
                      index=pd.DatetimeIndex(idx, name="ts"))
    df = df.dropna(subset=["close"])
    df["volume"] = df["volume"].fillna(0.0)
    df["res"] = mins
    # Yahoo also returns the bar that is still forming, stamped at its last trade (e.g. 20:43:23): not a whole bar
    df = df[(df.index.second == 0) & (df.index.microsecond == 0) & (df.index.minute % mins == 0)]
    return df[~df.index.duplicated(keep="last")]


SOURCE_PRIORITY = {"DB": 3, "TV": 2, "YH": 1}      # Databento > TradingView export > Yahoo
HALT_NY = (17 * 60, 18 * 60)                       # CME Globex daily halt, New York time (equity index, energy, metals)


def clean(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """The bars every consumer sees (applied in bars()):
    1. only whole bars: a stamp on the bar grid (Yahoo also sends the forming minute, stamped at its last trade);
    2. prices on the contract's tick grid, as 64-bit decimals (Yahoo sends float32 values: NG 4.5709999 for 4.571);
    3. no bar that opens inside the daily halt 17:00-18:00 New York: a few auction / settlement prints are stamped
       there (ES 2020-03-30 17:59, 2023-10-30 17:00), and one of them would otherwise end the previous session.
    Checked by app.data.audit (docs/DATA_AUDIT.md)."""
    if df is None or not len(df):
        return df
    idx = pd.DatetimeIndex(df.index)
    res = df["res"].to_numpy() if "res" in df else np.ones(len(df), dtype=int)
    res = np.where(pd.isna(res), 1, res).astype(int)
    whole = (np.asarray(idx.second) == 0) & (np.asarray(idx.microsecond) == 0) & (np.asarray(idx.minute) % np.maximum(res, 1) == 0)
    op = idx - pd.to_timedelta(res, unit="min")
    m = np.asarray(op.hour * 60 + op.minute)
    in_halt = (m >= HALT_NY[0]) & (m < HALT_NY[1]) & (np.asarray(op.dayofweek) < 5)
    out = df[whole & ~in_halt]
    try:
        tick = float(universe.get(symbol).tick_size)
    except Exception:  # noqa: BLE001
        tick = 0.0
    if tick > 0 and len(out):
        inv = round(1.0 / tick)
        if abs(inv * tick - 1.0) < 1e-9:                       # ticks of 1/n: round to n-ths, as the decimal prints
            out = out.copy()
            for c in ("open", "high", "low", "close"):
                if c in out:
                    out[c] = np.round(out[c].to_numpy(np.float64) * inv) / inv
    return out


def merge_bars(old: pd.DataFrame | None, new: pd.DataFrame | None) -> pd.DataFrame:
    """Merge two bar sets indexed by bar-close time: per timestamp keep the higher-priority source (column `src`),
    and between equal sources the newer data. Rows without `src` count as Yahoo."""
    frames = []
    for order, f in ((0, old), (1, new)):
        if f is None or not len(f):
            continue
        f = f.copy()
        if "src" not in f.columns:
            f["src"] = "YH"
        f["src"] = f["src"].fillna("YH")
        f["_ord"] = order
        frames.append(f)
    if not frames:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "res", "src"])
    allb = pd.concat(frames)
    allb["_p"] = allb["src"].map(SOURCE_PRIORITY).fillna(1)
    allb = allb.sort_values(["_p", "_ord"], ascending=[False, False], kind="stable")
    out = allb[~allb.index.duplicated(keep="first")].drop(columns=["_p", "_ord"]).sort_index()
    out.index.name = "ts"
    return databento_only_on_its_days(out)


def databento_only_on_its_days(df: pd.DataFrame) -> pd.DataFrame:
    """On every trading day that has Databento bars, drop the other sources' bars. A minute without a Databento bar had
    no trade; filling it with Yahoo's continuous contract put minutes of another contract into the series around the
    rolls (Yahoo switches days earlier than Databento's volume roll), e.g. NG 2026-11-22 18:53 at 3.649 between bars
    at 3.297. Days with no Databento bar at all (and the latest hours, after the last Databento bar) keep the others."""
    if not len(df) or "src" not in df or not (df["src"] == "DB").any():
        return df
    is_db = df["src"].to_numpy() == "DB"
    day = (df.index + pd.Timedelta(hours=6)).normalize()
    db_days = set(day[is_db])
    drop = ~is_db & np.asarray(day.isin(list(db_days))) & np.asarray(df.index <= df.index[is_db].max())
    return df[~drop]


def _store_path(md, sym: str) -> Path:
    return Path(md.settings.cache_dir) / "intraday" / f"{sym}_bars.csv.gz"


# Purchased history (Databento) is also kept in the repository so it survives cache resets and reaches every checkout
# with a git pull. Private repository only: the data is licensed for your own use, not for redistribution.
ARCHIVE_DIR = Path(os.getenv("MARKET_ARCHIVE_DIR", str(Path(__file__).resolve().parents[2] / "data" / "market")))


def archive_path(sym: str) -> Path:
    return Path(ARCHIVE_DIR) / f"{sym}_1m_db.csv.gz"


def save_archive(md, sym: str) -> dict:
    """Copy the Databento bars of the store into the repository archive (merged with what is already there)."""
    path = _store_path(md, sym)
    if not path.exists():
        return {"ok": False, "reason": "no store"}
    df = pd.read_csv(path, index_col="ts", parse_dates=["ts"])
    db = df[df["src"] == "DB"] if "src" in df else df.iloc[0:0]
    ap = archive_path(sym)
    if ap.exists():
        old = pd.read_csv(ap, index_col="ts", parse_dates=["ts"])
        db = pd.concat([old, db])
        db = db[~db.index.duplicated(keep="last")]
    db = db.sort_index()
    ap.parent.mkdir(parents=True, exist_ok=True)
    save_csv(db, ap, compression="gzip", float_format="%.10g")
    return {"ok": True, "bars": int(len(db)), "from": str(db.index[0]) if len(db) else None, "to": str(db.index[-1]) if len(db) else None}


STORE_SESSIONS = int(os.getenv("INTRADAY_STORE_SESSIONS", "400"))   # the live store keeps only recent sessions
_ARC: dict = {}


def trim(df: pd.DataFrame, sessions: int | None = None) -> pd.DataFrame:
    """Keep the last `sessions` trading sessions (a session starts at 18:00 New York time the evening before)."""
    if df is None or not len(df):
        return df
    s = (df.index + pd.Timedelta(hours=6)).normalize()
    keep = sorted(s.unique())[-(sessions or STORE_SESSIONS):]
    return df[s >= keep[0]]


def read_archive(sym: str) -> pd.DataFrame | None:
    ap = archive_path(sym)
    if not ap.exists():
        return None
    key = (sym, ap.stat().st_mtime)
    if _ARC.get(sym, (None,))[0] != key:
        _ARC[sym] = (key, pd.read_csv(ap, index_col="ts", parse_dates=["ts"]))
    return _ARC[sym][1]


def full_history(md, sym: str) -> pd.DataFrame:
    """Archive (years, in the repository) + the live store (recent days), read-only: for research."""
    path = _store_path(md, sym)
    store = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    return merge_bars(read_archive(sym), store)


def seed_from_archive(md, sym: str) -> bool:
    """Put the archive's most recent sessions into the local store when the store is missing them (the full archive
    stays in the repository: research reads it through full_history())."""
    arc = read_archive(sym)
    if arc is None or not len(arc):
        return False
    arc = trim(arc)
    path = _store_path(md, sym)
    old = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    if old is not None and len(arc) and arc.index[0] >= old.index[0] - pd.Timedelta(days=4) and arc.index[-1] <= old.index[-1]:
        return False
    merged = trim(merge_bars(old, arc))
    path.parent.mkdir(parents=True, exist_ok=True)
    save_csv(merged, path, compression="gzip")
    _CACHE.pop(sym, None)
    return True


def live_history(md, sym: str, max_age_s: int = 600) -> pd.DataFrame:
    """Real intraday history that grows over time.

    Each refresh pulls 1-minute bars for the last 30 days (Yahoo's limit) and 5-minute bars for the
    last 60 days, and merges them into a store on disk. 1-minute bars win wherever both exist, and
    days already stored are kept, so the history keeps lengthening the longer the terminal runs.
    """
    import time as _t
    c = universe.get(sym)
    path = _store_path(md, sym)
    try:
        seed_from_archive(md, sym)
    except Exception:  # noqa: BLE001
        pass
    old = None
    if path.exists():
        old = pd.read_csv(path, index_col="ts", parse_dates=["ts"])
        if _t.time() - path.stat().st_mtime < max_age_s:
            return old
    now = int(_t.time())
    parts = []
    for k in range(4, 0, -1):                                   # 4 x 7-day chunks of 1-minute bars
        p1 = now - min(k * 7, 29) * 86400 + 60
        p2 = now - (k - 1) * 7 * 86400
        try:
            parts.append(yahoo_chart(c.yahoo, "1m", p1, p2))
        except Exception:  # noqa: BLE001
            pass
    one = pd.concat(parts) if parts else pd.DataFrame()
    five = pd.DataFrame()
    try:
        five = yahoo_chart(c.yahoo, "5m", now - 59 * 86400, now)
    except Exception:  # noqa: BLE001
        pass
    if len(one):
        one = one.assign(src="YH")
    fine = merge_bars(old, one)                                  # stored Databento / TradingView bars are never overwritten
    if len(five):
        five = five.assign(src="YH")
        fine_days = set((fine.index + pd.Timedelta(hours=6)).normalize()) if len(fine) else set()
        five_days = (five.index + pd.Timedelta(hours=6)).normalize()
        five = five[~five_days.isin(list(fine_days))]
    out = pd.concat([fine, five]).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    if out.empty:
        raise ValueError(f"no Yahoo intraday bars for {sym}")
    out = trim(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    save_csv(out, path, compression="gzip")
    return out


MAX_SESSIONS = int(os.getenv("INTRADAY_SESSIONS", "250"))   # the validation harness raises this to use years of bars


def bars(md, symbol: str, sessions: int | None = None) -> tuple[pd.DataFrame, str]:
    """Intraday bars for a market and their source: 'CSV' (your file), 'YAHOO (delayed)' or 'DATABENTO (...)' (live
    mode, by which source supplies most bars) or 'SIM'.

    Bars are 1-minute where available; older live days may be 5-minute (column `res`)."""
    import time as _t
    sessions = sessions or MAX_SESSIONS
    c = universe.get(symbol)
    sym = c.data_symbol
    path = DATA_DIR / f"{sym}_1m.csv"
    live = bool(getattr(md.settings, "live", False)) and bool(c.yahoo) and not path.exists()
    key = f"{sym}:{sessions}:{len(md.daily[sym])}:{path.exists()}:{live}"
    hit = _CACHE.get(sym)
    if hit and hit[0] == key and (not live or _t.time() - hit[3] < 600):
        return hit[1], hit[2]
    src = "SIM"
    df = None
    if path.exists():
        df = _load_csv(path)
        src = "CSV"
    elif live:
        try:
            df = live_history(md, sym)
            if sessions > STORE_SESSIONS:                  # research asks for years: the archive + the recent store
                df = full_history(md, sym)
            src = LIVE_SRC
            if "src" in df and (df["src"] == "DB").mean() > 0.5:
                src = "DATABENTO (+ Yahoo for the latest days)"
        except Exception:  # noqa: BLE001
            df = None
    if df is not None:
        df = clean(df, symbol).copy()
        df["session"] = (df.index + pd.Timedelta(hours=6)).normalize()
        df = df[df["session"].dt.dayofweek < 5]           # keep Sunday-evening bars (Monday session)
        df = df[df["session"].isin(sorted(df["session"].unique())[-sessions:])]
        if "res" not in df:
            df["res"] = 1
    else:
        df = _simulate(sym, md.daily[sym], md.settings.sim_seed, sessions)
        df["res"] = 1
    _CACHE[sym] = (key, df, src, _t.time())
    return df, src


def is_real(src: str) -> bool:
    return src != "SIM"


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample 1-minute bars (bar-close timestamps) to a coarser timeframe."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    out = df[["open", "high", "low", "close", "volume"]].resample(rule, label="right", closed="right").agg(agg)
    return out.dropna(subset=["close"])
