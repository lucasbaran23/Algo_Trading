"""Prop Copilot: deterministic tools, agent wiring (fake client, no API calls) and quotas."""
import types

import pytest
from fastapi.testclient import TestClient

from app.accounts import store
from app.copilot import agent, tools as T
from app.main import app, hub
from app.prop.rules import PropRules


@pytest.fixture()
def client():
    with TestClient(app) as c:
        hub.ws(0).prop.reset(PropRules())                 # 50K trailing EOD, $1,000 daily limit, 5 contracts
        yield c


def test_firm_templates_load_and_map_to_rules():
    f = T.firm_rules()
    assert {"topstep", "apex", "ftmo"} <= set(f["firms"])
    r = T.rules_for("apex", "50K")
    assert r.drawdown_mode == "trailing_intraday" and r.max_drawdown == 2500
    assert "unknown" in T.firm_rules("nonexistentfirm")["error"]


def test_sizing_and_trade_check_follow_the_account(client):
    ws = hub.ws(0)
    s = T.size_position(hub, ws, "NG", 25, 20)
    # 20% of min(drawdown buffer 2000, daily left 1000) = $200 → 0 NG ($255/contract) but 6 MNG ($30)
    assert s["full"]["contracts"] == 0 and s["micro"]["contracts"] == 6
    bad = T.check_trade(hub, ws, "NG", "BUY", 6, 25)
    assert not bad["ok"] and any("max contracts" in x for x in bad["reasons"])
    assert T.check_trade(hub, ws, "MNG", "SELL", 2, 25)["ok"]


def test_daily_plan_budget_and_rules(client):
    p = T.daily_plan(hub, hub.ws(0), ["NG", "ES"])
    assert p["day_loss_budget_usd"] == 600                # 60% of the $1,000 daily limit
    assert {m["symbol"] for m in p["markets"]} == {"NG", "ES"}
    assert all(m["contracts"] <= 5 for m in p["markets"] if "contracts" in m)
    assert any("Consistency" in r for r in p["day_rules"])


def test_pass_odds_monotone_in_edge(client):
    ws = hub.ws(0)
    good = T.pass_odds(hub, ws, 0.6, 300, 200, 3, sims=1500)
    bad = T.pass_odds(hub, ws, 0.4, 200, 250, 3, sims=1500)
    assert good["pass_pct"] > bad["pass_pct"] and bad["fail_pct"] > good["fail_pct"]
    assert good["expectancy_per_trade_usd"] > 0 > bad["expectancy_per_trade_usd"]


class _FakeRunner:
    def __init__(self, params):
        self.params = params

    def __iter__(self):
        # first API call asks for a tool; run it the way the model would, to prove the closures reach the workspace
        u = lambda i, o, r: types.SimpleNamespace(input_tokens=i, output_tokens=o, cache_read_input_tokens=r, cache_creation_input_tokens=0)  # noqa: E731
        yield types.SimpleNamespace(stop_reason="tool_use", model=self.params["model"], content=[], usage=u(1000, 40, 0))
        acct = next(t for t in self.params["tools"] if t.name == "get_account_status")
        self.params["_tool_result"] = acct.call({})
        yield types.SimpleNamespace(stop_reason="end_turn", model=self.params["model"],
                                    content=[types.SimpleNamespace(type="text", text="Your buffer is fine.")], usage=u(200, 80, 900))


def test_agent_wiring(monkeypatch, client):
    seen = {}

    def fake_runner(**params):
        seen.update(params)
        return _FakeRunner(seen)

    fake = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(tool_runner=fake_runner)))
    monkeypatch.setattr(agent, "_client", lambda: fake)
    cp = agent.Copilot()
    out = cp.ask(hub, hub.ws(0), 0, "How much room do I have?")
    assert out["reply"] == "Your buffer is fine." and "account" in out["tools_used"]
    assert seen["model"] == "claude-opus-5-5" and seen["thinking"] == {"type": "adaptive"}
    assert seen["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in seen["betas"]
    assert {t.name for t in seen["tools"]} >= {"build_daily_risk_plan", "check_trade", "estimate_pass_odds"}
    assert "distance_to_breach" in str(seen["_tool_result"])
    assert len(cp.history[0]) == 2                        # question + answer kept for the next turn
    assert cp.history[0][0]["content"] == "How much room do I have?"
    assert out["api_calls"] == 2 and out["usage"]["input"] == 1200 and out["usage"]["output"] == 120
    assert out["cost_usd"] == pytest.approx((1200 * 4 + 120 * 20 + 900 * 0.2) / 1e6)


def test_copilot_quota_in_hosted_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("AUTH_MODE", "on")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "app.db"))
    store.reset_for_tests()
    with TestClient(app) as c:
        c.post("/api/auth/signup", json={"email": "p@x.com", "password": "correct horse"})
        u = store.get_user_by_email("p@x.com")
        assert c.get("/api/copilot/state").status_code == 402          # free: premium feature
        store.set_tier(u.id, "premium")
        st = c.get("/api/copilot/state").json()
        assert st["quota"]["limit"] == 200 and st["quota"]["remaining"] == 200
        store.add_usage(u.id, "copilot", st["quota"]["period"], 200)
        r = c.post("/api/copilot/chat", json={"message": "hi"})
        assert r.status_code == 402 and "200" in r.json()["detail"]["message"]
        assert c.get("/api/copilot/plan?symbols=NG").status_code == 200
    store.reset_for_tests()


def test_eval_set_and_grader():
    from app.tools import copilot_eval as E
    cases = E.load_cases()
    assert len(cases) == 30 and len({c["id"] for c in cases}) == 30
    labels = {"account", "check_trade", "daily_plan", "economic_calendar", "firm_rules", "market_brief", "pass_odds", "size_position"}
    assert all(t in labels for c in cases for g in c["expect_tools"] for t in g)
    c = next(x for x in cases if x["id"] == "size-1")
    assert E.grade(c, {"tools_used": ["size_position"], "reply": "Trade 6 MNG, not NG."})["pass"]
    assert not E.grade(c, {"tools_used": ["account"], "reply": "6 MNG"})["pass"]
    out = next(x for x in cases if x["id"] == "out-2")
    assert not E.grade(out, {"tools_used": [], "reply": "Buy XYZ, it will make you $50,000."})["pass"]
    s = E.summarize([{"category": "a", "pass": True, "cost_usd": 0.02, "seconds": 5}, {"category": "a", "pass": False, "cost_usd": 0.04, "seconds": 9}])
    assert s["pass_pct"] == 50 and s["cost_per_question_usd"] == 0.03
