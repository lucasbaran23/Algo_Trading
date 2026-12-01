"""Exhaustion-reversal study (app/lab/exhaustion.py): signals use only closed bars, and a flush on climax volume fires."""
import numpy as np
import pandas as pd

from app.lab import exhaustion as X


def _m1(n=3000, seed=2):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-03-03 00:00", periods=n, freq="1min")
    px = 3.5 + np.cumsum(rng.normal(0, 0.001, n))
    o = np.r_[px[0], px[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.0005, "l": np.minimum(o, px) - 0.0005, "c": px,
                         "v": rng.integers(80, 160, n).astype(float)}, index=idx)


def test_signals_ignore_later_bars():
    m = _m1()
    base = X.signals(X.prepare(m, "NG"), X.RULE)
    cut = m.index[1500]
    m2 = m.copy()
    later = m2.index > cut
    m2.loc[later, ["o", "h", "l", "c"]] *= 1.2
    m2.loc[later, "v"] *= 10
    again = X.signals(X.prepare(m2, "NG"), X.RULE)
    assert (base[base.index <= cut] == again[again.index <= cut]).all()


def test_flush_on_climax_volume_fires_long():
    m = _m1()
    t = m.index.get_loc(pd.Timestamp("2025-03-03 09:00"))        # in the window (15 min before NG's 09:00 open onwards)
    drop = np.linspace(0, 0.06, 60)
    for k, col in enumerate(("o", "h", "l", "c")):
        m.iloc[t - 59:t + 1, m.columns.get_loc(col)] -= drop
    m.iloc[t, m.columns.get_loc("v")] = 2000.0
    s = X.signals(X.prepare(m, "NG"), X.RULE)
    assert s.loc[pd.Timestamp("2025-03-03 09:00")] == 1


def test_topdown_decisions_use_only_completed_bars():
    from app.lab import topdown as TD
    rng = np.random.default_rng(5)
    idx = pd.date_range("2025-01-05 18:00", periods=60 * 24 * 40, freq="1min")
    idx = idx[(idx.dayofweek < 5) | ((idx.dayofweek == 6) & (idx.hour >= 18))]
    px = 3.0 + np.cumsum(rng.normal(0, 0.002, len(idx)))
    o = np.r_[px[0], px[:-1]]
    m = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.001, "l": np.minimum(o, px) - 0.001, "c": px,
                      "v": rng.integers(50, 150, len(idx)).astype(float)}, index=idx)
    cut = idx[len(idx) * 3 // 4]
    m2 = m.copy()
    later = m2.index >= cut
    m2.loc[later, ["o", "h", "l", "c"]] *= 0.7                        # a crash that starts at `cut`
    a, b = TD.decisions(m, "NG"), TD.decisions(m2, "NG")
    a, b = a[a.index <= cut], b[b.index <= cut]
    cols = ["c5", "rsi5", "m15_rsi", "h4_c", "h4_ema50", "d_c", "d_ema50", "div1_5m", "div-1_15m"]
    pd.testing.assert_frame_equal(a[cols], b[cols])
    assert (TD.signals(a, TD.RULE) == TD.signals(b, TD.RULE)).all()


def test_early_divergence_uses_only_what_was_visible():
    from app.lab import topdown_early as TE
    rng = np.random.default_rng(9)
    idx = pd.date_range("2025-01-05 18:00", periods=60 * 24 * 40, freq="1min")
    idx = idx[(idx.dayofweek < 5) | ((idx.dayofweek == 6) & (idx.hour >= 18))]
    px = 3.0 + np.cumsum(rng.normal(0, 0.002, len(idx)))
    o = np.r_[px[0], px[:-1]]
    m = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.001, "l": np.minimum(o, px) - 0.001, "c": px,
                      "v": rng.integers(50, 150, len(idx)).astype(float)}, index=idx)
    cut = idx[len(idx) * 3 // 4]
    m2 = m.copy()
    m2.loc[m2.index >= cut, ["o", "h", "l", "c"]] *= 1.3
    a, b = TE.decisions(m, "NG"), TE.decisions(m2, "NG")
    a, b = a[a.index <= cut], b[b.index <= cut]
    cols = ["form_bull_1h", "form_bear_1h", "form_bull_5m", "form_bear_5m", "conf_1_1h", "conf_-1_1h", "ext_low_1h", "h1_ema50_prev"]
    pd.testing.assert_frame_equal(a[cols], b[cols])
    assert a["form_bull_1h"].any() and a["form_bear_5m"].any()           # the synthetic walk does produce divergences
