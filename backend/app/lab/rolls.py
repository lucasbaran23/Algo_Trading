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

LIQUID ROLL (2026-12-04, docs/DATA_AUDIT.md). Databento's `.v.0` keeps the expiring contract 1-3 sessions after the
volume has moved to the next one (GC 2020-01-31: 638 contracts traded in the series vs ~300,000 in the next contract;
about 460 sessions over the six markets). Those sessions carry a thin, expiring contract that no trader would trade.
The next contract's bars for the 7 days before each switch are bought once (`fetch_next`, ~$0.02 per roll) and kept in
data/market/{SYM}_1m_next.csv.gz; `liquid()` then uses the new contract from the session after the first complete
session in which it traded more than the old one (the usual trader's roll; known when that session ends), at the latest
from the session in which Databento switches. The jump removed at such a switch is the spread between the two
contracts at the last minute both traded (no market move mixed in). Rolls outside the file keep Databento's switch.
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
    """The research series: the liquid contract (liquid()) with every roll removed, cached per data version (the
    studies and the NG plan card call this)."""
    f = next_path(sym)
    key = (sym, len(m1), str(m1.index[-1]) if len(m1) else "", str(m1.index[0]) if len(m1) else "",
           f.stat().st_mtime if f.exists() else 0)
    hit = _ADJ.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    adj = adjusted_liquid(m1, sym)[0]
    _ADJ[sym] = (key, adj)
    return adj


_ADJ: dict = {}
_NEXT: dict = {}
WINDOW_DAYS = 7
NEXT_DIR = Path(__file__).resolve().parents[2] / "data" / "market"


def next_path(sym: str) -> Path:
    return NEXT_DIR / f"{sym}_1m_next.csv.gz"


def _ny(d) -> pd.Timestamp:
    return pd.Timestamp(d).tz_localize("UTC").tz_convert("America/New_York").tz_localize(None)


def _sess(ix) -> pd.DatetimeIndex:
    return (pd.DatetimeIndex(ix) + pd.Timedelta(hours=6)).normalize()


def transitions(sym: str) -> list[dict]:
    """Every move of the continuous front to a newer contract: {inst, prev, first, last} (UTC dates of Databento's
    switches). The volume ranking sometimes flips back for a day (NG 2020-03-25, 2026-01-23): such a move counts once,
    from its first to its last switch."""
    per = periods(sym)
    seen, out = [str(per[0]["s"])], []
    for p in per[1:]:
        s_ = str(p["s"])
        if s_ in seen:
            continue
        out.append({"inst": s_, "prev": seen[-1], "first": p["d0"]})
        seen.append(s_)
    for t in out:
        t["last"] = max(p["d0"] for p in per if str(p["s"]) == t["inst"])
    return out


def fetch_next(sym: str, max_usd: float = 8.0, per_request_usd: float = 0.25, dry_run: bool = False) -> dict:
    """Buy the next contract's 1-minute bars for the WINDOW_DAYS before each switch (and through a flip-flop), once:
    windows already in the file are skipped. Each request's price is checked first (metadata.get_cost)."""
    import httpx
    from ..data import databento as DB
    from ..data import intraday
    if not DB.api_key():
        raise RuntimeError("DATABENTO_API_KEY is not set")
    path = next_path(sym)
    have = pd.read_csv(path, index_col="ts", parse_dates=["ts"], dtype={"inst": str}) if path.exists() else None
    done = set(have["inst"].astype(str)) if have is not None and len(have) else set()
    end_ok = DB.safe_end()
    spent, new, parts = 0.0, 0, []

    def save():
        frames = ([have] if have is not None else []) + parts
        allb = pd.concat(frames)
        allb.index.name = "ts"
        allb = allb.reset_index().drop_duplicates(subset=["ts", "inst"], keep="last").set_index("ts").sort_index()
        intraday.save_csv(allb, path, compression="gzip")

    for t in transitions(sym):
        if t["inst"] in done:
            continue
        start = pd.Timestamp(t["first"]) - pd.Timedelta(days=WINDOW_DAYS)
        end = min(pd.Timestamp(t["last"]), pd.Timestamp(end_ok.replace(tzinfo=None)))
        if end <= start:
            continue
        prm = {"dataset": DB.DATASET, "symbols": t["inst"], "stype_in": "instrument_id", "schema": "ohlcv-1m",
               "start": start.strftime("%Y-%m-%dT%H:%M"), "end": end.strftime("%Y-%m-%dT%H:%M")}
        c = float(httpx.get(DB.BASE + "metadata.get_cost", params=prm, auth=(DB.api_key(), ""), timeout=60).json())
        if c > per_request_usd or spent + c > max_usd:
            raise RuntimeError(f"{sym} {t}: cost {c:.3f} USD (spent {spent:.2f}) is over the limit")
        spent += c
        if dry_run:
            continue
        r = httpx.get(DB.BASE + "timeseries.get_range", auth=(DB.api_key(), ""), timeout=300,
                      params={**prm, "encoding": "csv", "pretty_px": "true", "pretty_ts": "true"})
        r.raise_for_status()
        df = DB.parse_csv(r.text)
        df["inst"] = t["inst"]
        parts.append(df[["open", "high", "low", "close", "volume", "res", "src", "inst"]])
        new += 1
        if new % 20 == 0:
            save()
    if parts and not dry_run:
        save()
    _NEXT.pop(sym, None)
    return {"symbol": sym, "windows_bought": new, "usd": round(spent, 3), "dry_run": dry_run}


def read_next(sym: str) -> pd.DataFrame | None:
    """The next contracts' bars around each roll: bar-OPEN stamps, columns o h l c v inst."""
    f = next_path(sym)
    if not f.exists():
        return None
    key = (sym, f.stat().st_mtime)
    if _NEXT.get(sym, (None,))[0] == key:
        return _NEXT[sym][1]
    from ..data import intraday
    raw = intraday.clean(pd.read_csv(f, index_col="ts", parse_dates=["ts"], dtype={"inst": str}), sym)
    g = pd.DataFrame({"o": raw["open"], "h": raw["high"], "l": raw["low"], "c": raw["close"], "v": raw["volume"],
                      "inst": raw["inst"].astype(str)})
    g.index = g.index - pd.Timedelta(minutes=1)                  # stored stamps are bar closes
    g = g.sort_index()
    _NEXT[sym] = (key, g)
    return g


def liquid_switches(m1: pd.DataFrame, sym: str, nxt: pd.DataFrame | None = None) -> list[dict]:
    """For every move to a newer contract that the next-contract file covers (and that falls inside m1): the session
    from which the new contract is used. From the session after the first complete session in which it traded more
    than the old one; at the latest from the session in which Databento's series switches."""
    nxt = read_next(sym) if nxt is None else nxt
    if nxt is None or not len(m1):
        return []
    sess = _sess(m1.index)
    v_old = m1["v"].groupby(sess).sum()
    days = v_old.index
    out = []
    for t in transitions(sym):
        B = nxt[nxt["inst"] == t["inst"]]
        if not len(B):
            continue
        t_first, t_last = _ny(t["first"]), _ny(t["last"])
        s_first = _sess([t_first])[0]
        w0 = _sess([_ny(pd.Timestamp(t["first"]) - pd.Timedelta(days=WINDOW_DAYS))])[0]
        if s_first <= days[0] or s_first > days[-1]:
            continue
        v_new = B["v"].groupby(_sess(B.index)).sum()
        cand = [d for d in days[(days > w0) & (days < s_first)]]
        crossed = next((d for d in cand if v_new.get(d, 0.0) > v_old.get(d, 0.0)), None)
        sw = s_first
        if crossed is not None:
            later = days[days > crossed]
            sw = min(later[0], s_first) if len(later) else s_first
        out.append({"inst": t["inst"], "prev": t["prev"], "databento_switch": str(t_first), "databento_last": str(t_last),
                    "crossed": str(crossed.date()) if crossed is not None else None,
                    "crossed_at_window_start": bool(crossed is not None and cand and crossed == cand[0]),
                    "session": str(sw.date()), "time": sw - pd.Timedelta(hours=6), "until": t_last,
                    "sessions_earlier": int(((days >= sw) & (days < s_first)).sum())})
    return out


def liquid(m1: pd.DataFrame, sym: str, nxt: pd.DataFrame | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """The 1-minute bars of the liquid contract (see the module note): Databento's series with the next contract's
    bars from each liquid switch to Databento's own (last) switch. Returns (bars o h l c v, switches with the spread
    new - old at the last minute both contracts traded before the switch)."""
    nxt = read_next(sym) if nxt is None else nxt
    sw = liquid_switches(m1, sym, nxt)
    if not sw:
        return m1[["o", "h", "l", "c", "v"]], []
    idx = m1.index
    keep = np.ones(len(m1), bool)
    pieces = []
    for s_ in sw:
        B = nxt[nxt["inst"] == s_["inst"]]
        a, b = s_["time"], min(s_["until"], idx[-1] + pd.Timedelta(minutes=1))
        keep &= ~((idx >= a) & (idx < b))
        pieces.append(B[(B.index >= a) & (B.index < b)][["o", "h", "l", "c", "v"]])
        A0 = m1[(idx < a) & (idx >= a - pd.Timedelta(days=5))]
        B0 = B[(B.index < a) & (B.index >= a - pd.Timedelta(days=5))]
        common = A0.index.intersection(B0.index)
        if len(common):
            tm = common[-1]
            s_["spread"] = float(B0.loc[tm, "c"] - A0.loc[tm, "c"])
            s_["spread_minute"] = str(tm)
        else:                                                    # no common minute: first new open - last old close
            nb = B[B.index >= a]
            s_["spread"] = float(nb["o"].iloc[0] - A0["c"].iloc[-1]) if len(nb) and len(A0) else 0.0
            s_["spread_minute"] = None
    out = pd.concat([m1.loc[keep, ["o", "h", "l", "c", "v"]]] + pieces).sort_index()
    out = out[~out.index.duplicated(keep="last")]
    return out, sw


def lag_sessions(m1: pd.DataFrame, sym: str, ratio: float = 0.5, before: int = 4) -> list[pd.Timestamp]:
    """Sessions in which the series still holds the expiring contract after the volume has moved on, for the rolls that
    liquid() cannot fix (no next-contract bars): among the `before` sessions ahead of Databento's switch session, those
    whose volume is below `ratio` x the median of the 20 sessions before them. Research leaves them out (no trade)."""
    if not len(m1):
        return []
    sess = _sess(m1.index)
    vol = m1["v"].groupby(sess).sum()
    days = vol.index
    nxt = read_next(sym)
    covered = {s_["inst"] for s_ in liquid_switches(m1, sym, nxt)} if nxt is not None else set()
    out = []
    for t in transitions(sym):
        if t["inst"] in covered:
            continue
        s_first = _sess([_ny(t["first"])])[0]
        k = int(days.searchsorted(s_first))
        if k <= before + 20 or k >= len(days):
            continue
        base = float(np.median(vol.iloc[k - before - 20:k - before]))
        for d in days[k - before:k]:
            if vol[d] < ratio * base:
                out.append(d)
    return sorted(set(out))


def adjusted_liquid(m1: pd.DataFrame, sym: str) -> tuple[pd.DataFrame, dict]:
    """liquid() with every roll removed (additive back-adjustment): each liquid switch with its same-minute spread, and
    each Databento switch outside the liquid stretches (rolls the next-contract file does not cover) with its open
    minus the previous close, as adjusted() does."""
    bars, sw = liquid(m1, sym)
    tick = TICK.get(sym, 0.0)
    idx = bars.index
    O, C = bars["o"].to_numpy(np.float64), bars["c"].to_numpy(np.float64)
    times = [s_["time"] for s_ in sw]
    jumps = [s_["spread"] for s_ in sw]
    kinds = ["liquid"] * len(sw)
    spans = [(s_["time"], s_["until"]) for s_ in sw]
    used = set()
    for p in periods(sym)[1:]:
        tt = _ny(p["d0"])
        if any(a_ <= tt <= b_ for a_, b_ in spans):
            continue                                              # the liquid switch already moved to this contract
        k = int(idx.searchsorted(tt))
        if 0 < k < len(idx) and k not in used:                    # two switches with no bar between count once
            used.add(k)
            times.append(tt); jumps.append(float(O[k] - C[k - 1])); kinds.append("databento")
    order = np.argsort(np.asarray(pd.DatetimeIndex(times).asi8)) if times else np.array([], int)
    times = [times[i] for i in order]; jumps = [jumps[i] for i in order]; kinds = [kinds[i] for i in order]
    ks = idx.searchsorted(pd.DatetimeIndex(times)) if times else np.array([], int)
    jmp = np.asarray(jumps, np.float64)
    if tick and len(jmp):
        jmp = np.round(jmp / tick) * tick
    add = np.zeros(len(idx) + 1)
    ok = (ks > 0) & (ks < len(idx))
    np.add.at(add, ks[ok], jmp[ok])
    shift = np.cumsum(add[::-1])[::-1][1:]
    out = bars.copy()
    for c in ("o", "h", "l", "c"):
        v = out[c].to_numpy(np.float64) + shift
        out[c] = np.round(v / tick) * tick if tick else v
    return out, {"roll_pos": ks[ok], "roll_time": [str(t) for t, o in zip(times, ok) if o], "jump": jmp[ok].tolist(),
                 "kind": [k for k, o in zip(kinds, ok) if o], "switches": sw}
