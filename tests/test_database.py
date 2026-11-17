"""Tests for the SQL weight and return queries on a small in-memory portfolio."""

import numpy as np
import pandas as pd
import pytest

from riskengine import database


@pytest.fixture
def connection():
    """An in-memory database holding two stocks over three days."""
    conn = database.connect(":memory:")
    database.replace_holdings(conn, pd.DataFrame({"ticker": ["AAA", "BBB"], "shares": [10, 30]}))
    closes = pd.DataFrame(
        {"AAA": [100.0, 110.0, 99.0], "BBB": [50.0, 50.0, 55.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
    )
    database.upsert_prices(conn, closes)
    return conn


def test_weights_use_latest_close(connection):
    weights = database.portfolio_weights(connection).set_index("ticker")

    assert weights.loc["AAA", "market_value"] == pytest.approx(990)
    assert weights.loc["BBB", "market_value"] == pytest.approx(1650)
    assert weights["weight"].sum() == pytest.approx(1.0)
    assert weights.loc["BBB", "weight"] == pytest.approx(1650 / 2640)


def test_asset_returns_match_pandas(connection):
    returns = database.asset_returns(connection, "2024-01-01", "2024-12-31", ["AAA", "BBB"])

    np.testing.assert_allclose(returns["AAA"], [0.10, -0.10])
    np.testing.assert_allclose(returns["BBB"], [0.0, 0.10])


def test_portfolio_returns_are_weighted_sum(connection):
    series = database.portfolio_returns(connection, "2024-01-01", "2024-12-31")
    w_aaa, w_bbb = 990 / 2640, 1650 / 2640

    np.testing.assert_allclose(series.values, [w_aaa * 0.10, w_aaa * -0.10 + w_bbb * 0.10])


def test_portfolio_returns_skip_days_with_missing_assets(connection):
    database.upsert_prices(connection, pd.DataFrame({"AAA": [120.0]}, index=pd.to_datetime(["2024-01-05"])))
    series = database.portfolio_returns(connection, "2024-01-01", "2024-12-31")

    assert pd.Timestamp("2024-01-05") not in series.index
