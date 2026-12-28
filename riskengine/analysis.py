"""End-to-end pipeline: holdings -> prices -> risk, VaR, backtests, stress tests and hedges."""

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from riskengine import database, hedging, prices, risk, stress, var
from riskengine.config import (
    BENCHMARK,
    ES_FUTURES_TICKER,
    RISK_FREE_TICKER,
    VIX_TICKER,
    RiskSettings,
)
from riskengine.holdings import adjust_for_splits

logger = logging.getLogger(__name__)

UNHEDGED = "Unhedged"
METHODS = ("Historical", "Parametric", "Monte Carlo")
# A holding needs prices on nearly every day of the window to enter the risk model;
# otherwise the constant-weight portfolio history would shrink to its shortest member.
MIN_COVERAGE = 0.95


@dataclass
class HedgeComparison:
    """VaR/ES and stress results for one hedging strategy."""

    name: str
    measures: dict[str, list[var.RiskMeasure]]
    stress_pnl: dict[str, float]
    cost: dict[str, float]
    description: str


@dataclass
class RiskReport:
    """Everything the report needs, gathered in one place."""

    source: str
    as_of: str
    window_start: str
    window_end: str
    settings: RiskSettings
    holdings: pd.DataFrame
    excluded: pd.DataFrame
    portfolio_value: float
    summary: risk.RiskSummary
    contributions: pd.DataFrame
    correlation: pd.DataFrame
    portfolio_returns: pd.Series
    benchmark_returns: pd.Series
    backtest_forecasts: dict[float, pd.DataFrame]
    backtest_results: dict[float, list[var.KupiecResult]]
    shocks: list[stress.ScenarioShock]
    market: hedging.MarketSnapshot
    put_hedge: hedging.PutHedge
    futures_hedge: hedging.FuturesHedge
    comparisons: list[HedgeComparison] = field(default_factory=list)


def refresh_prices(connection: sqlite3.Connection, tickers: list[str], settings: RiskSettings) -> None:
    """Download prices from the earliest stress window through today and store them."""
    earliest = min(scenario.start for scenario in settings.stress_scenarios)
    start = (pd.Timestamp(earliest) - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    universe = sorted(set(tickers) | {BENCHMARK, VIX_TICKER})
    logger.info("Downloading daily prices for %d tickers since %s", len(universe), start)
    closes = prices.download_closes(universe, start=start)
    rows = database.upsert_prices(connection, closes)
    logger.info("Stored %d price rows", rows)


def _select_modeled_holdings(
    connection: sqlite3.Connection, holdings: pd.DataFrame, start: str, end: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split holdings into those with enough price history and those without."""
    tickers = list(holdings["ticker"])
    returns = database.asset_returns(connection, start, end, tickers + [BENCHMARK])
    required = MIN_COVERAGE * returns[BENCHMARK].count()
    coverage = returns[tickers].count()
    has_history = holdings["ticker"].map(coverage).fillna(0) >= required
    return holdings[has_history].reset_index(drop=True), holdings[~has_history].reset_index(drop=True)


def market_snapshot() -> hedging.MarketSnapshot:
    """Fetch today's SPY price, VIX, T-bill yield and front-month ES futures price."""
    return hedging.MarketSnapshot(
        spy_price=prices.latest_value(BENCHMARK),
        vix=prices.latest_value(VIX_TICKER),
        risk_free_rate=prices.latest_value(RISK_FREE_TICKER) / 100,
        es_price=prices.latest_value(ES_FUTURES_TICKER),
    )


def _measures_from_pnl(pnl: np.ndarray, settings: RiskSettings) -> list[var.RiskMeasure]:
    """VaR/ES at every configured confidence level from a P&L sample."""
    return [var.historical_var_es(pnl, level) for level in settings.confidence_levels]


def _parametric_measures(
    exposures: pd.Series, factor_returns: pd.DataFrame, settings: RiskSettings
) -> list[var.RiskMeasure]:
    """Delta-normal VaR/ES for a set of dollar exposures to the given return series."""
    clean = factor_returns[exposures.index].dropna()
    dollars = exposures.to_numpy()
    mean = float(clean.mean().to_numpy() @ dollars)
    std = float(np.sqrt(dollars @ clean.cov().to_numpy() @ dollars))
    return [var.parametric_var_es(mean, std, level) for level in settings.confidence_levels]


def run(
    connection: sqlite3.Connection,
    holdings: pd.DataFrame,
    source: str,
    settings: RiskSettings,
    download: bool = True,
    market: hedging.MarketSnapshot | None = None,
    report_date: str | None = None,
) -> RiskReport:
    """Run the full risk analysis for `holdings` (columns: ticker, shares[, issuer, cusip]).

    Pass a 13F's `report_date` (with a `reported_value_usd` column) to restate its share
    counts for later splits. CSV share counts are taken as current.
    """
    if download:
        refresh_prices(connection, list(holdings["ticker"]), settings)
    if report_date:
        holdings = adjust_for_splits(holdings, connection, report_date)

    window_end = date.today().isoformat()
    window_start = (date.today() - timedelta(days=round(365.25 * settings.history_years))).isoformat()

    database.replace_holdings(connection, holdings)
    modeled, excluded = _select_modeled_holdings(connection, holdings, window_start, window_end)
    if modeled.empty:
        raise RuntimeError("No holdings have enough price history to model.")
    for row in excluded.itertuples(index=False):
        logger.warning("Excluded %s (%s): insufficient price history", row.ticker, row.issuer)

    # The SQL weight and return queries run over whatever is in the holdings table.
    database.replace_holdings(connection, modeled)
    weights_table = database.portfolio_weights(connection)
    portfolio_value = float(weights_table["market_value"].sum())
    weights = weights_table.set_index("ticker")["weight"]
    market_values = weights_table.set_index("ticker")["market_value"]
    tickers = list(weights.index)
    return_columns = list(dict.fromkeys(tickers + [BENCHMARK]))

    excluded_values = excluded.copy()
    if not excluded.empty:
        latest = database.price_history(connection, list(excluded["ticker"]), window_start, window_end).ffill()
        last_close = latest.iloc[-1] if not latest.empty else pd.Series(dtype=float)
        excluded_values["market_value"] = excluded_values["shares"] * excluded_values["ticker"].map(last_close)

    asset_returns = database.asset_returns(connection, window_start, window_end, return_columns)
    portfolio_returns = database.portfolio_returns(connection, window_start, window_end)
    benchmark_returns = asset_returns[BENCHMARK].dropna()
    vix_history = database.price_history(connection, [VIX_TICKER], window_start, window_end)[VIX_TICKER]
    vix_log_change = np.log(vix_history).diff().rename(VIX_TICKER)

    summary = risk.summarize(portfolio_returns, benchmark_returns)
    contributions = risk.risk_contributions(weights, asset_returns[tickers].dropna())
    betas = risk.asset_betas(asset_returns[tickers], benchmark_returns)
    as_of = weights_table["price_date"].max()
    logger.info("Portfolio value $%.0f across %d holdings, beta %.2f", portfolio_value, len(tickers), summary.beta)

    logger.info("Backtesting VaR over rolling %d-day windows", settings.backtest_window)
    forecasts, results = {}, {}
    for level in settings.confidence_levels:
        forecasts[level] = var.rolling_var_forecasts(
            asset_returns[tickers], weights, level, settings.backtest_window, 10_000, settings.random_seed
        )
        results[level] = var.backtest(forecasts[level], level)

    scenario_prices = database.price_history(
        connection, return_columns + [VIX_TICKER], "1990-01-01", window_end
    )
    shocks = [
        stress.build_shock(scenario, scenario_prices, betas, BENCHMARK, VIX_TICKER)
        for scenario in settings.stress_scenarios
    ]

    market = market or market_snapshot()
    put_hedge = hedging.size_put_hedge(portfolio_value, summary.beta, market, settings)
    futures_hedge = hedging.size_futures_hedge(portfolio_value, summary.beta, market, settings)

    # Joint one-day history of holdings, SPY and VIX: the common input to every method.
    factors = pd.concat([asset_returns, vix_log_change], axis=1, sort=True).dropna()
    historical = factors.join(portfolio_returns, how="inner")
    simulated = var.simulate_joint_returns(factors, settings.monte_carlo_paths, settings.random_seed)
    simulated_portfolio_pnl = simulated[tickers].to_numpy() @ market_values.to_numpy()

    report = RiskReport(
        source=source,
        as_of=as_of,
        window_start=str(portfolio_returns.index.min().date()),
        window_end=str(portfolio_returns.index.max().date()),
        settings=settings,
        holdings=weights_table,
        excluded=excluded_values,
        portfolio_value=portfolio_value,
        summary=summary,
        contributions=contributions,
        correlation=asset_returns[tickers].corr(),
        portfolio_returns=portfolio_returns,
        benchmark_returns=benchmark_returns,
        backtest_forecasts=forecasts,
        backtest_results=results,
        shocks=shocks,
        market=market,
        put_hedge=put_hedge,
        futures_hedge=futures_hedge,
    )

    strategies = [
        (UNHEDGED, None, "Current holdings with no hedge."),
        (
            put_hedge.name,
            put_hedge,
            f"Long {put_hedge.contracts:,} SPY {put_hedge.strike:.0f} puts, "
            f"{put_hedge.days_to_expiry} days to expiry, priced at VIX {market.vix:.1f}.",
        ),
        (
            futures_hedge.name,
            futures_hedge,
            f"Short {abs(futures_hedge.contracts):,} ES contracts "
            f"(${futures_hedge.notional / 1e9:,.2f}bn notional).",
        ),
    ]
    for name, hedge, description in strategies:
        report.comparisons.append(
            _evaluate_strategy(name, hedge, description, report, historical, simulated, simulated_portfolio_pnl, market_values, factors)
        )
    return report


def _evaluate_strategy(
    name: str,
    hedge,
    description: str,
    report: RiskReport,
    historical: pd.DataFrame,
    simulated: pd.DataFrame,
    simulated_portfolio_pnl: np.ndarray,
    market_values: pd.Series,
    factors: pd.DataFrame,
) -> HedgeComparison:
    """Compute VaR/ES by all three methods, plus stress P&L, for one strategy."""
    settings, market = report.settings, report.market
    historical_pnl = report.portfolio_value * historical["portfolio"].to_numpy()
    simulated_pnl = simulated_portfolio_pnl.copy()
    exposures = market_values.copy()

    if hedge is not None:
        # VIX moves proportionally to its historical/simulated log change from today's level.
        historical_pnl += hedge.pnl(historical[BENCHMARK], market.vix * np.exp(historical[VIX_TICKER]))
        simulated_pnl += hedge.pnl(simulated[BENCHMARK], market.vix * np.exp(simulated[VIX_TICKER]))
        exposures[BENCHMARK] = exposures.get(BENCHMARK, 0.0) + hedge.spy_dollar_exposure

    stress_pnl = {}
    for shock in report.shocks:
        pnl = stress.portfolio_shock_pnl(shock, market_values)
        if hedge is not None:
            pnl += float(hedge.pnl(shock.benchmark_return, shock.vix_end))
        stress_pnl[shock.scenario.name] = pnl

    return HedgeComparison(
        name=name,
        measures={
            "Historical": _measures_from_pnl(historical_pnl, settings),
            "Parametric": _parametric_measures(exposures, factors, settings),
            "Monte Carlo": _measures_from_pnl(simulated_pnl, settings),
        },
        stress_pnl=stress_pnl,
        cost=hedge.cost_summary(report.portfolio_value) if hedge is not None else {},
        description=description,
    )
