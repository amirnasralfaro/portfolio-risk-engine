"""Offline end-to-end test: synthetic prices in SQLite -> full analysis -> markdown report."""

import numpy as np
import pandas as pd

from riskengine import analysis, database, report
from riskengine.config import BENCHMARK, VIX_TICKER, RiskSettings
from riskengine.hedging import MarketSnapshot


def synthetic_prices() -> pd.DataFrame:
    """Daily prices since 2008 for SPY, VIX and three stocks driven by a common market factor.

    The young stock only starts trading in 2021, so the 2008 and 2020 stress
    tests must proxy it with beta.
    """
    rng = np.random.default_rng(7)
    dates = pd.bdate_range("2008-08-01", pd.Timestamp.today().normalize())
    market = rng.normal(0.0003, 0.012, len(dates))
    frame = pd.DataFrame(index=dates)
    frame[BENCHMARK] = 100 * np.exp(np.cumsum(market))
    frame[VIX_TICKER] = np.clip(20 * np.exp(np.cumsum(rng.normal(0, 0.05, len(dates))) * 0.1), 9, 80)
    for name, beta in (("AAA", 1.2), ("BBB", 0.6), ("YOUNG", 1.5)):
        returns = beta * market + rng.normal(0, 0.01, len(dates))
        frame[name] = 50 * np.exp(np.cumsum(returns))
    frame.loc[frame.index < "2021-01-01", "YOUNG"] = np.nan
    return frame


def test_full_pipeline_writes_report(tmp_path):
    connection = database.connect(tmp_path / "test.db")
    database.upsert_prices(connection, synthetic_prices())
    holdings = pd.DataFrame(
        {"ticker": ["AAA", "BBB", "YOUNG"], "shares": [1_000_000, 2_000_000, 500_000]}
    )
    holdings["issuer"] = holdings["ticker"]
    market = MarketSnapshot(spy_price=500.0, vix=20.0, risk_free_rate=0.04, es_price=5_000.0)
    settings = RiskSettings(monte_carlo_paths=20_000)

    results = analysis.run(connection, holdings, "synthetic", settings, download=False, market=market)
    path = report.write_report(results, tmp_path / "out")

    assert results.summary.beta > 0.5
    unhedged, puts, futures = results.comparisons
    for hedged in (puts, futures):
        assert hedged.measures["Monte Carlo"][-1].var < unhedged.measures["Monte Carlo"][-1].var
    young_proxied = [shock.scenario.name for shock in results.shocks if "YOUNG" in shock.proxied_assets]
    assert len(young_proxied) == 2

    text = path.read_text()
    for heading in ("## Portfolio risk", "## VaR backtest", "## Stress tests", "## Hedging"):
        assert heading in text
    assert len(list((tmp_path / "out" / "charts").glob("*.png"))) == 6


def test_pipeline_restates_13f_shares_after_split(tmp_path):
    connection = database.connect(tmp_path / "test.db")
    closes = synthetic_prices()
    database.upsert_prices(connection, closes)
    report_date = closes.index[-30]
    price, other = closes.loc[report_date, ["AAA", "BBB"]]
    # Filed before a 4-for-1 split: a quarter of today's shares at four times the adjusted price.
    holdings = pd.DataFrame(
        {
            "ticker": ["AAA", "BBB"],
            "shares": [1_000.0, 2_000.0],
            "reported_value_usd": [1_000 * 4 * price, 2_000 * other],
        }
    )
    market = MarketSnapshot(spy_price=500.0, vix=20.0, risk_free_rate=0.04, es_price=5_000.0)

    results = analysis.run(
        connection, holdings, "synthetic", RiskSettings(monte_carlo_paths=5_000), download=False,
        market=market, report_date=report_date.strftime("%Y-%m-%d"),
    )

    expected = 4_000 * closes["AAA"].iloc[-1] + 2_000 * closes["BBB"].iloc[-1]
    assert abs(results.portfolio_value - expected) < 1
