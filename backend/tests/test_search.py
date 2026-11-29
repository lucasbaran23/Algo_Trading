"""Edge search: stored variants match a fresh re-simulation, and the snooping statistics behave (noise is not an edge)."""
import random

import numpy as np
import pandas as pd

from app.lab import data as D, search as SR


def _synthetic(days=140, seed=11):
    rng = np.random.default_rng(seed)
    idx = [d + pd.Timedelta(hours=h) for d in pd.bdate_range("2026-01-05", periods=days) for h in range(24)]
    px = 2000 * np.exp(np.cumsum(rng.normal(0, 0.003, len(idx))))
    o = np.r_[px[0], px[:-1]]
    return pd.DataFrame({"o": o, "h": np.maximum(o, px) * 1.001, "l": np.minimum(o, px) * 0.999, "c": px, "v": 100.0},
                        index=pd.DatetimeIndex(idx))


def test_variants_match_resimulation(monkeypatch):
    from app.research import hourly as H
    monkeypatch.setattr(H, "load_bars", lambda sym, cache_dir, refresh_s=0: _synthetic())
    monkeypatch.setattr(SR, "SCOPES", {"All six": ["GC"], "Indices": ["ES"], "Commodities": ["GC"]})
    monkeypatch.setattr(SR.CE, "fomc_days", lambda: set())
    g, days = D.build("GC", None)
    res = SR.market_worker(("GC", None, (g, days)))
    bk = SR.Book([res])
    random.seed(2)
    for v in random.sample([v for v in bk.variants if v[2] == "All six"], 40):
        for mi, mode in enumerate(SR.MODES):
            r, side = bk.combine(v, mi)
            tr = SR.trades_for({"GC": (g, days)}, v, "2000", "2100", mode)
            a, b = np.sort(r[np.isfinite(r)]), np.sort([t["R"] for t in tr])
            assert len(a) == len(b) and np.allclose(a, b, atol=1e-4), SR.name(v)
            assert set(np.unique(side[np.isfinite(r)])) <= {-1, 1}
    # entries never use the decision bar's own future: market entries start after the signal bar
    for d in days[25:60]:
        A = tuple(g[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        for ent in ("close", "fade", "retest"):
            s = SR.signal(d, A, "or1", ent, "all", 1)
            if s:
                assert s["start"] >= d.pos[0] + 2


def test_snooping_statistics_on_noise_and_on_a_real_edge():
    rng = np.random.default_rng(5)
    noise = rng.normal(0, 1, (500, 300)).astype(np.float32)
    assert SR.spa_test(noise, B=300)["p_spa_c"] > 0.05            # the best of 300 noise series is not an edge
    edge = noise.copy()
    edge[:, 0] += 0.25                                              # one series with a true daily Sharpe of 0.25
    assert SR.spa_test(edge, B=300)["p_spa_c"] < 0.01
    assert 0.25 < SR.pbo_cscv(noise, S=8)["pbo"] < 0.75             # noise: in-sample winners are random out of sample
    assert SR.pbo_cscv(edge, S=8)["pbo"] < 0.1
    srs = noise.mean(0) / noise.std(0)
    assert SR.deflated_sharpe(noise[:, int(np.argmax(srs))].astype(float), srs)["dsr"] < 0.95
