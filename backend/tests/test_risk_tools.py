"""CHAMELEON playbook and WIZARD pass planner."""
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from app.research.propsim import Rules
from app.risk import passplan as PP, playbook as PB


def test_pass_planner_matches_gamblers_ruin_with_zero_edge():
    # static drawdown, fair coin, +-1R steps: P(pass) = DD / (DD + target) = 2000 / 5000 = 40%
    r = Rules("static", 50000, 3000, 2000, "static", None, 5, None, 1)
    out = PP.simulate(r, 0.5, 1.0, 10, 10, cost_r=0.0, days=120, paths=4000)
    assert out["pass_pct"] == pytest.approx(40, abs=3) and out["open_pct"] < 2


def test_pass_planner_edge_helps_and_trailing_hurts():
    static = Rules("s", 50000, 3000, 2000, "static", None, 5, None, 1)
    trail = Rules("t", 50000, 3000, 2000, "trailing_eod", None, 5, None, 1)
    zero = PP.simulate(static, 0.5, 1.0, 2, 10, cost_r=0.0, days=60)
    edge = PP.simulate(static, 0.55, 1.0, 2, 10, cost_r=0.0, days=60)
    assert edge["pass_pct"] > zero["pass_pct"] + 5
    assert PP.simulate(trail, 0.5, 1.0, 2, 10, cost_r=0.0, days=60)["pass_pct"] < zero["pass_pct"]


def test_pass_planner_plan_reports_expectancy_and_recommendation():
    out = PP.plan("topstep", "50K", 55, 1.5, 2, cost_r=0.05, days=30, paths=1500)
    assert out["expectancy_r"] == pytest.approx(0.55 * 1.5 - 0.45 - 0.05, abs=1e-6)
    assert out["edge"] == "positive" and out["recommended"]["pass_pct"] >= max(x["pass_pct"] for x in out["no_edge_reference"]) - 1e-9
    assert set(out["grid"]) == {"None", "2.0", "3.0"} and len(out["grid"]["None"]) == len(PP.RISK_PCTS)
    bad = PP.plan("topstep", "50K", 40, 1.0, 2, days=30, paths=1000)
    assert bad["edge"] == "negative" and "not positive" in bad["notes"][0]


def test_playbook_regime_noise_contract_and_lockouts():
    d = pd.DataFrame({"date": pd.bdate_range("2025-01-01", periods=260)})
    d["close"] = 5000 * np.exp(np.linspace(0, 0.25, 260))                # steady uptrend
    d["high"], d["low"] = d["close"] * 1.004, d["close"] * 0.996
    rg = PB.regime(d)
    assert rg["label"] == "Uptrend" and rg["above"]["200"] is True and rg["atr20"] > 0
    d2 = d.copy()
    d2["close"] = d["close"].to_numpy()[::-1]
    d2["high"], d2["low"] = d2["close"] * 1.004, d2["close"] * 0.996
    assert PB.regime(d2)["label"] == "Downtrend"
    idx = pd.date_range("2026-11-23 09:31", periods=390, freq="1min")
    px = 6000 + np.cumsum(np.random.default_rng(1).normal(0, 0.5, 390))
    bars = pd.DataFrame({"open": px, "high": px + 0.5, "low": px - 0.5, "close": px}, index=idx)
    nz = PB.noise(bars, "ES")
    assert 0 < nz["m5_median"] <= nz["m15_p80"] <= nz["m30_p80"] * 1.5
    assert PB.contract("ES")["name"] == "MES" and PB.contract("ES")["point_value"] == 5.0
    assert PB.contract("NG")["point_value"] == 10000 and PB.contract("CL")["point_value"] == 100
    ev = PB.events_for("ES", datetime(2026, 12, 10, 7, 0, tzinfo=ZoneInfo("America/New_York")))
    cpi = [e for e in ev if e["key"] == "cpi"]
    assert cpi and cpi[0]["lockout_from"] == "08:25" and cpi[0]["lockout_to"] == "08:45"
    assert not [e for e in PB.events_for("ES", datetime(2026, 12, 9, 7, 0, tzinfo=ZoneInfo("America/New_York"))) if e["key"] == "eia_gas"]


def test_shadow_verdict_rules(monkeypatch, tmp_path):
    from app.lab import shadow as SH
    def log(rs):
        return {"start": SH.START, "days": {f"2027-01-{i % 28 + 1:02d}-{i}": {"ES": {"trades": [{"R": r}]}} for i, r in enumerate(rs)}}
    assert SH.summary(log([0.5] * 10))["verdict"] == "COLLECTING"
    rng = np.random.default_rng(0)
    assert SH.summary(log(list(rng.normal(0.3, 1.0, 300))))["verdict"] == "CONFIRMED"
    assert SH.summary(log(list(rng.normal(-0.1, 1.0, 300))))["verdict"] == "REJECTED"
    s = SH.summary(log(list(rng.normal(0.02, 1.0, 300))))
    assert s["verdict"] in ("INCONCLUSIVE", "REJECTED") and s["trades"] == 300
