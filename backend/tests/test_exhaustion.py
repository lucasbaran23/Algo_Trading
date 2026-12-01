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
