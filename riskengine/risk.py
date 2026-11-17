"""Volatility, beta, correlation and risk-contribution analytics."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from riskengine.config import TRADING_DAYS


@dataclass(frozen=True)
class RiskSummary:
    """Headline risk statistics for a portfolio."""

    annual_volatility: float
    daily_volatility: float
    beta: float
    benchmark_annual_volatility: float
    correlation_to_benchmark: float
    annual_return: float


def asset_betas(asset_returns: pd.DataFrame, benchmark_returns: pd.Series) -> pd.Series:
    """Return each asset's beta to the benchmark over overlapping days."""
    betas = {}
    for ticker in asset_returns.columns:
        paired = pd.concat([asset_returns[ticker], benchmark_returns], axis=1).dropna()
        betas[ticker] = paired.iloc[:, 0].cov(paired.iloc[:, 1]) / paired.iloc[:, 1].var()
    return pd.Series(betas, name="beta")


def summarize(portfolio_returns: pd.Series, benchmark_returns: pd.Series) -> RiskSummary:
    """Compute annualized volatility, beta and correlation of the portfolio to the benchmark."""
    paired = pd.concat([portfolio_returns, benchmark_returns], axis=1, keys=["p", "b"]).dropna()
    daily_vol = paired["p"].std()
    return RiskSummary(
        annual_volatility=daily_vol * np.sqrt(TRADING_DAYS),
        daily_volatility=daily_vol,
        beta=paired["p"].cov(paired["b"]) / paired["b"].var(),
        benchmark_annual_volatility=paired["b"].std() * np.sqrt(TRADING_DAYS),
        correlation_to_benchmark=paired["p"].corr(paired["b"]),
        annual_return=(1 + paired["p"]).prod() ** (TRADING_DAYS / len(paired)) - 1,
    )


def risk_contributions(weights: pd.Series, asset_returns: pd.DataFrame) -> pd.DataFrame:
    """Decompose portfolio variance into each holding's contribution.

    Component contribution_i = w_i * (Cov @ w)_i, which sums to total portfolio
    variance. Dividing by variance gives each holding's share of total risk; a
    holding whose share exceeds its weight is adding more than its size suggests.
    """
    covariance = asset_returns[weights.index].cov().to_numpy()
    w = weights.to_numpy()
    marginal = covariance @ w
    portfolio_variance = w @ marginal
    annual_vol = np.sqrt(portfolio_variance * TRADING_DAYS)
    contribution = w * marginal / portfolio_variance

    table = pd.DataFrame(
        {
            "weight": w,
            "standalone_annual_vol": np.sqrt(np.diag(covariance) * TRADING_DAYS),
            "risk_contribution": contribution,
            "vol_contribution": contribution * annual_vol,
        },
        index=weights.index,
    )
    return table.sort_values("risk_contribution", ascending=False)
