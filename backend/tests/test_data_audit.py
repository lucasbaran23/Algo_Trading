"""Data audit (app.data.audit), the loader's cleaning step (intraday.clean) and the liquid roll (rolls.liquid)."""
import numpy as np
import pandas as pd
import pytest


def _bars(idx, px=4.5709999, res=1):
    return pd.DataFrame({"open": px, "high": px + 0.001, "low": px - 0.001, "close": px, "volume": 1.0, "res": res},
                        index=pd.DatetimeIndex(idx))


def test_clean_drops_partial_bars_and_halt_prints_and_rounds_to_ticks():
    from app.data import intraday
    # stored stamps are bar closes: 17:00 closes the 16:59 bar (kept); 17:01 and 18:00 open inside the halt (dropped)
    idx = ["2026-12-01 16:59", "2026-12-01 17:00", "2026-12-01 17:01", "2026-12-01 18:00", "2026-12-01 18:01",
           "2026-12-01 20:44:23", "2026-12-04 17:30"]
    out = intraday.clean(_bars(idx), "NG")
    assert [str(x) for x in out.index] == ["2026-12-01 16:59:00", "2026-12-01 17:00:00", "2026-12-01 18:01:00"]
    assert out["open"].iloc[0] == float("4.571") and out["high"].iloc[0] == float("4.572")    # the decimal print, 64-bit
    again = intraday.clean(out, "NG")                                                          # idempotent
    assert np.array_equal(again[["open", "high", "low", "close"]].to_numpy(), out[["open", "high", "low", "close"]].to_numpy())
    five = intraday.clean(_bars(["2026-12-01 10:05", "2026-12-01 10:07"], res=5), "NG")         # 5-minute grid
    assert len(five) == 1


def test_bars_goes_through_clean(monkeypatch):
    from app.data import intraday
    import inspect
    assert "clean(df, symbol)" in inspect.getsource(intraday.bars)


def _periods():
    return [{"d0": "2026-03-01", "d1": "2026-03-12", "s": "1"}, {"d0": "2026-03-12", "d1": "2026-04-30", "s": "2"}]


def _two_contracts():
    """Old contract A (series until Databento's switch 2026-03-12 00:00 UTC = 03-11 20:00 New York) and the next
    contract B 0.100 higher. B trades more than A from session 2026-03-09 on."""
    sessions = pd.bdate_range("2026-03-02", "2026-03-13")
    a_rows, b_rows = [], []
    for d in sessions:
        for k, t in enumerate(pd.date_range(d - pd.Timedelta(hours=6), d + pd.Timedelta(hours=16, minutes=59), freq="1min")):
            px = 3.0 + 0.001 * (k % 7)
            va, vb = (100.0, 10.0) if d < pd.Timestamp("2026-03-09") else (10.0, 100.0)
            a_rows.append((t, px, va))
            b_rows.append((t, px + 0.100, vb))
    A = pd.DataFrame(a_rows, columns=["t", "c", "v"]).set_index("t")
    B = pd.DataFrame(b_rows, columns=["t", "c", "v"]).set_index("t")
    sw = pd.Timestamp("2026-03-11 20:00")                                       # Databento's switch, New York time
    series = pd.concat([A[A.index < sw], B[B.index >= sw]])
    m1 = pd.DataFrame({"o": series["c"], "h": series["c"], "l": series["c"], "c": series["c"], "v": series["v"]})
    nxt = pd.DataFrame({"o": B["c"], "h": B["c"], "l": B["c"], "c": B["c"], "v": B["v"], "inst": "2"})
    nxt = nxt[(nxt.index >= pd.Timestamp("2026-03-04 19:00")) & (nxt.index < sw)]          # the 7-day window
    return m1, nxt


def test_liquid_roll_switches_the_session_after_the_volume_moved(monkeypatch):
    from app.lab import rolls
    monkeypatch.setattr(rolls, "periods", lambda sym, refresh=False: _periods())
    m1, nxt = _two_contracts()
    monkeypatch.setattr(rolls, "read_next", lambda sym: nxt)
    sw = rolls.liquid_switches(m1, "NG", nxt)
    assert len(sw) == 1 and sw[0]["crossed"] == "2026-03-09"
    assert sw[0]["session"] == "2026-03-10" and str(sw[0]["time"]) == "2026-03-09 18:00:00"   # from the next session on
    bars, sw = rolls.liquid(m1, "NG", nxt)
    assert bars.loc["2026-03-09 17:59":"2026-03-09 18:01", "c"].round(3).tolist()[-1] >= 3.1    # B from 18:00 on
    assert bars.loc["2026-03-09 16:59", "c"] < 3.1                                              # A before
    assert sw[0]["spread"] == pytest.approx(0.100)                                              # same-minute spread
    adj, info = rolls.adjusted_liquid(m1, "NG")
    assert info["kind"] == ["liquid"] and info["jump"][0] == pytest.approx(0.100)
    k = adj.index.searchsorted(pd.Timestamp("2026-03-09 18:00"))
    a, b = adj["c"].iloc[k - 1], adj["o"].iloc[k]
    assert abs(b - a) < 0.0075                                                                  # no spread-sized jump left
    assert np.allclose(adj.loc["2026-03-10":, "c"], bars.loc["2026-03-10":, "c"])               # latest contract unchanged


def test_without_next_contract_bars_research_matches_databento_adjustment(monkeypatch):
    from app.lab import rolls
    monkeypatch.setattr(rolls, "periods", lambda sym, refresh=False: _periods())
    monkeypatch.setattr(rolls, "read_next", lambda sym: None)
    m1, _ = _two_contracts()
    a, _ = rolls.adjusted(m1, "NG")
    b, info = rolls.adjusted_liquid(m1, "NG")
    assert info["kind"] == ["databento"]
    assert np.allclose(a[["o", "h", "l", "c"]].to_numpy(), b[["o", "h", "l", "c"]].to_numpy())


def test_lag_sessions_find_the_expiring_contract(monkeypatch):
    from app.lab import rolls
    days = pd.bdate_range("2026-01-05", "2026-03-13")
    monkeypatch.setattr(rolls, "periods", lambda sym, refresh=False: [{"d0": "2026-01-01", "d1": "2026-03-12", "s": "1"},
                                                                      {"d0": "2026-03-12", "d1": "2026-04-30", "s": "2"}])
    monkeypatch.setattr(rolls, "read_next", lambda sym: None)
    rows = []
    for d in days:
        v = 10.0 if pd.Timestamp("2026-03-09") <= d <= pd.Timestamp("2026-03-11") else 100.0
        for t in pd.date_range(d + pd.Timedelta(hours=9, minutes=30), periods=60, freq="1min"):
            rows.append((t, v))
    m1 = pd.DataFrame(rows, columns=["t", "v"]).set_index("t")
    m1["o"] = m1["h"] = m1["l"] = m1["c"] = 3.0
    lag = rolls.lag_sessions(m1, "NG")
    assert [str(d.date()) for d in lag] == ["2026-03-09", "2026-03-10", "2026-03-11"]


def test_clock_check_finds_the_volume_jump_minute():
    from app.data import audit
    days = pd.bdate_range("2025-01-06", "2025-08-29")
    rows = []
    for d in days:
        for t in pd.date_range(d + pd.Timedelta(hours=9, minutes=10), d + pd.Timedelta(hours=9, minutes=50), freq="1min"):
            rows.append((t, 50.0 if t.hour * 60 + t.minute >= 570 else 5.0))
    g = pd.DataFrame(rows, columns=["t", "v"]).set_index("t")
    r = audit._offsets(g, 9 * 60 + 30, None)
    assert r["winter_time"]["mode_offset"] == 0 and r["summer_time"]["mode_offset"] == 0
    g2 = g.copy()
    g2.index = g2.index + pd.Timedelta(minutes=1)                         # a one-minute stamp error is caught
    assert audit._offsets(g2, 9 * 60 + 30, None)["all"]["mode_offset"] == 1


def test_excluded_sessions_flag_gaps_and_thin_days(monkeypatch):
    from app.data import audit
    from app.lab import rolls
    monkeypatch.setattr(rolls, "lag_sessions", lambda m1, sym: [])
    rows = []
    for d in pd.bdate_range("2026-02-02", "2026-02-13"):
        ts = pd.date_range(d + pd.Timedelta(hours=9, minutes=30), periods=390, freq="1min")
        if d == pd.Timestamp("2026-02-04"):
            ts = ts[(ts < d + pd.Timedelta(hours=11)) | (ts >= d + pd.Timedelta(hours=12))]     # a 60-minute hole
        if d == pd.Timestamp("2026-02-10"):
            ts = ts[:150]                                                                    # a half day
        rows += [(t, 1.0) for t in ts]
    m1 = pd.DataFrame(rows, columns=["t", "v"]).set_index("t")
    m1["o"] = m1["h"] = m1["l"] = m1["c"] = 1.0
    ex = audit.excluded_sessions(m1, "ES")
    assert [str(d.date()) for d in ex["gap"]] == ["2026-02-04"] and [str(d.date()) for d in ex["thin"]] == ["2026-02-10"]
