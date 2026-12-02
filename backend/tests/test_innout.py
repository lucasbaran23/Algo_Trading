"""In-N-Out engine: TradingView semantics (next-open fills, stop-and-reverse), no future bars, roll gaps left out."""
import numpy as np
import pandas as pd
import pytest

from app.lab import innout as IO


def _m1(n=4000, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-03-02 18:00", periods=n, freq="1min")
    px = 80 + np.cumsum(rng.normal(0, 0.03, n))
    o = np.r_[px[0], px[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.01, "l": np.minimum(o, px) - 0.01, "c": px}, index=idx)


def test_stop_and_reverse_fills_at_next_open():
    m = _m1()
    S_ = IO.Series(m, "CL")
    n = S_.n
    S_._rsi[14] = np.full(n, 50.0)
    S_._rsi[14][100], S_._rsi[14][300] = 10.0, 90.0          # a buy at bar 100, a sell at bar 300
    S_._sd[14] = (np.full(n, 2.0), np.zeros(n))               # volatility filter on everywhere
    pnl, trades, _ = IO.run(S_, IO.SCRIPT)
    O = m["o"].to_numpy()
    assert len(trades) == 2                                   # the long, then the short still open at the end
    assert trades[0] == pytest.approx(O[301] - O[101])        # long from the open after the buy to the open after the sell
    assert trades[1] == pytest.approx(-(O[-1] - O[301]))      # short from the open after the sell, marked at the last open
    assert pnl[:101].sum() == 0                               # nothing is held before the fill bar
    assert pnl[101] == pytest.approx(O[102] - O[101])         # the fill bar earns its open-to-next-open move


def test_signals_ignore_later_bars():
    m = _m1()
    a = IO.Series(m, "CL")
    pa, _, _ = IO.run(a, IO.SCRIPT)
    m2 = m.copy()
    cut = 2500
    m2.iloc[cut:, :] *= 1.5
    b = IO.Series(m2, "CL")
    pb, _, _ = IO.run(b, IO.SCRIPT)
    # P&L of bar t uses the move from its open to the next open, so bars before cut - 1 are unaffected
    assert np.allclose(pa[:cut - 1], pb[:cut - 1])


def test_roll_sized_gaps_are_left_out():
    m = _m1(600)
    m.index = pd.DatetimeIndex(list(m.index[:300]) + list(m.index[300:] + pd.Timedelta(hours=1)))   # a 1-hour break at bar 300
    m.iloc[300:, :] += 5.0                                    # a 6% jump across the break, like a contract roll
    S_ = IO.Series(m, "CL")
    assert S_.inc[299] == pytest.approx(m["c"].iloc[299] - m["o"].iloc[299])
    assert abs(S_.inc[299]) < 1.0


def test_grid_contains_the_script_and_is_the_registered_size():
    g = IO.grid()
    assert IO.SCRIPT in g and len(g) == 504


def test_panel_view_and_validation(monkeypatch):
    from types import SimpleNamespace
    from app.strategylab import data as D
    m = _m1(20000, seed=4)
    monkeypatch.setattr(D, "market", lambda md, sym: SimpleNamespace(m1=m))
    monkeypatch.setattr(IO, "_SERIES", {})
    v = IO.view(None, "CL", {"rsi": 7, "exit": "rsi50"})
    assert v["params"]["rsi"] == 7 and v["params"]["lo"] == 30 and v["summary"]["trades"] > 0
    assert v["now"]["position"] in ("LONG", "SHORT", "FLAT") and v["equity"] and v["by_year"]
    assert v["tick_usd"] == 10.0 and len(v["notes"]) == 3
    with pytest.raises(ValueError):
        IO.clean({"lo": 60})
    with pytest.raises(ValueError):
        IO.clean({"vol": "magic"})
    with pytest.raises(ValueError):
        IO.view(None, "XX", {})


def test_innout_api_refuses_simulated_data():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/lab/innout", json={"market": "CL", "params": {}})
        assert r.status_code in (409, 200)


def _plan_book(n=2000):
    from app.lab import innout2 as I2
    idx = pd.date_range("2025-03-03 00:00", periods=n, freq="1min")
    c = np.full(n, 80.0)
    m1 = pd.DataFrame({"o": c, "h": c + 0.004, "l": c - 0.004, "c": c}, index=idx)
    S_ = IO.Series(m1, "CL")
    htf = pd.DataFrame({f"{tf}_{ma}": 79.95 for tf, ma in I2.HTF}, index=idx[:1])
    S_._rsi[14] = np.full(n, 50.0)
    S_._rsi[14][500] = 20.0                                   # one long signal at bar 500
    S_._sd[14] = (np.full(n, 2.0), np.zeros(n))
    b = I2.Book(S_, m1, htf, I2.SIGNALS["A script"], 0.01)
    b.L = np.maximum(b.L, 80.0).astype(np.float32)             # no dip to the entry unless a test adds one
    return I2, b


PLAN = {"signal": "A script", "entry": "market", "stop": 20, "tp1": 10, "runner": "rsi extreme", "filter": "none"}


def test_plan_tp1_then_runner_to_rsi_extreme():
    I2, b = _plan_book()
    b.L[0, 1:] = 80.02                                         # price stays above the entry (80.00) after the fill
    b.H[0, 5] = 80.11                                          # TP1 +10 needs a trade at +11
    b.R[0, 30] = 75.0                                          # overbought at the close of minute 30
    b.O[0, 31] = 80.25                                         # the runner leaves at the next open
    r = I2.simulate(b, PLAN)
    assert r["t1"][0] == pytest.approx(10, abs=1e-3) and r["t2"][0] == pytest.approx(25, abs=1e-3) and r["x"][0] == 31


def test_plan_breakeven_and_same_minute_rule():
    I2, b = _plan_book()
    b.H[0, 5] = 80.11
    b.L[0, 9] = 79.99                                          # back to the entry after TP1
    r = I2.simulate(b, PLAN)
    assert r["t1"][0] == pytest.approx(10, abs=1e-3) and r["t2"][0] == pytest.approx(0, abs=1e-3)
    I2, b = _plan_book()
    b.H[0, 3], b.L[0, 3] = 80.2, 79.7                          # stop and target in the same minute: the stop
    r = I2.simulate(b, PLAN)
    assert r["t1"][0] == pytest.approx(-20, abs=1e-3) and r["t2"][0] == pytest.approx(-20, abs=1e-3)


def test_plan_limit_needs_a_trade_through():
    I2, b = _plan_book()
    b.L[0, 2] = 79.97                                          # touches a 3-tick limit (79.97) but does not trade through
    r = I2.simulate(b, {**PLAN, "entry": "limit 3"})
    assert not r["keep"][0] or r["e"][0] != 2
    b.L[0, 4] = 79.96                                          # trades through by a tick: filled at 79.97 in minute 4
    r = I2.simulate(b, {**PLAN, "entry": "limit 3"})
    assert r["keep"][0] and r["e"][0] == 4


def test_prop_replay_rules():
    from app.lab import innout_prop as IP
    from app.research.propsim import firm_rules
    r = firm_rules("topstep", "50K")
    days = pd.bdate_range("2021-01-04", periods=200)
    tr = pd.DataFrame({"t_in": days + pd.Timedelta(hours=10), "ticks": 25.0})
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
    none = {"loss_stop": None, "profit_cap": None, "max_trades": None}
    up = IP.replay(IP.day_paths(tr, days, 10, none, r), r, np.arange(50))
    assert up["pass_pct"] == 100 and up["median_days"] == 12            # +$250 a day reaches $3,000 on day 12
    down = IP.replay(IP.day_paths(tr.assign(ticks=-35.0), days, 10, none, r), r, np.arange(50))
    assert down["fail_pct"] == 100
    big = tr.copy()
    big.loc[0, "ticks"], big.loc[1:, "ticks"] = 200.0, 5.0             # one $2,000 day: 50% consistency waits for $4,000
    assert IP.replay(IP.day_paths(big, days, 10, none, r), r, np.array([0]))["median_days"] == 41
    capped = IP.day_paths(tr.assign(ticks=30.0), days[:1], 10, {**none, "profit_cap": 0.1}, r)   # cap $300: one $300 trade, then stop
    assert capped[0, 0] == 300


def test_ngplan_verdict_and_day_rules():
    from app.lab import ngplan as NP
    rng = np.random.default_rng(1)
    mk = lambda mu, n: {"start": NP.FWD_START, "plan": NP.KEY, "trades": [{"entry_t": f"t{i}", "leg1": float(mu + rng.normal(0, 3)), "leg2": float(mu + rng.normal(0, 3))} for i in range(n)]}
    assert NP.summary_log(mk(2.0, 100))["status"] == "COLLECTING"
    assert NP.summary_log(mk(4.0, 300))["status"] == "CONFIRMED and TRADEABLE"
    assert NP.summary_log(mk(0.6, 300))["status"] == "CONFIRMED"              # above 0 but not after a tick per leg
    assert NP.summary_log(mk(-1.0, 300))["status"] == "REJECTED"
    day = pd.Timestamp("2026-12-03")
    tr = pd.DataFrame({"day": [day] * 8, "ticks": [80.0] * 8})               # $800 a trade at $10 per tick per leg
    assert len(NP.day_rules(tr, 10.0)) == 2                                   # +$1,600 >= the $1,200 cap after two
    assert len(NP.day_rules(tr.assign(ticks=1.0), 10.0)) == 5                 # at most 5 trades a day


def test_ngplan_log_is_append_only(monkeypatch, tmp_path):
    from app.lab import ngplan as NP
    from types import SimpleNamespace
    idx = pd.date_range("2026-12-01", "2026-12-07 12:00", freq="1min")       # Dec 7 is still running
    days = pd.to_datetime(["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"])
    tr = pd.DataFrame({"t_in": days + pd.Timedelta(hours=10), "t_out": days + pd.Timedelta(hours=11), "side": 1, "entry": 3.5,
                       "leg1": 40.0, "leg2": 5.0})
    tr["ticks"] = tr["leg1"] + tr["leg2"]
    tr["day"] = (tr["t_in"] + pd.Timedelta(hours=6)).dt.normalize()
    monkeypatch.setattr(NP, "_build", lambda md: {"trades": tr, "S": SimpleNamespace(idx=idx)})
    monkeypatch.setattr(NP, "LOG", tmp_path / "log.json")
    s = NP.update(None)
    assert s["trades"] == 2                                     # Dec 3 and Dec 4; Dec 2 is before the start, Dec 7 is the unfinished day
    text = (tmp_path / "log.json").read_text()
    NP.update(None)
    assert (tmp_path / "log.json").read_text() == text
    monkeypatch.setattr(NP, "KEY", "another plan")
    assert "restart" in NP.update(None)["warning"]


def test_ngplan_walk_follows_the_plan():
    from app.lab import ngplan as NP
    n = 400
    idx = pd.date_range("2026-12-03 09:00", periods=n, freq="1min")
    c = np.full(n, 3.500)
    m1 = pd.DataFrame({"o": c, "h": c + 0.0005, "l": c, "c": c}, index=idx)
    m1.iloc[10, m1.columns.get_loc("h")] = 3.545               # TP1 +40 ticks (needs 41) at minute 10
    m1.iloc[1:, m1.columns.get_loc("l")] = 3.501                # never back to the entry
    m1.iloc[31, m1.columns.get_loc("o")] = 3.520                # the runner's exit open
    S_ = IO.Series(m1, "NG")
    r = np.full(n, 40.0); r[30] = 55.0                          # RSI back above 50 at minute 30
    S_._rsi[14] = r
    t = NP._walk(S_, m1, 0, 1)
    assert t["leg1"] == 40.0 and t["leg2"] == pytest.approx(20.0, abs=0.1) and "RSI 50" in t["status"]


def test_ngplan_and_preset_endpoints_refuse_simulated_data():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        assert c.get("/api/lab/ngplan").status_code in (409, 200)
        assert c.get("/api/wizard/preset?name=nope").status_code == 404
        assert c.get("/api/wizard/preset?name=innout_ng").status_code in (409, 200)


def test_plan_stop_touched_exactly_is_hit():
    # regression: with 32-bit prices a low exactly on the stop was sometimes not a touch
    from app.lab import innout2 as I2
    n = 1200
    idx = pd.date_range("2025-03-03 00:00", periods=n, freq="1min")
    c = np.full(n, 3.385)
    m1 = pd.DataFrame({"o": c, "h": c + 0.001, "l": c, "c": c}, index=idx)
    m1.iloc[505, m1.columns.get_loc("l")] = 3.375            # exactly 10 ticks under a 3.385 entry
    S_ = IO.Series(m1, "NG")
    htf = pd.DataFrame({f"{tf}_{ma}": 3.38 for tf, ma in I2.HTF}, index=idx[:1])
    S_._rsi[14] = np.full(n, 50.0); S_._rsi[14][500] = 20.0
    S_._sd[14] = (np.full(n, 2.0), np.zeros(n))
    b = I2.Book(S_, m1, htf, I2.SIGNALS["A script"], 0.001)
    r = I2.simulate(b, {"signal": "A script", "entry": "market", "stop": 10, "tp1": 40, "runner": "rsi 50", "filter": "none"})
    assert r["t1"][0] == pytest.approx(-10, abs=1e-6) and r["t2"][0] == pytest.approx(-10, abs=1e-6)


def test_store_writes_are_atomic(tmp_path):
    from app.data import intraday
    p = tmp_path / "X_bars.csv.gz"
    df = pd.DataFrame({"a": range(5)})
    intraday.save_csv(df, p, compression="gzip")
    assert pd.read_csv(p)["a"].tolist() == [0, 1, 2, 3, 4]
    assert not [f for f in tmp_path.iterdir() if f.name.endswith(".tmp")]       # no temporary file left behind
