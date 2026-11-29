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


# ---------------------------------------------------------------------- gold
def test_gc_contract_calendar():
    from app.desks import gold
    assert gold.first_notice(2027, 2) == date(2027, 1, 29)
    assert gold.last_trade_date(2027, 2) == date(2027, 2, 24)
    assert gold.last_trade_date(2026, 12) == date(2026, 12, 29)
    m = gold.active_months(date(2026, 11, 29))
    assert m[0] == (2026, 12) and m[1] == (2027, 2) and all(x[1] in gold.ACTIVE for x in m)


def test_fomc_parser():
    from app.econ import fomc
    html = ('<h4><a id="1">2027 FOMC Meetings</a></h4>'
            '<div class="fomc-meeting__month col"><strong>January</strong></div>\n<div class="fomc-meeting__date col">26-27</div>'
            '<div class="fomc-meeting__month col"><strong>Apr/May</strong></div>\n<div class="fomc-meeting__date col">30-1*</div>')
    rows = fomc.parse(html)
    assert [r["date"] for r in rows] == ["2027-01-27", "2027-05-01"] and rows[1]["sep"] and not rows[0]["sep"]


def test_gold_drivers_and_flows():
    import numpy as np
    from app.desks import gold
    idx = pd.bdate_range(end="2026-11-27", periods=400)
    rng = np.random.default_rng(3)
    real = 2 + rng.normal(0, 0.04, len(idx)).cumsum()
    dxy = 100 + rng.normal(0, 0.3, len(idx)).cumsum()
    gc = 3000 * np.exp(-0.08 * (real - 2) - 0.004 * (dxy - 100) + rng.normal(0, 0.002, len(idx)))
    px = pd.DataFrame({"GC": gc, "DXY": dxy, "GLD": gc / 11, "GLD_vol": 8e6}, index=idx)
    yl = pd.DataFrame({"real10": real, "nominal10": real + 2.2, "breakeven10": 2.2, "bill3m": 4.2}, index=idx)
    d = gold.drivers(px, yl)
    assert d["corr60_real10"] < -0.5 and d["beta_per_10bp_real"] < 0 and d["beta_per_1pct_dxy"] < 0
    f = gold.flows(px)
    assert f["available"] and f["series"]["values"]


def test_gold_endpoint():
    with TestClient(app) as c:
        d = c.get("/api/gold/desk").json()
        assert d["yield_source"] == "SIM" and d["rates"]["real10"] is not None
        assert d["curve"]["summary"]["active"] and d["curve"]["carry"] and d["cot"]["available"]
        assert d["fomc"]["upcoming"] is not None and d["seasonality"]["months"]
