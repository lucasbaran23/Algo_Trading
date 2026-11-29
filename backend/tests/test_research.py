"""Hourly research engine and prop-firm simulation (offline, synthetic bars)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from app.research import hourly as H, propsim as P


def _bars(sym="GC", days=80, seed=1):
    rng = np.random.default_rng(seed)
    idx = [d + pd.Timedelta(hours=h) for d in pd.bdate_range("2026-01-05", periods=days) for h in range(0, 24)]
    px = 2000 * np.exp(np.cumsum(rng.normal(0, 0.002, len(idx))))
    o = np.r_[px[0], px[:-1]]
    hi, lo = np.maximum(o, px) * 1.001, np.minimum(o, px) * 0.999
    return pd.DataFrame({"o": o, "h": hi, "l": lo, "c": px, "v": 1.0}, index=pd.DatetimeIndex(idx))


def test_sessions_and_features_use_only_past():
    S = H.sessions(_bars(), "GC")
    a, b = H.SESSIONS["GC"]
    assert len(S) > 60 and all(len(s.c) == b - a + 1 for s in S)
    s = S[30]
    assert s.feat["ok"] and 0 <= s.feat["or_pct"] <= 1 and s.prev_close == pytest.approx(S[29].c[-1])


def test_simulate_conservative_fills():
    s = H.Session(pd.Timestamp("2026-01-05"), o=np.array([100., 100, 101]), h=np.array([101., 103, 102]), l=np.array([99., 98, 100]),
                  c=np.array([100., 101, 101.5]), prev_close=100.)
    # bar 1 touches both stop (98.5) and target (102.5): the stop is assumed first
    x = H.simulate(s, 1, 1, 100.0, 98.5, 102.5, True)
    assert x["why"] == "stop" and x["exit"] == 98.5
    # no stop/target touched: time exit at the last close
    assert H.simulate(s, 1, 2, 101.0, 95.0, 110.0, True)["why"] == "time"


def test_orb_and_costs():
    sp = H.spec("GC")
    S = H.sessions(_bars(), "GC")
    tr = H.orb(sp, S, stop_frac=1.0, tp_mult=2.0, filt="none")
    assert tr and all(t["risk"] > 0 for t in tr)
    t = tr[0]
    gross = (t["exit"] - t["entry"]) * t["side"] * sp.pv
    assert t["pnl"] < gross                                   # commissions and slippage always cost


def _rules(mode="trailing_eod", dll=None):
    return P.Rules("Test", 50_000, 3_000, 2_000, mode, dll, 5, None, 1)


def test_replay_pass_fail_and_daily_limit():
    days = [f"2026-01-{d:02d}" for d in range(5, 25)]
    win = [{"day": d, "t": pd.Timestamp(d), "pnl": 700.0, "mfe": 700.0, "size": 1, "market": "GC"} for d in days]
    assert P.replay(win, _rules(), days)["outcome"] == "PASS"
    lose = [{"day": d, "t": pd.Timestamp(d), "pnl": -700.0, "mfe": 0.0, "size": 1, "market": "GC"} for d in days]
    out = P.replay(lose, _rules(), days)
    assert out["outcome"] == "FAIL" and out["day"] == 3
    # daily loss limit: the second loss of the day is never taken
    two = [{"day": days[0], "t": pd.Timestamp(days[0]), "pnl": -1200.0, "mfe": 0.0, "size": 1, "market": "GC"},
           {"day": days[0], "t": pd.Timestamp(days[0]) + pd.Timedelta(hours=1), "pnl": -1200.0, "mfe": 0.0, "size": 1, "market": "GC"}]
    assert P.replay(two, _rules(dll=1000), days[:1])["outcome"] == "OPEN"
    # trailing intraday: open profit raises the threshold, so giving it back fails sooner
    give_back = [{"day": days[0], "t": pd.Timestamp(days[0]), "pnl": -100.0, "mfe": 1950.0, "size": 1, "market": "GC"}]
    assert P.replay(give_back, _rules("trailing_intraday"), days[:1])["outcome"] == "FAIL"


def test_sizing_uses_micros_and_cap():
    t = {"pnl": 300.0, "pnl_micro": 28.5, "risk": 1000.0}
    pnl, size = P.size_trade(t, 250, 5)                        # $250 risk on a $1,000/contract stop -> 2 micros
    assert size == pytest.approx(0.2) and pnl == pytest.approx(57.0)
    pnl, size = P.size_trade(t, 100_000, 1.5)                  # capped at 1.5 contracts
    assert size == pytest.approx(1.5)


def test_orb_nr_setup_plan():
    from app.tradesignals import setups
    ET = ZoneInfo("America/New_York")
    ctx = {"symbol": "GC", "sector": "Metals", "tick": 0.1, "last": 2005.0, "rnd": lambda v: round(round(v / 0.1) * 0.1, 6),
           "adr": 30.0, "atr": 30.0, "prev_close": 2000.0, "levels": {"atr": 30.0, "vwap": 2004.0, "pivot": 2004.0, "s1": 1990.0, "r1": 2020.0, "s2": 1980.0, "r2": 2030.0, "pdh": 2025.0, "pdl": 1985.0, "prev_high": 2025.0, "prev_low": 1985.0},
           "session": {"high": 2010.0, "low": 2000.0, "open": 2002.0, "bars": []},
           "regime": {"kind": "mixed", "direction": "FLAT", "adx": 15.0}, "day_score": 0, "swing_score": 0, "swing_bias": "NEUTRAL",
           "cot_state": "NEUTRAL", "now_et": datetime(2026, 11, 30, 10, 0, tzinfo=ET), "news_items": [], "natgas": None,
           "sigma": None, "optlv": None, "voldiv": None,
           "orb_nr": {"hi": 2010.0, "lo": 2000.0, "range": 10.0, "pct": 0.2, "nr": 0.7, "qualifies": True, "already_broken": False,
                      "tp_mult": 2.0, "stop_frac": 1.0, "expires_in": 3 * 3600, "stats": None}}
    plans = [p for p in setups.detect(ctx) if p["setup"] == "orb_nr"]
    assert {p["side"] for p in plans} == {1, -1}
    long = next(p for p in plans if p["side"] == 1)
    assert long["entry"] == 2010.0 and long["stop"] == 2000.0 and long["tp1"] == 2030.0 and long["group"] == "orb_nr-GC"
    ctx["orb_nr"]["qualifies"] = False
    assert not [p for p in setups.detect(ctx) if p["setup"] == "orb_nr"]


def test_prop_endpoint_serves_saved_study():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.research import propsim
    p = propsim.ROOT / "data" / "validation" / "prop_backtest.json"
    with TestClient(app) as c:
        r = c.get("/api/research/prop")
        if p.exists():
            j = r.json()
            assert r.status_code == 200 and set(j["portfolios"]) == set(propsim.PORTFOLIOS) and j["strategies"]
            row = j["portfolios"]["All six"]["by_firm"]["Topstep 50K"]["rows"][0]
            assert {"pass_pct", "fail_pct", "continuous"} <= set(row) and "max_drawdown_trade_by_trade" in row["continuous"]
        else:
            assert r.status_code == 404
