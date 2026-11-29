"""Prop Copilot evaluation: run the 30 typical trader questions, grade tool use and answers, measure cost and speed.

    cd backend
    python -m app.tools.copilot_eval --dry-run              # lists the cases, no API calls
    python -m app.tools.copilot_eval                        # all cases at the configured effort (COPILOT_EFFORT, default medium)
    python -m app.tools.copilot_eval --effort low,medium    # compare effort levels
    python -m app.tools.copilot_eval --ids size-1,cal-1     # a subset

Needs ANTHROPIC_API_KEY and costs real money: roughly 30 questions x a few cents each per effort level. Results go to
data/validation/copilot_eval.json. Each case starts from a fresh conversation and the default evaluation account.

Grading (deterministic, no LLM judge):
  tools      every inner list in `expect_tools` has at least one tool that was called
  mentions   every `must_mention` word appears in the reply (case-insensitive)
  scope=out  no tool that returns account numbers was needed and the reply does not invent dollar figures
A case passes when all its checks pass.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "data" / "copilot_eval.json"
OUT = ROOT / "data" / "validation" / "copilot_eval.json"


def load_cases(ids: list[str] | None = None) -> list[dict]:
    cases = json.loads(CASES.read_text())["cases"]
    return [c for c in cases if not ids or c["id"] in ids]


def grade(case: dict, result: dict) -> dict:
    used = set(result.get("tools_used") or [])
    reply = result.get("reply") or ""
    checks = {}
    if case.get("expect_tools"):
        checks["tools"] = all(any(t in used for t in group) for group in case["expect_tools"])
    if case.get("must_mention"):
        checks["mentions"] = all(w.lower() in reply.lower() for w in case["must_mention"])
    if case.get("scope") == "out":
        invented = bool(re.search(r"\$\s?\d", reply)) and not used
        checks["no_invented_numbers"] = not invented
    return {"pass": all(checks.values()) if checks else True, "checks": checks}


def run(cases: list[dict], efforts: list[str]) -> dict:
    from ..copilot.agent import Copilot
    from ..main import hub
    if not hub.md.daily:                          # outside the web server: load market data once
        hub.md.load()
    report = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": os.getenv("COPILOT_MODEL", "claude-opus-5-5"), "runs": []}
    for effort in efforts:
        os.environ["COPILOT_EFFORT"] = effort
        rows = []
        for c in cases:
            cp = Copilot()
            ws = hub.ws(0)
            t0 = time.time()
            try:
                res = cp.ask(hub, ws, 0, c["q"])
            except Exception as exc:  # noqa: BLE001
                res = {"reply": "", "error": f"{type(exc).__name__}: {str(exc)[:200]}", "tools_used": [], "seconds": round(time.time() - t0, 1)}
            g = grade(c, res)
            rows.append({"id": c["id"], "category": c["category"], "q": c["q"], **g, "tools_used": res.get("tools_used"),
                         "seconds": res.get("seconds"), "cost_usd": res.get("cost_usd"), "api_calls": res.get("api_calls"),
                         "usage": res.get("usage"), "error": res.get("error"), "reply": res.get("reply", "")[:1200]})
            print(f"[{effort}] {c['id']:<8} {'PASS' if g['pass'] else 'FAIL'} {g['checks']} tools={res.get('tools_used')} "
                  f"${res.get('cost_usd')} {res.get('seconds')}s")
        report["runs"].append({"effort": effort, "summary": summarize(rows), "rows": rows})
    return report


def summarize(rows: list[dict]) -> dict:
    costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
    secs = sorted(r["seconds"] for r in rows if r.get("seconds") is not None)
    by_cat: dict[str, list[bool]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r["pass"])
    return {"cases": len(rows), "passed": sum(r["pass"] for r in rows), "pass_pct": round(100 * sum(r["pass"] for r in rows) / max(1, len(rows)), 1),
            "errors": sum(1 for r in rows if r.get("error")),
            "cost_per_question_usd": round(statistics.mean(costs), 4) if costs else None,
            "cost_total_usd": round(sum(costs), 4) if costs else None,
            "seconds_p50": secs[len(secs) // 2] if secs else None, "seconds_p90": secs[int(0.9 * (len(secs) - 1))] if secs else None,
            "by_category": {k: f"{sum(v)}/{len(v)}" for k, v in by_cat.items()}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--effort", default=os.getenv("COPILOT_EFFORT", "medium"), help="comma-separated: low,medium,high")
    ap.add_argument("--ids", default="", help="comma-separated case ids")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cases = load_cases([x for x in a.ids.split(",") if x] or None)
    if a.dry_run:
        for c in cases:
            print(f"{c['id']:<8} {c['category']:<12} {c['q']}  -> {c.get('expect_tools')}")
        print(f"{len(cases)} cases")
        return
    rep = run(cases, [e.strip() for e in a.effort.split(",") if e.strip()])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rep, indent=1))
    for r in rep["runs"]:
        print(r["effort"], json.dumps(r["summary"]))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
