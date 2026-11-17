"""Value at Risk and expected shortfall: historical, parametric and Monte Carlo, plus backtesting.

Conventions: VaR and expected shortfall are reported as positive numbers meaning
a loss (dollars or fraction of portfolio value, matching the input's units).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats


@dataclass(frozen=True)
class RiskMeasure:
    """VaR and expected shortfall at one confidence level."""

    confidence: float
    var: float
    expected_shortfall: float


def historical_var_es(pnl: np.ndarray, confidence: float) -> RiskMeasure:
    """VaR and ES from an empirical P&L distribution (historical or simulated).

    VaR is the loss at the (1 - confidence) quantile; ES is the average of the
    outcomes at or beyond that quantile.
    """
    pnl = np.asarray(pnl, dtype=float)
    threshold = np.quantile(pnl, 1 - confidence)
    tail = pnl[pnl <= threshold]
    return RiskMeasure(confidence, -threshold, -tail.mean())


def parametric_var_es(mean: float, std: float, confidence: float) -> RiskMeasure:
    """VaR and ES under a normal distribution with the given mean and standard deviation."""
    z = stats.norm.ppf(1 - confidence)
    var = -(mean + z * std)
    expected_shortfall = -(mean - std * stats.norm.pdf(z) / (1 - confidence))
    return RiskMeasure(confidence, var, expected_shortfall)


def simulate_joint_returns(
    returns: pd.DataFrame, paths: int, seed: int
) -> pd.DataFrame:
    """Draw one-day joint scenarios from a multivariate normal fitted to `returns`.

    Uses the sample mean vector and covariance matrix, so correlations between
    holdings (and any extra columns such as SPY or VIX changes) are preserved.
    """
    clean = returns.dropna()
    rng = np.random.default_rng(seed)
    draws = rng.multivariate_normal(
        clean.mean().to_numpy(), clean.cov().to_numpy(), size=paths, method="cholesky"
    )
    return pd.DataFrame(draws, columns=returns.columns)


@dataclass(frozen=True)
class KupiecResult:
    """Outcome of Kupiec's proportion-of-failures test for one VaR model."""

    method: str
    confidence: float
    observations: int
    exceptions: int
    expected_exceptions: float
    likelihood_ratio: float
    p_value: float

    @property
    def exception_rate(self) -> float:
        """Observed fraction of days on which the loss exceeded VaR."""
        return self.exceptions / self.observations

    @property
    def passes(self) -> bool:
        """True if the exception count is consistent with the VaR level at the 5% significance level."""
        return self.p_value >= 0.05


def kupiec_test(exceptions: int, observations: int, confidence: float, method: str = "") -> KupiecResult:
    """Kupiec (1995) proportion-of-failures likelihood-ratio test.

    Under the null hypothesis that the model is correct, exceptions follow a
    binomial distribution with probability p = 1 - confidence, and the LR
    statistic is chi-squared with one degree of freedom.
    """
    p = 1 - confidence
    observed = exceptions / observations

    def log_likelihood(prob: float) -> float:
        # Handles prob = 0 or 1 by treating 0 * log(0) as 0.
        hits = exceptions * np.log(prob) if exceptions else 0.0
        misses = (observations - exceptions) * np.log(1 - prob) if observations - exceptions else 0.0
        return hits + misses

    likelihood_ratio = -2 * (log_likelihood(p) - log_likelihood(observed))
    p_value = 1 - stats.chi2.cdf(likelihood_ratio, df=1)
    return KupiecResult(
        method, confidence, observations, exceptions, p * observations, likelihood_ratio, p_value
    )


def rolling_var_forecasts(
    asset_returns: pd.DataFrame,
    weights: pd.Series,
    confidence: float,
    window: int,
    monte_carlo_paths: int,
    seed: int,
) -> pd.DataFrame:
    """Forecast next-day VaR (fraction of value) using only the prior `window` days.

    Each day's forecast is compared with that day's realized portfolio return,
    which is what a risk desk would have seen in real time. Weights are held at
    today's values throughout.
    """
    aligned = asset_returns[weights.index].dropna()
    w = weights.to_numpy()
    portfolio = aligned.to_numpy() @ w
    rng = np.random.default_rng(seed)
    z = stats.norm.ppf(1 - confidence)

    rows = []
    for t in range(window, len(aligned)):
        history = aligned.iloc[t - window : t].to_numpy()
        history_portfolio = portfolio[t - window : t]
        mean_vec = history.mean(axis=0)
        covariance = np.cov(history, rowvar=False)
        portfolio_mean = mean_vec @ w
        portfolio_std = np.sqrt(w @ covariance @ w)

        simulated = rng.multivariate_normal(mean_vec, covariance, size=monte_carlo_paths, method="cholesky") @ w
        rows.append(
            {
                "date": aligned.index[t],
                "realized": portfolio[t],
                "historical": -np.quantile(history_portfolio, 1 - confidence),
                "parametric": -(portfolio_mean + z * portfolio_std),
                "monte_carlo": -np.quantile(simulated, 1 - confidence),
            }
        )
    return pd.DataFrame(rows).set_index("date")


def backtest(forecasts: pd.DataFrame, confidence: float) -> list[KupiecResult]:
    """Count VaR exceptions for each method in `forecasts` and run the Kupiec test."""
    losses = -forecasts["realized"]
    results = []
    for method in ("historical", "parametric", "monte_carlo"):
        exceptions = int((losses > forecasts[method]).sum())
        results.append(kupiec_test(exceptions, len(forecasts), confidence, method))
    return results
