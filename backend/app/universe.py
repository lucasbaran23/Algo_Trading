"""Tradable commodity futures universe and contract specifications."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass

from . import config as _config

_ENV = _config.ENV_INFO          # importing config loads .env first, so MARKETS below is honoured


@dataclass(frozen=True)
class Contract:
    symbol: str            # root symbol, e.g. "CL"
    name: str
    sector: str            # Indices / Energy / Metals / Grains / Softs / Livestock
    exchange: str
    tick_size: float       # minimum price increment
    point_value: float     # USD per 1.0 price move per contract
    yahoo: str             # Yahoo Finance continuous symbol (live price adapter)
    cftc_code: str         # CFTC contract market code (COT reports)
    sim_price: float       # starting level for the simulator
    sim_vol: float         # annualised volatility for the simulator
    season_peak_month: int  # month where seasonal strength peaks (simulator + priors)
    eia_series: str = ""   # EIA weekly inventory series id, if any
    parent: str = ""       # micro contracts share data with their parent

    @property
    def tick_value(self) -> float:
        return round(self.tick_size * self.point_value, 4)

    @property
    def financial(self) -> bool:
        """Financial futures use the CFTC TFF report (leveraged funds / asset managers)."""
        return self.sector == "Indices"

    @property
    def data_symbol(self) -> str:
        return self.parent or self.symbol

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tick_value"] = self.tick_value
        return d


ALL_CONTRACTS: list[Contract] = [
    # Equity index futures (CME). COT comes from the CFTC Traders in Financial Futures report.
    Contract("ES", "E-mini S&P 500", "Indices", "CME", 0.25, 50, "ES=F", "13874A", 6800.0, 0.17, 12),
    Contract("NQ", "E-mini Nasdaq-100", "Indices", "CME", 0.25, 20, "NQ=F", "209742", 25000.0, 0.22, 12),
    Contract("YM", "E-mini Dow ($5)", "Indices", "CBOT", 1.0, 5, "YM=F", "124603", 47000.0, 0.16, 12),
    # Energy
    Contract("CL", "WTI Crude Oil", "Energy", "NYMEX", 0.01, 1000, "CL=F", "067651", 68.0, 0.34, 6, "PET.WCESTUS1.W"),
    Contract("NG", "Henry Hub Natural Gas", "Energy", "NYMEX", 0.001, 10000, "NG=F", "023651", 3.40, 0.60, 1, "NG.NW2_EPG0_SWO_R48_BCF.W"),
    Contract("RB", "RBOB Gasoline", "Energy", "NYMEX", 0.0001, 42000, "RB=F", "111659", 2.05, 0.36, 4, "PET.WGTSTUS1.W"),
    Contract("HO", "NY Harbor ULSD", "Energy", "NYMEX", 0.0001, 42000, "HO=F", "022651", 2.30, 0.33, 11, "PET.WDISTUS1.W"),
    # Metals
    Contract("GC", "Gold", "Metals", "COMEX", 0.1, 100, "GC=F", "088691", 4100.0, 0.18, 1),
    Contract("SI", "Silver", "Metals", "COMEX", 0.005, 5000, "SI=F", "084691", 48.0, 0.30, 2),
    Contract("HG", "Copper", "Metals", "COMEX", 0.0005, 25000, "HG=F", "085692", 5.00, 0.24, 3),
    Contract("PL", "Platinum", "Metals", "NYMEX", 0.1, 50, "PL=F", "076651", 1500.0, 0.28, 2),
    # Grains (prices in cents/bu)
    Contract("ZC", "Corn", "Grains", "CBOT", 0.25, 50, "ZC=F", "002602", 440.0, 0.22, 6),
    Contract("ZS", "Soybeans", "Grains", "CBOT", 0.25, 50, "ZS=F", "005602", 1080.0, 0.18, 7),
    Contract("ZW", "Chicago SRW Wheat", "Grains", "CBOT", 0.25, 50, "ZW=F", "001602", 540.0, 0.28, 5),
    # Softs
    Contract("KC", "Coffee C", "Softs", "ICE US", 0.05, 375, "KC=F", "083731", 380.0, 0.36, 9),
    Contract("SB", "Sugar No. 11", "Softs", "ICE US", 0.01, 1120, "SB=F", "080732", 15.5, 0.30, 3),
    Contract("CC", "Cocoa", "Softs", "ICE US", 1.0, 10, "CC=F", "073732", 6000.0, 0.45, 10),
    Contract("CT", "Cotton No. 2", "Softs", "ICE US", 0.01, 500, "CT=F", "033661", 66.0, 0.24, 7),
    # Livestock
    Contract("LE", "Live Cattle", "Livestock", "CME", 0.025, 400, "LE=F", "057642", 230.0, 0.16, 3),
    Contract("HE", "Lean Hogs", "Livestock", "CME", 0.025, 400, "HE=F", "054642", 85.0, 0.28, 6),
    # Micros (popular with prop accounts) share data with the parent
    Contract("MCL", "Micro WTI Crude", "Energy", "NYMEX", 0.01, 100, "MCL=F", "067651", 68.0, 0.34, 6, parent="CL"),
    Contract("MGC", "Micro Gold", "Metals", "COMEX", 0.1, 10, "MGC=F", "088691", 4100.0, 0.18, 1, parent="GC"),
    Contract("QG", "E-mini Henry Hub Natural Gas", "Energy", "NYMEX", 0.005, 2500, "QG=F", "023651", 3.40, 0.60, 1, parent="NG"),
    Contract("MNG", "Micro Henry Hub Natural Gas", "Energy", "NYMEX", 0.001, 1000, "MNG=F", "023651", 3.40, 0.60, 1, parent="NG"),
    Contract("MES", "Micro E-mini S&P 500", "Indices", "CME", 0.25, 5, "MES=F", "13874A", 6800.0, 0.17, 12, parent="ES"),
    Contract("MNQ", "Micro E-mini Nasdaq-100", "Indices", "CME", 0.25, 2, "MNQ=F", "209742", 25000.0, 0.22, 12,
             parent="NQ"),
    Contract("MYM", "Micro E-mini Dow", "Indices", "CBOT", 1.0, 0.5, "MYM=F", "124603", 47000.0, 0.16, 12, parent="YM"),
]

# Focus mode. MARKETS=mvp (default): the launch markets and their micros. MARKETS=all: every market above.
# A comma-separated list of roots also works, e.g. MARKETS=ES,NQ,NG.
MVP_ROOTS = ("ES", "NQ", "YM", "GC", "CL", "NG")


def select(market_set: str) -> list[Contract]:
    m = (market_set or "mvp").strip().lower()
    if m == "all":
        return list(ALL_CONTRACTS)
    roots = set(MVP_ROOTS) if m == "mvp" else {x.strip().upper() for x in m.split(",") if x.strip()}
    return [c for c in ALL_CONTRACTS if c.data_symbol in roots]


MARKET_SET = os.getenv("MARKETS", "mvp")
CONTRACTS: list[Contract] = select(MARKET_SET) or list(ALL_CONTRACTS)
BY_SYMBOL: dict[str, Contract] = {c.symbol: c for c in CONTRACTS}
DATA_SYMBOLS: list[str] = [c.symbol for c in CONTRACTS if not c.parent]


def get(symbol: str) -> Contract:
    try:
        return BY_SYMBOL[symbol.upper()]
    except KeyError as exc:
        raise KeyError(f"Unknown symbol {symbol!r}") from exc
