"""Tests for Black-Scholes pricing and hedge sizing."""

import numpy as np
import pytest
from scipy.stats import norm

from riskengine.config import RiskSettings
from riskengine.hedging import (
    MarketSnapshot,
    black_scholes_put,
    black_scholes_put_delta,
    size_futures_hedge,
    size_put_hedge,
)

MARKET = MarketSnapshot(spy_price=500.0, vix=20.0, risk_free_rate=0.04, es_price=5_000.0)


def black_scholes_call(spot, strike, years, rate, dividend_yield, volatility):
    """Reference call price used to check put-call parity."""
    d1 = (np.log(spot / strike) + (rate - dividend_yield + 0.5 * volatility**2) * years) / (
        volatility * np.sqrt(years)
    )
    d2 = d1 - volatility * np.sqrt(years)
    return spot * np.exp(-dividend_yield * years) * norm.cdf(d1) - strike * np.exp(-rate * years) * norm.cdf(d2)


def test_put_matches_known_value():
    # Hull, Options Futures and Other Derivatives: S=42, K=40, r=10%, sigma=20%, T=0.5 -> put 0.81
    assert black_scholes_put(42, 40, 0.5, 0.10, 0.0, 0.20) == pytest.approx(0.8086, abs=1e-4)


def test_put_call_parity():
    spot, strike, years, rate, q, vol = 500, 475, 30 / 365, 0.04, 0.013, 0.2
    put = black_scholes_put(spot, strike, years, rate, q, vol)
    call = black_scholes_call(spot, strike, years, rate, q, vol)

    assert call - put == pytest.approx(spot * np.exp(-q * years) - strike * np.exp(-rate * years))


def test_put_at_expiry_is_intrinsic():
    prices = black_scholes_put(np.array([450.0, 500.0]), 475, 0.0, 0.04, 0.0, 0.2)
    np.testing.assert_allclose(prices, [25.0, 0.0])


def test_delta_matches_finite_difference():
    bump = 0.01
    up = black_scholes_put(500 + bump, 475, 0.1, 0.04, 0.01, 0.2)
    down = black_scholes_put(500 - bump, 475, 0.1, 0.04, 0.01, 0.2)

    assert black_scholes_put_delta(500, 475, 0.1, 0.04, 0.01, 0.2) == pytest.approx((up - down) / (2 * bump), rel=1e-5)


def test_hedges_are_sized_to_beta_adjusted_exposure():
    settings = RiskSettings()
    puts = size_put_hedge(10_000_000, 0.8, MARKET, settings)
    futures = size_futures_hedge(10_000_000, 0.8, MARKET, settings)

    assert puts.contracts == 160  # $8m / (100 * $500)
    assert puts.strike == 475
    assert futures.contracts == -32  # $8m / (50 * $5,000)
    assert futures.pnl(-0.10) == pytest.approx(800_000)


def test_put_gains_more_than_it_costs_in_a_crash():
    puts = size_put_hedge(10_000_000, 1.0, MARKET, RiskSettings())

    assert puts.pnl(-0.20, 40.0) > 5 * puts.premium
    assert puts.pnl(0.0, 20.0) < 0  # one day of time decay
