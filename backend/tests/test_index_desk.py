"""Index Desk (YM/ES/NQ): Dow 30 price-weight math, scenarios and index relationships (offline, SIM data)."""
import pytest
from fastapi.testclient import TestClient

from app.indices import data as idd, dow, relations as rel
from app.main import app


@pytest.fixture(scope="module")
def sim():
    daily = idd.sim_daily(42)
    return daily, idd.sim_intraday(daily, 42)


def test_divisor_and_member_list(sim):
    daily, intra = sim
    chk = dow.divisor_check(daily, intra)
    assert chk["divisor"] == pytest.approx(idd.SIM_DIVISOR, rel=1e-6) and chk["stable"]
    assert chk["points_per_dollar"] == pytest.approx(1 / idd.SIM_DIVISOR, rel=1e-4)
    if "explained_pct" in chk:                            # SIM Dow is exactly sum/divisor
        assert chk["explained_pct"] == pytest.approx(100, abs=1)


def test_weights_are_price_weights(sim):
    daily, intra = sim
    w = dow.weights(daily, intra)
    assert len(w) == 30 and sum(r["weight_pct"] for r in w) == pytest.approx(100, abs=0.2)
    top = w[0]
    assert top["price"] == max(r["price"] for r in w)       # highest price = biggest weight
    assert top["pts_per_1pct"] == pytest.approx(top["price"] * 0.01 / idd.SIM_DIVISOR, rel=1e-2)
    total_pts = sum(r["points"] for r in w)
    assert total_pts == pytest.approx(intra["DJI"]["last"] - intra["DJI"]["prev_close"], abs=2)


def test_scenario_direct_and_comovement(sim):
    daily, _ = sim
    s = dow.scenario(daily, {"UNH": -5})
    unh = float(daily["UNH"].iloc[-1])
    assert s["direct_points"] == pytest.approx(unh * -0.05 / idd.SIM_DIVISOR, rel=1e-3)
    assert s["co_movement_points"] < 0                       # members are positively correlated in the sim
    assert s["usd_per_ym_contract"] == pytest.approx(5 * s["total_points"], abs=3)
    assert "error" in dow.scenario(daily, {"ZZZZ": 3})


def test_risk_share_and_correlation(sim):
    daily, _ = sim
    rs = dow.risk_share(daily)
    assert sum(r["risk_pct"] for r in rs) == pytest.approx(100, abs=0.5)
    c = dow.correlation(daily)
    assert len(c["matrix"]) == 30 and all(c["matrix"][i][i] == pytest.approx(1) for i in range(30))


def test_relations(sim):
    daily, intra = sim
    r = rel.daily_stats(daily)
    total = sum(v for row in r["sign_table"].values() for v in row.values())
    assert total == r["days"] == 250
    assert 0 < r["beta"]["dow_per_nasdaq_60"] < 1.2               # the Dow moves less than the Nasdaq
    assert r["rolling"]["SPX_NDX"]["avg250"] > r["rolling"]["DJI_NDX"]["avg250"]
    assert r["rotation"]["label"] in ("TECH LEADING (Nasdaq over Dow)", "VALUE / DOW LEADING", "IN STEP")
    t = rel.today(intra, daily)
    assert set(t["chg_pct"]) == {"DJI", "SPX", "NDX"}
    v = rel.vol(daily, intra)
    assert {"VIX", "VXN", "VXD"} <= set(v) and v["VXD"]["implied_day_move_pts"] > 0


def test_endpoints():
    with TestClient(app) as c:
        j = c.get("/api/indices/desk").json()
        assert j["source"] == "SIM" and len(j["weights"]) == 30 and "relations" in j and j["news"]
        r = c.post("/api/indices/scenario", json={"shocks": {"GS": 2, "CAT": -1}})
        assert r.status_code == 200 and "total_points" in r.json()
        assert c.post("/api/indices/scenario", json={"shocks": {"NOPE": 1}}).status_code == 400


def test_ndx_capping_rule():
    import pandas as pd
    from app.indices import megacap as mc
    raw = pd.Series([30, 20, 15, 10, 5] + [1] * 20, index=[f"T{i}" for i in range(25)], dtype=float)
    w = mc.cap_ndx(raw.copy(), 40)
    assert w.sum() == pytest.approx(100) and w.max() <= 24
    big = w[w > 4.5]
    assert big.sum() <= 48.01
    assert list(w.sort_values(ascending=False).index[:3]) == ["T0", "T1", "T2"]   # order preserved


def test_es_nq_internals_sim():
    from app.indices import megacap as mc
    from app.main import hub

    with TestClient(app):
        out = mc.internals(hub.md)
    assert out["source"] == "SIM"
    es, nq = out["ES"], out["NQ"]
    assert es["tracking_bp"] == pytest.approx(0, abs=1)          # SIM SPX is built from the same weights
    assert es["mega_bp"] + es["rest_bp"] == pytest.approx(es["model_bp"], abs=0.2)
    assert es["breadth"]["up"] + es["breadth"]["down"] <= es["breadth"]["n"] and es["top"] and nq["mega"]
    assert 28 <= out["ndx_weights"]["cap_target_pct"] <= 48


def test_internals_endpoint():
    with TestClient(app) as c:
        j = c.get("/api/indices/internals").json()
        assert "ES" in j and "NQ" in j and j["equal_vs_cap"]
