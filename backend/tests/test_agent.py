"""Agentic Trader: decisions use earlier sessions only, it learns which strategy works, it stands aside otherwise."""
import numpy as np
import pandas as pd
import pytest

from app.agent import core as AG


def _ctx(days, seed):
    rng = np.random.default_rng(seed)
    c = pd.DataFrame(index=days)
    for f in AG.FEATURES[1:9]:
        c[f] = rng.normal(0, 0.5, len(days)) if f in ("vol", "gap", "prev_ret", "ma20") else rng.integers(0, 2, len(days)).astype(float)
    return c


def _setup(n_days=500, seed=1):
    rng = np.random.default_rng(seed)
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2019-01-02", periods=n_days)]
    ctx = {"ES": _ctx(days, seed), "NQ": _ctx(days, seed + 1)}
    trades = {}
    for mkt in ("ES", "NQ"):
        for name, mu, hour in (("good", 0.4, "10:00"), ("bad", -0.4, "09:45"), ("noise", 0.0, "09:40")):
            trades[(mkt, name)] = [{"d": d, "R": float(mu + rng.normal(0, 1.0)), "Rg": 0.0, "usd": 50.0, "t": f"{d} {hour}"}
                                   for d in days if rng.random() < 0.8]
    return days, ctx, trades


def test_decisions_use_only_earlier_sessions():
    days, ctx, trades = _setup()
    start, cut = days[200], days[350]
    base = AG.walk_forward(trades, ctx, AG.Rules(min_n=50), start=start)
    changed = {k: [dict(t, R=t["R"] * -3 + 5) if t["d"] >= cut else t for t in v] for k, v in trades.items()}
    ctx2 = {m: c.copy() for m, c in ctx.items()}
    for c in ctx2.values():
        c.loc[c.index > cut] = 9.0                                    # later market states change too
    again = AG.walk_forward(changed, ctx2, AG.Rules(min_n=50), start=start)
    a = [x for x in base["decisions"] if x["d"] <= cut]
    b = [x for x in again["decisions"] if x["d"] <= cut]
    assert a and [(x["d"], x["m"], x["armed"]) for x in a] == [(x["d"], x["m"], x["armed"]) for x in b]


def test_agent_learns_the_good_strategy_and_skips_the_bad_one():
    days, ctx, trades = _setup(700)
    r = AG.walk_forward(trades, ctx, AG.Rules(min_n=50), start=days[250])
    took = pd.Series([t["s"] for t in r["taken"]]).value_counts()
    assert took.get("good", 0) > 2 * took.get("noise", 0) and took.get("bad", 0) == 0     # chance arms of "noise" still happen
    s = AG.score(r["taken"], r["days"])
    assert s["avg_r"] > 0.2 and AG.verdict(s, s)["level"] in ("promising", "strong", "weak")
    # one trade per market and day, the first armed fill
    assert len({(t["d"], t["m"]) for t in r["taken"]}) == len(r["taken"])


def test_agent_stands_aside_when_nothing_works():
    days, ctx, trades = _setup(500, seed=4)
    for k in trades:
        for t in trades[k]:
            t["R"] = t["R"] - 0.4 if k[1] == "good" else t["R"]       # now nothing has an edge
    r = AG.walk_forward(trades, ctx, AG.Rules(min_n=50), start=days[200])
    assert len(r["taken"]) < 0.1 * len(r["decisions"])
    assert AG.score([], r["days"])["n"] == 0


def test_state_and_features():
    days, ctx, trades = _setup(30)
    row = ctx["ES"].iloc[0]
    v = AG.state_view(row)
    assert v["vol_regime"] in ("low", "normal", "high") and v["trend"] in ("up", "down", "none")
    x = AG.features(row, (0.1, -0.2), AG.PRIMARY)
    assert len(x) == len(AG.FEATURES) and x[0] == 1.0 and x[-1] == pytest.approx(-0.2)
    assert AG.features(row, (0.1, -0.2), AG.Rules(context=False))[1:9].tolist() == [0.0] * 8


def test_service_view_and_forward_log(monkeypatch, tmp_path):
    from app.agent import service as AS
    from app.strategylab import engine as E, templates as TP
    rng = np.random.default_rng(7)
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-06-02", "2027-01-29")]
    ctx = {"ES": _ctx(days, 1), "NQ": _ctx(days, 2)}
    names = list(TP.TEMPLATES)[:3]
    trades = {(m, n): [{"d": d, "R": float(rng.normal(0.3 if n == names[0] else -0.2, 1)), "Rg": 0.0, "usd": 40.0, "t": f"{d} 10:0{i}"}
                       for d in days if rng.random() < 0.7] for m in ctx for i, n in enumerate(names)}
    monkeypatch.setattr(AS, "_inputs", lambda md: (trades, ctx, {m: object() for m in ctx}))
    monkeypatch.setattr(E, "today_context", lambda mk, now: None)
    monkeypatch.setattr(E, "basket", lambda md, refresh=False: {"status": "ready", "items": [], "done": 1, "total": 1, "built": 1.0})
    monkeypatch.setattr(E, "_TRADES", {k: v for k, v in trades.items()})
    monkeypatch.setattr(AG, "START", "2025-01-01")
    monkeypatch.setattr(AS, "LOG", tmp_path / "log.json")
    monkeypatch.setattr(AS, "_CACHE", {"key": None, "val": None, "built": 0.0, "grid": None, "grid_key": None})
    v = AS.view(None)
    assert v["status"] == "ready" and v["mode"] == "paper" and len(v["today"]) == 2
    assert all(not t["in_session"] and "closed" in t["action"].lower() for t in v["today"])
    assert v["record"]["summary"]["n"] > 0 and v["record"]["verdict"]["level"] in ("none", "weak", "promising", "strong")
    assert v["learned"] and {"armed_pct_by_year", "sensitivities"} <= set(v["learned"][0])
    f = v["forward"]
    assert f["start"] == AS.FWD_START and f["sessions"] > 0 and f["status"] == "COLLECTING"
    logged = (tmp_path / "log.json").read_text()
    monkeypatch.setattr(AS, "_CACHE", {"key": None, "val": None, "built": 0.0, "grid": None, "grid_key": None})
    AS.view(None, force=True)
    assert (tmp_path / "log.json").read_text() == logged                  # completed sessions are logged once, never rewritten
    monkeypatch.setattr(AG, "PRIMARY", AG.Rules(z=2.0))
    monkeypatch.setattr(AS, "_CACHE", {"key": None, "val": None, "built": 0.0, "grid": None, "grid_key": None})
    assert "restart" in AS.view(None)["forward"]["warning"]
    b = AS.brief(None, "es")
    assert b["mode"].startswith("paper") and all(t["market"] == "ES" for t in b["today"])
