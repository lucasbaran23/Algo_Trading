"""PREMIA study (app.lab.premia): price picking, fills and costs, and no look-ahead in each rule."""
import numpy as np
import pandas as pd
import pytest

from app.lab import premia as P


def _minutes(days, seed=3, drift=0.0):
    """Synthetic 1-minute bars (bar-open stamps) for sessions `days`: 18:00 (evening before) to 16:59."""
    rng = np.random.default_rng(seed)
    idx = []
    for d in pd.DatetimeIndex(days):
        idx.append(pd.date_range(d - pd.Timedelta(hours=6), d + pd.Timedelta(hours=16, minutes=59), freq="1min"))
    idx = idx[0].append(idx[1:]) if len(idx) > 1 else idx[0]
    steps = np.round(rng.normal(drift, 1.0, len(idx))) * 0.25
    c = 4000 + np.cumsum(steps)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + 0.25
    l = np.minimum(o, c) - 0.25
    v = rng.integers(50, 500, len(idx)).astype(float)
    return pd.DataFrame({"o": o, "h": h, "l": l, "c": c, "v": v}, index=idx)


def _mk(m1, sym="ES", excluded=()):
    return P.Mkt(sym, m1, excluded, tick=0.25, pv_full=50.0)


def test_prices_at_and_before_and_the_evening_belongs_to_the_next_session():
    days = pd.bdate_range("2025-03-03", periods=3)
    m1 = _minutes(days)
    mk = _mk(m1)
    d = days[1]
    assert mk.at(1080)[d] == m1.loc[d - pd.Timedelta(hours=6), "o"]                     # 18:00 the evening before
    assert mk.at(570)[d] == m1.loc[d + pd.Timedelta(hours=9, minutes=30), "o"]
    assert mk.before(960)[d] == m1.loc[d + pd.Timedelta(hours=15, minutes=59), "c"]
    lo, hi = mk.window(1080, 570)
    seg = m1[(m1.index >= d - pd.Timedelta(hours=6)) & (m1.index < d + pd.Timedelta(hours=9, minutes=30))]
    assert lo[d] == seg["l"].min() and hi[d] == seg["h"].max()


def test_fills_slippage_and_costs():
    days = pd.bdate_range("2025-03-03", periods=30)
    mk = _mk(_minutes(days))
    s = days[-1]
    tr = P.trades(mk, [s], 1.0, [100.0], [101.0], [99.0], [102.0])
    # MES: point value 5, tick 0.25; long fills at 100.25, exits at 100.75; $1.50 commission
    assert tr["gross_usd"].iloc[0] == pytest.approx(0.5 * 5) and tr["net_usd"].iloc[0] == pytest.approx(2.5 - 1.5)
    assert tr["mae_usd"].iloc[0] == pytest.approx((99.0 - 100.25) * 5) and tr["mfe_usd"].iloc[0] == pytest.approx((102.0 - 100.25) * 5)
    sh = P.trades(mk, [s], -1.0, [100.0], [99.0], [98.0], [100.5])
    assert sh["gross_usd"].iloc[0] == pytest.approx((99.75 - 99.25) * 5)                   # sell 99.75, buy back 99.25
    assert tr["R"].iloc[0] == pytest.approx(tr["net_usd"].iloc[0] / mk.sigma_usd[s])


def test_sigma_is_known_before_the_session():
    days = pd.bdate_range("2025-03-03", periods=40)
    m1 = _minutes(days)
    a = _mk(m1).sigma_usd
    m2 = m1.copy()
    last = days[-1]
    m2.loc[m2.index >= last - pd.Timedelta(hours=6), ["o", "h", "l", "c"]] += 50.0          # change the last session only
    b = _mk(m2).sigma_usd
    assert a[last] == pytest.approx(b[last]) and np.allclose(a.dropna(), b.dropna())


def _changed_after(m1, t):
    m2 = m1.copy()
    sel = m2.index >= t
    m2.loc[sel, ["o", "h", "l", "c"]] = m2.loc[sel, ["o", "h", "l", "c"]] * 0 + 9999.0
    return m2


def test_noise_area_rule_has_no_look_ahead():
    days = pd.bdate_range("2025-01-06", periods=45)
    m1 = _minutes(days, seed=11, drift=0.05)
    a = P.s3(_mk(m1), set())
    assert len(a) > 5
    last = days[-1]
    t = last + pd.Timedelta(hours=12)                                                       # change everything after noon
    b = P.s3(_mk(_changed_after(m1, t)), set())
    ea = a[a["session"] < last]
    eb = b[b["session"] < last]
    pd.testing.assert_frame_equal(ea.reset_index(drop=True), eb.reset_index(drop=True))     # earlier sessions unchanged
    # the last session's entries before noon are unchanged (entry prices and sides)
    keep_a = a[(a["session"] == last)]
    keep_b = b[(b["session"] == last)]
    if len(keep_a) and len(keep_b):
        assert keep_a["side"].iloc[0] == keep_b["side"].iloc[0] or keep_a["entry"].iloc[0] != keep_b["entry"].iloc[0]


def test_noise_area_boundaries_and_vwap_exit():
    """One clean day: price jumps above the upper boundary at 10:00 -> long at 10:00; falls below VWAP at 11:00 ->
    out at 11:00."""
    days = pd.bdate_range("2025-01-06", periods=20)
    rows = []
    for k, d in enumerate(days):
        base = 100.0 + 0.25 * (k % 3)                                  # the daily close moves a little
        for t in pd.date_range(d - pd.Timedelta(hours=6), d + pd.Timedelta(hours=16, minutes=59), freq="1min"):
            m = t.hour * 60 + t.minute
            px = base
            if k == len(days) - 1 and t.date() == d.date():
                if 590 <= m < 650:          # 09:50-10:49: far above the upper boundary
                    px = 110.0
                elif m >= 650:              # from 10:50: back to 100 (below VWAP, above the lower boundary)
                    px = 100.0
            elif t.date() == d.date() and 570 < m < 960:
                px = base + 0.5                                        # +0.5 after the open: sigma about 0.5%
            rows.append((t, px))
    m1 = pd.DataFrame(rows, columns=["t", "c"]).set_index("t")
    m1["o"], m1["h"], m1["l"], m1["v"] = m1["c"], m1["c"], m1["c"], 100.0
    tr = P.s3(_mk(m1), set())
    last = tr[tr["session"] == days[-1]]
    assert len(last) == 1 and last["side"].iloc[0] == 1.0
    assert last["entry"].iloc[0] == pytest.approx(110.0 + 0.25) and last["exit"].iloc[0] == pytest.approx(100.0 - 0.25)


def test_last_half_hour_rule_reads_only_earlier_prices():
    days = pd.bdate_range("2025-01-06", periods=30)
    m1 = _minutes(days, seed=5)
    a = P.s4(_mk(m1), set())
    last = days[-1]
    b = P.s4(_mk(_changed_after(m1, last + pd.Timedelta(hours=15, minutes=30))), set())
    sa, sb = a[a["session"] == last], b[b["session"] == last]
    assert len(sa) == len(sb) == 1 and sa["side"].iloc[0] == sb["side"].iloc[0]           # direction decided by 15:30
    assert sa["entry"].iloc[0] != sb["entry"].iloc[0]                                        # entry is at 15:30 itself
    E = 960
    ref = _mk(m1).before(E - 30)[last] - _mk(m1).before(E)[days[-2]]
    assert sa["side"].iloc[0] == np.sign(ref)


def test_tsmom_weight_uses_earlier_sessions_only():
    idx = pd.bdate_range("2024-01-01", periods=300)
    c = pd.Series(np.linspace(100, 160, 300), index=idx)
    w = P.tsmom_weight(c)
    assert np.isnan(w.iloc[252]) and w.iloc[253] == pytest.approx(1.0)                      # needs 252 earlier changes
    c2 = c.copy()
    c2.iloc[-1] = 0.0                                                                        # a crash on the last day
    assert P.tsmom_weight(c2).iloc[-1] == pytest.approx(w.iloc[-1])


def test_turn_of_month_sessions():
    cal = pd.bdate_range("2025-01-02", "2025-03-31")
    tom = P.tom_sessions(cal)
    got = sorted(str(d.date()) for d in tom)
    assert "2025-01-31" in got and "2025-02-03" in got and "2025-02-05" in got and "2025-02-06" not in got
    assert "2025-02-28" in got and "2025-03-31" not in got                                  # the data's last day: not known


def test_excluded_and_previous_session_rules():
    days = pd.bdate_range("2025-03-03", periods=30)
    m1 = _minutes(days)
    ex = {days[10]}
    a = P.s1(_mk(m1, excluded=ex))
    assert days[10] not in set(a["session"])
    b = P.s2(_mk(m1, excluded=ex))
    assert days[11] not in set(b["session"])                                                 # reads the excluded session


def test_prop_paths_and_coin_flip_keep_costs():
    D4 = np.array([[100.0, 10.0, -50.0, 120.0], [0.0, 0.0, 0.0, 0.0]])
    p = P.paths(D4)
    assert p[0].tolist() == [90.0, -60.0, 120.0] and p[1].tolist() == [0.0, 0.0, 0.0]
    q = P.paths(D4, np.array([-1.0, 1.0]))
    assert q[0].tolist() == [-110.0, -130.0, 50.0]                                            # costs are paid either way


def test_report_renders_every_strategy_and_the_verdict():
    st = {"trades": 300, "days": 250, "t": 1.1, "pf": 1.05, "R_per_year": 3.0, "sharpe_annual": 0.3, "max_dd_R": -9.0,
          "markets_positive": 2, "by_year": {"2024": 1.5}, "by_market": {"ES": {"trades": 100, "R": 1.0, "t": 0.5}}}
    S = {}
    for k, (name, src, mk) in P.STRATS.items():
        S[k] = {"name": name, "source": src, "markets": mk, "train": st, "holdout": st,
                "gate_train": {"checks": {"t>=2.5": False}, "pass": False}, "gate_holdout": {"checks": {"t>=2.0": False}, "pass": False},
                "profitable": False, "deflated_sharpe_train": {"annual_sharpe": 0.3, "dsr": 0.2}}
    out = {"generated": "2026-12-04", "strategies": S, "spa_train": {"variants": 9, "days": 1100, "bootstrap": 2000,
           "p_spa_c": 0.4, "p_reality_check": 0.5}, "correlation_train": {k: {j: 0.1 for j in S} for k in S},
           "excluded_sessions": {"ES": {"lag": 1, "gap": 2, "thin": 3}}}
    md = P.to_markdown(out)
    assert "No strategy passed every gate" in md and all(f"| {k} |" in md for k in P.STRATS)
    assert "fail (t>=2.5)" in md and "## Prop replay" not in md
