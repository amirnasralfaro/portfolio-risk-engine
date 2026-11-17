"""Tests for the holdings CSV loader."""

import pytest

from riskengine.holdings import load_holdings_csv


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
