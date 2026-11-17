"""Tests for 13F parsing and ticker normalization (no network access)."""

from pathlib import Path

import pytest

from riskengine.edgar import edgar_session, figi_id_type, normalize_ticker, parse_information_table

FIXTURE = Path(__file__).parent / "fixtures" / "sample_infotable.xml"


def test_parse_aggregates_lines_per_cusip_and_drops_options_and_bonds():
    holdings = parse_information_table(FIXTURE.read_bytes())

    assert list(holdings["cusip"]) == ["037833100", "526057302"]
    apple = holdings.iloc[0]
    assert apple["shares"] == 6000
    assert apple["reported_value_usd"] == 1_500_000


@pytest.mark.parametrize(
    "raw, expected",
    [("LEN/B", "LEN-B"), ("BRK.B", "BRK-B"), (" aapl ", "AAPL"), ("HEI/A", "HEI-A")],
)
def test_normalize_ticker(raw, expected):
    assert normalize_ticker(raw) == expected


def test_edgar_session_rejects_missing_contact():
    with pytest.raises(ValueError):
        edgar_session("")
    with pytest.raises(ValueError):
        edgar_session("just a name")


def test_foreign_issuers_use_cins():
    assert figi_id_type("H1467J104") == "ID_CINS"
    assert figi_id_type("037833100") == "ID_CUSIP"
