"""Subscription tiers and what each one unlocks.

Gating is by API path prefix (see FEATURE_PATHS), enforced once in middleware, so new endpoints only
need a line here. The frontend reads /api/auth/me to show locks and the plans page.
"""
from __future__ import annotations

TIERS = ["free", "pro", "premium", "ultimate"]
RANK = {t: i for i, t in enumerate(TIERS)}

PLANS = {
    "free": {"name": "Free", "price_month": 0, "tagline": "Fundamentals and the Nat Gas Desk",
             "features": ["Market monitor (delayed)", "Nat Gas Desk: curve, storage, supply & demand, weather, seasonality",
                          "COT positioning", "Supply & demand screen", "News feed and market alerts"]},
    "pro": {"name": "Pro", "price_month": 34, "tagline": "The prop desk: trade inside your firm's rules",
            "features": ["Everything in Free",
                         "Prop rules monitor: drawdown, daily loss, consistency and contract limits, live",
                         "Order ticket with automatic stop and target for your limit or market order: sized under your "
                         "firm's rules, with how the same order went in past sessions",
                         "Paper trading with OCO brackets and a trade log",
                         "Index Desk: Dow 30 weights, scenarios, YM/ES/NQ divergence",
                         "Backtest lab: run, optimise, walk-forward, Monte Carlo",
                         "Notifications (Discord, Telegram, webhook) and 25 custom price/indicator alerts"]},
    "premium": {"name": "Premium", "price_month": 89, "tagline": "CHAMELEON, WIZARD and Signal Lab",
                "features": ["Everything in Pro",
                             "CHAMELEON market playbook: daily regime, noise-based minimum stop, release lockouts, micro sizing",
                             "WIZARD pass planner: Monte Carlo of your own statistics under your firm's rules",
                             "Signal Lab: test your own setups on years of real 1-minute bars, with honest verdicts and a "
                             "prop replay of the trades",
                             "Prop Copilot AI (200 questions / month)",
                             "Options & gamma (GEX, walls, skew), levels and intraday research"]},
    "ultimate": {"name": "Ultimate", "price_month": 229, "tagline": "Multi-account prop trading",
                 "features": ["Everything in Premium", "Prop Copilot fair-use (1,000 questions / month)",
                              "Multiple prop accounts and firms",
                              "Broker linking for live order routing (coming to the hosted app)",
                              "Priority support and feature requests"]},
}

LIMITS = {
    "free": {"copilot_month": 0, "alerts": 1, "workspaces": 1},
    "pro": {"copilot_month": 0, "alerts": 25, "workspaces": 1},
    "premium": {"copilot_month": 200, "alerts": 100, "workspaces": 1},
    "ultimate": {"copilot_month": 1000, "alerts": 500, "workspaces": 5},
}

# (path prefix, minimum tier). The longest matching prefix wins; unlisted /api paths are free.
FEATURE_PATHS: list[tuple[str, str]] = [
    ("/api/insider", "pro"), ("/api/tsignals", "pro"), ("/api/matrix", "pro"), ("/api/forecast", "pro"),
    ("/api/backtest", "pro"), ("/api/prop", "pro"), ("/api/orders", "pro"), ("/api/intraday/", "pro"),
    ("/api/alerts/rules", "pro"), ("/api/indices", "pro"), ("/api/chameleon", "premium"), ("/api/wizard", "premium"), ("/api/shadow", "premium"), ("/api/lab", "premium"), ("/api/agent", "premium"),
    ("/api/options", "premium"), ("/api/backtest/gammascalp", "premium"), ("/api/backtest/gamma-regime", "premium"),
    ("/api/strategy", "premium"), ("/api/intraday/research", "premium"), ("/api/intraday/topdown", "premium"),
    ("/api/copilot", "premium"),
    ("/api/workspaces", "ultimate"),
]

# Frontend views -> minimum tier (locks shown on the tabs)
VIEW_TIERS = {"IDX": "pro", "CHM": "premium", "WIZ": "premium", "LAB": "premium", "AGENT": "premium", "DT": "pro", "TS": "pro", "SIG": "pro", "FCST": "pro", "PROP": "pro", "BT": "pro",
              "OPT": "premium", "GS": "premium", "LX": "premium", "IR": "premium", "COP": "premium"}


def required_tier(path: str) -> str:
    best, tier = -1, "free"
    for prefix, t in FEATURE_PATHS:
        if path.startswith(prefix) and len(prefix) > best:
            best, tier = len(prefix), t
    return tier


def allows(user_tier: str, needed: str) -> bool:
    return RANK.get(user_tier, 0) >= RANK[needed]
