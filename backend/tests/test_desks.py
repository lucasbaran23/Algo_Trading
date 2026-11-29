"""Market desks (crude, gold): contract calendars, EIA weekly report math, cracks, strips (offline, SIM data)."""
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.desks import common as cm, crude
from app.main import app


def test_cl_last_trade_dates():
    # CLF27: 25 Dec 2026 is a holiday (Christmas) -> last business day before is Thu 24 Dec -> 3 business days before = Mon 21 Dec
    assert crude.last_trade_date(2027, 1) == date(2026, 12, 21)
    # CLZ26: 25 Nov 2026 is a Wednesday -> Fri 20 Nov
    assert crude.last_trade_date(2026, 12) == date(2026, 11, 20)
    assert crude.front_contract(date(2026, 11, 20)) == (2026, 12)
    assert crude.front_contract(date(2026, 11, 23)) == (2027, 1)


def test_weekly_report_vs_five_year():
    df = crude._sim_weekly(1)
    r = crude.report(df)
    by = {x["key"]: x for x in r["rows"]}
    c = df["crude"].dropna()
    assert by["crude"]["value"] == pytest.approx(c.iloc[-1] / 1000, abs=0.01)
    assert by["crude"]["chg"] == pytest.approx((c.iloc[-1] - c.iloc[-2]) / 1000, abs=0.01)
    assert by["crude"]["vs_5y"] is not None and r["reading"]
    b = crude.band(df, "cushing")
    assert len(b["weeks"]) == 52 and len(b["range_years"]) == 5


def test_strip_ignores_stray_print():
    months = [(2027, m) for m in range(1, 7)]
    prices = [80, 79, 78, 90, 76, 75]
    live = {f"CL{cm.MONTH_CODES[m - 1]}27.NYM": {"last": p, "prev": p - (12 if p == 90 else 0)} for (y, m), p in zip(months, prices)}
    orig = cm.yahoo_quote
    cm.yahoo_quote = lambda s: live[s]
    try:
        st = cm.strip("CL", "NYM", months, crude.last_trade_date, date(2026, 12, 1), True, lambda k, y, m: 0)
    finally:
        cm.yahoo_quote = orig
    bad = st["contracts"][3]
    assert bad["suspect"] and bad["last"] == 78 and st["source"].startswith("LIVE")


def test_seasonality_shape():
    idx = pd.bdate_range("2015-01-01", "2026-11-20")
    s = pd.Series(range(len(idx)), index=idx, dtype=float) + 100
    out = cm.seasonality(s)
    assert len(out["months"]) == 12 and all(m["avg_pct"] > 0 for m in out["months"])
    assert out["path"]["year"] == 2026 and out["path"]["years"] >= 9


def test_next_report_dates_shift_after_holiday():
    # Labor Day Mon 7 Sep 2026: API moves to Wed 9th, EIA to Thu 10th
    assert cm.next_weekday_at(date(2026, 9, 5), 1) == date(2026, 9, 9)
    assert cm.next_weekday_at(date(2026, 9, 5), 2) == date(2026, 9, 10)
    assert cm.next_weekday_at(date(2026, 11, 29), 2) == date(2026, 12, 2)


def test_crude_endpoint():
    with TestClient(app) as c:
        d = c.get("/api/crude/desk").json()
        assert d["weekly_source"] == "SIM" and d["report"]["rows"] and set(d["bands"]) == set(crude.BAND_KEYS)
        assert d["curve"]["summary"]["shape"] and d["cracks"]["stats"]["crack_321"]["last"] > 0
        assert d["balance"]["world"] and d["calendar"]["next_eia"] and d["seasonality"]["months"]
