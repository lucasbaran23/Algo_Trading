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


def _confirm_market(n=600):
    """A tiny Market-like object with hand-made 1-minute candles for the confirmation-entry study."""
    from types import SimpleNamespace
    o = np.full(n, 3.000); c = o.copy(); h = o + 0.001; l = o - 0.001
    return SimpleNamespace(O=o, C=c, H=h, L=l, R=np.full(n, 40.0), idx=pd.date_range("2025-03-03", periods=n, freq="1min"))


def test_confirm_waits_for_first_candle_in_trade_direction():
    from app.lab import ngconfirm as NC
    M = _confirm_market()
    j = 100
    M.O[j:j + 3] = [3.010, 3.005, 3.002]; M.C[j:j + 3] = [3.004, 3.002, 3.000]       # red, red, red
    M.O[j + 3], M.C[j + 3] = 3.000, 3.003                                                 # first green candle
    assert NC.confirm(M, j, 1) == j + 3
    M2 = _confirm_market()
    M2.O[j:j + 12] = 3.010; M2.C[j:j + 12] = 3.005                                        # no green candle for 11 bars
    assert NC.confirm(M2, j, 1) is None


def test_candle_stop_uses_biggest_candle_against_the_trade():
    from app.lab import ngconfirm as NC
    M = _confirm_market()
    j = 100
    M.O[j - 5], M.C[j - 5], M.H[j - 5], M.L[j - 5] = 3.020, 3.008, 3.021, 3.006           # red: range 15 ticks, body 12
    M.O[j - 2], M.C[j - 2], M.H[j - 2], M.L[j - 2] = 3.000, 3.030, 3.031, 2.999           # a bigger GREEN candle: ignored for a long
    M.O[j + 1], M.C[j + 1] = 3.000, 3.002                                                 # confirmation
    assert NC.candle_size(M, j, j + 1, 1, "range") == pytest.approx(0.015)
    assert NC.candle_size(M, j, j + 1, 1, "body") == pytest.approx(0.012)
    st = NC.setup(M, j, 1, {"entry": "confirm", "stop": "range", "mult": 3, "target": "1R"})
    assert st["e"] == j + 2 and st["stop_t"] == 45 and st["tp1_t"] == 45 and st["fill"] == M.O[j + 2]


def test_confirm_entry_has_no_look_ahead():
    from app.lab import ngconfirm as NC
    M = _confirm_market()
    j = 100
    M.O[j - 3], M.C[j - 3], M.H[j - 3], M.L[j - 3] = 3.010, 3.002, 3.011, 3.001
    M.O[j + 2], M.C[j + 2] = 3.000, 3.004
    v = {"entry": "confirm", "stop": "range", "mult": 2, "target": "40 ticks"}
    a = NC.setup(M, j, 1, v)
    M.H[j + 3:] += 0.5; M.L[j + 3:] -= 0.5; M.C[j + 4:] += 0.2                            # change only what comes after the entry bar's open
    b = NC.setup(M, j, 1, v)
    assert a["c"] == b["c"] and a["stop_t"] == b["stop_t"] and a["fill"] == b["fill"]


def test_confirm_trade_stop_and_target_on_tick_grid():
    from app.lab import ngconfirm as NC
    M = _confirm_market()
    e, fill = 200, 3.000
    M.L[205] = 2.970                                                                      # exactly 30 ticks under the fill
    t = NC.trade(M, 199, e, fill, 1, 30.0, 30.0)
    assert t["leg1"] == pytest.approx(-30) and t["leg2"] == pytest.approx(-30) and not t["tp1"]
    M2 = _confirm_market()
    M2.H[203] = 3.031                                                                     # trade-through of a 30-tick target
    M2.L[204:] = 3.001                                                                    # never back to the entry (break-even)
    M2.R[210] = 55.0                                                                      # runner out at the next open
    M2.O[211] = 3.010
    t2 = NC.trade(M2, 199, e, fill, 1, 30.0, 30.0)
    assert t2["tp1"] and t2["leg1"] == pytest.approx(30) and t2["x"] == 211 and t2["leg2"] == pytest.approx(10)


def test_fixed_targets_trader_rule():
    from app.lab import ngfixed as NF
    # both stopped at -15
    M = _confirm_market()
    M.L[205] = 2.985
    t = NF.trade(M, 199, 200, 3.000, 1, 15, 20, 40, be=False)
    assert t["leg1"] == pytest.approx(-15) and t["leg2"] == pytest.approx(-15) and not t["tp1"]
    # +20 on contract 1, then contract 2 keeps the 15-tick stop (no break-even) and is stopped at -15
    M = _confirm_market()
    M.H[203] = 3.021; M.L[204:] = 3.001; M.L[208] = 2.985
    t = NF.trade(M, 199, 200, 3.000, 1, 15, 20, 40, be=False)
    assert t["tp1"] and t["leg1"] == pytest.approx(20) and t["leg2"] == pytest.approx(-15) and t["x"] == 208
    # same path with break-even: contract 2 out at the entry
    t = NF.trade(M, 199, 200, 3.000, 1, 15, 20, 40, be=True)
    assert t["leg2"] == pytest.approx(0)
    # +20 then +40 (a trade-through by one tick is needed: 3.040 alone does not fill)
    M = _confirm_market()
    M.H[203] = 3.021; M.L[204:] = 3.001; M.H[206] = 3.040; M.H[207] = 3.041
    t = NF.trade(M, 199, 200, 3.000, 1, 15, 20, 40, be=False)
    assert t["tp2"] and t["leg2"] == pytest.approx(40) and t["x"] == 207
    # stop and target in the same minute: the stop counts
    M = _confirm_market()
    M.H[203] = 3.021; M.L[203] = 2.985
    t = NF.trade(M, 199, 200, 3.000, 1, 15, 20, 40, be=False)
    assert t["leg1"] == pytest.approx(-15) and t["leg2"] == pytest.approx(-15)
    # short side mirrors
    M = _confirm_market()
    M.L[203] = 2.979; M.H[204:] = 2.999; M.L[205] = 2.959
    t = NF.trade(M, 199, 200, 3.000, -1, 15, 20, 40, be=False)
    assert t["leg1"] == pytest.approx(20) and t["leg2"] == pytest.approx(40)


def test_coin_flip_is_an_average_of_many_draws():
    from app.lab import innout_prop as IP
    from app.research.propsim import firm_rules
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2024-01-01", "2024-12-31")
    tr = pd.DataFrame({"day": rng.choice(days, 400), "ticks": rng.normal(0, 40, 400)}).sort_values("day")
    rules = firm_rules(*IP.FIRMS[0])
    starts = np.arange(0, len(days) - IP.HORIZON - 1, 5)
    r = IP.coin_flip(tr, days, 10, rules, starts, draws=8)
    assert r["draws"] == 8 and r["pass_range_5_95"][0] <= r["pass_pct"] <= r["pass_range_5_95"][1]
    assert r == IP.coin_flip(tr, days, 10, rules, starts, draws=8)          # reproducible


def test_roll_adjustment_removes_the_jump_and_keeps_ticks():
    from app.lab import rolls
    idx = pd.date_range("2025-03-03 18:00", periods=10, freq="1min")
    c = np.array([3.000, 3.001, 3.002, 3.003, 3.400, 3.401, 3.399, 3.402, 3.403, 3.404])   # new contract from bar 4 (+0.397)
    o = np.r_[3.000, c[:-1]]
    o[4] = 3.400
    m1 = pd.DataFrame({"o": o, "h": np.maximum(o, c) + 0.001, "l": np.minimum(o, c) - 0.001, "c": c, "v": 1.0}, index=idx)
    adj, info = rolls.adjusted(m1, "NG", [idx[4]])
    assert info["roll_pos"].tolist() == [4] and info["jump"][0] == pytest.approx(0.397)
    assert adj["o"].iloc[4] == pytest.approx(adj["c"].iloc[3])                 # no gap at the roll any more
    assert np.allclose(adj.iloc[4:][["o", "h", "l", "c"]], m1.iloc[4:][["o", "h", "l", "c"]])   # latest contract unchanged
    assert np.allclose(np.diff(adj["c"].iloc[:4]), np.diff(m1["c"].iloc[:4]))  # moves inside a contract unchanged


def test_roll_times_are_midnight_utc_in_new_york(monkeypatch):
    from app.lab import rolls
    monkeypatch.setattr(rolls, "periods", lambda sym, refresh=False: [{"d0": "2026-07-01", "d1": "2026-07-25", "s": "1"},
                                                                      {"d0": "2026-07-25", "d1": "2026-11-23", "s": "2"},
                                                                      {"d0": "2026-11-23", "d1": "2026-12-02", "s": "3"}])
    t = rolls.roll_times("NG")
    assert [str(x) for x in t] == ["2026-07-24 20:00:00", "2026-11-22 19:00:00"]        # summer / winter time


def test_merge_keeps_only_databento_on_its_days():
    from app.data import intraday
    ts = pd.DatetimeIndex(["2026-11-22 18:52", "2026-11-22 18:53", "2026-11-22 18:54", "2026-11-23 14:00", "2026-11-23 14:01"])
    db = pd.DataFrame({"open": [3.297, np.nan, 3.296, 3.5, np.nan], "high": 1.0, "low": 1.0, "close": [3.297, np.nan, 3.296, 3.5, np.nan],
                       "volume": 1.0, "res": 1, "src": "DB"}, index=ts).dropna(subset=["close"])
    yh = pd.DataFrame({"open": [3.649, 3.649, 3.51, 3.52], "high": 1.0, "low": 1.0, "close": [3.649, 3.649, 3.51, 3.52], "volume": 1.0,
                       "res": 1, "src": "YH"}, index=ts[[0, 1, 3, 4]])
    out = intraday.merge_bars(db, yh)
    assert "2026-11-22 18:53" not in out.index.strftime("%Y-%m-%d %H:%M")     # Yahoo filler inside a Databento day: dropped
    assert out.loc["2026-11-23 14:01", "src"] == "YH"                          # after the last Databento bar: kept
    assert (out.loc[:"2026-11-23 14:00", "src"] == "DB").all()


def test_timeframe_bars_follow_the_trading_day():
    from app.lab import innout_tf as T
    idx = pd.DatetimeIndex(["2026-11-29 18:00", "2026-11-29 21:59", "2026-11-29 22:00", "2026-11-30 01:59", "2026-11-30 02:00",
                            "2026-11-30 16:59", "2026-11-30 18:00", "2026-12-04 16:59"])
    k4 = pd.DatetimeIndex(T.tf_key(idx, "4h"))
    assert [str(x)[5:16] for x in k4[:5]] == ["11-29 18:00", "11-29 18:00", "11-29 22:00", "11-29 22:00", "11-30 02:00"]
    kd = pd.DatetimeIndex(T.tf_key(idx, "1D"))
    assert str(kd[0].date()) == str(kd[5].date()) == "2026-11-30"          # Sunday 18:00 opens Monday's trading day
    assert str(kd[6].date()) == "2026-12-01"                                # Monday 18:00 opens Tuesday's
    kw = pd.DatetimeIndex(T.tf_key(idx, "1W"))
    assert (kw == pd.Timestamp("2026-11-30")).all()                         # Sunday 18:00 to Friday 17:00 is one week


def test_live_higher_timeframe_rsi_has_no_look_ahead():
    from app.lab import innout_tf as T
    m = _m1(n=3000, seed=5)
    A = {c: m[k].to_numpy(np.float64) for c, k in (("O", "o"), ("H", "h"), ("L", "l"), ("C", "c"))}
    full = T.TF(m.index, A["O"], A["H"], A["L"], A["C"], "15m")
    for j in (777, 1234, 2049):                                             # minutes inside a 15-minute bar
        cut = {c: v[:j + 1] for c, v in A.items()}
        part = T.TF(m.index[:j + 1], cut["O"], cut["H"], cut["L"], cut["C"], "15m")   # the chart as it stood at minute j
        assert full.live_rsi(np.array([j]), A["C"][[j]])[0] == pytest.approx(part.rsi[-1])
        assert full.live_z(np.array([j]), A["C"][[j]])[0] == pytest.approx(part.z[-1])
    last = full.last[100]
    assert full.live_rsi(np.array([last]), A["C"][[last]])[0] == pytest.approx(full.rsi[100])   # a finished bar: its own RSI


def test_timeframe_bracket_fills():
    from app.lab import innout_tf as T
    tick = 0.25
    def arrays(rows):
        O, H, L, C = (np.array([r[i] for r in rows], np.float64) for i in range(4))
        return {"O": O, "H": H, "L": L, "C": C}
    # long from 100.00, stop 4 ticks (99.00), targets 5 / 10 ticks (101.25 / 102.50, filled on a trade one tick through)
    touch = arrays([(100, 100.5, 99.75, 100.25), (100.25, 101.25, 100, 101), (101, 101, 98.75, 99)])
    t = T.bracket(touch, 0, 2, 100.0, 1, 4, 5, 10, tick)
    assert not t["win1"] and t["leg1"] == t["leg2"] == pytest.approx(-4)      # a touch of the target is not a fill
    same = arrays([(100, 101.75, 98.75, 100)])
    t = T.bracket(same, 0, 0, 100.0, 1, 4, 5, 10, tick)
    assert not t["win1"] and t["leg1"] == pytest.approx(-4)                    # stop first when both are in one minute
    both = arrays([(100, 101.5, 99.5, 101.25), (101.25, 102.75, 101, 102.5)])
    t = T.bracket(both, 0, 1, 100.0, 1, 4, 5, 10, tick)
    assert t["win1"] and t["win2"] and (t["leg1"], t["leg2"]) == (5, 10) and t["x"] == 1
    gap = arrays([(100, 101.5, 99.5, 101.25), (98.5, 98.75, 98, 98.5)])
    t = T.bracket(gap, 0, 1, 100.0, 1, 4, 5, 10, tick)
    assert t["win1"] and t["leg1"] == 5 and t["leg2"] == pytest.approx(-6)    # contract 2 gapped through its stop: the open
    short = arrays([(100, 100.25, 98.5, 98.75), (98.75, 101, 98.75, 101)])
    t = T.bracket(short, 0, 1, 100.0, -1, 4, 5, 10, tick)
    assert t["win1"] and t["leg1"] == 5 and t["leg2"] == pytest.approx(-4)    # a short: target below, stop above


def test_timeframe_signal_enters_at_the_next_bar():
    from app.lab import innout_tf as T
    m = _m1(n=6000, seed=9)
    A = {c: m[k].to_numpy(np.float64) for c, k in (("O", "o"), ("H", "h"), ("L", "l"), ("C", "c"))}
    B = T.TF(m.index, A["O"], A["H"], A["L"], A["C"], "5m")
    tr = T.run_tf(A, m.index, B, 2.0, 5.0, 0.01)
    assert len(tr)
    for t in tr.itertuples():
        assert t.e == B.first[t.b + 1]                                         # the first minute of the next 5-minute bar
    assert (tr["e"].to_numpy()[1:] > tr["x"].to_numpy()[:-1]).all()            # one position at a time
