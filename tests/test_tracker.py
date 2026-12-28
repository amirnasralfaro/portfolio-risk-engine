"""Tests for the 13F change tracker. No network access.

Every expected number is worked out by hand in the comment beside it. "Source" says where the
inputs and the rule come from. Inputs marked "made up" are round numbers chosen for the sum.
"""

import json
import time

import pandas as pd
import pytest
import requests

from riskengine import edgar, tracker


def positions(*rows):
    """(cusip, issuer, shares, value) rows in the shape edgar.parse_information_table returns."""
    frame = pd.DataFrame(rows, columns=["cusip", "issuer", "shares", "reported_value_usd"])
    return frame.assign(title_of_class="COM", shares=frame["shares"].astype(float))


def by_cusip(table):
    return table.set_index("cusip")


# --- Concentration -----------------------------------------------------------------------------


def test_hhi():
    # Source: HHI definition, sum of squared percentage weights (US DOJ/FTC Merger Guidelines).
    # Values made up. Weights 50%, 30%, 20%: 50^2 + 30^2 + 20^2 = 2500 + 900 + 400 = 3800.
    assert tracker.hhi(pd.Series([500, 300, 200])) == pytest.approx(3800)
    # Four equal holdings: 4 x 25^2 = 2500, which is 10,000 / 4.
    assert tracker.hhi(pd.Series([7, 7, 7, 7])) == pytest.approx(2500)


def test_real_hhi_of_tci():
    # Source: the 12 values in TCI's 13F-HR for 2026-09-30,
    #   https://www.sec.gov/Archives/edgar/data/1647251/000164725126000011/0001647251-26-000011-index.htm
    # Each value / 49,583,884,496 in percent, squared:
    # 890.04 + 484.84 + 171.03 + 125.51 + 58.34 + 47.86 + 5.17 + 5.13 + 3.04 + 2.69 + 1.88 + 0.00 = 1795.53
    values = [14792625484, 10917930511, 6484531807, 5554909578, 3787134760, 3430344750,
              1127199439, 1122649584, 864084551, 812471975, 679306442, 10695615]  # fmt: skip
    assert sum(values) == 49_583_884_496
    assert tracker.hhi(pd.Series(values)) == pytest.approx(1795.53, abs=0.1)


# --- Changes and turnover ----------------------------------------------------------------------


@pytest.fixture
def quarter_table():
    # Source: made up. Every price stays at $10, so only trades matter.
    prior = positions(
        ("AAAAAA101", "KEEP", 100, 1000), ("BBBBBB101", "MORE", 100, 1000),
        ("CCCCCC101", "LESS", 100, 1000), ("DDDDDD101", "GONE", 100, 1000),
    )  # fmt: skip
    current = positions(
        ("AAAAAA101", "KEEP", 100, 1000), ("BBBBBB101", "MORE", 150, 1500),
        ("CCCCCC101", "LESS", 75, 750), ("EEEEEE101", "NEW", 75, 750),
    )  # fmt: skip
    return tracker.compare(prior, current)


def test_actions(quarter_table):
    rows = by_cusip(quarter_table)
    assert rows["action"].to_dict() == {
        "AAAAAA101": "unchanged", "BBBBBB101": "increased", "CCCCCC101": "cut",
        "DDDDDD101": "closed", "EEEEEE101": "added",
    }  # fmt: skip
    # Source: fixture. (150 - 100) / 100 = +50%; (75 - 100) / 100 = -25%; closed = -100%.
    assert rows.loc["BBBBBB101", "share_change_pct"] == pytest.approx(50)
    assert rows.loc["CCCCCC101", "share_change_pct"] == pytest.approx(-25)
    assert rows.loc["DDDDDD101", "share_change_pct"] == pytest.approx(-100)
    # Source: fixture. New total = 1000 + 1500 + 750 + 750 = 4000. MORE = 1500 / 4000 = 37.5%.
    assert rows.loc["BBBBBB101", "weight_pct"] == pytest.approx(37.5)
    assert rows.loc["BBBBBB101", "rank"] == 1


def test_turnover(quarter_table):
    # Source: fixture. Traded: 50 + 25 + 100 + 75 = 250 shares x $10 = $2,500.
    # Most that could trade: 4000 (sell all) + 4000 (buy all) = 8000. 2500 / 8000 = 31.25%.
    assert tracker.turnover_pct(quarter_table) == pytest.approx(31.25)


def test_price_moves_alone_are_not_trades():
    # Source: made up. The price goes from $10 to $13 with 100 shares throughout.
    table = tracker.compare(positions(("AAAAAA101", "A", 100, 1000)), positions(("AAAAAA101", "A", 100, 1300)))
    assert table["action"].tolist() == ["unchanged"]
    assert tracker.turnover_pct(table) == 0


# --- Stock splits ------------------------------------------------------------------------------


def test_split_is_not_a_purchase():
    # Source: made up. 4-for-1: 100 shares at $400 become 400 at $110 (a 10% rise after the split).
    # 100 x 4 = 400, so nothing was bought.
    row = tracker.compare(
        positions(("AAAAAA101", "A", 100, 40_000)), positions(("AAAAAA101", "A", 400, 44_000))
    ).iloc[0]
    assert (row["split_ratio"], row["action"], row["share_change"]) == (4, "unchanged", 0)


def test_large_purchase_is_not_a_split():
    # Source: made up. Shares x 4 but the price stays at $400: 400 - 100 = 300 shares bought.
    row = tracker.compare(
        positions(("AAAAAA101", "A", 100, 40_000)), positions(("AAAAAA101", "A", 400, 160_000))
    ).iloc[0]
    assert (row["split_ratio"], row["action"], row["share_change"]) == (1, "increased", 300)


def test_split_plus_trade_is_held_for_checking_until_confirmed(tmp_path):
    # Source: made up. 4-for-1, then 20 more shares: 100 x 4 = 400, and 420 - 400 = 20, which is +5%.
    prior, current = positions(("AAAAAA101", "A", 100, 40_000)), positions(("AAAAAA101", "A", 420, 42_000))
    assert tracker.compare(prior, current)["action"].tolist() == ["check_split"]

    splits = tmp_path / "splits.csv"
    splits.write_text(
        "cusip,effective_date,ratio,source_url\n"
        "AAAAAA101,2026-08-03,4,x\n"
        "AAAAAA101,2026-06-30,2,the prior quarter end is already in the prior filing\n"
        "AAAAAA101,2026-10-01,3,after the quarter\n"
    )
    confirmed = tracker.load_confirmed_splits(splits, "2026-06-30", "2026-09-30")
    assert confirmed == {"AAAAAA101": 4}
    row = tracker.compare(prior, current, confirmed).iloc[0]
    assert (row["action"], row["share_change"]) == ("increased", 20)
    assert row["share_change_pct"] == pytest.approx(5)


def test_split_seen_at_one_filer_applies_to_another_that_traded():
    # Source: made up. The other filer shows a clean 4-for-1. This one sold 90 shares after it:
    # 100 x 4 = 400, 310 - 400 = -90, -90 / 400 = -22.5%. Unadjusted it would look like +210%.
    table = tracker.compare(
        positions(("AAAAAA101", "A", 100, 40_000)), positions(("AAAAAA101", "A", 310, 31_000)),
        inferred={"AAAAAA101": 4.0},
    )  # fmt: skip
    assert table["action"].tolist() == ["cut"]
    assert table["share_change_pct"].iloc[0] == pytest.approx(-22.5)


def test_filers_that_disagree_on_a_ratio_are_held_for_checking():
    # Source: made up. A 4-for-1 at the other filer, but this one sold down to exactly 300 shares.
    # Alone that looks like 3-for-1 (300 / 100 = 3, price 100 / 400 = 0.25, and 0.25 x 3 = 0.75).
    prior, current = positions(("AAAAAA101", "A", 100, 40_000)), positions(("AAAAAA101", "A", 300, 30_000))
    assert tracker.compare(prior, current, inferred={"AAAAAA101": 4.0})["action"].tolist() == ["check_split"]


def test_small_split_in_a_rising_stock_is_held_for_checking():
    # Source: made up. 2-for-1 with a 40% rise: 100 shares at $100 become 200 at $70.
    # 0.70 x 2 = 1.4 is outside the 25% price fit, so it is not adjusted, but not called a purchase either.
    table = tracker.compare(positions(("AAAAAA101", "A", 100, 10_000)), positions(("AAAAAA101", "A", 200, 14_000)))
    assert table["action"].tolist() == ["check_split"]
    assert tracker.turnover_pct(table) == 0


def test_reverse_split_with_new_cusip_is_one_holding():
    # Source: made up. 1-for-10: 1,000 shares at $1 become 100 at $10 under a new CUSIP of the
    # same issuer (same first six characters). 1000 / 10 = 100, so nothing was sold or bought.
    table = tracker.compare(positions(("AAAAAA101", "A", 1000, 1000)), positions(("AAAAAA200", "A", 100, 1000)))
    row = table.iloc[0]
    assert len(table) == 1
    assert (row["action"], row["split_ratio"], row["prior_cusip"]) == ("unchanged", 0.1, "AAAAAA101")


def test_switch_between_share_classes_stays_a_sale_and_a_purchase():
    # Source: made up. Same issuer, but 100 shares sold and 55 bought: 0.55 fits no split.
    table = tracker.compare(positions(("AAAAAA101", "A", 100, 1000)), positions(("AAAAAA200", "A", 55, 550)))
    assert by_cusip(table)["action"].to_dict() == {"AAAAAA101": "closed", "AAAAAA200": "added"}


def test_real_nvidia_split_at_appaloosa():
    # Source: Appaloosa 13F-HR for 2024-03-31 and 2024-06-30,
    #   https://www.sec.gov/Archives/edgar/data/1656456/000165645624000002/0001656456-24-000002-index.htm
    #   https://www.sec.gov/Archives/edgar/data/1656456/000165645624000003/0001656456-24-000003-index.htm
    # Split: 10-for-1, NVIDIA 8-K of 2024-06-07,
    #   https://www.sec.gov/Archives/edgar/data/1045810/000104581024000144/nvda-20240607.htm
    # 442,000 x 10 = 4,420,000. 690,000 - 4,420,000 = -3,730,000. / 4,420,000 = -84.39%.
    # Unadjusted, 690,000 / 442,000 looks like a 56% purchase.
    prior = positions(("67066G104", "NVIDIA", 442_000, 399_373_520))
    current = positions(("67066G104", "NVIDIA", 690_000, 85_242_600))
    assert tracker.compare(prior, current)["action"].tolist() == ["check_split"]
    row = tracker.compare(prior, current, {"67066G104": 10}).iloc[0]
    assert (row["action"], row["share_change"]) == ("cut", -3_730_000)
    assert row["share_change_pct"] == pytest.approx(-84.39, abs=0.005)


def test_real_chipotle_split_at_pershing_square():
    # Source: Pershing Square 13F-HR for 2024-03-31 and 2024-06-30 (values rounded to $1,000),
    #   https://www.sec.gov/Archives/edgar/data/1336528/000117266124002519/0001172661-24-002519-index.htm
    #   https://www.sec.gov/Archives/edgar/data/1336528/000117266124003511/0001172661-24-003511-index.htm
    # Split: 50-for-1, Chipotle 8-K of 2024-06-07,
    #   https://www.sec.gov/Archives/edgar/data/1058090/000105809024000024/cmg-20240606.htm
    # 743,984 x 50 = 37,199,200. 28,815,165 - 37,199,200 = -8,384,035. / 37,199,200 = -22.54%.
    prior = positions(("169656105", "CHIPOTLE", 743_984, 2_162_590_000))
    current = positions(("169656105", "CHIPOTLE", 28_815_165, 1_805_270_000))
    row = tracker.compare(prior, current, {"169656105": 50}).iloc[0]
    assert (row["action"], row["share_change"]) == ("cut", -8_384_035)
    assert row["share_change_pct"] == pytest.approx(-22.54, abs=0.005)


def test_real_capital_one_cut_at_berkshire():
    # Source: Berkshire 13F-HR for 2026-06-30 and 2026-09-30, all lines for CUSIP 14040H105 added up,
    #   https://www.sec.gov/Archives/edgar/data/1067983/000119312526352200/0001193125-26-352200-index.htm
    #   https://www.sec.gov/Archives/edgar/data/1067983/000119312526463399/0001193125-26-463399-index.htm
    # 1,150,000 - 3,000,000 = -1,850,000. / 3,000,000 = -61.67%.
    # Prices in the filings: $200.62 and $193.07, so values are 601,860,000 and 222,030,500.
    row = tracker.compare(
        positions(("14040H105", "CAPITAL ONE", 3_000_000, 601_860_000)),
        positions(("14040H105", "CAPITAL ONE", 1_150_000, 222_030_500)),
    ).iloc[0]
    assert (row["action"], row["split_ratio"], row["share_change"]) == ("cut", 1, -1_850_000)
    assert row["share_change_pct"] == pytest.approx(-61.67, abs=0.005)


def test_mixed_units_are_rejected():
    # Source: made up. $10 a share in dollars, then $0.01 because the value is in thousands.
    with pytest.raises(ValueError, match="thousands"):
        tracker.check_units(positions(("AAAAAA101", "A", 100, 1000)), positions(("AAAAAA101", "A", 100, 1)))


# --- Whole run against a fake EDGAR ------------------------------------------------------------

CIK = "1067983"
NAME = tracker.FILERS[CIK]


def info_table(*rows):
    entries = "".join(
        f"<infoTable><nameOfIssuer>{name}</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>{cusip}</cusip>"
        f"<value>{value}</value><shrsOrPrnAmt><sshPrnamt>{shares}</sshPrnamt><sshPrnamtType>SH</sshPrnamtType>"
        f"</shrsOrPrnAmt>{extra}</infoTable>"
        for cusip, name, shares, value, extra in rows
    )
    return f"<informationTable>{entries}</informationTable>"


def cover(entries, value):
    return (
        f"<edgarSubmission><tableEntryTotal>{entries}</tableEntryTotal>"
        f"<tableValueTotal>{value}</tableValueTotal></edgarSubmission>"
    )


class FakeEdgar:
    """Serves submissions, folder indexes and filing XML from memory."""

    def __init__(self, name=NAME):
        self.name, self.filings, self.calls = name, {}, 0

    def add(self, period, table, cover_xml, form="13F-HR"):
        accession = f"0000000000-26-{len(self.filings) + 1:06d}"
        self.filings[accession] = (form, period, table, cover_xml)

    def get(self, url, timeout=None):
        self.calls += 1
        response = requests.Response()
        response.status_code = 200
        if "submissions" in url:
            accessions = list(self.filings)
            body = {"name": self.name, "filings": {"recent": {
                "form": [self.filings[a][0] for a in accessions], "accessionNumber": accessions,
                "filingDate": [self.filings[a][1] for a in accessions],
                "reportDate": [self.filings[a][1] for a in accessions],
            }}}  # fmt: skip
            response._content = json.dumps(body).encode()
            return response
        folder, filename = url.split("/")[-2:]
        _, _, table, cover_xml = next(v for k, v in self.filings.items() if k.replace("-", "") == folder)
        names = [{"name": "primary_doc.xml"}, {"name": "table.xml"}]
        files = {"index.json": json.dumps({"directory": {"item": names}}), "primary_doc.xml": cover_xml,
                 "table.xml": table}  # fmt: skip
        response._content = files[filename].encode()
        return response


@pytest.fixture
def fake():
    edgar_site = FakeEdgar()
    edgar_site.add("2026-03-31", info_table(("037833100", "APPLE", 100, 1000, "")), cover(1, 1000))
    edgar_site.add(
        "2026-06-30",
        info_table(("037833100", "APPLE", 80, 800, ""), ("12345E102", "OTHER", 20, 200, ""),
                   ("999999999", "OPTION", 5, 500, "<putCall>Put</putCall>")),
        cover(3, 1500),
    )  # fmt: skip
    return edgar_site


def test_run_saves_once_and_keeps_old_quarters(tmp_path, fake):
    filers = {CIK: NAME}
    written, errors = tracker.update(tmp_path, fake, filers)
    assert errors == [] and written == [tmp_path / "2026-Q2.csv"]
    first = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert set(first) == {"2026-Q2.csv", "2026-Q2.md"}

    saved = tracker.read_quarter(tmp_path / "2026-Q2.csv")
    # Source: the `fake` filing above, made up. Shares only: 800 + 200 = 1000, so 80% and 20%.
    # HHI = 80^2 + 20^2 = 6400 + 400 = 6800. The $500 put is left out and reported.
    assert saved["cusip"].tolist() == ["037833100", "12345E102"]
    assert saved["weight_pct"].tolist() == [80, 20]
    assert saved["hhi"].unique().tolist() == [6800]
    assert saved["excluded_value_usd"].unique().tolist() == [500]

    # No new filing: only the submissions list is read, and no file changes.
    fake.calls = 0
    assert tracker.update(tmp_path, fake, filers) == ([], [])
    assert fake.calls == 2
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == first

    # A new quarter gets its own files and leaves the old ones alone.
    fake.add("2026-09-30", info_table(("037833100", "APPLE", 80, 900, "")), cover(1, 900))
    written, _ = tracker.update(tmp_path, fake, filers)
    assert written == [tmp_path / "2026-Q3.csv"]
    assert {name: (tmp_path / name).read_bytes() for name in first} == first


def test_late_filer_is_added_without_changing_saved_rows(tmp_path, fake):
    tracker.update(tmp_path, fake, {CIK: NAME})
    before = (tmp_path / "2026-Q2.csv").read_bytes()
    fake.name = "LATE FILER"
    tracker.update(tmp_path, fake, {"42": "LATE FILER"})
    assert (tmp_path / "2026-Q2.csv").read_bytes().startswith(before)
    assert "## LATE FILER" in (tmp_path / "2026-Q2.md").read_text()


def test_wrong_cik_name_is_an_error_and_saves_nothing(tmp_path, fake):
    written, errors = tracker.update(tmp_path, fake, {CIK: "SOMEONE ELSE"})
    assert written == [] and "expected 'SOMEONE ELSE'" in errors[0]
    assert list(tmp_path.iterdir()) == []


def test_cover_mismatch_and_amendment_are_noted(tmp_path, fake):
    # Source: made up. The table holds $900 but the cover page declares $901.
    fake.add("2026-09-30", info_table(("037833100", "APPLE", 80, 900, "")), cover(1, 901))
    fake.add("2026-09-30", "", "", form="13F-HR/A")
    tracker.update(tmp_path, fake, {CIK: NAME})
    summary = (tmp_path / "2026-Q3.md").read_text()
    assert "worth $900, but its cover page says 1 rows and $901" in summary
    assert "an amendment (13F-HR/A) exists for 2026-09-30" in summary


def test_values_filed_in_thousands_become_dollars(tmp_path):
    # Source: made up. 100 shares worth "2" and "3" thousand: $2,000 and $3,000, or $20 and $30 a share.
    site = FakeEdgar()
    site.add("2026-03-31", info_table(("037833100", "APPLE", 100, 2, "")), cover(1, 2))
    site.add("2026-06-30", info_table(("037833100", "APPLE", 100, 3, "")), cover(1, 3))
    assert tracker.update(tmp_path, site, {CIK: NAME})[1] == []
    saved = tracker.read_quarter(tmp_path / "2026-Q2.csv").iloc[0]
    assert (saved["prior_value_usd"], saved["value_usd"]) == (2000, 3000)
    assert "2026-Q2 values were filed in thousands" in saved["note"]


# --- SEC rate limit ----------------------------------------------------------------------------


def test_requests_stay_below_ten_per_second(monkeypatch):
    answers = iter([429, 200, 200, 200])

    def fake_send(self, request, **kwargs):
        sent.append(time.monotonic())
        response = requests.Response()
        response.status_code = next(answers)
        return response

    sent: list[float] = []
    monkeypatch.setattr(requests.Session, "send", fake_send)
    session = edgar.edgar_session("test-agent someone@example.com")
    prepared = requests.Request("GET", "https://example.com").prepare()
    assert [session.send(prepared).status_code for _ in range(3)] == [200, 200, 200]
    # Source: SEC fair-access limit of 10 requests a second, so at least 0.1 s between requests.
    # The code waits 0.2 s; the first answer is a 429, so three calls send four requests.
    assert len(sent) == 4
    assert min(later - earlier for earlier, later in zip(sent, sent[1:])) >= 0.19
