"""5-minute lab: order-flow proxy, causal indicators and valid orders from every package (offline, synthetic bars)."""
import numpy as np
import pandas as pd
import pytest

from app.lab import fivemin as F


def _bars(days=30, seed=5):
    rng = np.random.default_rng(seed)
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=5 * k) for d in pd.bdate_range("2026-09-01", periods=days) for k in range(288)])
    px = 6000 * np.exp(np.cumsum(rng.normal(0, 0.0008, len(idx))))
    o = np.r_[px[0], px[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.5, "l": np.minimum(o, px) - 0.5, "c": px,
                         "v": rng.integers(50, 500, len(idx)).astype(float)}, index=idx)


def test_norm_cdf_and_bvc_sign():
    assert F.norm_cdf(np.array([0.0]))[0] == pytest.approx(0.5)
    assert F.norm_cdf(np.array([1.96]))[0] == pytest.approx(0.975, abs=1e-3)
    g = F.indicators(_bars(5))
    up = g["c"].diff() > 0
    assert (g.loc[up, "delta"].iloc[200:] >= 0).mean() > 0.95        # rising bars are classified mostly as buying


def test_indicators_are_causal():
    g = _bars(8)
    a = F.indicators(g)
    g2 = g.copy()
    g2.iloc[-300:, :4] *= 1.5                                         # change only the future
    b = F.indicators(g2)
    k = len(g) - 301
    for col in ("rsi14", "ema20", "ema50", "delta", "sig1"):
        assert np.allclose(a[col].iloc[:k].fillna(0), b[col].iloc[:k].fillna(0)), col


class _MD:
    def __init__(self, bars):
        self.bars = bars
        d = bars["c"].resample("1D").last().dropna()
        self.daily = {"ES": pd.DataFrame({"date": d.index, "close": d.to_numpy()})}


def test_packages_place_valid_orders(monkeypatch):
    bars = _bars(30)
    monkeypatch.setattr(F, "load_5m", lambda md, sym: (bars, "SYNTH"))
    g, days, _ = F.build(_MD(bars), "ES")
    assert days and all(len(d.ctx["vwap"]) == len(d.pos) for d in days)
    for fam, fn in F.FUNCS.items():
        for p in F.GRIDS[fam][:4]:
            for d, od in fn(g, days, 0.25, **p):
                assert d.pos[0] <= od.start <= d.pos[-1] and od.end == d.pos[-1]
                ref = od.level if od.kind != "market" else g["o"].iloc[od.start]
                assert (ref - od.stop) * od.side > 0, fam


def test_flow_from_trades_csv_aggregates_aggressor_volume():
    from app.data import databento
    text = ("ts_event,price,size,side\n"
            "2026-10-01T13:30:05Z,6000,3,B\n2026-10-01T13:30:40Z,6000.25,2,A\n"
            "2026-10-01T13:30:59Z,6000,5,N\n2026-10-01T13:31:10Z,6000.5,4,B\n")
    f = databento.flow_from_trades_csv(text)
    # 13:30 UTC = 09:30 New York; bars carry close stamps like the bar store
    assert list(f.index) == [pd.Timestamp("2026-10-01 09:31"), pd.Timestamp("2026-10-01 09:32")]
    assert f["buy"].tolist() == [3, 4] and f["sell"].tolist() == [2, 0]            # 'N' (unknown) is ignored


def test_true_order_flow_replaces_bvc_estimate():
    g = _bars(3)
    g["buy"], g["sell"] = 100.0, 40.0
    g.iloc[:10, g.columns.get_loc("buy")] = np.nan                                   # missing flow -> BVC estimate kept
    a = F.indicators(g)
    assert (a["delta"].iloc[10:] == 60.0).all()
    assert not np.allclose(a["delta"].iloc[1:10], 60.0)


def test_imom30_and_round_levels(monkeypatch):
    bars = _bars(30)
    monkeypatch.setattr(F, "load_5m", lambda md, sym: (bars, "SYNTH"))
    g, days, _ = F.build(_MD(bars), "ES")
    orders = F.imom30(g, days, 0.25)
    assert orders
    c = g["c"].to_numpy()
    for d, od in orders:
        r1 = c[d.pos[5]] / d.ctx["pdc"] - 1
        assert od.kind == "market" and od.start == d.pos[-6] and od.side == (1 if r1 > 0 else -1)
    for p in F.GRIDS["micro_fakeout"]:
        if p["level"] != "round":
            continue
        for d, od in F.micro_fakeout(g, days, 0.25, **p):
            ref = od.level if od.kind != "market" else g["o"].iloc[od.start]
            assert (ref - od.stop) * od.side > 0
    for p in F.GRIDS["spike_flow"]:
        if p["hv"]:
            for d, od in F.spike_flow(g, days, 0.25, **p):
                assert d.ctx["vol_pct"] >= p["hv"]
