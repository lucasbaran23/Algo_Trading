"""Databento: real CME Globex 1-minute bars for years of intraday history.

Sign up at https://databento.com/signup (new accounts get free credit; historical data is billed per
GB and one market's 1-minute bars cost cents to a few dollars). Put the key in .env as
DATABENTO_API_KEY. Bars are merged into the same on-disk intraday store the Yahoo feed fills, so
every intraday screen and backtest picks them up.

  python -m app.tools.backfill NG --years 3          # one-off, prints the cost first
  (also runs automatically in live mode when the store holds fewer than ~200 sessions)

Symbol: the continuous front month by volume (NG.v.0), so rolls follow where the liquidity is.
Spend guard: DATABENTO_MAX_USD (default 5) per request; the cost is checked with Databento's
metadata.get_cost before any download.
"""
from __future__ import annotations

import io
from pathlib import Path
import logging
import os
from datetime import date, datetime, timedelta, timezone

import pandas as pd

log = logging.getLogger(__name__)
BASE = "https://hist.databento.com/v0/"
SIGNUP = "https://databento.com/signup"
DATASET = "GLBX.MDP3"


def api_key() -> str:
    return os.getenv("DATABENTO_API_KEY", "").strip()


def _params(root: str, start: str, end: str, schema: str = "ohlcv-1m") -> dict:
    return {"dataset": DATASET, "symbols": f"{root}.v.0", "stype_in": "continuous", "schema": schema, "start": start, "end": end}


def cost(root: str, start: str, end: str) -> float:
    import httpx
    r = httpx.get(BASE + "metadata.get_cost", params=_params(root, start, end), auth=(api_key(), ""), timeout=40)
    r.raise_for_status()
    return float(r.json())


def fetch(root: str, start: str, end: str) -> pd.DataFrame:
    """1-minute OHLCV, indexed by bar-CLOSE time in naive America/New_York (the app's convention)."""
    import httpx
    p = {**_params(root, start, end), "encoding": "csv", "pretty_px": "true", "pretty_ts": "true", "map_symbols": "true"}
    with httpx.Client(timeout=300) as client:
        r = client.get(BASE + "timeseries.get_range", params=p, auth=(api_key(), ""))
        r.raise_for_status()
    return parse_csv(r.text)


def parse_csv(text: str) -> pd.DataFrame:
    raw = pd.read_csv(io.StringIO(text))
    if raw.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "res"])
    ts = pd.to_datetime(raw["ts_event"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None) + pd.Timedelta(minutes=1)
    out = pd.DataFrame({k: pd.to_numeric(raw[k], errors="coerce").to_numpy() for k in ("open", "high", "low", "close", "volume")},
                       index=pd.DatetimeIndex(ts, name="ts"))
    out["res"] = 1
    out["src"] = "DB"
    return out.dropna(subset=["close"]).sort_index()


def backfill(md, symbol: str = "NG", years: float = 2.0, max_usd: float | None = None, dry_run: bool = False) -> dict:
    """Download `years` of 1-minute bars (in yearly chunks) and merge them into the intraday store."""
    from . import intraday
    if not api_key():
        return {"ok": False, "reason": "DATABENTO_API_KEY not set", "signup": SIGNUP}
    max_usd = float(os.getenv("DATABENTO_MAX_USD", "5")) if max_usd is None else max_usd
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=30)   # stay clear of the live edge
    start = end - timedelta(days=int(365 * years))
    chunks, t = [], start
    while t < end:
        t2 = min(end, t + timedelta(days=365))
        chunks.append((t.strftime("%Y-%m-%dT%H:%M"), t2.strftime("%Y-%m-%dT%H:%M")))
        t = t2
    total = sum(cost(symbol, a, b) for a, b in chunks)
    if dry_run or total > max_usd:
        return {"ok": dry_run and total <= max_usd, "cost_usd": round(total, 4), "max_usd": max_usd, "chunks": len(chunks),
                "reason": None if dry_run else f"cost ${total:.2f} is above DATABENTO_MAX_USD=${max_usd:.2f}"}
    frames = [fetch(symbol, a, b) for a, b in chunks]
    new = pd.concat(frames).sort_index()
    new = new[~new.index.duplicated(keep="last")]
    path = intraday._store_path(md, symbol)
    old = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    merged = intraday.merge_bars(old, new)                               # Databento wins where sources overlap
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, compression="gzip")
    intraday._CACHE.pop(symbol, None)
    sess = (merged.index + pd.Timedelta(hours=6)).normalize().nunique()
    log.warning("Databento backfill %s: %d bars, %s -> %s, cost ~$%.2f; store now %d sessions",
                symbol, len(new), new.index[0], new.index[-1], total, sess)
    return {"ok": True, "bars": int(len(new)), "from": str(new.index[0]), "to": str(new.index[-1]),
            "cost_usd": round(total, 4), "sessions_in_store": int(sess)}


def auto_backfill(md, symbol: str = "NG") -> None:
    """Called in a background thread at startup: top up the store once if it is short of history."""
    from . import intraday
    if not api_key() or not md.settings.live:
        return
    try:
        path = intraday._store_path(md, symbol)
        if path.exists():
            df = pd.read_csv(path, index_col="ts", parse_dates=["ts"])
            if (df.index + pd.Timedelta(hours=6)).normalize().nunique() >= 200 and (df["res"] == 1).mean() > 0.9:
                return
        res = backfill(md, symbol, float(os.getenv("DATABENTO_YEARS", "2")))
        if not res.get("ok"):
            log.warning("Databento auto-backfill skipped: %s", res.get("reason"))
    except Exception as exc:  # noqa: BLE001
        log.warning("Databento auto-backfill failed: %s", exc)


MVP = ("ES", "NQ", "YM", "GC", "CL", "NG")


def flow_from_trades_csv(text: str) -> pd.DataFrame:
    """Aggregate Databento `trades` rows to 1-minute aggressor volume. `side` is the side that initiated the trade:
    'B' = buy aggressor (lifted the offer), 'A' = sell aggressor (hit the bid), 'N' = not specified (ignored)."""
    raw = pd.read_csv(io.StringIO(text))
    if raw.empty:
        return pd.DataFrame(columns=["buy", "sell"])
    ts = pd.to_datetime(raw["ts_event"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
    minute = ts.dt.floor("1min") + pd.Timedelta(minutes=1)               # bar-close stamps, like the bar store
    size = pd.to_numeric(raw["size"], errors="coerce").fillna(0)
    side = raw["side"].astype(str).str.upper()
    df = pd.DataFrame({"ts": minute, "buy": size.where(side == "B", 0), "sell": size.where(side == "A", 0)})
    out = df.groupby("ts")[["buy", "sell"]].sum()
    out.index.name = "ts"
    return out


def backfill_flow(md, symbol: str, days: int = 60, max_usd: float | None = None, dry_run: bool = False) -> dict:
    """Trades schema (every trade with its aggressor side) for the last `days`, aggregated to per-minute buy/sell
    volume in <cache>/intraday/<SYM>_flow.csv.gz. Much larger than 1-minute bars: check the cost first."""
    import httpx
    from . import intraday
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=30)
    start = end - timedelta(days=days)
    a, b = start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")
    p = _params(symbol, a, b, "trades")
    r = httpx.get(BASE + "metadata.get_cost", params=p, auth=(api_key(), ""), timeout=60)
    r.raise_for_status()
    c = float(r.json())
    cap = float(os.getenv("DATABENTO_MAX_USD", "5")) if max_usd is None else max_usd
    if dry_run or c > cap:
        return {"ok": dry_run and c <= cap, "cost_usd": round(c, 4), "max_usd": cap, "days": days}
    with httpx.Client(timeout=900) as client:
        resp = client.get(BASE + "timeseries.get_range", params={**p, "encoding": "csv", "pretty_ts": "true", "map_symbols": "true"},
                          auth=(api_key(), ""))
        resp.raise_for_status()
    new = flow_from_trades_csv(resp.text)
    path = Path(md.settings.cache_dir) / "intraday" / f"{symbol}_flow.csv.gz"
    old = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    merged = pd.concat([old, new]) if old is not None else new
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, compression="gzip")
    return {"ok": True, "minutes": int(len(new)), "cost_usd": round(c, 4)}


def append(md, symbol: str, max_usd: float | None = None) -> dict:
    """Daily top-up: download only the 1-minute bars after the last Databento bar in the store."""
    from . import intraday
    path = intraday._store_path(md, symbol)
    old = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    db = old[old.get("src") == "DB"] if old is not None and "src" in old else None
    if db is None or db.empty:
        return backfill(md, symbol, float(os.getenv("DATABENTO_YEARS", "2")), max_usd)
    start = (db.index.max() - pd.Timedelta(minutes=1)).tz_localize("America/New_York").tz_convert("UTC")
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=30)
    if end - start.to_pydatetime() < timedelta(hours=1):
        return {"ok": True, "bars": 0, "reason": "up to date"}
    a, b = start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")
    c = cost(symbol, a, b)
    cap = float(os.getenv("DATABENTO_MAX_USD", "5")) if max_usd is None else max_usd
    if c > cap:
        return {"ok": False, "cost_usd": round(c, 4), "reason": f"cost ${c:.2f} above DATABENTO_MAX_USD"}
    new = fetch(symbol, a, b)
    merged = intraday.merge_bars(old, new)
    merged.to_csv(path, compression="gzip")
    intraday._CACHE.pop(symbol, None)
    return {"ok": True, "bars": int(len(new)), "cost_usd": round(c, 4), "to": str(new.index[-1]) if len(new) else None}


def daily_loop(md) -> None:
    """Background job: on start-up and every evening (~18:30 ET) top up every market in DATABENTO_MARKETS."""
    import time as _t
    from zoneinfo import ZoneInfo
    if not api_key() or not md.settings.live:
        return
    markets = [m.strip().upper() for m in os.getenv("DATABENTO_MARKETS", ",".join(MVP)).split(",") if m.strip()]
    while True:
        for m in markets:
            try:
                res = append(md, m)
                log.warning("Databento update %s: %s", m, res)
            except Exception as exc:  # noqa: BLE001
                log.warning("Databento update %s failed: %s", m, exc)
        now = datetime.now(ZoneInfo("America/New_York"))
        nxt = now.replace(hour=18, minute=30, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        _t.sleep(max(60, (nxt - now).total_seconds()))


def status() -> dict:
    return {"configured": bool(api_key()), "signup": SIGNUP, "max_usd": float(os.getenv("DATABENTO_MAX_USD", "5")),
            "checked": str(date.today())}
