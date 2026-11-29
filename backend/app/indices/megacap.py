"""ES / NQ internals: who is moving the S&P 500 and the Nasdaq-100, and how broad the move is.

Weights
  S&P 500 (ES): the SPY ETF's daily holdings file from State Street (ssga.com), which tracks the index weights.
  Nasdaq-100 (NQ): ESTIMATED. Invesco's QQQ file blocks automated downloads, so the S&P weights of the Nasdaq-100
    members (backend/data/nasdaq100.json) are rescaled to 100% and the Nasdaq-100 capping rule is applied
    (no name above 24%; names above 4.5% may not total more than 48%). Members outside the S&P 500 (ASML, AZN, PDD,
    ARM, MELI, ...) get no weight, so the estimate covers ~90-95% of the index; the tracking check shows how close it is.

Contribution of a stock to the index today = weight x its % change; in index points = that x the prior index level,
and in futures points the same scaled by the futures/cash ratio.
"""
from __future__ import annotations

import io
import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .data import _frame, _spark

log = logging.getLogger(__name__)
SPY_URL = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"
NDX_PATH = Path(__file__).resolve().parents[2] / "data" / "nasdaq100.json"
MEGA8 = ["NVDA", "MSFT", "AAPL", "AMZN", "META", "GOOGL", "AVGO", "TSLA"]
_MEM: dict = {}


def _yahoo(t: str) -> str:
    return t.replace(".", "-").replace("/", "-")


# ---------------------------------------------------------------------- weights
def spy_holdings(cache_dir: Path) -> tuple[pd.DataFrame, str]:
    """(DataFrame ticker/name/weight in %, 'As of' text). Downloaded once a day."""
    import httpx
    import openpyxl
    p = Path(cache_dir) / "indices" / "spy_holdings.xlsx"
    if not p.exists() or time.time() - p.stat().st_mtime > 12 * 3600:
        try:
            r = httpx.get(SPY_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, follow_redirects=True)
            r.raise_for_status()
            if not r.content.startswith(b"PK"):
                raise ValueError("SPY holdings: not an xlsx file")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.content)
        except Exception:
            if not p.exists():
                raise
    ws = openpyxl.load_workbook(io.BytesIO(p.read_bytes()), read_only=True).active
    rows, asof, start = [], "", False
    for row in ws.iter_rows(values_only=True):
        if row[0] == "Holdings:":
            asof = str(row[1] or "").replace("As of", "").strip()
        if row[0] == "Name" and row[1] == "Ticker":
            start = True
            continue
        if start:
            if not row[1] or not isinstance(row[4], (int, float)):
                if rows:
                    break
                continue
            if row[1] in ("-", "CASH_USD") or str(row[0]).upper().startswith(("US DOLLAR", "SSI US GOV")):
                continue
            rows.append({"ticker": str(row[1]).strip(), "name": str(row[0]).title(), "weight": float(row[4])})
    df = pd.DataFrame(rows)
    df["weight"] = 100 * df["weight"] / df["weight"].sum()
    return df, asof


def ndx_members() -> dict:
    return json.loads(NDX_PATH.read_text())


def cap_ndx(w: pd.Series, target: float = 40.0) -> pd.Series:
    """Nasdaq-100 modified market-cap rule (simplified), weights in % summing to 100. Names above 4.5% are scaled to
    `target` in aggregate when they exceed 48%. The index applies 40% at a rebalance and lets it drift up to 48% in
    between, so the desk calibrates `target` to recent index moves (see calibrate_ndx)."""
    w = 100 * w / w.sum()
    for _ in range(20):
        changed = False
        if w.max() > 24:
            excess = w[w > 20] - 20
            w[w > 20] = 20
            rest = w[w < 20]
            w[rest.index] += excess.sum() * rest / rest.sum()
            changed = True
        big = w[w > 4.5]
        if big.sum() > max(48, target) + 1e-9 or (big.sum() > target + 1e-9 and target < 48):
            scale = target / big.sum()
            freed = big.sum() - target
            w[big.index] = big * scale
            rest = w.drop(big.index)
            w[rest.index] += freed * rest / rest.sum()
            changed = True
        if not changed:
            break
    return w


def calibrate_ndx(raw: pd.Series, px: pd.DataFrame) -> tuple[float, float | None]:
    """Pick the aggregate cap for the >4.5% names (28-48%) that best reproduces the Nasdaq-100's daily moves over the
    last month. Returns (target, tracking error in bp/day)."""
    if "NDX" not in px or len(px) < 8:
        return 40.0, None
    r = px.ffill().pct_change().iloc[1:] * 10000
    best = (40.0, None)
    for target in np.arange(28, 48.5, 1.0):
        w = cap_ndx(raw.copy(), float(target)) / 100
        cols = [t for t in w.index if t in r]
        model = (r[cols] * w[cols]).sum(axis=1)
        te = float(np.sqrt(((model - r["NDX"]) ** 2).mean()))
        if best[1] is None or te < best[1]:
            best = (float(target), te)
    return best[0], round(best[1], 1)


def weights(spy: pd.DataFrame, px: pd.DataFrame | None = None) -> dict:
    sp = spy.set_index("ticker")["weight"]
    members = ndx_members()["tickers"]
    have = [t for t in members if t in sp.index]
    target, te = calibrate_ndx(sp[have].copy(), px) if px is not None else (40.0, None)
    ndx = cap_ndx(sp[have].copy(), target)
    return {"SPX": sp, "NDX": ndx, "ndx_missing": [t for t in members if t not in sp.index], "ndx_covered": len(have),
            "ndx_cap_target": target, "ndx_tracking_bp_day": te}


# ---------------------------------------------------------------------- prices
def quotes(tickers: list[str]) -> pd.DataFrame:
    """1 month of daily closes (today's close = the latest delayed price) for every ticker, via the spark endpoint."""
    sp = _spark([_yahoo(t) for t in tickers], "1mo", "1d")
    df = _frame(sp, daily=True)
    back = {_yahoo(t): t for t in tickers}
    return df.rename(columns=back)


def _sim(seed: int) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    rng = np.random.default_rng(seed + 21)
    names = MEGA8 + ["GOOG", "BRK.B", "LLY", "JPM", "V", "XOM", "UNH", "COST", "NFLX", "AMD", "PEP", "CSCO", "ADBE", "WMT",
                     "PG", "HD", "MA", "KO", "INTU", "QCOM", "TXN", "AMGN", "ISRG", "BKNG", "AMAT", "HON", "MU", "LRCX", "PLTR"]
    names += [f"S{i:03d}" for i in range(80)]
    raw = np.r_[[7.2, 6.4, 6.6, 4.0, 2.9, 2.2, 2.4, 2.0], rng.uniform(0.15, 1.6, len(names) - 8)]
    spy = pd.DataFrame({"ticker": names, "name": names, "weight": 100 * raw / raw.sum()})
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=22)
    mkt = rng.normal(0, 0.009, len(idx))
    px = {t: 100 * np.exp(np.cumsum(mkt * rng.uniform(0.7, 1.6) + rng.normal(0, 0.012, len(idx)))) for t in names}
    df = pd.DataFrame(px, index=idx)
    w = spy.set_index("ticker")["weight"] / 100
    r = df.pct_change()
    spx = 6000 * np.exp(np.cumsum(np.nan_to_num((r * w).sum(axis=1))))
    members = set(ndx_members()["tickers"])
    nw = w[[t for t in names if t in members]]
    ndx = 21000 * np.exp(np.cumsum(np.nan_to_num((r[nw.index] * nw / nw.sum()).sum(axis=1))))
    idxdf = pd.DataFrame({"SPX": spx, "NDX": ndx, "RSP": 180 * np.exp(np.cumsum(r.mean(axis=1).fillna(0))), "SPY": spx / 10}, index=idx)
    return spy, pd.concat([df, idxdf], axis=1), "SIM"


def load(md) -> tuple[pd.DataFrame, pd.DataFrame, str, str]:
    key = md.settings.data_mode
    hit = _MEM.get(key)
    if hit and time.time() - hit[0] < 180:
        return hit[1]
    out = None
    if md.settings.live:
        try:
            spy, asof = spy_holdings(md.settings.cache_dir)
            tick = sorted(set(spy["ticker"]) | set(ndx_members()["tickers"]))
            px = quotes(tick + ["^GSPC", "^NDX", "RSP", "SPY", "QQQ", "QQEW"])
            px = px.rename(columns={"^GSPC": "SPX", "^NDX": "NDX"})
            out = (spy, px, "LIVE (SPY holdings + Yahoo, delayed)", asof)
        except Exception as exc:  # noqa: BLE001
            log.warning("ES/NQ internals live load failed: %s", exc)
    if out is None:
        spy, px, src = _sim(md.settings.sim_seed)
        out = (spy, px, src, "SIM")
    _MEM[key] = (time.time(), out)
    return out


# ---------------------------------------------------------------------- analytics
def _contrib(w: pd.Series, chg: pd.Series, level_prev: float, fut_ratio: float, names: dict) -> dict:
    common = [t for t in w.index if t in chg.index and pd.notna(chg[t])]
    c = pd.DataFrame({"w": w[common], "chg": chg[common]})
    c["bp"] = c["w"] * c["chg"]                                  # weight % x change % = basis points of the index
    c["pts"] = c["bp"] / 10000 * level_prev * fut_ratio
    rows = [{"ticker": t, "name": names.get(t, t), "weight_pct": round(float(r.w), 3), "chg_pct": round(float(r.chg), 2),
             "bp": round(float(r.bp), 2), "fut_pts": round(float(r.pts), 2),
             "pts_per_1pct": round(float(r.w / 100 * 0.01 * level_prev * fut_ratio), 2)} for t, r in c.iterrows()]
    rows.sort(key=lambda x: -abs(x["fut_pts"]))
    mega = c.loc[[t for t in MEGA8 + ["GOOG"] if t in c.index]]
    return {"rows": rows, "model_bp": round(float(c["bp"].sum()), 1), "mega_bp": round(float(mega["bp"].sum()), 1),
            "mega_pts": round(float(mega["pts"].sum()), 1), "rest_bp": round(float(c["bp"].sum() - mega["bp"].sum()), 1),
            "mega_weight_pct": round(float(mega["w"].sum()), 1), "covered_weight_pct": round(float(c["w"].sum()), 1)}


def _breadth(px: pd.DataFrame, tickers: list[str]) -> dict:
    t = [x for x in tickers if x in px.columns]
    p = px[t].ffill()
    chg = 100 * (p.iloc[-1] / p.iloc[-2] - 1)
    chg = chg.dropna()
    ma20 = p.tail(20).mean()
    above = (p.iloc[-1] > ma20).sum()
    return {"n": int(len(chg)), "up": int((chg > 0).sum()), "down": int((chg < 0).sum()),
            "median_chg_pct": round(float(chg.median()), 2), "avg_chg_pct": round(float(chg.mean()), 2),
            "pct_above_20d": round(100 * float(above) / max(1, len(t)), 1),
            "up_2pct": int((chg >= 2).sum()), "down_2pct": int((chg <= -2).sum())}


def internals(md) -> dict:
    spy, px, src, asof = load(md)
    w = weights(spy, px)
    names = dict(zip(spy["ticker"], spy["name"]))
    p = px.ffill()
    chg = 100 * (p.iloc[-1] / p.iloc[-2] - 1)
    out = {"source": src, "holdings_asof": asof, "date": str(p.index[-1].date()),
           "ndx_weights": {"estimated": True, "covered_members": w["ndx_covered"], "missing": w["ndx_missing"],
                           "verified_list": ndx_members().get("verified", False),
                           "cap_target_pct": w["ndx_cap_target"], "tracking_bp_per_day_1m": w["ndx_tracking_bp_day"]}}
    for idx, fut, wkey, members in (("SPX", "ES", "SPX", list(w["SPX"].index)), ("NDX", "NQ", "NDX", list(w["NDX"].index))):
        if idx not in p:
            continue
        prev = float(p[idx].iloc[-2])
        fut_ratio = 1.0
        if fut in md.sessions:
            fut_ratio = float(md.sessions[fut].last) / float(p[idx].iloc[-1])
        c = _contrib(w[wkey], chg, prev, fut_ratio, names)
        actual_bp = float(chg[idx]) * 100
        c.update({"index_chg_pct": round(float(chg[idx]), 2), "index_last": round(float(p[idx].iloc[-1]), 2),
                  "actual_bp": round(actual_bp, 1), "tracking_bp": round(c["model_bp"] - actual_bp, 1),
                  "fut_ratio": round(fut_ratio, 4), "future": fut,
                  "fut_pts_total": round(actual_bp / 10000 * prev * fut_ratio, 1),
                  "breadth": _breadth(p, members),
                  "top": c["rows"][:12], "mega": [r for r in c["rows"] if r["ticker"] in MEGA8 + ["GOOG"]]})
        b = c["breadth"]
        share = c["mega_bp"] / c["model_bp"] if c["model_bp"] else 0
        c["reading"] = _reading(idx, c["index_chg_pct"], c["mega_bp"], c["rest_bp"], b, share)
        c.pop("rows")
        out[fut] = c
    # equal weight vs cap weight: is the market narrow?
    ew = {}
    for cap, eq, lab in (("SPY", "RSP", "S&P 500"), ("QQQ", "QQEW", "Nasdaq-100")):
        if cap in p and eq in p and len(p) > 21:
            d1 = float(chg[eq] - chg[cap])
            d20 = 100 * (float(p[eq].iloc[-1] / p[eq].iloc[-21]) - float(p[cap].iloc[-1] / p[cap].iloc[-21]))
            ew[lab] = {"equal_minus_cap_1d": round(d1, 2), "equal_minus_cap_20d": round(d20, 2), "pair": f"{eq} vs {cap}"}
    out["equal_vs_cap"] = ew
    return out


def _reading(idx, chg, mega_bp, rest_bp, b, share) -> str:
    name = "S&P 500" if idx == "SPX" else "Nasdaq-100"
    who = "the mega-caps" if abs(mega_bp) > abs(rest_bp) else "the rest of the index"
    s = f"{name} {chg:+.2f}%: {who} did most of it (mega-caps {mega_bp:+.0f} bp, the other members {rest_bp:+.0f} bp). "
    if chg > 0 and b["median_chg_pct"] < 0:
        s += f"Narrow rally: the median stock fell ({b['up']} up / {b['down']} down), so the index is being carried by a few names."
    elif chg < 0 and b["median_chg_pct"] > 0:
        s += f"Narrow selloff: most stocks rose ({b['up']} up / {b['down']} down); the heavyweights are dragging."
    else:
        s += f"Breadth confirms: {b['up']} up / {b['down']} down, {b['pct_above_20d']:.0f}% above their 20-day average."
    return s
