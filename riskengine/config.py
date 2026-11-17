"""Central settings for the risk engine.

Every model assumption lives here so the report can state exactly what was used.
"""

from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
REPORTS_DIR = PROJECT_ROOT / "reports"
DEFAULT_DB_PATH = DATA_DIR / "risk.db"

BERKSHIRE_CIK = "1067983"
BENCHMARK = "SPY"
VIX_TICKER = "^VIX"
RISK_FREE_TICKER = "^IRX"  # 13-week T-bill yield, quoted in percent
ES_FUTURES_TICKER = "ES=F"

TRADING_DAYS = 252


@dataclass(frozen=True)
class StressScenario:
    """A historical window replayed as an instantaneous shock to today's portfolio."""

    name: str
    start: str
    end: str
    description: str


STRESS_SCENARIOS = (
    StressScenario(
        "2008 financial crisis",
        "2008-09-12",
        "2009-03-09",
        "Lehman bankruptcy weekend to the March 2009 market bottom",
    ),
    StressScenario(
        "COVID crash (Feb-Mar 2020)",
        "2020-02-19",
        "2020-03-23",
        "S&P 500 record high to the pandemic low",
    ),
    StressScenario(
        "2022 rate shock",
        "2022-01-03",
        "2022-10-12",
        "Start of the Fed hiking cycle to the 2022 bear-market low",
    ),
)


@dataclass(frozen=True)
class RiskSettings:
    """Parameters for the VaR, backtest and hedging models."""

    history_years: int = 3
    confidence_levels: tuple[float, ...] = (0.95, 0.99)
    monte_carlo_paths: int = 100_000
    random_seed: int = 42
    backtest_window: int = 250
    min_history_days: int = 200
    put_moneyness: float = 0.95
    put_days_to_expiry: int = 30
    spy_dividend_yield: float = 0.013
    es_multiplier: float = 50.0
    es_initial_margin_per_contract: float = 25_000.0
    equity_risk_premium: float = 0.05
    hedge_ratio: float = 1.0
    stress_scenarios: tuple[StressScenario, ...] = field(default=STRESS_SCENARIOS)
