"""Tests for the holdings CSV loader."""

import pandas as pd
import pytest

from riskengine import database
from riskengine.holdings import adjust_for_splits, load_holdings_csv, split_factor


def test_csv_is_normalized_and_aggregated(tmp_path):
    path = tmp_path / "holdings.csv"
    path.write_text("Ticker,Shares\naapl,10\nBRK.B,5\nAAPL,15\nMSFT,0\n")

    holdings = load_holdings_csv(path).set_index("ticker")

    assert sorted(holdings.index) == ["AAPL", "BRK-B"]
    assert holdings.loc["AAPL", "shares"] == 25


def test_csv_without_required_columns_fails(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("symbol,qty\nAAPL,10\n")

    with pytest.raises(ValueError, match="ticker"):
        load_holdings_csv(path)


@pytest.mark.parametrize(
    "reported, adjusted, expected",
    [
        (400.0, 100.0, 4.0),  # 4-for-1 split: $400 / 4 = $100
        (400.0, 98.5, 4.0),  # same split, plus a 1.5% dividend adjustment
        (300.0, 200.0, 1.5),  # 3-for-2 split
        (2.0, 20.0, 0.1),  # 1-for-10 reverse split
        (100.0, 100.0, 1.0),
        (100.0, 97.0, 1.0),  # dividends only
        (100.0, 80.0, 1.0),  # no split fits, leave alone
        (100.0, float("nan"), 1.0),
    ],
)
def test_split_factor(reported, adjusted, expected):
    assert split_factor(reported, adjusted) == expected


def test_split_after_quarter_end_keeps_position_value():
    # Hand calculation: 250 shares x $400 = $100,000 filed; after 4-for-1, 1,000 x $100 = $100,000.
    connection = database.connect(":memory:")
    # The quarter ended on a Saturday, so the last close is Friday's.
    dates = pd.to_datetime(["2026-01-29", "2026-01-30"])
    database.upsert_prices(connection, pd.DataFrame({"SPLT": [99.0, 100.0], "FLAT": [51.0, 50.0]}, index=dates))
    holdings = pd.DataFrame(
        {"ticker": ["SPLT", "FLAT", "NONE"], "shares": [250.0, 10.0, 5.0], "reported_value_usd": [100_000.0, 500.0, 50.0]}
    )

    adjusted = adjust_for_splits(holdings, connection, "2026-01-31").set_index("ticker")

    assert adjusted.loc["SPLT", "shares"] * 100.0 == pytest.approx(100_000)
    assert adjusted.loc["FLAT", "shares"] == 10
    assert adjusted.loc["NONE", "shares"] == 5
