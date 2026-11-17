"""Tests for historical stress-scenario construction."""

import pandas as pd
import pytest

from riskengine.config import StressScenario
from riskengine.stress import build_shock, portfolio_shock_pnl

SCENARIO = StressScenario("test crash", "2020-01-03", "2020-01-08", "")


@pytest.fixture
def prices():
    """SPY falls 20%; OLD exists throughout; NEW only lists after the window starts."""
    dates = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08"])
    return pd.DataFrame(
        {
            "SPY": [100, 100, 90, 85, 80],
            "OLD": [50, 50, 40, 35, 25],
            "NEW": [None, None, None, 10, 9],
            "^VIX": [15, 15, 30, 40, 45],
        },
        index=dates,
    )


def test_actual_and_proxied_returns(prices):
    shock = build_shock(SCENARIO, prices, pd.Series({"OLD": 1.5, "NEW": 2.0}), "SPY", "^VIX")

    assert shock.benchmark_return == pytest.approx(-0.20)
    assert shock.asset_returns["OLD"] == pytest.approx(-0.50)
    assert shock.asset_returns["NEW"] == pytest.approx(-0.40)
    assert shock.proxied_assets == ("NEW",)
    assert (shock.vix_start, shock.vix_end) == (15, 45)


def test_portfolio_pnl(prices):
    shock = build_shock(SCENARIO, prices, pd.Series({"OLD": 1.5, "NEW": 2.0}), "SPY", "^VIX")

    assert portfolio_shock_pnl(shock, pd.Series({"OLD": 1_000.0, "NEW": 500.0})) == pytest.approx(-700.0)
