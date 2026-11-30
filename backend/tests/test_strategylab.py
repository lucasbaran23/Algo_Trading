"""Signal Lab: two-target fills, no look-ahead in the templates, parameter validation, gap statistics, API."""
import numpy as np
import pandas as pd
import pytest

from app.strategylab import data as D, engine as E, templates as TP


def _arr(rows):
    a = np.array(rows, float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def _od(side=1, kind="market", price=100.0, stop=99.0, tp1=101.0, tp2=102.0):
    return {"side": side, "kind": kind, "price": price, "stop": stop, "tp1": tp1, "tp2": tp2}


def test_two_target_fill_math():
    # long at 100, stop 99, TP1 101, TP2 102; price walks up through both
    A = _arr([(100, 100.2, 99.9, 100.1), (100.1, 101.2, 100.0, 101.1), (101.1, 102.3, 101.0, 102.2)])
    t = E.sim2(A, _od(), 0, 0, 2, 0.25, 50, 0.0, 50, True)
    slip_r = 0.25 * 50 / (1 * 50)                                  # one tick per slipped fill, in R
    assert t["tp1_hit"] and t["tp2_hit"] and t["R"] == pytest.approx(0.5 * (1 - slip_r) + 0.5 * (2 - slip_r))
    # TP1 then back to the entry: the rest leaves at break-even
    A = _arr([(100, 100.2, 99.9, 100.1), (100.1, 101.2, 100.0, 101.1), (101.1, 101.1, 99.5, 99.6)])
    t = E.sim2(A, _od(), 0, 0, 2, 0.25, 50, 0.0, 50, True)
    assert t["tp1_hit"] and not t["tp2_hit"] and t["R"] == pytest.approx(0.5 * (1 - slip_r) + 0.5 * (0 - 2 * slip_r))
    # gap through the stop fills at the open (worse than the stop)
    A = _arr([(100, 100.2, 99.9, 100.1), (98.5, 98.7, 98.2, 98.4)])
    t = E.sim2(A, _od(), 0, 0, 1, 0.25, 50, 0.0, 50, True)
    assert t["stopped_first"] and t["R"] < -1.5
    # a buy limit needs a trade one tick through the price
    A = _arr([(100.5, 100.6, 100.0, 100.4), (100.4, 100.5, 99.75, 100.2)])
    t = E.sim2(A, _od(kind="limit", price=100.0, stop=99.0, tp1=101.0, tp2=None), 0, 1, 1, 0.25, 50, 0.0, 100, True)
    assert t is not None and t["e_bar"] == 1 and t["entry"] == 100.0
    # fees are charged per contract in R
    A = _arr([(100, 100.2, 99.9, 100.1), (100.1, 101.2, 100.0, 101.1)])
    t0 = E.sim2(A, _od(tp2=None), 0, 0, 1, 0.25, 5, 0.0, 100, True)
    t1 = E.sim2(A, _od(tp2=None), 0, 0, 1, 0.25, 5, 1.5, 100, True)
    assert t0["R"] - t1["R"] == pytest.approx(1.5 / 5)


def _market(days=140, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.DatetimeIndex([d + pd.Timedelta(minutes=k) for d in pd.bdate_range("2025-01-06", periods=days) for k in range(0, 1440, 1)])
    px = 5000 * np.exp(np.cumsum(rng.normal(0, 0.00035, len(idx))))
    o = np.r_[px[0], px[:-1]]
    m1 = pd.DataFrame({"o": o, "h": np.maximum(o, px) + 0.25, "l": np.minimum(o, px) - 0.25, "c": px,
                       "v": rng.integers(50, 300, len(idx)).astype(float)}, index=idx)
    return D.Market("ES", m1, D.session_table("ES", m1), "TEST")


def test_templates_use_no_future_bars():
    mk = _market()
    for name in TP.TEMPLATES:
        p, f = TP.clean_params(name, {}), TP.clean_filters({})
        tf = TP.TEMPLATES[name]["tf"]
        base = E.generate(mk, name, tf, p, f)
        for day, od in base[:15]:
            mk2 = D.Market("ES", mk.m1.copy(), mk.days, "TEST")
            later = mk2.m1.index > od["t_start"]                        # the decision instant itself (e.g. the open) is known
            mk2.m1.loc[later, ["o", "h", "l", "c"]] *= 1.05            # change only what happens after the decision
            again = [o for d, o in E.generate(mk2, name, tf, p, f, days=[day]) if o["side"] == od["side"] and o.get("group") == od.get("group")]
            assert again, (name, day)
            assert again[0]["price"] == pytest.approx(od["price"]) and again[0]["stop"] == pytest.approx(od["stop"]), (name, day)


def test_run_reports_honest_structure_and_validation():
    mk = _market()
    r = E.run(None, "ES", "orb", 5, {"tp1_r": 1.0, "tp2_r": 2.0}, {}, mk=mk, with_today=False)
    s = r["summary"]
    assert s["n"] > 50 and s["p_tp1_ci"][0] <= s["p_tp1"] <= s["p_tp1_ci"][1]
    assert r["badge"]["level"] in ("none", "weak", "promising", "strong", "insufficient")
    assert r["contract"]["name"] == "MES" and r["prop"]["available"] in (True, False)
    with pytest.raises(ValueError):
        TP.clean_params("orb", {"tp1_r": 99})
    with pytest.raises(ValueError):
        TP.clean_params("orb", {"stop_mode": "nonsense"})
    assert TP.clean_params("gap_fill", {"min_gap": "0.5", "unknown": 3})["min_gap"] == 0.5


def test_gap_statistics_count_fills():
    mk = _market(days=90)
    g = E.gap_stats(mk)
    assert g["sessions"] > 50 and sum(r["n"] for r in g["table"]) == g["sessions"]
    for r in g["table"]:
        assert r["by_1030"]["pct"] <= r["by_1200"]["pct"] <= r["by_close"]["pct"]


def test_lab_api_requires_real_data_and_validates():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        sc = c.get("/api/lab/schema").json()
        assert set(sc["templates"]) == set(TP.TEMPLATES) and sc["filters"]
        r = c.post("/api/lab/backtest", json={"market": "ES", "strategy": "orb"})
        assert r.status_code in (409, 200)                         # simulated data mode: the lab refuses fake history
        assert c.post("/api/lab/backtest", json={"market": "ES", "strategy": "nope"}).status_code == 400


def test_cost_modes_order_and_breakdown():
    mk = _market()
    p, f = TP.clean_params("orb", {}), TP.clean_filters({})
    orders = E.generate(mk, "orb", 5, p, f)
    r = {c: E.stats(E.simulate(mk, orders, p, costs=c))["avg_r"] for c in ("none", "slippage_only", "mini", "micro")}
    assert r["none"] > r["slippage_only"] > r["mini"] > r["micro"]           # each cost layer lowers the average trade
    out = E.run(None, "ES", "orb", 5, {}, {}, mk=mk, with_today=False)["costs"]
    assert out["cost_per_trade_r"] > 0 and out["gross"]["avg_r"] > out["net"]["avg_r"] and "MES" in out["assumed"]


def test_runner_exits_and_points_target():
    # long at the open of bar 0 (100), stop 99, TP1 101; slippage 1 tick = 0.25R on the market entry and on stop/time exits
    up = [(100, 100.2, 99.9, 100.1), (100.1, 101.2, 100.0, 101.1), (101.1, 103.0, 101.0, 102.9)]
    A = _arr(up)
    tgt = E.sim2(A, _od(), 0, 0, 2, 0.25, 50, 0.0, 50, True)
    run = E.sim2(A, _od(), 0, 0, 2, 0.25, 50, 0.0, 50, True, runner="close")
    assert tgt["R"] == pytest.approx(0.5 * 0.75 + 0.5 * 1.75)                   # TP2 at 102
    assert run["R"] == pytest.approx(0.5 * 0.75 + 0.5 * (2.9 - 0.5)) and not run["tp2_hit"] and run["exit"] == "time"
    # trailing 1R: after TP1 (bar 1, high 101.2) the stop moves to 100.2 at that bar's close; bar 2 makes 102.5 and dips to
    # 100.9 in the same minute: the stop only moves at the close (to 101.5), so bar 3 opening at 101.0 exits there
    A = _arr([up[0], up[1], (101.1, 102.5, 100.9, 101.0), (101.0, 101.2, 100.5, 100.6), (100.6, 100.7, 100.4, 100.5)])
    t = E.sim2(A, _od(), 0, 0, 4, 0.25, 50, 0.0, 50, True, runner="trail", trail_r=1.0)
    assert t["exit"] == "stop" and t["x_bar"] == 3 and t["R"] == pytest.approx(0.5 * 0.75 + 0.5 * (1.0 - 0.5))
    # the trailing stop never loosens and never goes below break-even
    A = _arr([up[0], up[1], (101.1, 101.15, 99.0, 99.2)])
    t = E.sim2(A, _od(), 0, 0, 2, 0.25, 50, 0.0, 50, True, runner="trail", trail_r=3.0)
    assert t["exit"] == "stop" and t["R"] == pytest.approx(0.5 * 0.75 + 0.5 * (0.0 - 0.5))
    # TP1 in points is measured from the actual fill
    A = _arr([(100, 100.6, 99.9, 100.5), (100.5, 100.6, 100.4, 100.5)])
    t = E.sim2(A, _od(tp1=105.0), 0, 0, 1, 0.25, 50, 0.0, 50, True, runner="close", tp1_pts=0.5)
    assert t["tp1_hit"]
    p = TP.clean_params("orb", {"tp1_pts": 10, "runner": "trail", "trail_r": 1.5})
    assert p["runner"] == "trail" and p["tp1_pts"] == 10
    with pytest.raises(ValueError):
        TP.clean_params("orb", {"runner": "moon"})
    od = {"side": 1, "price": 100.0, "tp1": 101.0, "tp2": 102.0}
    E._apply_exits(od, p)
    assert od["tp1"] == 110.0 and od["tp2"] is None


def test_optimiser_tries_runner_styles():
    mk = _market(days=90)
    o = E.optimise(None, "ES", "orb", 5, {}, {}, mk=mk)
    assert o["combos_tested"] == 3 * 3 * 4                              # stop x TP1 x (one target, TP2 2R, trail 1R, to close)
    assert o["your_setting"] is not None and o["your_setting"]["params"]["runner"] == "target"
    assert {r["params"]["runner"] for r in o["table"]} <= {"target", "trail", "close"}


def test_portfolio_picks_members_from_earlier_years_only(monkeypatch):
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2019-10-01", "2024-06-28")]
    A = [{"d": d, "R": 0.2, "Rg": 0.3, "usd": 50.0, "t": d + " 10:00"} for d in days]                       # always positive
    B = [{"d": d, "R": -0.1 if d < "2022-01-01" else 1.0, "Rg": 0.0, "usd": 50.0, "t": d + " 11:00"} for d in days]  # good from 2022
    C = [{"d": d, "R": -0.2, "Rg": -0.1, "usd": 50.0, "t": d + " 12:00"} for d in days]                      # always negative
    monkeypatch.setattr(E, "_TRADES", {("ES", "orb"): A, ("NQ", "orb"): B, ("GC", "gap_fill"): C})
    monkeypatch.setattr(E, "_REGIME", {m: {d: "normal" for d in days} for m in ("ES", "NQ", "GC")})
    monkeypatch.setattr(E, "basket", lambda md, refresh=False: {"status": "ready", "items": [], "done": 3, "total": 3, "built": 1.0})
    r = E.portfolio(None, "wf_positive")
    yr = {y["year"]: y for y in r["by_year"]}
    assert yr["2021"]["members"] == 1 and yr["2022"]["members"] == 1      # B's good 2022 is not known in 2022
    assert yr["2023"]["members"] == 2 and yr["2022"]["avg_r"] == pytest.approx(0.2)
    assert {(m["market"], m["strategy"]) for m in r["current"]} == {("ES", "orb"), ("NQ", "orb")}
    assert r["oos_from"] >= "2021-01-01" and r["summary"]["n"] == sum(y["n"] for y in r["by_year"])
    assert r["corr"]["strategies"] >= 1 and [c["contracts"] for c in r["prop"]["contracts"]] == [1, 2, 3, 4, 5]
    c = E.portfolio(None, "custom", ["GC:gap_fill"])
    assert c["summary"]["avg_r"] == pytest.approx(-0.2) and c["badge"]["level"] == "none"
    with pytest.raises(ValueError):
        E.portfolio(None, "nope")


def test_basket_retries_and_reports_a_market_that_fails_to_load(monkeypatch):
    calls = {"n": 0}
    mk = _market(days=70)

    def flaky(md, sym):
        if sym == "ES":
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("file is being rewritten")
            return mk
        raise OSError("no data")

    monkeypatch.setattr(D, "market", flaky)
    monkeypatch.setattr(D, "MARKETS", ["ES", "NQ"])
    monkeypatch.setattr(E, "run", lambda md, sym, name, mk=None, keep=None: (_ for _ in ()).throw(ValueError("skip")))
    monkeypatch.setattr(E, "_BASKET", {"status": "building", "items": [], "done": 0, "total": 2 * len(TP.TEMPLATES), "built": None})
    E._build_basket(None, retries=2, pause=0)
    items = E._BASKET["items"]
    assert calls["n"] == 2                                                   # ES retried once, then loaded
    assert all("market data failed to load" in i["error"] for i in items if i["market"] == "NQ")
    assert len(items) == 2 * len(TP.TEMPLATES) and E._BASKET["status"] == "ready"
