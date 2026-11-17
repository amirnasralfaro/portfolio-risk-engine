"""Historical stress tests: replay past crises as instantaneous shocks to today's holdings."""

from dataclasses import dataclass

import pandas as pd

from riskengine.config import StressScenario


@dataclass(frozen=True)
class ScenarioShock:
    """Market moves over one historical window, ready to apply to the current portfolio."""

    scenario: StressScenario
    asset_returns: pd.Series
    proxied_assets: tuple[str, ...]
    benchmark_return: float
    vix_start: float
    vix_end: float


def _window_return(prices: pd.Series, start: str, end: str) -> float | None:
    """Total return from the last close on/before `start` to the last close on/before `end`.

    Returns None when the security wasn't trading at the start of the window.
    """
    history = prices.dropna()
    before_start = history[history.index <= start]
    before_end = history[history.index <= end]
    if before_start.empty or before_end.empty or before_start.index[-1] < pd.Timestamp(start) - pd.Timedelta(days=7):
        return None
    return before_end.iloc[-1] / before_start.iloc[-1] - 1


def build_shock(
    scenario: StressScenario,
    prices: pd.DataFrame,
    betas: pd.Series,
    benchmark: str,
    vix_ticker: str,
) -> ScenarioShock:
    """Measure each holding's move over the scenario window.

    Holdings that didn't exist yet (e.g. a 2008 replay of a company listed in
    2015) are given beta * benchmark return instead, so every position is shocked.
    """
    benchmark_return = _window_return(prices[benchmark], scenario.start, scenario.end)
    if benchmark_return is None:
        raise ValueError(f"No {benchmark} prices for the {scenario.name} window.")

    returns, proxied = {}, []
    for ticker in betas.index:
        actual = _window_return(prices[ticker], scenario.start, scenario.end) if ticker in prices else None
        if actual is None:
            proxied.append(ticker)
            actual = betas[ticker] * benchmark_return
        returns[ticker] = actual

    vix = prices[vix_ticker].dropna()
    return ScenarioShock(
        scenario=scenario,
        asset_returns=pd.Series(returns),
        proxied_assets=tuple(proxied),
        benchmark_return=benchmark_return,
        vix_start=float(vix[vix.index <= scenario.start].iloc[-1]),
        vix_end=float(vix[vix.index <= scenario.end].iloc[-1]),
    )


def portfolio_shock_pnl(shock: ScenarioShock, market_values: pd.Series) -> float:
    """Dollar P&L of the current holdings under the scenario's moves."""
    return float((market_values * shock.asset_returns.reindex(market_values.index)).sum())
