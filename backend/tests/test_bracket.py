"""Bracket planner (app.risk.bracket): fills of the replay, the session clock, the automatic stop / target / size, no
look-ahead, and the order path (paper brackets on limit fills, live orders never drop a stop)."""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app.prop.brokers import Order, PaperBroker
from app.prop.rules import PRESETS, PropAccount, PropRules
from app.risk import bracket as B
from app.risk import playbook as PB

ET = B.ET
NAN = np.nan


# ------------------------------------------------------------------------------------------------ replay (ticks)
def _grid(bars: list[tuple], width: int = 40):
    """One session: bars[i] = (open, high, low, close) in ticks at column i."""
    O, H, L, C = (np.full((1, width), NAN) for _ in range(4))
    for i, (o, h, l, c) in enumerate(bars):
        O[0, i], H[0, i], L[0, i], C[0, i] = o, h, l, c
    return O, H, L, C


def _one(res: dict) -> dict:
    return {k: (v[0].item() if hasattr(v[0], "item") else v[0]) for k, v in res.items()}


def test_limit_fills_only_on_a_trade_through_then_the_target_from_the_next_bar():
    g = _grid([(1000, 1001, 995, 996),      # placed here: limit at 990
               (996, 997, 990, 991),        # touches 990: no fill
               (991, 1002, 989, 1000),      # trades through: filled at 990; the high here does not count for the target
               (1000, 1000, 992, 999),
               (999, 1001, 998, 1000)])     # target 1000 needs 1001: hit
    r = _one(B.replay(*g, k0=0, kF=30, side=1, off=10, stop=5, tgt=10, market=False, cut=5))
    assert r["filled"] and r["minutes_to_fill"] == 2 and r["outcome"] == 1
    assert r["r_gross"] == pytest.approx(2.0)


def test_stop_counts_inside_the_fill_bar_and_fills_a_tick_worse():
    g = _grid([(1000, 1001, 995, 996), (996, 997, 985, 990)])     # through the limit 990 and down to the stop 985
    r = _one(B.replay(*g, k0=0, kF=30, side=1, off=10, stop=5, tgt=10, market=False, cut=5))
    assert r["outcome"] == -1 and r["r_gross"] == pytest.approx((984 - 990) / 5)


def test_a_bar_reaching_stop_and_target_is_a_stop():
    g = _grid([(1000, 1000, 1000, 1000), (1000, 1012, 996, 1005)])   # market entry 1001: stop 996, target 1011
    r = _one(B.replay(*g, k0=0, kF=30, side=1, off=0, stop=5, tgt=10, market=True))
    assert r["outcome"] == -1 and r["ambiguous"] and r["r_gross"] == pytest.approx((995 - 1001) / 5)


def test_a_gap_through_the_stop_fills_at_the_open():
    g = _grid([(1000, 1002, 999, 1001), (990, 991, 988, 989)])
    r = _one(B.replay(*g, k0=0, kF=30, side=1, off=0, stop=5, tgt=10, market=True))
    assert r["outcome"] == -1 and r["r_gross"] == pytest.approx((989 - 1001) / 5)


def test_open_at_the_closeout_exits_on_the_last_close_a_tick_worse():
    g = _grid([(1000, 1001, 999, 1000)] + [(1000, 1002, 999, 1001)] * 9 + [(1001, 1050, 950, 1000)] * 3)
    r = _one(B.replay(*g, k0=0, kF=10, side=1, off=0, stop=5, tgt=10, market=True))     # bars from column 10 on are after
    assert r["outcome"] == 0 and r["r_gross"] == pytest.approx((1001 - 1 - 1001) / 5)


def test_unfilled_limits_are_cancelled_before_the_closeout():
    g = _grid([(1000, 1000, 1000, 1000)] * 24 + [(1000, 1000, 980, 985)])    # through the limit at column 24
    r = _one(B.replay(*g, k0=0, kF=30, side=1, off=10, stop=5, tgt=10, market=False, cut=5))
    assert r["filled"]                                                         # 24 <= 30 - 5
    r = _one(B.replay(*g, k0=0, kF=28, side=1, off=10, stop=5, tgt=10, market=False, cut=5))
    assert not r["filled"] and r["valid"]


def test_sell_side_mirrors_and_marketable_limits_fill_at_once():
    g = _grid([(1000, 1001, 999, 1000), (1000, 1000, 989, 990)])
    r = _one(B.replay(*g, k0=0, kF=30, side=-1, off=-3, stop=5, tgt=10, market=False))
    assert r["filled"] and r["minutes_to_fill"] == 0                           # entry 999: target 989 needs 988
    assert r["outcome"] == 0
    g = _grid([(1000, 1001, 999, 1000), (1000, 1000, 988, 990)])
    r = _one(B.replay(*g, k0=0, kF=30, side=-1, off=-3, stop=5, tgt=10, market=False))
    assert r["outcome"] == 1 and r["r_gross"] == pytest.approx(2.0)


# ------------------------------------------------------------------------------------------------ prices and clock
def test_tick_grid_in_64_bit():
    assert B.on_grid(4.5709999, 0.001) == 4.571
    assert B.on_grid(70.129999, 0.01) == 70.13
    assert B.to_ticks(np.array([4.571, 4.564]), 0.001).tolist() == [4571.0, 4564.0]
    assert B.ticks_up(0.033, 0.001) == 33 and B.ticks_up(32.25, 0.25) == 129 and B.ticks_up(32.3, 0.25) == 130


@pytest.mark.parametrize("now,session,k0,note", [
    ("2026-12-02 10:00", "2026-12-02", 960, False),     # Wednesday morning
    ("2026-12-01 20:00", "2026-12-02", 120, False),     # Tuesday evening: Wednesday's session
    ("2026-12-02 16:30", "2026-12-03", 0, True),        # past the close-out: Thursday from 18:00
    ("2026-12-02 17:30", "2026-12-03", 0, True),        # the daily halt
    ("2026-12-04 17:30", "2026-12-07", 0, True),        # Friday after the close: Monday's session
    ("2026-12-05 11:00", "2026-12-07", 0, True),        # Saturday
    ("2026-12-06 19:00", "2026-12-07", 60, False),      # Sunday evening: Monday's session is open
])
def test_clock(now, session, k0, note):
    c = B.clock(datetime.strptime(now, "%Y-%m-%d %H:%M").replace(tzinfo=ET), "16:10")
    assert c["session"].isoformat() == session and c["k0"] == k0 and (c["note"] is not None) == note
    assert c["kF"] == 1330 and c["flat"].strftime("%Y-%m-%d %H:%M") == f"{session} 16:10"
    with pytest.raises(ValueError):
        B.clock(datetime(2026, 12, 2, 10, 0, tzinfo=ET), "17:30")


# ------------------------------------------------------------------------------------------------ the plan
def _bars(days: pd.DatetimeIndex, seed: int = 3, start: float = 5000.0, tick: float = 0.25) -> pd.DataFrame:
    """1-minute bars (stamped at their close, like intraday.bars) for whole sessions 18:00-16:59."""
    rng = np.random.default_rng(seed)
    idx = pd.DatetimeIndex(np.concatenate([pd.date_range(d - pd.Timedelta(hours=6), periods=B.K, freq="min").values
                                           for d in days]))
    c = round(start / tick) + np.cumsum(rng.integers(-3, 4, len(idx)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + rng.integers(0, 2, len(idx))
    l = np.minimum(o, c) - rng.integers(0, 2, len(idx))
    return pd.DataFrame({"open": o * tick, "high": h * tick, "low": l * tick, "close": c * tick, "volume": 10, "res": 1},
                        index=idx + pd.Timedelta(minutes=1))


class _MD:
    def __init__(self, bars):
        d = bars.groupby((bars.index - pd.Timedelta(minutes=1) + pd.Timedelta(hours=6)).normalize()).agg(
            {"open": "first", "high": "max", "low": "min", "close": "last"})
        self.daily = {"ES": d}


@pytest.fixture
def market(monkeypatch):
    from app.data import audit, intraday
    from app.lab import rolls
    state = {"bars": None, "src": "CSV", "excluded": set(), "events": []}
    monkeypatch.setattr(intraday, "bars", lambda md, sym, sessions=None: (state["bars"], state["src"]))
    monkeypatch.setattr(rolls, "adjusted_m1", lambda m1, sym: m1)
    monkeypatch.setattr(audit, "excluded_set", lambda m1, sym: set(state["excluded"]))
    monkeypatch.setattr(PB, "events_for", lambda sym, now: list(state["events"]))
    B._HIST.clear()
    yield state
    B._HIST.clear()


def _acct():
    return PropAccount(PropRules(**PRESETS["eval_50k_eod"].to_dict()))


DAYS = pd.bdate_range("2025-03-03", periods=90)


def test_plan_picks_the_noise_stop_a_2r_target_and_sizes_it(market):
    market["bars"] = bars = _bars(DAYS[:-1])
    now = datetime(*DAYS[-1].timetuple()[:3], 10, 0, tzinfo=ET)
    last = float(bars["close"].iloc[-1])
    a = _acct()
    p = B.plan(_MD(bars), a, "MES", "BUY", price=last - 2.0, now=now, prices={"ES": last})
    noise = PB.noise(bars, "ES")["m15_p80"]
    st = max(B.MIN_STOP_TICKS, B.ticks_up(noise, 0.25))
    assert p["order_type"] == "LIMIT" and p["limit_offset_ticks"] == 8 and not p["marketable"]
    assert p["stop"]["ticks"] == st and p["stop"]["price"] == B.on_grid(last - 2.0 - st * 0.25, 0.25)
    assert p["target"]["r"] == 2.0 and p["target"]["price"] == B.on_grid(last - 2.0 + 2 * st * 0.25, 0.25)
    size = a.risk_size("MES", st, 20, {"ES": last})
    assert p["size"]["contracts"] == max(1, size["contracts"])
    assert p["history"]["sessions"] == len(DAYS) - 1 - B.NOISE_SESSIONS
    assert [t["r_nominal"] for t in p["targets"]] == [1.0, 1.5, 2.0, 3.0]
    two = p["targets"][2]
    assert two["filled"] > 0 and two["target_first_pct"] + two["stop_first_pct"] + two["open_at_closeout_pct"] == pytest.approx(100, abs=0.2)
    assert two["breakeven_win_pct"] == pytest.approx(100 * (1 + 1 / st + 2 * 2.5 / (st * 1.25)) /
                                                     (2 + 1 + 1 / st), abs=0.05)


def test_plan_reads_no_session_on_or_after_the_planned_one(market):
    bars = _bars(DAYS)
    planned = DAYS[-6]
    now = datetime(*planned.timetuple()[:3], 11, 30, tzinfo=ET)
    args = dict(price=None, now=now, prices={"ES": 5000.0}, stop_ticks=40, target_ticks=80)
    market["bars"] = bars
    a = B.plan(_MD(bars), _acct(), "MES", "SELL", **args)
    cut = bars.index - pd.Timedelta(minutes=1) + pd.Timedelta(hours=6) >= planned
    wild = bars.copy()
    wild.loc[cut, ["open", "high", "low", "close"]] += np.linspace(0, 400, int(cut.sum()))[:, None].round() * 0.25
    market["bars"] = wild
    B._HIST.clear()
    b = B.plan(_MD(bars), _acct(), "MES", "SELL", **args)
    assert a["targets"] == b["targets"] and a["chosen"] == b["chosen"] and a["history"] == b["history"]


def test_plan_leaves_out_the_audit_sessions_and_warns_about_releases(market):
    bars = _bars(DAYS[:-1])
    market.update(bars=bars, excluded={DAYS[40], DAYS[50], DAYS[60]})
    day = DAYS[-1].date().isoformat()
    market["events"] = [{"day": day, "time": "14:00", "name": "FOMC rate decision", "lockout_from": "13:55",
                         "lockout_to": "14:15"},
                        {"day": day, "time": "08:30", "name": "CPI", "lockout_from": "08:25", "lockout_to": "08:45"}]
    now = datetime(*DAYS[-1].timetuple()[:3], 10, 0, tzinfo=ET)
    p = B.plan(_MD(bars), _acct(), "ES", "BUY", now=now, prices={"ES": 5000.0})
    assert p["history"]["left_out_by_audit"] == 3
    assert p["history"]["sessions"] == len(DAYS) - 1 - B.NOISE_SESSIONS - 3
    assert [e["name"] for e in p["context"]["events"]] == ["FOMC rate decision"]          # CPI's lockout is over
    assert any("FOMC rate decision at 14:00" in w for w in p["warnings"])


def test_late_orders_get_a_shorter_target_and_a_warning(market):
    market["bars"] = bars = _bars(DAYS[:-1])
    now = datetime(*DAYS[-1].timetuple()[:3], 15, 50, tzinfo=ET)
    p = B.plan(_MD(bars), _acct(), "MES", "BUY", now=now, prices={"ES": 5000.0})
    assert p["target"]["r"] < 2.0
    assert any("minutes before the close-out" in w for w in p["warnings"])


def test_closed_market_plans_the_next_session_and_simulated_bars_are_refused(market):
    market["bars"] = bars = _bars(DAYS[:-1])
    sat = datetime(2025, 7, 5, 11, 0, tzinfo=ET)                                     # DAYS end on 2025-07-04 (Friday)
    p = B.plan(_MD(bars), _acct(), "MES", "BUY", now=sat, prices={"ES": 5000.0})
    assert p["context"]["session"] == "2025-07-07" and p["context"]["minutes_to_closeout"] == 1330
    assert "next session" in p["context"]["clock_note"]
    market["src"] = "SIM"
    B._HIST.clear()
    with pytest.raises(ValueError, match="simulated"):
        B.plan(_MD(bars), _acct(), "MES", "BUY", now=sat)


def test_own_stop_inside_the_noise_is_flagged(market):
    market["bars"] = bars = _bars(DAYS[:-1])
    now = datetime(*DAYS[-1].timetuple()[:3], 10, 0, tzinfo=ET)
    p = B.plan(_MD(bars), _acct(), "MES", "BUY", now=now, prices={"ES": 5000.0}, stop_ticks=2, target_ticks=6)
    assert not p["stop"]["auto"] and p["stop"]["ticks"] == 2 and p["target"]["ticks"] == 6
    assert any("inside the normal 15-minute swing" in w for w in p["warnings"])
    assert p["chosen"]["target_ticks"] == 6


# ------------------------------------------------------------------------------------------------ the order path
def test_paper_limit_entry_gets_its_bracket_when_it_fills():
    a = PropAccount(PropRules(commission_per_side=0))
    px = {"CL": 70.0}
    b = PaperBroker(lambda s: px["CL"], lambda o: a.on_fill(o.symbol, o.qty, o.fill_price, 0), slippage_ticks=0)
    entry = b.place(Order("CL", 1, "LIMIT", 69.90, stop_ticks=20, target_ticks=40))
    assert entry.status == "WORKING" and len(b.working) == 1
    assert b.on_prices({"CL": 69.95}) == []
    b.on_prices({"CL": 69.90})
    legs = sorted((o.type, o.price) for o in b.working.values())
    assert entry.status == "FILLED" and legs == [("LIMIT", 70.30), ("STOP", 69.70)]
    b.on_prices({"CL": 70.30})
    assert not b.working and a.balance == pytest.approx(50_000 + 0.40 * 1000)


def test_paper_brackets_sit_on_the_tick_grid():
    a = PropAccount(PropRules(commission_per_side=0))
    b = PaperBroker(lambda s: 4.571, lambda o: a.on_fill(o.symbol, o.qty, o.fill_price, 0), slippage_ticks=0)
    b.place(Order("NG", -1, stop_ticks=7, target_ticks=13))
    legs = {o.type: o.price for o in b.working.values()}
    assert legs == {"STOP": 4.578, "LIMIT": 4.558}


def test_order_api_needs_limit_prices_and_never_drops_a_live_stop(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main

    class _Live:
        sent = []

        def place(self, o):
            self.sent.append(o)
            o.status = "SENT"
            return o

    with TestClient(main.app) as c:
        r = c.post("/api/orders", json={"symbol": "MES", "side": "BUY", "qty": 1, "type": "LIMIT"})
        assert r.status_code == 400
        r = c.post("/api/prop/bracket", json={"symbol": "MES", "side": "BUY"})
        assert r.status_code == 422 and "simulated" in r.json()["detail"]
        live = _Live()
        monkeypatch.setattr(main.hub, "live_broker", live)
        r = c.post("/api/orders", json={"symbol": "MES", "side": "BUY", "qty": 1, "type": "LIMIT", "price": 5000.1,
                                        "stop_ticks": 20, "target_ticks": 40, "route": "live"})
        assert r.status_code == 409 and "entry only" in r.json()["detail"]["message"] and not live.sent
        r = c.post("/api/orders", json={"symbol": "MES", "side": "BUY", "qty": 1, "type": "LIMIT", "price": 5000.1,
                                        "route": "live"})
        assert r.status_code == 200 and live.sent[0].price == 5000.0 and live.sent[0].stop_ticks is None


def test_a_limit_that_never_filled_keeps_the_2r_target_and_says_so(market):
    market["bars"] = bars = _bars(DAYS[:-1])
    now = datetime(*DAYS[-1].timetuple()[:3], 10, 0, tzinfo=ET)
    p = B.plan(_MD(bars), _acct(), "MES", "BUY", price=4750.0, now=now, prices={"ES": 5000.0})
    assert p["limit_offset_ticks"] == 1000 and p["history"]["fill_pct"] == 0 and p["target"]["r"] == 2.0
    assert any("filled in only 0%" in w for w in p["warnings"]) and not any("Even a 1R" in w for w in p["warnings"])
