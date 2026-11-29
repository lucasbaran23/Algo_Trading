"""Validate every strategy on real history and label it VALIDATED / PROMISING / EXPERIMENTAL.

    cd backend
    python -m app.tools.validate                   # all six MVP markets, writes data/validation/report.json + docs/VALIDATION.md
    python -m app.tools.validate NG CL --sessions 750

What it uses: the intraday store (Yahoo delayed bars that accumulate while the terminal runs, plus any Databento
backfill: `python -m app.tools.backfill NG --years 3`) or a CSV in data/intraday/. With only Yahoo data (~60 sessions)
most strategies will be INSUFFICIENT DATA; that is the honest answer until a backfill is loaded.

How a verdict is decided (the same rule for every strategy, after commissions and slippage):
  parameters are chosen on the first 60% of sessions only; the last 40% is out-of-sample (OOS)
  VALIDATED     OOS trades >= 30, OOS average > 0, OOS t-stat >= 2.0, OOS profit factor >= 1.1
                (and, where a rolling walk-forward exists, its t-stat >= 1.5)
  PROMISING     OOS trades >= 15, OOS average > 0, OOS t-stat >= 1.0
  INSUFFICIENT  fewer than 15 OOS trades
  EXPERIMENTAL  everything else (no demonstrated edge, keep it labelled as such in the product)
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)
MARKETS = ["ES", "NQ", "YM", "GC", "CL", "NG"]
ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "data" / "validation" / "report.json"
OUT_MD = ROOT.parent / "docs" / "VALIDATION.md"
ORDER = {"VALIDATED": 0, "PROMISING": 1, "EXPERIMENTAL": 2, "INSUFFICIENT DATA": 3}


def verdict(oos: dict, wf: dict | None = None) -> str:
    n, avg, t, pf = oos.get("n", 0) or 0, oos.get("avg", 0) or 0, oos.get("t_stat", 0) or 0, oos.get("pf", 0) or 0
    if n < 15:
        return "INSUFFICIENT DATA"
    wf_ok = wf is None or (wf.get("t_stat", 0) or 0) >= 1.5
    if n >= 30 and avg > 0 and t >= 2.0 and pf >= 1.1 and wf_ok:
        return "VALIDATED"
    if avg > 0 and t >= 1.0:
        return "PROMISING"
    return "EXPERIMENTAL"


def _row(market, family, name, oos, wf=None, extra=None):
    keep = ("n", "avg", "avg_ticks", "win_pct", "pf", "t_stat", "total")
    return {"market": market, "family": family, "strategy": name, "oos": {k: oos.get(k) for k in keep},
            "walk_forward": {k: wf.get(k) for k in keep + ("sharpe",)} if wf else None,
            "verdict": verdict(oos, wf), **(extra or {})}


def validate_market(md, sym: str) -> dict:
    from ..data import intraday
    from ..intraday import extremes, research, voldiv
    from ..options import chains, levels
    df, src = intraday.bars(md, sym)
    sess = sorted(df["session"].unique())
    one_min = float((df.get("res", 1) == 1).mean()) if len(df) else 0.0
    info = {"market": sym, "source": src, "sessions": len(sess), "from": str(sess[0].date()) if sess else None,
            "to": str(sess[-1].date()) if sess else None, "one_minute_share": round(one_min, 2)}
    rows, errors = [], {}
    try:
        r = research.research(md, sym)
        for s in r["strategies"]:
            rows.append(_row(sym, "Published intraday", s["name"], s["oos"], s.get("wf"),
                             {"params": {"tf": s.get("best_tf"), **(s.get("best_params") or {})}}))
    except Exception as exc:  # noqa: BLE001
        errors["research"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    try:
        b = extremes.backtest(md, sym)
        rows.append(_row(sym, "Sigma fade", "σ-extreme fade (swing, daily)", b["swing"]["oos"], None, {"params": b["swing"]["chosen"]}))
        rows.append(_row(sym, "Sigma fade", "σ-extreme fade (intraday)", b["intraday"]["oos"], None, {"params": b["intraday"]["chosen"]}))
    except Exception as exc:  # noqa: BLE001
        errors["extremes"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    try:
        v = voldiv.backtest(md, sym)
        rows.append(_row(sym, "Vol + level + RSI divergence", "Vol push at key level with RSI divergence", v["oos"], None, {"params": v["chosen"]}))
    except Exception as exc:  # noqa: BLE001
        errors["voldiv"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    if sym in getattr(chains, "SUPPORTED", ()):
        try:
            lv = levels.backtest(md, sym)
            rows.append(_row(sym, "Options levels", "Options key-level playbook (combined)", lv["combined"]["oos"]))
        except Exception as exc:  # noqa: BLE001
            errors["levels"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    rows.sort(key=lambda x: (ORDER[x["verdict"]], -(x["oos"].get("t_stat") or -99)))
    return {**info, "rows": rows, "errors": errors}


def run(md, markets: list[str] | None = None, sessions: int = 750) -> dict:
    from ..data import intraday
    intraday.MAX_SESSIONS = sessions
    intraday._CACHE.clear()
    t0 = time.time()
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "data_mode": md.settings.data_mode,
           "rule": __doc__.split("How a verdict is decided")[1].strip(), "markets": []}
    for sym in markets or MARKETS:
        log.info("validating %s", sym)
        out["markets"].append(validate_market(md, sym))
    out["seconds"] = round(time.time() - t0, 1)
    allrows = [r for m in out["markets"] for r in m["rows"]]
    out["summary"] = {v: sum(1 for r in allrows if r["verdict"] == v) for v in ORDER}
    return out


def to_markdown(rep: dict) -> str:
    L = ["# Strategy validation", "",
         f"Generated {rep['generated']} (data mode `{rep['data_mode']}`). Re-run with `cd backend && python -m app.tools.validate`.", "",
         "## Rule", "", "```", rep["rule"], "```", "",
         "## Summary", "", " · ".join(f"**{k}** {v}" for k, v in rep["summary"].items()), ""]
    for m in rep["markets"]:
        L += [f"## {m['market']}", "",
              f"Data: {m['source']}, {m['sessions']} sessions ({m['from']} to {m['to']}), {int(100 * m['one_minute_share'])}% 1-minute bars.", "",
              *([f"> **Too little history to validate anything** ({m['sessions']} sessions; aim for 500+). Load years of 1-minute bars with "
                 f"`python -m app.tools.backfill {m['market']} --years 3` (Databento key) and re-run. PROMISING here means \"worth testing\", not proven.", ""]
                if m["sessions"] < 250 else []),
              "| Verdict | Strategy | Family | OOS trades | OOS avg $ | Win % | PF | t-stat | Walk-forward t |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in m["rows"]:
            o, w = r["oos"], r["walk_forward"] or {}
            L.append(f"| {r['verdict']} | {r['strategy']} | {r['family']} | {o.get('n') or 0} | {o.get('avg', '—')} | {o.get('win_pct', '—')} | "
                     f"{o.get('pf', '—')} | {o.get('t_stat', '—')} | {w.get('t_stat') if w.get('t_stat') is not None else '—'} |")
        if m["errors"]:
            L += ["", "Errors: " + "; ".join(f"{k}: {v}" for k, v in m["errors"].items())]
        L.append("")
    return "\n".join(L)


def load_report() -> dict | None:
    return json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else None


def main() -> None:
    from ..config import Settings
    from ..data.store import MarketData
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("markets", nargs="*", default=MARKETS)
    ap.add_argument("--sessions", type=int, default=750, help="max intraday sessions to use (default 750, about 3 years)")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    md = MarketData(Settings())
    md.load()
    rep = run(md, [m.upper() for m in a.markets], a.sessions)
    if not a.no_write:
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(rep, indent=1, default=str))
        OUT_MD.write_text(to_markdown(rep))
        print(f"wrote {OUT_JSON} and {OUT_MD}")
    print(json.dumps(rep["summary"]))
    for m in rep["markets"]:
        print(m["market"], m["source"], m["sessions"], "sessions:", ", ".join(f"{r['strategy'][:28]}={r['verdict']}" for r in m["rows"][:4]))


if __name__ == "__main__":
    main()
