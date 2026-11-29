"""Trade-signal lifecycle: generate -> PENDING -> ACTIVE -> (TP1, stop to breakeven) -> CLOSED.

Rules
* One open signal per market and setup; a 30-minute cool-down after it closes.
* PENDING: a stop entry triggers when price trades through the entry, a limit entry when price
  touches it. If price hits the stop before the entry fills, the setup is INVALIDATED.
  Unfilled signals EXPIRE.
* ACTIVE: stop -> STOPPED. TP1 -> half is taken and the stop moves to breakeven. TP2 -> TARGET.
  Intraday signals still open at expiry close at the market (TIME).
* Result in R (risk multiples): 0.5 × R at TP1 + 0.5 × R of the final exit when TP1 was hit,
  otherwise R of the exit.
* Every transition is an event: pushed to the UI, the alert feed, and (if configured) Discord /
  Telegram / webhook. Signals persist to disk, so the track record survives restarts.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path

from .. import universe
from ..daytrade import analytics
from . import notify, setups

log = logging.getLogger(__name__)

MICRO = {"ES": "MES", "NQ": "MNQ", "YM": "MYM", "CL": "MCL", "GC": "MGC", "NG": "MNG"}
OPEN = ("PENDING", "ACTIVE")


def _fmt(sym, v):
    t = universe.get(sym).tick_size
    dec = len(f"{t:.10f}".rstrip("0").split(".")[1])
    return f"{v:,.{dec}f}"


class SignalManager:
    def __init__(self, cache_dir: Path):
        self.path = Path(cache_dir) / "trade_signals.json"
        self.signals: dict[str, dict] = {}
        self._cooldown: dict[tuple, float] = {}
        self._regime: dict[str, tuple[str, dict]] = {}
        self._load()

    # ------------------------------------------------------------------ persistence
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
            self.signals = {s["id"]: s for s in data}
        except Exception:  # noqa: BLE001 - no file yet / unreadable: start fresh
            self.signals = {}

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            keep = sorted(self.signals.values(), key=lambda s: s["created"])[-500:]
            self.path.write_text(json.dumps(keep))
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not save signals: %s", exc)

    # ------------------------------------------------------------------ generation
    def _regime_for(self, sym: str, daily) -> dict:
        key = str(daily["date"].iloc[-1])
        hit = self._regime.get(sym)
        if hit and hit[0] == key:
            return hit[1]
        reg = analytics.regime(daily.iloc[:-1])
        self._regime[sym] = (key, reg)
        return reg

    def generate(self, hub) -> list[dict]:
        """Scan every market for new setups. Returns 'created' events."""
        events = []
        now = time.time()
        now_et = setups.now_et()
        news_scores = hub.engine.news_scores or {}
        recent = [it for it in hub.news.query(min_stars=3, limit=60) if now - it["ts"] < 15 * 60]
        for sym in universe.DATA_SYMBOLS:
            snap = hub.engine.snapshots.get(sym)
            if not snap:
                continue
            c = universe.get(sym)
            daily = hub.md.daily[sym]
            ses = hub.md.sessions[sym]
            lv = snap["levels"]
            tick = c.tick_size
            ctx = {
                "symbol": sym, "sector": c.sector, "tick": tick, "last": ses.last,
                "rnd": lambda v, t=tick: round(round(v / t) * t, 6),
                "adr": setups.adr(daily), "atr": float(lv["atr"]), "prev_close": float(daily.iloc[-2].close),
                "levels": {**lv, "vwap": ses.vwap},
                "session": {"high": ses.high, "low": ses.low, "open": ses.open, "bars": list(ses.bars)},
                "regime": self._regime_for(sym, daily), "day_score": snap["day"]["score"],
                "swing_score": snap["swing"]["score"], "swing_bias": snap["swing"]["bias"],
                "cot_state": snap["cot"]["state"], "now_et": now_et,
                "news_items": [{"title": it["title"], "direction": s["direction"]} for it in recent
                               for s in it["signals"] if s["symbol"] == sym and s["stars"] == 3],
                "natgas": self._ng_state(hub) if sym == "NG" else None,
                "sigma": self._sigma_state(hub, sym, c, now_et),
                "optlv": self._opt_levels(hub, sym),
            }
            ctx["voldiv"] = self._voldiv_state(hub, sym, ctx)
            try:
                from ..chameleon import live as clive
                ctx["chameleon"] = clive.state(hub.md, sym, now_et)
            except Exception:  # noqa: BLE001
                ctx["chameleon"] = None
            try:
                from ..wizard import live as wlive
                ctx["wizard"] = wlive.state(hub.md, sym, now_et)
            except Exception:  # noqa: BLE001
                ctx["wizard"] = None
            for plan in setups.detect(ctx):
                key = (sym, plan["setup"], plan["side"] if plan["setup"] in ("orb", "chameleon", "wizard") else 0)
                if any(s["symbol"] == sym and s["setup"] == plan["setup"] and s["status"] in OPEN and
                       (plan["setup"] not in ("orb", "chameleon", "wizard") or s["side"] == plan["side"]) for s in self.signals.values()):
                    continue
                if now - self._cooldown.get(key, 0) < 1800:
                    continue
                sig = self._create(hub, sym, plan, snap, news_scores.get(sym), ctx["regime"], ctx["natgas"])
                if sig is None:
                    continue
                events.append(self._event("created", sig))
                if sig["status"] == "ACTIVE":           # market entries are live immediately
                    events.append(self._event("activated", sig))
        if events:
            self.save()
        return events

    def _sigma_state(self, hub, sym, c, now_et) -> dict | None:
        try:
            from ..daytrade import calendar as cal
            from ..intraday import extremes
            ref = extremes.live_ref(hub.md, sym)
            if not ref:
                return None
            o_s, c_s = (setups._hm(x) for x in cal.session_window(c.sector, sym))
            mins = now_et.hour * 60 + now_et.minute
            frac_t = (mins - o_s) / (c_s - o_s)
            z = extremes.live_z(ref, hub.md.sessions[sym].last, frac_t)
            return {"z": z, "sd_px": ref["sd"] * ref["pc"], "pc": ref["pc"], "in_window": 15 <= mins - o_s <= (c_s - o_s) - 45}
        except Exception:  # noqa: BLE001
            return None

    def _voldiv_state(self, hub, sym, ctx) -> dict | None:
        """Live check of the vol + level + RSI divergence setup on the session's 1-minute bars."""
        try:
            from ..intraday import voldiv as vdm
            bars = ctx["session"]["bars"]
            sg = ctx.get("sigma")
            if not sg or not sg["in_window"] or len(bars) < 100:
                return None
            import numpy as np
            a = np.array([[x[1], x[2], x[3], x[4]] for x in bars], float)
            m = np.arange(1, len(a) + 1)
            b = vdm.tf_bars(m, a[:, 0], a[:, 1], a[:, 2], a[:, 3], 5)
            if b is None or len(b["c"]) < 20:
                return None
            r = vdm.rsi(b["c"])
            n_last = len(b["c"]) - 1                       # the bar that just confirmed
            ref = {"sd": sg["sd_px"] / sg["pc"], "gs": 0.2}
            for n in range(max(15, n_last - 3), n_last):
                for side in (1, -1):
                    p = vdm.divergence(b, r, n, side)
                    if p is None:
                        continue
                    if (b["c"][n_last] - (b["h"][n] if side > 0 else b["l"][n])) * side <= 0:
                        continue
                    legs = [vdm.leg_z(b, q, ref["sd"], ref["gs"], 390.0, 5, sg["pc"]) for q in range(max(6, n - 30), n + 1)]
                    z = min(legs) if side > 0 else max(legs)
                    if z * side > -1.5:
                        continue
                    ext = float(b["l"][n:].min() if side > 0 else b["h"][n:].max())
                    lv = ctx["levels"]
                    levels = {k: lv.get(k) for k in ("prev_high", "prev_low", "prev_close")}
                    ol = ctx.get("optlv") or {}
                    levels.update({k: ol.get(k) for k in ("call_wall", "put_wall", "flip", "max_pain")})
                    hit = vdm.near_level(float(b["l"][n] if side > 0 else b["h"][n]), levels, 0.25 * sg["sd_px"])
                    if not hit:
                        continue
                    return {"side": side, "ext": ext, "sd_px": sg["sd_px"], "z": z, "level": vdm.LEVEL_NAMES.get(hit[0], hit[0]),
                            "level_px": hit[2], "rsi_now": float(r[n]), "rsi_prior": float(r[p])}
        except Exception:  # noqa: BLE001
            return None
        return None

    def _opt_levels(self, hub, sym) -> dict | None:
        from ..options import chains
        if sym not in chains.SUPPORTED:
            return None
        from ..options.levels import quick_levels
        return quick_levels(hub.md, sym)

    def _ng_state(self, hub) -> dict | None:
        try:
            from ..natgas.dynamics import quick_state
            return quick_state(hub.md, hub.md.settings)
        except Exception:  # noqa: BLE001
            return None

    def _create(self, hub, sym, plan, snap, news, reg, ng=None) -> dict | None:
        side0 = plan["side"]
        if ng and ng["policy"] and side0 < 0 and plan["horizon"].startswith("Swing"):
            return None                                  # winter policy: no swing shorts in natural gas
        c = universe.get(sym)
        now = time.time()
        side = plan["side"]
        risk_pts = abs(plan["entry"] - plan["stop"])
        stop_ticks = max(1, int(round(risk_pts / c.tick_size)))
        # confidence: independent confirmations, 1-3 stars
        conf, why = 1, []
        if (side > 0 and snap["day"]["score"] > 15) or (side < 0 and snap["day"]["score"] < -15) or plan["horizon"].startswith("Swing"):
            conf += 1
            why.append("intraday composite agrees")
        reg_dir = {"UP": 1, "DOWN": -1}.get(reg["direction"], 0)
        if (plan["style"] in ("Breakout", "Trend", "Momentum", "Swing") and reg_dir == side) or \
                (plan["style"] == "Reversion" and reg["kind"] == "range"):
            conf += 1
            why.append("regime fits the setup")
        if news and news.get("count") and news["score"] * side > 20:
            conf += 1
            why.append("news flow agrees")
        policy_note = None
        if ng and ng["policy"]:
            if side < 0:
                conf -= 1
                why.append("winter policy: short downgraded")
                policy_note = "Winter policy: shorts are intraday-only at HALF size (upside spikes are bigger than drops)"
            elif ng["bias"] == "BULLISH" or (ng["rev_hdd"] or 0) >= 10:
                conf += 1
                why.append("colder forecast")
        conf = max(1, min(3, conf))
        size = hub.prop.risk_size(sym, stop_ticks, 20, hub.prices())
        micro = None
        if sym in MICRO:
            micro = hub.prop.risk_size(MICRO[sym], stop_ticks, 20, hub.prices())
            micro["symbol"] = MICRO[sym]
        if policy_note:
            size["contracts"] = size["contracts"] // 2
            if micro:
                micro["contracts"] = micro["contracts"] // 2
            plan = {**plan, "reasons": plan["reasons"] + [policy_note]}
        rr1 = abs(plan["tp1"] - plan["entry"]) / risk_pts
        rr2 = abs(plan["tp2"] - plan["entry"]) / risk_pts
        status = "ACTIVE" if plan["entry_type"] == "market" else "PENDING"
        sig = {
            "id": uuid.uuid4().hex[:10], "symbol": sym, "name_full": c.name, **{k: plan[k] for k in (
                "setup", "name", "style", "timeframe", "horizon", "grade", "side", "entry_type", "entry", "stop", "tp1",
                "tp2", "reasons", "group")}, "invalidate_on_stop": plan.get("invalidate_on_stop", True),
            "direction": "LONG" if side > 0 else "SHORT", "status": status, "outcome": None,
            "created": now, "expires": now + plan["expires_in"], "filled": now if status == "ACTIVE" else None,
            "fill": plan["entry"] if status == "ACTIVE" else None, "closed": None, "exit": None,
            "stop_initial": plan["stop"], "tp1_hit": False, "r": None,
            "risk_ticks": stop_ticks, "risk_usd": round(stop_ticks * c.tick_value, 2),
            "rr1": round(rr1, 2), "rr2": round(rr2, 2), "confidence": conf, "confidence_why": why,
            "size": {"contracts": size["contracts"], "risk_per_contract": size["risk_per_contract"],
                     "micro": micro and {"symbol": micro["symbol"], "contracts": micro["contracts"]}},
            "price_at_signal": hub.md.sessions[sym].last,
        }
        self.signals[sig["id"]] = sig
        return sig

    # ------------------------------------------------------------------ lifecycle
    def on_prices(self, prices: dict[str, float]) -> list[dict]:
        events, now = [], time.time()
        for s in list(self.signals.values()):
            if s["status"] not in OPEN:
                continue
            px = prices.get(s["symbol"])
            if px is None:
                continue
            side = s["side"]
            if s["status"] == "PENDING":
                beyond_stop = (px - s["stop"]) * side <= 0
                if s["entry_type"] == "stop":
                    trig = (px - s["entry"]) * side >= 0
                    if beyond_stop and s.get("invalidate_on_stop", True):   # moved away through the stop: setup failed
                        events.append(self._close(s, "CANCELLED", "INVALIDATED", None, now))
                        continue
                else:
                    trig = (px - s["entry"]) * side <= 0     # limit touched (a gap through the stop still fills first)
                if trig:
                    s.update(status="ACTIVE", filled=now, fill=s["entry"])
                    events.append(self._event("activated", s))
                    for o in self.signals.values():           # OCO: cancel the other side
                        if o is not s and s["group"] and o["group"] == s["group"] and o["status"] == "PENDING":
                            events.append(self._close(o, "CANCELLED", "OCO", None, now))
                    if beyond_stop:                          # filled and stopped in the same tick: an honest -1R
                        events.append(self._close(s, "CLOSED", "STOPPED", s["stop"], now))
                elif now > s["expires"]:
                    events.append(self._close(s, "EXPIRED", "NOT FILLED", None, now))
                continue
            # ACTIVE
            if (px - s["stop"]) * side <= 0:
                events.append(self._close(s, "CLOSED", "BREAKEVEN" if s["tp1_hit"] else "STOPPED", s["stop"], now))
            elif (px - s["tp2"]) * side >= 0:
                events.append(self._close(s, "CLOSED", "TARGET", s["tp2"], now))
            elif not s["tp1_hit"] and (px - s["tp1"]) * side >= 0:
                s["tp1_hit"] = True
                s["stop"] = s["fill"]                        # move the stop to breakeven
                events.append(self._event("tp1", s))
            elif now > s["expires"]:
                events.append(self._close(s, "CLOSED", "TIME", px, now))
        if events:
            self.save()
        return events

    def _close(self, s, status, outcome, exit_px, now) -> dict:
        s.update(status=status, outcome=outcome, closed=now, exit=exit_px)
        risk = abs(s["fill"] - s["stop_initial"]) if s["fill"] is not None else None
        if exit_px is not None and risk:
            r_exit = (exit_px - s["fill"]) * s["side"] / risk
            r_tp1 = (s["tp1"] - s["fill"]) * s["side"] / risk
            s["r"] = round(0.5 * r_tp1 + 0.5 * r_exit if s["tp1_hit"] else r_exit, 2)
        self._cooldown[(s["symbol"], s["setup"], s["side"] if s["setup"] in ("orb", "chameleon", "wizard") else 0)] = now
        return self._event("closed", s)

    def dismiss(self, sid: str) -> dict | None:
        s = self.signals.get(sid)
        if not s or s["status"] not in OPEN:
            return None
        ev = self._close(s, "CANCELLED", "DISMISSED", None, time.time())
        self.save()
        return ev

    # ------------------------------------------------------------------ events & notifications
    def _event(self, kind: str, s: dict) -> dict:
        f = lambda v: _fmt(s["symbol"], v)  # noqa: E731
        head = {"created": "NEW SIGNAL", "activated": "SIGNAL ACTIVATED", "tp1": "TP1 HIT", "closed": "SIGNAL CLOSED"}[kind]
        if kind == "created":
            how = {"stop": "on a break of", "limit": "at", "market": "now at"}[s["entry_type"]]
            text = (f"{head}: {s['direction']} {s['symbol']} {how} {f(s['entry'])} · SL {f(s['stop'])} · "
                    f"TP1 {f(s['tp1'])} · TP2 {f(s['tp2'])} · {s['name']} ({s['timeframe']}, {s['horizon']}) · {'★' * s['confidence']}")
        elif kind == "activated":
            text = (f"{head}: {s['direction']} {s['symbol']} filled {f(s['fill'])} · SL {f(s['stop'])} · "
                    f"TP1 {f(s['tp1'])} · TP2 {f(s['tp2'])} · {s['name']}")
        elif kind == "tp1":
            text = f"{head}: {s['symbol']} {s['direction']} reached {f(s['tp1'])}. Take half, stop to breakeven {f(s['stop'])}"
        else:
            r = f" · {s['r']:+.2f}R" if s["r"] is not None else ""
            text = f"{head}: {s['symbol']} {s['direction']} {s['outcome']}{' at ' + f(s['exit']) if s['exit'] is not None else ''}{r} · {s['name']}"
        notify.push(kind, text, {"event": kind, "signal": s})
        return {"event": kind, "text": text, "signal": dict(s)}

    # ------------------------------------------------------------------ queries
    def list(self, status: str | None = None, symbol: str | None = None, limit: int = 200) -> list[dict]:
        out = sorted(self.signals.values(), key=lambda s: s["created"], reverse=True)
        if status == "open":
            out = [s for s in out if s["status"] in OPEN]
        elif status == "closed":
            out = [s for s in out if s["status"] not in OPEN]
        if symbol:
            sym = universe.get(symbol).data_symbol
            out = [s for s in out if s["symbol"] == sym]
        return out[:limit]

    def stats(self, exclude: set | None = None) -> dict:
        pool = [s for s in self.signals.values() if not exclude or s.get("setup") not in exclude]
        done = [s for s in pool if s["r"] is not None]
        def agg(rows):
            if not rows:
                return {"n": 0}
            rs = [s["r"] for s in rows]
            return {"n": len(rs), "win_pct": round(100 * sum(r > 0 for r in rs) / len(rs), 1),
                    "avg_r": round(sum(rs) / len(rs), 2), "total_r": round(sum(rs), 2)}
        by = {}
        for s in done:
            by.setdefault(s["name"], []).append(s)
        counts = {}
        for s in pool:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        return {"overall": agg(done), "by_setup": {k: agg(v) for k, v in sorted(by.items())}, "counts": counts,
                "channels": notify.channels()}
