"""Tests for VaR/ES estimators, the Kupiec test and risk contributions."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from riskengine import risk, var


def test_parametric_matches_textbook_values():
    measure = var.parametric_var_es(mean=0.0, std=0.01, confidence=0.99)

    assert measure.var == pytest.approx(0.023263, rel=1e-4)
    # Normal ES at 99%: sigma * pdf(z) / (1 - c) = 0.026652
    assert measure.expected_shortfall == pytest.approx(0.026652, rel=1e-4)


def test_historical_converges_to_parametric_for_normal_data():
    sample = np.random.default_rng(0).normal(0, 0.01, 500_000)
    historical = var.historical_var_es(sample, 0.95)
    parametric = var.parametric_var_es(0, 0.01, 0.95)

    assert historical.var == pytest.approx(parametric.var, rel=0.01)
    assert historical.expected_shortfall == pytest.approx(parametric.expected_shortfall, rel=0.01)
    assert historical.expected_shortfall > historical.var


def test_simulated_returns_preserve_correlation():
    rng = np.random.default_rng(1)
    base = rng.multivariate_normal([0, 0], [[1e-4, 8e-5], [8e-5, 1e-4]], size=5_000)
    simulated = var.simulate_joint_returns(pd.DataFrame(base, columns=["a", "b"]), 200_000, seed=2)

    assert simulated.corr().loc["a", "b"] == pytest.approx(0.8, abs=0.02)


def test_kupiec_accepts_expected_count_and_rejects_too_many():
    on_target = var.kupiec_test(exceptions=25, observations=500, confidence=0.95)
    too_many = var.kupiec_test(exceptions=60, observations=500, confidence=0.95)

    assert on_target.likelihood_ratio == pytest.approx(0.0, abs=1e-9)
    assert on_target.passes
    assert not too_many.passes


def test_kupiec_handles_zero_exceptions():
    result = var.kupiec_test(exceptions=0, observations=250, confidence=0.99)
    expected_lr = -2 * 250 * np.log(0.99)

    assert result.likelihood_ratio == pytest.approx(expected_lr)
    assert result.p_value == pytest.approx(1 - stats.chi2.cdf(expected_lr, 1))


def test_risk_contributions_sum_to_one():
    rng = np.random.default_rng(3)
    returns = pd.DataFrame(rng.normal(0, 0.01, (1_000, 3)), columns=["x", "y", "z"])
    weights = pd.Series([0.5, 0.3, 0.2], index=["x", "y", "z"])

    table = risk.risk_contributions(weights, returns)

    assert table["risk_contribution"].sum() == pytest.approx(1.0)


def test_rolling_backtest_on_normal_data_is_well_calibrated():
    rng = np.random.default_rng(4)
    returns = pd.DataFrame(
        rng.normal(0, 0.01, (1_250, 2)),
        columns=["a", "b"],
        index=pd.bdate_range("2020-01-01", periods=1_250),
    )
    forecasts = var.rolling_var_forecasts(returns, pd.Series([0.6, 0.4], index=["a", "b"]), 0.95, 250, 2_000, 5)
    results = var.backtest(forecasts, 0.95)

    assert len(forecasts) == 1_000
    for result in results:
        assert 0.03 < result.exception_rate < 0.07
