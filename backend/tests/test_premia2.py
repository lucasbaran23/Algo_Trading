"""PREMIA-2 (app.lab.premia2): FOMC cycle days, the daily reversal's direction, and S3's rule on other sessions."""
import numpy as np
import pandas as pd

from app.lab import premia as P
from app.lab import premia2 as P2
from tests.test_premia import _changed_after, _mk, _minutes


def test_fomc_cycle_days_restart_on_the_next_meetings_day_minus_one():
    cal = pd.bdate_range("2025-01-02", "2025-04-30")
    day = P2.fomc_cycle_day(cal, {"2025-01-29", "2025-03-19"})
    d = {str(k.date()): v for k, v in day.items()}
    assert np.isnan(d["2025-01-27"]) and d["2025-01-28"] == -1 and d["2025-01-29"] == 0 and d["2025-02-03"] == 3
    assert d["2025-02-04"] == 4 and d["2025-03-17"] == 33 and d["2025-03-18"] == -1 and d["2025-03-19"] == 0
    ev = P2.even_week(day)
    assert ev["2025-02-03"] and not ev["2025-02-04"] and ev["2025-02-11"] and not ev["2025-02-18"]   # days 3, 4, 9, 14


def test_fomc_cycle_ignores_unscheduled_meetings():
    sch = P2.scheduled_fomc({"2020-01-29", "2020-03-03", "2020-03-16", "2020-04-29"})
    assert sch == {"2020-01-29", "2020-04-29"}


def test_daily_reversal_trades_against_the_previous_session_and_reads_nothing_later():
    days = pd.bdate_range("2025-03-03", periods=40)
    m1 = _minutes(days, seed=9)
    mk = _mk(m1)
    tr = P2.t2(mk).set_index("session")
    d = days[-1]
    c = mk.close16
    assert tr.loc[d, "side"] == -np.sign(c[days[-2]] - c[days[-3]])
    b = P2.t2(_mk(_changed_after(m1, d + pd.Timedelta(hours=9)))).set_index("session")
    assert b.loc[d, "side"] == tr.loc[d, "side"] and b.loc[d, "entry"] == tr.loc[d, "entry"]


def test_daily_reversal_needs_both_earlier_sessions_traded():
    days = pd.bdate_range("2025-03-03", periods=40)
    m1 = _minutes(days, seed=9)
    tr = P2.t2(_mk(m1, excluded={days[20]}))
    s = set(tr["session"])
    assert days[20] not in s and days[21] not in s and days[22] not in s and days[23] in s


def test_noise_area_on_the_index_session_is_s3():
    days = pd.bdate_range("2025-01-06", periods=45)
    mk = _mk(_minutes(days, seed=11, drift=0.05))
    a = P.s3(mk, set())
    b = P2.noise_area(mk, set(), 570, 960)
    assert len(a) > 5
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))


def test_noise_area_on_a_commodity_session_has_no_look_ahead():
    days = pd.bdate_range("2025-01-06", periods=45)
    m1 = _minutes(days, seed=13, drift=-0.05)
    a = P2.noise_area(_mk(m1, sym="GC"), set(), 500, 810)
    assert len(a) > 5
    last = days[-1]
    b = P2.noise_area(_mk(_changed_after(m1, last + pd.Timedelta(hours=11)), sym="GC"), set(), 500, 810)
    ea, eb = a[a["session"] < last], b[b["session"] < last]
    pd.testing.assert_frame_equal(ea.reset_index(drop=True), eb.reset_index(drop=True))
    assert not len(a) or a["exit"].notna().all()
