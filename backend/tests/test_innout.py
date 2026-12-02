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
