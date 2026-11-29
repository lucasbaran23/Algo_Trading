"""Strategy validation harness: verdict rule and an offline run on SIM data."""
from fastapi.testclient import TestClient

from app.main import app
from app.tools import validate as V


def test_verdict_rule():
    assert V.verdict({"n": 10, "avg": 50, "t_stat": 3, "pf": 2}) == "INSUFFICIENT DATA"
    assert V.verdict({"n": 40, "avg": 12, "t_stat": 2.4, "pf": 1.3}) == "VALIDATED"
    assert V.verdict({"n": 40, "avg": 12, "t_stat": 2.4, "pf": 1.3}, {"t_stat": 0.5}) == "PROMISING"   # walk-forward fails
    assert V.verdict({"n": 20, "avg": 5, "t_stat": 1.2, "pf": 1.1}) == "PROMISING"
    assert V.verdict({"n": 50, "avg": -3, "t_stat": -1, "pf": 0.8}) == "EXPERIMENTAL"


def test_run_on_sim_and_markdown():
    from app.main import hub
    with TestClient(app):
        rep = V.run(hub.md, ["NG"], sessions=120)
    m = rep["markets"][0]
    assert m["source"] == "SIM" and m["sessions"] > 0 and m["rows"]
    assert {r["verdict"] for r in m["rows"]} <= set(V.ORDER)
    md = V.to_markdown(rep)
    assert "## NG" in md and "| Verdict |" in md
    from app.data import intraday
    intraday.MAX_SESSIONS = 250
    intraday._CACHE.clear()
