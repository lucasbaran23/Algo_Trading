"""TradingView chart-data import: turn manual "Export chart data" CSVs into the terminal's market database.

What it does
  * Recognises the market and timeframe from TradingView's file name (e.g. "CME_MINI_ES1!, 1.csv",
    "NYMEX_CL1!, 5_ab12c.csv", "COMEX_MGC1!, 1.csv") or from --symbol / --tf.
  * Reads the time column whether it was exported as UNIX seconds or ISO time (with or without offset; a naive ISO
    time is read in TV_TIMEZONE, default America/New_York).
  * Keeps OHLCV only. Indicator columns (RSI, MAs, standard deviation...) are ignored: the lab recomputes indicators
    from raw bars so every timeframe and source is consistent.
  * 1-minute files are merged into the intraday store the research lab reads (bar-close timestamps, source "TV");
    Databento bars win over TradingView, TradingView over Yahoo. Every file, any timeframe, is also appended to the
    archive <cache>/history/<ROOT>/<tf>.csv.gz (duplicates removed, newest wins).
  * Micro contracts map to the full-size root (same prices).
Usage
  python -m app.tools.import_tv "C:/Users/me/Downloads/CME_MINI_ES1!, 1.csv"     # one or more files
  python -m app.tools.import_tv --scan                                           # everything in TV_IMPORT_DIR
  The terminal also scans TV_IMPORT_DIR every few minutes when that variable is set (see docs/DATA_PIPELINE.md).
TradingView's terms do not allow automated access, so the export click stays manual; everything after it is automatic.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)
ROOTS = {"MES": "ES", "MNQ": "NQ", "MYM": "YM", "MGC": "GC", "MCL": "CL", "MNG": "NG", "QG": "NG",
         "ES": "ES", "NQ": "NQ", "YM": "YM", "GC": "GC", "CL": "CL", "NG": "NG"}
_SYM = re.compile(r"(?:^|[_\s:,!])(MES|MNQ|MYM|MGC|MCL|MNG|QG|ES|NQ|YM|GC|CL|NG)(?:1!|2!|[FGHJKMNQUVXZ]\d{2,4})", re.I)
_TF = re.compile(r",\s*(\d+)\s*([SDWM]?)(?:[_\s(.]|$)", re.I)


def parse_name(name: str) -> tuple[str | None, int | None]:
    """(root, timeframe in minutes) from a TradingView export file name. Daily = 1440."""
    base = Path(name).name
    m = _SYM.search(base.upper())
    root = ROOTS.get(m.group(1).upper()) if m else None
    t = _TF.search(base)
    tf = None
    if t:
        n, unit = int(t.group(1)), t.group(2).upper()
        tf = n if unit == "" else n * 1440 if unit == "D" else n * 10080 if unit == "W" else None if unit == "S" else n * 43200
    return root, tf


def read_csv(path: str | Path, tf: int, tz: str | None = None) -> pd.DataFrame:
    """OHLCV indexed by bar-CLOSE time (naive New York), the store's convention."""
    raw = pd.read_csv(path)
    cols = {c.lower().strip(): c for c in raw.columns}
    need = ["time", "open", "high", "low", "close"]
    if any(k not in cols for k in need):
        raise ValueError(f"not a TradingView chart export (columns: {list(raw.columns)[:8]})")
    t = raw[cols["time"]]
    if pd.api.types.is_numeric_dtype(t):
        ts = pd.to_datetime(t.astype("int64"), unit="s", utc=True)
    else:
        parsed = pd.to_datetime(t, utc=False, errors="coerce")
        if getattr(parsed.dt, "tz", None) is None:
            parsed = pd.to_datetime(t, errors="coerce").dt.tz_localize(tz or os.getenv("TV_TIMEZONE", "America/New_York"),
                                                                         ambiguous="NaT", nonexistent="NaT")
        ts = parsed.dt.tz_convert("UTC")
    start = ts.dt.tz_convert("America/New_York").dt.tz_localize(None)
    close_ts = start + pd.Timedelta(minutes=min(tf, 1440))
    vol_col = next((cols[k] for k in ("volume", "vol") if k in cols), None)
    out = pd.DataFrame({"open": pd.to_numeric(raw[cols["open"]], errors="coerce").to_numpy(),
                        "high": pd.to_numeric(raw[cols["high"]], errors="coerce").to_numpy(),
                        "low": pd.to_numeric(raw[cols["low"]], errors="coerce").to_numpy(),
                        "close": pd.to_numeric(raw[cols["close"]], errors="coerce").to_numpy(),
                        "volume": pd.to_numeric(raw[vol_col], errors="coerce").fillna(0.0).to_numpy() if vol_col else 0.0},
                       index=pd.DatetimeIndex(close_ts, name="ts"))
    out = out.dropna(subset=["open", "high", "low", "close"])
    out = out[~out.index.isna()]
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out["res"] = tf
    out["src"] = "TV"
    return out


def history_dir(cache_dir: Path) -> Path:
    return Path(os.getenv("HISTORY_DIR") or Path(cache_dir) / "history")


def archive(cache_dir: Path, root: str, tf: int, bars: pd.DataFrame) -> Path:
    p = history_dir(cache_dir) / root / f"{tf}m.csv.gz"
    old = pd.read_csv(p, index_col="ts", parse_dates=["ts"]) if p.exists() else None
    from . import intraday
    from .intraday import merge_bars
    merged = merge_bars(old, bars)
    p.parent.mkdir(parents=True, exist_ok=True)
    intraday.save_csv(merged, p, compression="gzip")
    return p


def import_file(md, path: str | Path, symbol: str | None = None, tf: int | None = None, tz: str | None = None) -> dict:
    from . import intraday
    root0, tf0 = parse_name(str(path))
    root = ROOTS.get((symbol or "").upper()) or root0
    tf = tf or tf0
    if not root or not tf:
        raise ValueError(f"could not tell the market/timeframe from '{Path(path).name}': pass --symbol and --tf")
    bars = read_csv(path, tf, tz)
    if bars.empty:
        raise ValueError("no bars in file")
    archive(md.settings.cache_dir, root, tf, bars)
    added = None
    if tf == 1:
        store = intraday._store_path(md, root)
        old = pd.read_csv(store, index_col="ts", parse_dates=["ts"]) if store.exists() else None
        n_old = 0 if old is None else len(old)
        merged = intraday.merge_bars(old, bars)
        store.parent.mkdir(parents=True, exist_ok=True)
        intraday.save_csv(merged, store, compression="gzip")
        intraday._CACHE.pop(root, None)
        added = int(len(merged) - n_old)
    res = {"file": Path(path).name, "market": root, "tf_min": tf, "bars": int(len(bars)), "from": str(bars.index[0]), "to": str(bars.index[-1]),
           "new_bars_in_store": added}
    log.warning("TradingView import: %s", res)
    return res


def scan(md, folder: str | Path | None = None, move: bool = True) -> list[dict]:
    """Import every TradingView export in the folder (default TV_IMPORT_DIR); move each imported file to ./imported."""
    folder = Path(folder or os.getenv("TV_IMPORT_DIR", ""))
    if not str(folder) or not folder.is_dir():
        return []
    out = []
    for f in sorted(folder.glob("*.csv")):
        root, tf = parse_name(f.name)
        if not root or not tf:
            continue                                              # not a TradingView export of an MVP market
        try:
            out.append(import_file(md, f))
            if move:
                dest = folder / "imported"
                dest.mkdir(exist_ok=True)
                shutil.move(str(f), str(dest / f.name))
        except Exception as exc:  # noqa: BLE001
            out.append({"file": f.name, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
    return out


def coverage(md) -> dict:
    """What the database holds per market: sessions, date span, sources, 1-minute share, gaps, archive timeframes."""
    from ..daytrade.calendar import holiday
    from . import intraday
    out = {}
    for root in ("ES", "NQ", "YM", "GC", "CL", "NG"):
        p = intraday._store_path(md, root)
        row: dict = {"store": None, "archive": {}}
        if p.exists():
            df = pd.read_csv(p, index_col="ts", parse_dates=["ts"])
            sess = (df.index + pd.Timedelta(hours=6)).normalize()
            days = sorted(set(sess[sess.dayofweek < 5]))
            if days:
                one = df[pd.to_numeric(df.get("res", 1), errors="coerce").fillna(1) == 1]
                one_days = set((one.index + pd.Timedelta(hours=6)).normalize())
                want = [d for d in pd.bdate_range(days[0], days[-1]) if not holiday(d.date())]
                missing = [str(d.date()) for d in want if d not in set(days)]
                src = df["src"].fillna("YH").value_counts().to_dict() if "src" in df else {"YH": len(df)}
                last_tv = df[df.get("src") == "TV"].index.max() if "src" in df and (df["src"] == "TV").any() else None
                row["store"] = {"sessions": len(days), "from": str(days[0].date()), "to": str(days[-1].date()),
                                "one_minute_sessions": sum(1 for d in days if d in one_days), "missing_weekdays": len(missing),
                                "missing_sample": missing[-5:], "bars_by_source": {k: int(v) for k, v in src.items()},
                                "last_tradingview_bar": str(last_tv) if last_tv is not None else None}
        hd = history_dir(md.settings.cache_dir) / root
        if hd.is_dir():
            for f in sorted(hd.glob("*.csv.gz")):
                a = pd.read_csv(f, index_col="ts", parse_dates=["ts"])
                if len(a):
                    row["archive"][f.name.replace(".csv.gz", "")] = {"bars": int(len(a)), "from": str(a.index[0]), "to": str(a.index[-1])}
        out[root] = row
    return out


def watch_loop(md, every_s: int = 300) -> None:
    """Background job: import new TradingView exports from TV_IMPORT_DIR every few minutes."""
    import time as _t
    while os.getenv("TV_IMPORT_DIR"):
        try:
            done = scan(md)
            if done:
                log.warning("TradingView folder import: %s", done)
        except Exception as exc:  # noqa: BLE001
            log.warning("TradingView folder import failed: %s", exc)
        _t.sleep(every_s)
