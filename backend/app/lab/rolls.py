"""Contract rolls of the continuous futures series, and a roll-adjusted copy of the 1-minute bars for research.

Databento's continuous symbol (`NG.v.0`: the front contract by volume) switches to the next contract at 00:00 UTC of
the roll date, i.e. 19:00 or 20:00 New York in the middle of the evening session, not at the 18:00 daily break. The
price jumps there by the spread between the two contracts (NG since 2019: median 0.121 = 121 ticks, largest 1.541).
A position held through the roll does not see that jump (it stays in its own contract), and indicators, above all on
daily and weekly bars, mistake it for a real move.

`adjusted()` removes it: every bar before a roll is shifted by that roll's jump (additive back-adjustment; the latest
contract keeps its real prices), so price differences, ticks and P&L stay exact. The jump is measured as the roll
bar's open minus the previous bar's close; when the roll falls on a weekend that is the weekend gap, so the genuine
weekend move of those few weekends is removed with it.

Roll times come from Databento's symbology (`symbology.resolve`, a free metadata call, no data cost) and are cached in
data/lab/rolls/{SYM}.json, refreshed at most once a day.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

CACHE = Path(__file__).resolve().parents[2] / "data" / "lab" / "rolls"
TICK = {"NG": 0.001, "CL": 0.01, "GC": 0.1, "ES": 0.25, "NQ": 0.25, "YM": 1.0}


def _fetch(sym: str, start: str = "2019-07-01") -> list[dict]:
    import httpx
    from ..data import databento as DB
    if not DB.api_key():
        raise RuntimeError("DATABENTO_API_KEY is not set")
    end = datetime.now(timezone.utc).date().isoformat()
    r = httpx.post(DB.BASE + "symbology.resolve", auth=(DB.api_key(), ""), timeout=60,
                   data={"dataset": DB.DATASET, "symbols": f"{sym}.v.0", "stype_in": "continuous", "stype_out": "instrument_id",
                         "start_date": start, "end_date": end})
    r.raise_for_status()
    return r.json()["result"][f"{sym}.v.0"]


def periods(sym: str, refresh: bool = False) -> list[dict]:
    """[{d0, d1, s}]: the dates (UTC) on which each contract was the continuous front, oldest first."""
    f = CACHE / f"{sym}.json"
    cached = json.loads(f.read_text()) if f.exists() else None
    fresh = cached and (datetime.now(timezone.utc) - datetime.fromisoformat(cached["fetched"])).total_seconds() < 86400
    if cached and fresh and not refresh:
        return cached["periods"]
    try:
        p = _fetch(sym)
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"symbol": f"{sym}.v.0", "fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "source": "Databento symbology.resolve (GLBX.MDP3, continuous -> instrument_id)", "periods": p},
                                indent=1))
        return p
    except Exception as exc:  # noqa: BLE001
        if cached:
            return cached["periods"]
        raise RuntimeError(f"No roll dates for {sym}: {exc}") from exc


def roll_times(sym: str, refresh: bool = False) -> list[pd.Timestamp]:
    """New York wall-clock times (naive, like the bars) at which the continuous series switches contract."""
    out = []
    for p in periods(sym, refresh)[1:]:
        out.append(pd.Timestamp(p["d0"]).tz_localize("UTC").tz_convert("America/New_York").tz_localize(None))
    return out


def adjusted(m1: pd.DataFrame, sym: str, times: list[pd.Timestamp] | None = None) -> tuple[pd.DataFrame, dict]:
    """A copy of the 1-minute bars (columns o h l c [v]) with every roll jump removed (additive back-adjustment).

    Returns (bars, info): info["roll_pos"] are the positions of the first bar of each new contract, info["jump"] the
    removed jumps (price units, new contract minus old)."""
    times = roll_times(sym) if times is None else times
    idx = m1.index
    ks = np.unique(idx.searchsorted(pd.DatetimeIndex(times)))
    ks = ks[(ks > 0) & (ks < len(idx))]
    tick = TICK.get(sym, 0.0)
    O, C = m1["o"].to_numpy(np.float64), m1["c"].to_numpy(np.float64)
    jump = O[ks] - C[ks - 1]
    if tick:
        jump = np.round(jump / tick) * tick
    # bar i gets the sum of the jumps of every roll after it
    add = np.zeros(len(idx) + 1)
    np.add.at(add, ks, jump)                    # jump applies to bars before position k
    shift = np.cumsum(add[::-1])[::-1][1:]      # shift[i] = sum of jump[k] for k > i
    out = m1.copy()
    for c in ("o", "h", "l", "c"):
        v = out[c].to_numpy(np.float64) + shift
        out[c] = np.round(v / tick) * tick if tick else v
    return out, {"roll_pos": ks, "roll_time": [str(idx[k]) for k in ks], "jump": jump.tolist()}


def adjusted_m1(m1: pd.DataFrame, sym: str) -> pd.DataFrame:
    """adjusted() without the info, cached per data version (the studies and the NG plan card call this)."""
    key = (sym, len(m1), str(m1.index[-1]) if len(m1) else "")
    hit = _ADJ.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    adj = adjusted(m1, sym)[0]
    _ADJ[sym] = (key, adj)
    return adj


_ADJ: dict = {}
