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


def test_five_minute_variants_match_resimulation_and_one_minute_path(monkeypatch):
    from app.lab import fivemin as F, search5 as S5
    rng = np.random.default_rng(9)
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=k) for d in pd.bdate_range("2026-03-02", periods=110) for k in range(0, 1440)])
    px = 6000 * np.exp(np.cumsum(rng.normal(0, 0.00035, len(idx))))
    o = np.r_[px[0], px[:-1]]
    one = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.25, "l": np.minimum(o, px) - 0.25, "c": px, "v": 50.0}, index=idx)
    five = one.resample("5min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()

    class _MD:
        def __init__(self):
            dd = one["c"].resample("1D").agg(["first", "max", "min", "last"]).dropna()
            dd = pd.concat([pd.DataFrame({"date": pd.bdate_range("2025-09-01", periods=130), "close": 6000.0, "high": 6040.0, "low": 5960.0}),
                            pd.DataFrame({"date": dd.index, "close": dd["last"].to_numpy(), "high": dd["max"].to_numpy(), "low": dd["min"].to_numpy()})])
            self.daily = {"ES": dd.reset_index(drop=True)}
    monkeypatch.setattr(F, "load_5m", lambda md, sym: (five.copy(), "SYNTH"))
    monkeypatch.setattr(S5.CE, "fomc_days", lambda: set())
    monkeypatch.setattr(S5.S, "SCOPES", {"All six": ["ES"], "Indices": ["ES"], "Commodities": ["GC"]})
    g, days, _ = F.build(_MD(), "ES")
    assert days and all("trend" in d.ctx for d in days)
    S5._DATA = {"ES": (g, days)}
    bk = S5.Book5([S5.market_worker("ES")])
    random.seed(4)
    vs = random.sample([v for v in bk.variants if v[2] == "All six"], 30)
    for v in vs:
        for mi, mode in enumerate(S5.MODES):
            r, _ = bk.combine(v, mi)
            tr = S5.trades_for(v, "2000", "2100", mode)
            a, b = np.sort(r[np.isfinite(r)]), np.sort([t["R"] for t in tr])
            assert len(a) == len(b) and np.allclose(a, b, atol=1e-4), bk.name(v)
    # the 1-minute path runs the same orders and gives finite micro R values
    g1 = one[["o", "h", "l", "c"]]
    t1 = S5.trades_for(vs[0], "2000", "2100", one_min={"ES": g1})
    assert all(np.isfinite(t["R"]) for t in t1)


def test_event_study_rules_and_schedule():
    from datetime import date
    from app.lab import events as EVS
    t = EVS.event_times(date(2025, 8, 25), date(2025, 9, 12))
    # Labor Day (Mon 1 Sep 2025) moves the EIA petroleum report from Wednesday to Thursday 11:00
    assert pd.Timestamp("2025-08-27 10:30") in t["eia_crude"] and pd.Timestamp("2025-09-04 11:00") in t["eia_crude"]
    assert pd.Timestamp("2025-09-11 08:30") in t["cpi"] and pd.Timestamp("2025-09-05 08:30") in t["nfp"]
    # synthetic CL minute bars: a release at 10:30 that jumps up and keeps going
    idx = pd.date_range("2025-08-27 09:00", "2025-08-27 15:59", freq="1min")
    px = np.full(len(idx), 70.0)
    k0 = idx.get_loc(pd.Timestamp("2025-08-27 10:30"))
    px[k0:] = 70.0 + np.minimum(np.arange(len(idx) - k0), 60) * 0.02
    o = np.r_[px[0], px[:-1]]
    g = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.01, "l": np.minimum(o, px) - 0.01, "c": px, "v": 100.0}, index=idx)
    T = pd.Timestamp("2025-08-27 10:30")
    c = EVS.event_trades(g, "CL", T, 5, 60, "cont", "ohlc")
    f = EVS.event_trades(g, "CL", T, 5, 60, "fade", "ohlc")
    assert c["side"] == 1 and c["R"] > 0 and f["side"] == -1 and f["R"] < 0
    # the extra event slippage is charged: micro R is below the plain simulator's micro R
    assert c["R"] < (c["gross"] / 10 - 1.5) / (c["risk"] / 10)


def test_timeframe_search_arrays_match_resimulation(monkeypatch):
    from app.lab import fivemin as F, search_tf as T
    rng = np.random.default_rng(12)
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=k) for d in pd.bdate_range("2026-03-02", periods=60) for k in range(0, 1440)])
    px = 6000 * np.exp(np.cumsum(rng.normal(0, 0.0004, len(idx))))
    o = np.r_[px[0], px[:-1]]
    one = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.25, "l": np.minimum(o, px) - 0.25, "c": px, "v": 50.0}, index=idx)

    def load(md, sym, tf=5):
        return one.resample(f"{tf}min", label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna(), "SYNTH"

    class _MD:
        def __init__(self):
            dd = one["c"].resample("1D").agg(["max", "min", "last"]).dropna()
            dd = pd.concat([pd.DataFrame({"date": pd.bdate_range("2025-09-01", periods=130), "close": 6000.0, "high": 6040.0, "low": 5960.0}),
                            pd.DataFrame({"date": dd.index, "close": dd["last"].to_numpy(), "high": dd["max"].to_numpy(), "low": dd["min"].to_numpy()})])
            self.daily = {m: dd.reset_index(drop=True) for m in ("ES", "NQ")}
    monkeypatch.setattr(F, "load_5m", load)
    monkeypatch.setattr(T.CE, "fomc_days", lambda: set())
    monkeypatch.setattr(T.EV, "MARKETS", ["ES"])
    T._MD, T._BUILT = _MD(), {}
    r = T.worker(("ES", 2))
    bk = T.TFBook([r])
    checked = 0
    for k, v in enumerate(r["vars"]):
        ro = bk.combine(v, 0)[0]
        tr = T.trades_for(v, "2000", "2100")
        assert np.allclose(np.sort(ro[np.isfinite(ro)]), np.sort([t["R"] for t in tr]), atol=1e-4), bk.name(v)
        checked += len(tr)
    assert checked > 0


def test_noise_area_momentum_rides_a_trend_day():
    from types import SimpleNamespace
    from app.lab import search_mkt as SM
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=5 * k) for d in pd.bdate_range("2026-03-02", periods=20) for k in range(78)]) + pd.Timedelta(hours=9, minutes=30)
    rng = np.random.default_rng(3)
    px = 6000 + rng.normal(0, 1.0, len(idx)).cumsum() * 0.2
    last = slice(len(idx) - 78, len(idx))
    px[last] = px[len(idx) - 79] + np.linspace(0, 60, 78)                 # final day trends up all session
    o = np.r_[px[0], px[:-1]]
    g = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.25, "l": np.minimum(o, px) - 0.25, "c": px}, index=idx)
    days = []
    for k in range(20):
        pos = np.arange(78 * k, 78 * (k + 1))
        vw = pd.Series(px[pos]).expanding().mean().to_numpy()
        days.append(SimpleNamespace(date=str(idx[pos[0]].date()), pos=pos, ctx={"pdc": px[pos[0] - 1] if k else px[0], "vwap": vw, "atr_d": 20.0}))
    tr = SM.noise_trades(g, days, "ES", mult=1.0, every=30, stop="band_vwap", exit="checkpoint", reentry=False)
    t = [x for x in tr if x["date"] == days[-1].date]
    assert t and t[0]["side"] == 1 and t[0]["R"] > 0 and t[0]["why"] in ("time", "trail")
    assert t[0]["risk"] >= 0.1 * 20.0 * 50 - 1e-6                         # risk unit floor: 10% of the daily range


def test_ml_features_use_no_future_bars(monkeypatch):
    from app.lab import fivemin as F, ml as ML
    rng = np.random.default_rng(21)
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=k) for d in pd.bdate_range("2025-01-06", periods=80) for k in range(0, 1440)])
    px = 6000 * np.exp(np.cumsum(rng.normal(0, 0.0004, len(idx))))

    def frames(p):
        o = np.r_[p[0], p[:-1]]
        one = pd.DataFrame({"o": o, "h": np.maximum(o, p) + 0.25, "l": np.minimum(o, p) - 0.25, "c": p, "v": 50.0 + (np.arange(len(p)) % 7)}, index=idx)
        return one

    class _MD:
        def __init__(self, one):
            dd = one["c"].resample("1D").agg(["max", "min", "last"]).dropna()
            dd = pd.concat([pd.DataFrame({"date": pd.bdate_range("2024-06-03", periods=140), "close": 6000.0, "high": 6040.0, "low": 5960.0}),
                            pd.DataFrame({"date": dd.index, "close": dd["last"].to_numpy(), "high": dd["max"].to_numpy(), "low": dd["min"].to_numpy()})])
            self.daily = {"ES": dd.reset_index(drop=True)}
    monkeypatch.setattr(ML.CE, "fomc_days", lambda: set())

    def feats(one):
        monkeypatch.setattr(F, "load_5m", lambda md, sym, tf=5: (one.resample("5min", label="left", closed="left").agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna(), "SYNTH"))
        g5, days, _ = F.build(_MD(one), "ES")
        return ML.features("ES", g5, days, one)
    a = feats(frames(px))
    last = a["date"].max()
    t_dec = a[(a["date"] == last) & (a["mins"] == 60)]["t_dec"].iloc[0]
    px2 = px.copy()
    px2[idx >= t_dec] *= 1.03                                            # change only what happens after the decision
    b = feats(frames(px2))
    ra = a[(a["date"] == last) & (a["mins"] == 60)][ML.FEATURES].to_numpy(float)
    rb = b[(b["date"] == last) & (b["mins"] == 60)][ML.FEATURES].to_numpy(float)
    assert np.allclose(np.nan_to_num(ra), np.nan_to_num(rb)), [f for f, x, y in zip(ML.FEATURES, ra[0], rb[0]) if not np.isclose(np.nan_to_num(x), np.nan_to_num(y))]
    ya = a[(a["date"] == last) & (a["mins"] == 60)]["y_close"].iloc[0]
    yb = b[(b["date"] == last) & (b["mins"] == 60)]["y_close"].iloc[0]
    assert not np.isclose(ya, yb)                                        # ...while the label does change
