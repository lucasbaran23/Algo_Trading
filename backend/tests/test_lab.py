"""Day-trading lab: intrabar path model, order types, no look-ahead, strategy sanity, WIZARD product wiring."""
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from app.lab import data as D, sim, strategies as ST
from app.lab.sim import Order


def _g(rows):
    idx = pd.date_range("2026-01-05 09:00", periods=len(rows), freq="60min")
    return pd.DataFrame(rows, columns=["o", "h", "l", "c"], index=idx)


def test_ohlc_path_model_orders_extremes():
    # up bar (c > o): low first, then high -> a long with stop below and target above is STOPPED
    g = _g([(100, 103, 98, 102)])
    t = sim.run(g, Order(1, "market", 0, 0, 0, 98.5, 102.5), tick=0.25, pv=50, mode="ohlc")
    assert t["why"] == "stop"
    # down bar (c < o): high first -> the target fills first
    g = _g([(100, 103, 98, 99)])
    t = sim.run(g, Order(1, "market", 0, 0, 0, 98.5, 102.5), tick=0.25, pv=50, mode="ohlc")
    assert t["why"] == "target"
    # conservative model always takes the stop
    assert sim.run(g, Order(1, "market", 0, 0, 0, 98.5, 102.5), 0.25, 50, "conservative")["why"] == "stop"


def test_limit_needs_trade_through_and_cancels_if_target_first():
    g = _g([(100, 101, 99.0, 100.5), (100.5, 101, 98.75, 99.5)])
    # long limit at 99.0: bar 0 only touches 99.0 (not through) -> fills in bar 1 at 99.0
    t = sim.run(g, Order(1, "limit", 99.0, 0, 1, 97.0, None), tick=0.25, pv=50)
    assert t is not None and t["e_bar"] == 1 and t["entry"] == 99.0
    # target trades before the limit fills -> no trade
    g2 = _g([(100, 104, 99.9, 103.5)])
    assert sim.run(g2, Order(1, "limit", 99.0, 0, 0, 97.0, 103.0), tick=0.25, pv=50) is None


def test_costs_and_risk():
    g = _g([(100, 100.5, 99.5, 100.25)])
    t = sim.run(g, Order(1, "market", 0, 0, 0, 99.0, None), tick=0.25, pv=50)
    assert t["why"] == "time"
    gross = (100.25 - 100) * 50
    assert t["pnl"] == pytest.approx(gross - 4.5 - 2 * 0.25 * 50)          # commission + 1 tick in, 1 tick out
    assert t["risk"] == pytest.approx(1.0 * 50)


def _synthetic(sym="GC", days=90, seed=4):
    rng = np.random.default_rng(seed)
    idx = [d + pd.Timedelta(hours=h) for d in pd.bdate_range("2026-01-05", periods=days) for h in range(24)]
    px = 2000 * np.exp(np.cumsum(rng.normal(0, 0.003, len(idx))))
    o = np.r_[px[0], px[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, px) * 1.001, "l": np.minimum(o, px) * 0.999, "c": px, "v": 100.0},
                        index=pd.DatetimeIndex(idx))


def test_strategies_place_valid_orders_without_look_ahead(monkeypatch):
    from app.research import hourly as H
    monkeypatch.setattr(H, "load_bars", lambda sym, cache_dir, refresh_s=0: _synthetic())
    g, days = D.build("GC", None)
    assert days and all(np.isfinite(d.ctx["pdh"]) for d in days)
    for fam, fn in ST.FUNCS.items():
        for d, od in fn(g, days, 0.1, **ST.GRIDS[fam][0]):
            assert od.start >= d.pos[0] and od.end == d.pos[-1]
            ref = od.level if od.kind != "market" else g["o"].iloc[od.start]
            assert (ref - od.stop) * od.side > 0, fam                      # stop on the losing side of the entry
            if od.tp is not None and od.kind != "stop":
                assert (od.tp - ref) * od.side > 0, fam


def test_value_area_contains_poc():
    o = np.array([100, 101, 102.0]); h = np.array([101.5, 102.5, 103.0]); l = np.array([99.5, 100.5, 101.0]); c = np.array([101, 102, 102.5])
    poc, vah, val = D.value_area(o, h, l, c, np.array([10, 30, 10.0]))
    assert val <= poc <= vah and val >= l.min() and vah <= h.max()


def test_wizard_setup_and_gating(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.accounts import store
    from app.main import app
    from app.tradesignals import setups
    ET = ZoneInfo("America/New_York")
    ctx = {"symbol": "ES", "sector": "Indices", "tick": 0.25, "last": 6000.0, "rnd": lambda v: round(round(v / 0.25) * 0.25, 6),
           "adr": 60.0, "atr": 60.0, "prev_close": 5990.0,
           "levels": {"atr": 60.0, "vwap": 6000.0, "pivot": 6000.0, "s1": 5980.0, "r1": 6020.0, "s2": 5960.0, "r2": 6040.0,
                      "pdh": 6030.0, "pdl": 5970.0, "prev_high": 6030.0, "prev_low": 5970.0},
           "session": {"high": 6005.0, "low": 5995.0, "open": 5998.0, "bars": []},
           "regime": {"kind": "mixed", "direction": "FLAT", "adx": 15.0}, "day_score": 0, "swing_score": 0, "swing_bias": "NEUTRAL",
           "cot_state": "NEUTRAL", "now_et": datetime(2026, 11, 30, 11, 0, tzinfo=ET), "news_items": [], "natgas": None,
           "sigma": None, "optlv": None, "voldiv": None, "chameleon": None,
           "wizard": {"hi": 6020.0, "lo": 5980.0, "range": 40.0, "stop_frac": 0.25, "tp_r": 1.0, "expires_in": 3600,
                      "holdout": {"trades": 130, "win_pct": 59.0, "pf": 1.3}, "sizing": {"Topstep 50K": 15}}}
    plans = [p for p in setups.detect(ctx) if p["setup"] == "wizard"]
    long = next(p for p in plans if p["side"] == 1)
    assert long["entry"] == 6020.0 and long["stop"] == 6010.0 and long["tp1"] == 6030.0 and long["name"] == "WIZARD"
    text = " ".join(long["reasons"]).lower()
    assert not any(w in text for w in ("overnight", "range", "breakout", "liquidity", "high", "low"))
    monkeypatch.setenv("AUTH_MODE", "on")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "app.db"))
    store.reset_for_tests()
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"email": "p@x.com", "password": "correct horse"})
        store.set_tier(store.get_user_by_email("p@x.com").id, "pro")
        assert c.get("/api/wizard").status_code == 402


def test_stop_inside_orders_stay_pending_until_entry():
    from app.tradesignals.manager import SignalManager
    m = SignalManager.__new__(SignalManager)
    m.signals, m._cooldown = {}, {}
    m.save = lambda: None
    base = {"symbol": "ES", "status": "PENDING", "entry_type": "stop", "side": 1, "entry": 6020.0, "stop": 6010.0, "tp1": 6030.0,
            "tp2": 6030.0, "group": "wizard-ES", "expires": 9e12, "setup": "wizard", "name": "WIZARD", "timeframe": "Intraday",
            "horizon": "Intraday", "id": "w1", "r": None, "tp1_hit": False, "invalidate_on_stop": False}
    m.signals["w1"] = dict(base)
    m._close = lambda s, status, outcome, px, now: (s.update(status=status, outcome=outcome), {"event": "closed"})[1]
    m._event = lambda kind, s: {"event": kind}
    m.on_prices({"ES": 6000.0})                       # below the protective stop, but the entry is not reached: still pending
    assert m.signals["w1"]["status"] == "PENDING"
    m.on_prices({"ES": 6021.0})
    assert m.signals["w1"]["status"] == "ACTIVE"


def test_conservative_mode_is_a_true_worst_case_on_the_fill_bar():
    # stop entry at 101 fills mid-bar; the bar also reaches the stop (100) -> worst case is a loss, even though the
    # OHLC path (up bar: low then high) would fill after the low and never see the stop again
    g = _g([(100.5, 103, 99.5, 102.5), (102.5, 103.5, 102, 103)])
    od = Order(1, "stop", 101.0, 0, 1, 100.0, 103.0)
    assert sim.run(g, od, 0.25, 50, "ohlc")["why"] == "target"
    assert sim.run(g, od, 0.25, 50, "conservative")["why"] == "stop"
    # a stop entry passes its level on the way to the bar's high, so a target inside the fill bar is reached after it
    od2 = Order(1, "stop", 101.0, 0, 1, 99.0, 102.0)
    t = sim.run(g, od2, 0.25, 50, "conservative")
    assert t["why"] == "target" and t["x_bar"] == 0
    # a limit entry may have filled after the high: its fill-bar target never counts in the worst case
    g3 = _g([(101, 102.5, 99.5, 100.5), (100.5, 100.75, 100.25, 100.5)])
    t = sim.run(g3, Order(1, "limit", 100.0, 0, 1, 99.0, 102.0), 0.25, 50, "conservative")
    assert t["why"] == "time"


def test_resting_orders_fill_when_a_bar_opens_beyond_them():
    # long filled in bar 0; bar 1 opens and stays above the target -> target, not a run to the close
    g = _g([(100, 101.5, 99.75, 101.25), (102.5, 103, 102.25, 102.75)])
    t = sim.run(g, Order(1, "market", 0, 0, 1, 99.0, 102.0), 0.25, 50, "conservative")
    assert t["why"] == "target" and t["exit"] == 102.0 and t["x_bar"] == 1
    # bar 1 gaps below the stop -> filled at the open (worse than the stop)
    g = _g([(100, 100.5, 99.75, 100.25), (98.5, 98.75, 98.0, 98.25)])
    t = sim.run(g, Order(1, "market", 0, 0, 1, 99.0, 102.0), 0.25, 50, "ohlc")
    assert t["why"] == "stop" and t["exit"] == 98.5


def test_round_step():
    assert D.round_step(60, 0.25) == 25
    assert D.round_step(4.0, 0.25) == 1
    assert D.round_step(0.3, 0.25) == 0.1


def test_product_gate_pauses_live_orders(monkeypatch):
    from app.chameleon import core as CC, live as clive
    from app.wizard import live as wlive, product as WP
    ok = CC.product_status({"n": 800, "t": 2.4, "pf": 1.3})
    bad = CC.product_status({"n": 800, "t": -0.5, "pf": 0.96})
    assert ok["live"] and not bad["live"] and "paused" in bad["reason"]
    assert not CC.product_status({"n": 800, "t": 3.0, "pf": 1.4}, "needs 1-minute validation")["live"]
    assert CC.is_live({"summary": {}}) and not CC.is_live({"status": bad}) and not CC.is_live(None)
    monkeypatch.setattr(CC, "load_public", lambda: {"status": bad})
    monkeypatch.setattr(WP, "load_public", lambda: {"status": bad})
    now = datetime(2026, 11, 24, 11, 0, tzinfo=ZoneInfo("America/New_York"))
    assert clive.state(None, "ES", now) is None and wlive.state(None, "ES", now) is None


def test_same_hour_double_breakout_is_never_skipped():
    from app.lab import evaluate as EV
    g = _g([(100, 101, 99, 100.5), (100.5, 102.0, 98.0, 99.0)])       # bar 1 breaks both sides; down bar -> high first
    long_ = sim.run(g, Order(1, "stop", 101.0, 1, 1, 99.0, 103.0), 0.25, 50)
    short = sim.run(g, Order(-1, "stop", 99.0, 1, 1, 101.0, 97.0), 0.25, 50)
    tie = [(None, long_), (None, short)]
    assert EV._first_of_tie(g, tie, "ohlc")[1]["side"] == 1             # the high is reached first on a down bar
    worse = min((long_, short), key=lambda t: t["pnl"] / t["risk"])
    assert EV._first_of_tie(g, tie, "conservative")[1] is worse
