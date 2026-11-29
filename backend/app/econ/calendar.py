"""Economic calendar with real dates for the MVP markets (ES, NQ, YM, GC, CL, NG).

Where each date comes from:
  FOMC decisions and minutes   federalreserve.gov calendar page (live, cached daily)          app.econ.fomc
  CPI, payrolls                bls.gov schedules, stored in backend/data/econ_calendar.json   (bls.gov blocks bots)
  GDP, PCE (personal income)   bea.gov release schedule page (live, cached daily)
  ISM manufacturing/services   rule: 1st / 3rd business day of the month, 10:00 ET
  Weekly reports               rules with holiday shifts: API Tue 16:30, EIA petroleum Wed 10:30, jobless claims
                               Thu 08:30, EIA gas storage Thu 10:30 (Wed 12:00 when Thursday is a holiday),
                               CFTC COT Fri 15:30 (Mon when Friday is a holiday)
Each event carries `source` and `estimated` so the UI can say how sure it is.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)
DATA = Path(__file__).resolve().parents[2] / "data" / "econ_calendar.json"
BEA_URL = "https://www.bea.gov/news/schedule"
IDX = ["ES", "NQ", "YM"]
MACRO = IDX + ["GC", "SI", "CL"]
_MEM: dict = {}


def _settings():
    from ..config import Settings
    return Settings()


def _ev(time_, name, markets, stars, note="", estimated=False, source=""):
    return {"time": time_, "name": name, "markets": markets, "stars": stars, "note": note, "estimated": estimated, "source": source}


# ---------------------------------------------------------------------- sources
@lru_cache(maxsize=1)
def bls_dates() -> dict:
    d = json.loads(DATA.read_text())
    return {"cpi": {date.fromisoformat(x) for x in d["cpi"]}, "nfp": {date.fromisoformat(x) for x in d["nfp"]},
            "last": max(date.fromisoformat(x) for x in d["cpi"] + d["nfp"])}


def parse_bea(html: str, year: int) -> list[dict]:
    """Rows of the BEA schedule table: date, time, title. The table is headed 'Year YYYY'."""
    m = re.search(r"Year (\d{4})", html)
    year = int(m.group(1)) if m else year
    out = []
    for r in re.finditer(r'<div class="release-date">([A-Za-z]+ \d{1,2})</div>\s*<small[^>]*>([^<]+)</small>.*?release-title[^>]*>([^<]+)<',
                         html, re.S):
        try:
            d = date(year, *_md(r.group(1)))
        except ValueError:
            continue
        t = r.group(2).strip().upper().replace(" AM", "").replace(" PM", "")
        hh, mm = (t.split(":") + ["00"])[:2]
        hh = int(hh) + (12 if "PM" in r.group(2).upper() and int(hh) < 12 else 0)
        out.append({"date": d.isoformat(), "time": f"{hh:02d}:{mm[:2]}", "title": " ".join(r.group(3).split())})
    return out


def _md(s: str) -> tuple[int, int]:
    mon, day = s.split()
    months = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
    return months.index(mon.lower()) + 1, int(day)


def bea_releases(live: bool, cache_dir: Path) -> tuple[list[dict], str]:
    p = Path(cache_dir) / "econ" / "bea_schedule.json"
    if p.exists() and time.time() - p.stat().st_mtime < 24 * 3600:
        return json.loads(p.read_text()), "LIVE (bea.gov)"
    if live:
        try:
            import httpx
            r = httpx.get(BEA_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20, follow_redirects=True)
            r.raise_for_status()
            rows = parse_bea(r.text, date.today().year)
            if rows:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(rows))
                return rows, "LIVE (bea.gov)"
        except Exception as exc:  # noqa: BLE001
            log.warning("BEA schedule failed: %s", exc)
    if p.exists():
        return json.loads(p.read_text()), "CACHED (bea.gov)"
    return [], "UNAVAILABLE"


def _sources() -> dict:
    """Live sources, refreshed at most every 30 minutes in-process."""
    hit = _MEM.get("src")
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    from . import fomc
    s = _settings()
    rows, fsrc = fomc.meetings(s.cache_dir, s.live)
    bea, bsrc = bea_releases(s.live, s.cache_dir)
    src = {"fomc": {date.fromisoformat(x["date"]): x for x in rows}, "fomc_source": fsrc, "bea": bea, "bea_source": bsrc}
    _MEM["src"] = (time.time(), src)
    return src


# ---------------------------------------------------------------------- rules
def _bd(d: date) -> bool:
    from ..daytrade.calendar import holiday
    return d.weekday() < 5 and not holiday(d)


def nth_business_day(year: int, month: int, n: int) -> date:
    d, k = date(year, month, 1), 0
    while True:
        if _bd(d):
            k += 1
            if k == n:
                return d
        d += timedelta(days=1)


def release_day(d: date, base_wd: int) -> date:
    """The week's release day for a report normally out on weekday `base_wd`: one day later when a holiday falls on
    or before that day in the same week (e.g. Labor Day Monday moves API to Wednesday and EIA to Thursday)."""
    from ..daytrade.calendar import holiday
    monday = d - timedelta(days=d.weekday())
    base = monday + timedelta(days=base_wd)
    return base + timedelta(days=1) if any(holiday(monday + timedelta(days=i)) for i in range(base_wd + 1)) else base


def weekly(d: date) -> list[dict]:
    """API, EIA petroleum, jobless claims, EIA storage, Baker Hughes, CFTC COT, with holiday shifts."""
    from ..daytrade.calendar import holiday
    ev = []
    wd = d.weekday()
    if d == release_day(d, 1):
        ev.append(_ev("16:30", "API weekly crude inventories (private)", ["CL", "RB", "HO"], 2, "After the close: sets the tone for the EIA report",
                      source="rule"))
    if d == release_day(d, 2):
        ev.append(_ev("10:30" if wd == 2 else "11:00", "EIA Weekly Petroleum Status Report", ["CL", "RB", "HO"], 3,
                      "Crude/gasoline/distillate stocks. Spikes of 1+ ATR in minutes are common: be flat or tighten up before.", source="rule"))
    thursday = d + timedelta(days=3 - wd) if wd <= 3 else None
    thu_hol = thursday is not None and bool(holiday(thursday))
    if (wd == 3 and not thu_hol) or (wd == 2 and thu_hol):
        ev.append(_ev("08:30", "U.S. initial jobless claims", MACRO, 1, source="rule"))
        ev.append(_ev("10:30" if wd == 3 else "12:00", "EIA Natural Gas Storage Report", ["NG"], 3,
                      "The NG event of the week: compare the build/draw with the consensus and the 5-year average.", source="rule"))
    if wd == 4:
        ev.append(_ev("13:00", "Baker Hughes rig count", ["CL", "NG"], 1, source="rule"))
        ev.append(_ev("15:30", "CFTC Commitments of Traders", "ALL", 1, "Positioning as of Tuesday: see the COT screen", source="rule"))
    if wd == 0 and holiday(d - timedelta(days=3)):
        ev.append(_ev("15:30", "CFTC Commitments of Traders (holiday-delayed)", "ALL", 1, source="rule"))
    return ev


def macro(d: date) -> list[dict]:
    ev = []
    b = bls_dates()
    src = _sources()
    if d in b["nfp"]:
        ev.append(_ev("08:30", "U.S. Employment Situation (payrolls)", MACRO, 3,
                      "Expect a fast, two-sided move at 8:30; liquidity is thin in the first minute.", source="bls.gov schedule"))
    elif d > b["last"] and d.weekday() == 4 and d.day <= 7:
        ev.append(_ev("08:30", "U.S. Employment Situation (payrolls)", MACRO, 3, "Date estimated (first Friday): confirm on bls.gov",
                      estimated=True, source="rule"))
    if d in b["cpi"]:
        ev.append(_ev("08:30", "U.S. CPI", MACRO, 3, "Inflation surprise moves yields, the dollar, gold and the index futures at once.",
                      source="bls.gov schedule"))
    elif d > b["last"] and 10 <= d.day <= 15 and d.weekday() in (1, 2, 3) and \
            d == next(x for x in (date(d.year, d.month, k) for k in range(10, 16)) if x.weekday() in (1, 2, 3)):
        ev.append(_ev("08:30", "U.S. CPI", MACRO, 3, "Date estimated: confirm on bls.gov", estimated=True, source="rule"))
    f = src["fomc"].get(d)
    if f:
        ev.append(_ev("14:00", "FOMC rate decision" + (" + projections (dot plot)" if f.get("sep") else ""), MACRO, 3,
                      "Press conference at 14:30. Volatility often reverses the first move.", source=src["fomc_source"]))
        ev.append(_ev("14:30", "Fed Chair press conference", MACRO, 3, source=src["fomc_source"]))
    for fd in src["fomc"]:
        if fd + timedelta(days=21) == d:
            ev.append(_ev("14:00", "FOMC minutes", MACRO, 2, f"Minutes of the {fd.isoformat()} meeting", source=src["fomc_source"]))
    for r in src["bea"]:
        if r["date"] != d.isoformat():
            continue
        t = r["title"]
        if t.startswith("GDP") and "County" not in t and "State" not in t and "Industry" not in t:
            ev.append(_ev(r["time"], f"U.S. {t}", MACRO, 2, source=src["bea_source"]))
        elif t.startswith("Personal Income and Outlays"):
            ev.append(_ev(r["time"], f"U.S. {t} (PCE inflation)", MACRO, 3, "The Fed's preferred inflation gauge.", source=src["bea_source"]))
    if _bd(d) and d == nth_business_day(d.year, d.month, 1):
        ev.append(_ev("10:00", "ISM Manufacturing PMI", MACRO + ["HG"], 2, "First business day of the month", source="rule"))
    if _bd(d) and d == nth_business_day(d.year, d.month, 3):
        ev.append(_ev("10:00", "ISM Services PMI", MACRO, 2, "Third business day of the month", source="rule"))
    return ev


def events(d: date) -> list[dict]:
    if not _bd(d):
        return []
    return weekly(d) + macro(d)


def upcoming(start: date, days: int = 21, markets: set[str] | None = None) -> list[dict]:
    from ..daytrade import calendar as dcal
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        for e in dcal.events_for(d):
            if markets and e["markets"] != "ALL" and not markets & set(e["markets"]):
                continue
            out.append({"date": d.isoformat(), "weekday": d.strftime("%a"), **e})
    return out


def status() -> dict:
    s = _sources()
    b = bls_dates()
    return {"fomc": s["fomc_source"], "bea": s["bea_source"], "bls": f"stored list through {b['last'].isoformat()}",
            "fomc_next": next((x.isoformat() for x in sorted(s["fomc"]) if x >= date.today()), None)}
