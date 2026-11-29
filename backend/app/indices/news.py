"""Company news for the Dow 30: Yahoo Finance RSS per ticker (keyless), with a simple tone tag and the
stock's Dow-point sensitivity, so a headline on a heavy member (GS, CAT, MSFT ...) stands out.

Fetched for the heaviest members and today's biggest point movers (about 15 tickers), cached 10 minutes.
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor

from ..news.classifier import importance
from ..news.feeds import parse_rss

RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US"
POS = r"\b(beat|beats|raises?|upgrade[ds]?|record|surge[sd]?|soar[s]?|jumps?|rall(y|ies)|strong|approval|wins?|buyback|outperform)\b"
NEG = r"\b(miss(es)?|cuts?|downgrade[ds]?|plunge[sd]?|slump[s]?|falls?|drops?|probe|lawsuit|recall|weak|warns?|layoffs?|investigation|underperform)\b"
_CACHE: dict = {}


def tone(title: str) -> str:
    t = title.lower()
    p, n = len(re.findall(POS, t)), len(re.findall(NEG, t))
    return "positive" if p > n else "negative" if n > p else "neutral"


def _fetch(ticker: str) -> list[dict]:
    import httpx
    r = httpx.get(RSS.format(t=ticker), headers={"User-Agent": "Mozilla/5.0"}, timeout=15, follow_redirects=True)
    r.raise_for_status()
    return parse_rss(r.text, "Yahoo Finance")[:6]


def headlines(live: bool, weights: list[dict], max_tickers: int = 15) -> list[dict]:
    heavy = [w["ticker"] for w in weights[:10]]
    movers = [w["ticker"] for w in sorted(weights, key=lambda w: -abs(w.get("points") or 0))[:8]]
    pick = list(dict.fromkeys(heavy + movers))[:max_tickers]
    pts = {w["ticker"]: w for w in weights}
    key = ",".join(sorted(pick))
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    items = []
    if live:
        with ThreadPoolExecutor(max_workers=6) as pool:
            res = list(pool.map(lambda t: (t, _safe(_fetch, t)), pick))
        for t, rows in res:
            for it in rows or []:
                stars, _ = importance(it["title"])
                items.append({"ticker": t, "title": it["title"], "url": it["url"], "source": it["source"], "ts": it["ts"],
                              "tone": tone(it["title"]), "stars": stars, "pts_per_1pct": pts[t]["pts_per_1pct"]})
    else:
        demo = {"UNH": "UnitedHealth shares slump after insurer cuts profit outlook", "GS": "Goldman Sachs beats estimates on trading revenue",
                "CAT": "Caterpillar raises guidance on strong infrastructure demand", "MSFT": "Microsoft cloud growth tops forecasts",
                "AMGN": "Amgen falls after obesity drug trial data disappoint"}
        now = time.time()
        for i, (t, title) in enumerate(demo.items()):
            if t in pts:
                items.append({"ticker": t, "title": title + " (SIM)", "url": "", "source": "SIM", "ts": now - 600 * i,
                              "tone": tone(title), "stars": 2, "pts_per_1pct": pts[t]["pts_per_1pct"]})
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["ts"]):
        k = it["title"].lower()[:80]
        if k not in seen:
            seen.add(k)
            out.append(it)
    out = out[:40]
    _CACHE[key] = (time.time(), out)
    return out


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001
        return []
