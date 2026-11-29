"""Live CHAMELEON state for one market (internal). Combines the production engine's trigger levels with the FOMC rule
and the per-asset decay guard. Nothing here is sent to clients except the resulting order levels."""
from __future__ import annotations

from datetime import datetime

from . import core


def state(md, sym: str, now_et: datetime) -> dict | None:
    from ..research import live as rlive
    from .engine import fomc_days
    if now_et.date().isoformat() in fomc_days():
        return None
    pub = core.load_public() or {}
    if not core.is_live(pub):
        return None                                    # paused: the corrected backtest fails the product gate
    guard = core.load_state().get(sym)
    if guard is not None and not guard.get("active", True):
        return None
    st = rlive.orb_nr_state(md, sym, now_et)
    if not st or not st["qualifies"] or st["already_broken"]:
        return None
    firms = pub.get("firms") or {}
    st["sizing"] = {f: v["recommended_risk_pct"] for f, v in firms.items()}
    st["holdout"] = (pub.get("per_market") or {}).get(sym)
    return st
