"""FOMC meeting dates from the Federal Reserve's own calendar page (federalreserve.gov/monetarypolicy/fomccalendars.htm).

The page lists each year's scheduled meetings ("January 27-28", "Apr/May 28-29*" ...; * = Summary of Economic
Projections, i.e. the dot plot). The decision is announced at 14:00 ET on the last day, press conference 14:30.
Parsed once a day and cached on disk; a built-in list is used when the page can't be reached.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)
URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
# Fallback: as published by the Fed (2026 and 2027 schedules); the live page wins when reachable.
FALLBACK = {
    "2026": [("2026-01-28", False), ("2026-03-18", True), ("2026-04-29", False), ("2026-06-17", True),
             ("2026-07-29", False), ("2026-09-16", True), ("2026-10-28", False), ("2026-12-09", True)],
}


def parse(html: str) -> list[dict]:
    out = []
    parts = re.split(r'<h4><a id="\d+">(\d{4}) FOMC Meetings</a></h4>', html)
    for k in range(1, len(parts), 2):
        year, body = int(parts[k]), parts[k + 1]
        for m in re.finditer(r'fomc-meeting__month[^>]*><strong>([^<]+)</strong></div>\s*<div class="fomc-meeting__date[^>]*>([^<]+)</div>', body):
            mon, days = m.group(1).strip(), m.group(2).strip()
            if "notation" in days.lower() or "unscheduled" in days.lower():
                continue
            sep = "*" in days
            nums = [int(x) for x in re.findall(r"\d+", days)]
            if not nums:
                continue
            months = [MONTHS.get(x.strip()[:3].lower()) for x in mon.split("/")]
            last_month = months[-1] if len(nums) > 1 and len(months) > 1 and nums[-1] < nums[0] else months[0]
            if not last_month:
                continue
            try:
                d = date(year, last_month, nums[-1])
            except ValueError:
                continue
            out.append({"date": d.isoformat(), "sep": sep, "label": f"{mon} {days.replace('*', '')}"})
    return sorted({x["date"]: x for x in out}.values(), key=lambda x: x["date"])


def meetings(cache_dir: Path | None = None, live: bool = True) -> tuple[list[dict], str]:
    """All scheduled meetings found (several years), and the source label."""
    p = Path(cache_dir) / "econ" / "fomc.json" if cache_dir else None
    if p and p.exists() and time.time() - p.stat().st_mtime < 24 * 3600:
        return json.loads(p.read_text()), "LIVE (federalreserve.gov)"
    if live:
        try:
            import httpx
            r = httpx.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            r.raise_for_status()
            rows = parse(r.text)
            if len(rows) >= 8:
                if p:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(rows))
                return rows, "LIVE (federalreserve.gov)"
        except Exception as exc:  # noqa: BLE001
            log.warning("FOMC calendar failed: %s", exc)
    if p and p.exists():
        return json.loads(p.read_text()), "CACHED (federalreserve.gov)"
    return [{"date": d, "sep": s, "label": d} for v in FALLBACK.values() for d, s in v], "BUILT-IN"


def dates(cache_dir: Path | None = None, live: bool = True) -> set[date]:
    return {date.fromisoformat(x["date"]) for x in meetings(cache_dir, live)[0]}


def next_meeting(today: date, cache_dir: Path | None = None, live: bool = True) -> dict | None:
    rows, src = meetings(cache_dir, live)
    nxt = next((x for x in rows if x["date"] >= today.isoformat()), None)
    if nxt:
        nxt = {**nxt, "days": (date.fromisoformat(nxt["date"]) - today).days, "source": src}
    return nxt
