"""Economic calendar: real dates (BLS list, Fed page parser), rule-based weekly reports with holiday shifts."""
from datetime import date

from fastapi.testclient import TestClient

from app.daytrade import calendar as dcal
from app.econ import calendar as ec
from app.main import app


def _names(d):
    return [e["name"] for e in dcal.events_for(d)]


def test_bls_dates_from_schedule():
    assert any("Employment Situation" in n for n in _names(date(2026, 12, 4)))
    assert any(n == "U.S. CPI" for n in _names(date(2026, 12, 10)))
    assert not any(n == "U.S. CPI" for n in _names(date(2026, 12, 9)))
    cpi = [e for e in dcal.events_for(date(2027, 1, 13)) if e["name"] == "U.S. CPI"][0]
    assert not cpi["estimated"] and "bls" in cpi["source"]


def test_fomc_and_minutes():
    n = _names(date(2026, 12, 9))
    assert any(x.startswith("FOMC rate decision") for x in n) and "Fed Chair press conference" in n
    assert "FOMC minutes" in _names(date(2026, 12, 30))


def test_weekly_reports_shift_for_holidays():
    # Labor Day week 2026: API Wed 9 Sep, EIA Thu 10 Sep 11:00
    assert any("API" in x for x in _names(date(2026, 9, 9))) and not any("API" in x for x in _names(date(2026, 9, 8)))
    eia = [e for e in dcal.events_for(date(2026, 9, 10)) if e["name"].startswith("EIA Weekly Petroleum")]
    assert eia and eia[0]["time"] == "11:00"
    # Thanksgiving: gas storage moves to Wednesday 12:00
    st = [e for e in dcal.events_for(date(2026, 11, 25)) if e["name"] == "EIA Natural Gas Storage Report"]
    assert st and st[0]["time"] == "12:00"
    # normal week
    assert any("API" in x for x in _names(date(2026, 12, 1))) and any(x.startswith("EIA Weekly") for x in _names(date(2026, 12, 2)))


def test_ism_business_days():
    assert ec.nth_business_day(2027, 1, 1) == date(2027, 1, 4)        # 1 Jan holiday, then the weekend
    assert "ISM Manufacturing PMI" in _names(date(2026, 12, 1)) and "ISM Services PMI" in _names(date(2026, 12, 3))


def test_bea_parser():
    html = ('<th>Year 2026</th><div class="release-date">December 23</div>\n<small class="text-muted">10:00 AM</small></td>'
            '<td></td><td class="release-title views-field">Personal Income and Outlays, November 2026 </td>')
    rows = ec.parse_bea(html, 2026)
    assert rows == [{"date": "2026-12-23", "time": "10:00", "title": "Personal Income and Outlays, November 2026"}]


def test_calendar_endpoint():
    with TestClient(app) as c:
        j = c.get("/api/econ/calendar?days=14&markets=GC,ES").json()
        assert j["events"] and all(set(e["markets"]) <= {"GC", "ES"} for e in j["events"]) and j["sources"]["bls"]


def test_copilot_calendar_tool():
    from app.copilot import tools as T
    out = T.economic_calendar(10, ["NG"])
    assert out["markets"] == ["NG"] and all("NG" in e["markets"] for e in out["events"])
