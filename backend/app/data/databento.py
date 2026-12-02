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

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
BASE = "https://hist.databento.com/v0/"
SIGNUP = "https://databento.com/signup"
DATASET = "GLBX.MDP3"


def api_key() -> str:
    return os.getenv("DATABENTO_API_KEY", "").strip()


_AVAIL: dict = {}


def available_end(schema: str = "ohlcv-1m") -> datetime:
    """Latest time the account may download for this schema. Without a live CME licence historical data stops a few
    hours before now, and asking past it fails with 422 (dataset_unavailable_range)."""
    import httpx
    hit = _AVAIL.get(schema)
    if hit and (datetime.now(timezone.utc) - hit[1]) < timedelta(minutes=30):
        return hit[0]
    try:
        r = httpx.get(BASE + "metadata.get_dataset_range", params={"dataset": DATASET}, auth=(api_key(), ""), timeout=30)
        r.raise_for_status()
        js = r.json()
        raw = (js.get("schema", {}).get(schema) or {}).get("end") or js["end"]
        end = pd.Timestamp(raw).tz_convert("UTC").to_pydatetime()
    except Exception:  # noqa: BLE001
        end = datetime.now(timezone.utc) - timedelta(days=1)
    _AVAIL[schema] = (end, datetime.now(timezone.utc))
    return end


def safe_end(schema: str = "ohlcv-1m") -> datetime:
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=30)
    return min(now, (available_end(schema) - timedelta(minutes=1)).replace(second=0, microsecond=0))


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


def backfill(md, symbol: str = "NG", years: float = 2.0, max_usd: float | None = None, dry_run: bool = False,
             start_date: str | None = None) -> dict:
    """Download `years` of 1-minute bars in yearly chunks and merge them into the intraday store.

    Safe to re-run: every chunk is saved as soon as it arrives, and chunks already covered by Databento bars in the
    store are skipped (never paid twice). The end is clamped to what the account may download."""
    from . import intraday
    if not api_key():
        return {"ok": False, "reason": "DATABENTO_API_KEY not set", "signup": SIGNUP}
    max_usd = float(os.getenv("DATABENTO_MAX_USD", "5")) if max_usd is None else max_usd
    end = safe_end()
    start = (datetime.fromisoformat(start_date).replace(tzinfo=timezone.utc) if start_date
             else end - timedelta(days=int(365 * years)))
    path = intraday._store_path(md, symbol) if md is not None else None
    have, holes = None, []
    if path is not None:
        old = intraday.full_history(md, symbol)                       # what is stored anywhere (archive + local store)
        db = old[old["src"] == "DB"] if "src" in old else old.iloc[0:0]
        if len(db):
            utc = lambda x: pd.Timestamp(x).tz_localize("America/New_York").tz_convert("UTC").to_pydatetime()  # noqa: E731
            have = (utc(db.index.min()), utc(db.index.max()))
            ix = db.index.sort_values()
            gap = ix[1:] - ix[:-1]
            for k in np.where(gap > pd.Timedelta(days=5))[0]:           # holes inside the stored range (e.g. a failed chunk)
                holes.append((utc(ix[k]), utc(ix[k + 1])))
    # only the parts NOT already covered by Databento bars: before the stored range and after it (so nothing is bought
    # twice); a gap of a few days is only a weekend or holiday (the daily top-up handles fresh days)
    segments = [(start, end)] if not have else [(start, min(end, have[0])), (max(start, have[1] - timedelta(minutes=1)), end)]
    segments += [(max(a, start), min(b, end)) for a, b in holes]
    chunks = []
    for s0, s1 in segments:
        if s1 <= s0 or (have and s1 - s0 <= timedelta(days=4)):
            continue
        t = s0
        while t < s1:
            t2 = min(s1, t + timedelta(days=365))
            chunks.append((t.strftime("%Y-%m-%dT%H:%M"), t2.strftime("%Y-%m-%dT%H:%M")))
            t = t2
    if not chunks:
        return {"ok": True, "cost_usd": 0.0, "chunks": 0, "reason": "already downloaded"}
    total = sum(cost(symbol, a, b) for a, b in chunks)
    if dry_run or total > max_usd:
        return {"ok": dry_run and total <= max_usd, "cost_usd": round(total, 4), "max_usd": max_usd, "chunks": len(chunks),
                "to": chunks[-1][1], "reason": None if dry_run else f"cost ${total:.2f} is above DATABENTO_MAX_USD=${max_usd:.2f}"}
    n_bars, first, last = 0, None, None
    for a, b in chunks:
        new = fetch(symbol, a, b)
        new = new[~new.index.duplicated(keep="last")]
        old = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
        merged = intraday.merge_bars(old, new)                           # Databento wins where sources overlap
        path.parent.mkdir(parents=True, exist_ok=True)
        intraday.save_csv(merged, path, compression="gzip")                          # saved per chunk: a later failure loses nothing
        intraday._CACHE.pop(symbol, None)
        n_bars += len(new)
        if len(new):
            first = first or str(new.index[0])
            last = str(new.index[-1])
        log.warning("Databento %s chunk %s -> %s: %d bars saved", symbol, a, b, len(new))
    sess = (merged.index + pd.Timedelta(hours=6)).normalize().nunique()
    arc = intraday.save_archive(md, symbol)                           # the years go to the repository archive...
    intraday.save_csv(intraday.trim(merged), path, compression="gzip")            # ...and the live store keeps recent sessions only
    intraday._CACHE.pop(symbol, None)
    return {"ok": True, "bars": int(n_bars), "from": first, "to": last, "cost_usd": round(total, 4), "chunks": len(chunks),
            "sessions_in_store": int(sess), "archive_bars": arc.get("bars")}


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
    end = safe_end("trades")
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
    intraday.save_csv(merged, path, compression="gzip")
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
    end = safe_end()
    if end - start.to_pydatetime() < timedelta(hours=1):
        return {"ok": True, "bars": 0, "reason": "up to date"}
    a, b = start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")
    c = cost(symbol, a, b)
    cap = float(os.getenv("DATABENTO_MAX_USD", "5")) if max_usd is None else max_usd
    if c > cap:
        return {"ok": False, "cost_usd": round(c, 4), "reason": f"cost ${c:.2f} above DATABENTO_MAX_USD"}
    new = fetch(symbol, a, b)
    merged = intraday.merge_bars(old, new)
    intraday.save_csv(merged, path, compression="gzip")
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
        try:                                                          # forward shadow record of the ES/NQ research lead
            from ..lab import shadow
            log.warning("Shadow test: %s", shadow.update(md))
        except Exception as exc:  # noqa: BLE001
            log.warning("Shadow test update failed: %s", exc)
        try:                                                          # Agentic Trader: rebuild on the new data, log the forward paper record
            from ..agent import service as agent_service
            log.warning("Agentic Trader: %s", agent_service.refresh(md))
        except Exception as exc:  # noqa: BLE001
            log.warning("Agentic Trader update failed: %s", exc)
        try:                                                          # NG prop plan (In-N-Out preset): forward paper record
            from ..lab import ngplan
            log.warning("NG prop plan: %s", ngplan.update(md)["status"])
        except Exception as exc:  # noqa: BLE001
            log.warning("NG prop plan update failed: %s", exc)
        now = datetime.now(ZoneInfo("America/New_York"))
        nxt = now.replace(hour=18, minute=30, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        _t.sleep(max(60, (nxt - now).total_seconds()))


def status() -> dict:
    return {"configured": bool(api_key()), "signup": SIGNUP, "max_usd": float(os.getenv("DATABENTO_MAX_USD", "5")),
            "checked": str(date.today())}
