"""Compare a filer's two latest 13F-HR filings, using only values from the filings.

Each quarter gets one CSV (every position of every filer) and one Markdown summary
built from that CSV. Rows already saved are never changed.
"""

import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests

from riskengine import edgar

logger = logging.getLogger(__name__)

CONFIRMED_SPLITS_PATH = Path(__file__).with_name("confirmed_splits.csv")

# CIK and the exact name SEC EDGAR gives it. A mismatch stops that filer's update.
FILERS = {
    "1067983": "BERKSHIRE HATHAWAY INC",
    "1656456": "Appaloosa LP",
    "1061768": "BAUPOST GROUP LLC/MA",
    "1647251": "TCI Fund Management Ltd",
    "1040273": "Third Point LLC",
}

SPLIT_RATIOS = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50)
# A holder that did not trade shows the split ratio almost exactly (cash is paid for fractions).
SHARE_TOLERANCE = 0.001
# The stock also moves during the quarter, so the price fit is loose.
PRICE_TOLERANCE = 0.25

# At or below this price ratio, a 3-for-2 or larger split is possible: 1/1.5, plus 8% for price moves.
SPLIT_PRICE_RATIO = 0.72

CHANGES = ("added", "increased", "cut", "closed")
SHARE_COLUMNS = ("shares", "prior_shares", "prior_shares_adjusted", "share_change")


@dataclass(frozen=True)
class Snapshot:
    """One 13F-HR filing: its identity, share positions and any warnings."""

    filing: edgar.FilingRef
    positions: pd.DataFrame
    excluded_value: float = 0.0
    note: str = ""


def quarter_label(report_date: str) -> str:
    """'2026-09-30' -> '2026-Q3'."""
    period = pd.Timestamp(report_date).to_period("Q")
    return f"{period.year}-Q{period.quarter}"


def hhi(values: pd.Series) -> float:
    """Herfindahl-Hirschman index of position values: 10,000 for one holding, 10,000/n for n equal ones."""
    weights = values / values.sum()
    return float((weights**2).sum() * 10_000)


def _near(value: float, target: float, tolerance: float) -> bool:
    return abs(value / target - 1) <= tolerance


def infer_split(share_ratio: float, price_ratio: float) -> float | None:
    """The split ratio if shares and price both fit one and the holder did not trade, else None.

    A 4-for-1 split multiplies shares by 4 and divides the price by 4. A purchase
    multiplies the shares but leaves the price alone.
    """
    for split in SPLIT_RATIOS:
        for ratio in (float(split), 1 / split):
            if _near(share_ratio, ratio, SHARE_TOLERANCE) and _near(price_ratio * ratio, 1, PRICE_TOLERANCE):
                return ratio
    return None


def looks_like_split(share_ratio: float, price_ratio: float) -> bool:
    """True when a split plus a trade could explain the change, so a person must check it."""
    if _near(share_ratio, 1, SHARE_TOLERANCE):
        return False
    # An exact 1.5x or 2x with a clear price fall: a small split in a rising stock, or a round purchase.
    small_split = price_ratio <= 0.85 and any(_near(share_ratio, n, SHARE_TOLERANCE) for n in (1.5, 2))
    smallest = SPLIT_RATIOS[0]
    forward = price_ratio <= SPLIT_PRICE_RATIO
    reverse = price_ratio / smallest >= 1 - PRICE_TOLERANCE and share_ratio * smallest <= 1 + PRICE_TOLERANCE
    return small_split or forward or reverse


def load_confirmed_splits(path: Path, prior_date: str, report_date: str) -> dict[str, float]:
    """Splits a person checked against an SEC filing, effective between two quarter ends.

    A ratio of 1 records that a suspected split was checked and is not one.
    """
    table = pd.read_csv(path, dtype={"cusip": str, "effective_date": str})
    inside = table[(table["effective_date"] > prior_date) & (table["effective_date"] <= report_date)]
    return inside.groupby("cusip")["ratio"].prod().astype(float).to_dict()


def _merge(prior: pd.DataFrame, current: pd.DataFrame) -> pd.DataFrame:
    """Join two filings per CUSIP, following a holding whose CUSIP changed."""
    prior = prior.rename(columns={"shares": "prior_shares", "reported_value_usd": "prior_value_usd"})
    prior = prior.assign(prior_cusip=prior["cusip"])
    prior["cusip"] = prior["cusip"].replace(_changed_cusips(prior, current))
    current = current.rename(columns={"reported_value_usd": "value_usd"})
    merged = current.merge(prior, on="cusip", how="outer", suffixes=("", "_old"))
    for column in ("issuer", "title_of_class"):
        merged[column] = merged[column].fillna(merged[f"{column}_old"])
    merged = merged.drop(columns=["issuer_old", "title_of_class_old"])
    numbers = ["shares", "value_usd", "prior_shares", "prior_value_usd"]
    merged[numbers] = merged[numbers].fillna(0.0)
    return merged


def _changed_cusips(prior: pd.DataFrame, current: pd.DataFrame) -> dict[str, str]:
    """Old CUSIP -> new CUSIP where one issuer's holding left and came back under a new number.

    Reverse splits and reincorporations change the CUSIP. The share count must be the same,
    or fit a split, so that a real switch between share classes stays a sale and a purchase.
    """
    gone = prior[~prior["cusip"].isin(current["cusip"])]
    new = current[~current["cusip"].isin(prior["cusip"])]
    renamed: dict[str, str] = {}
    for old in gone.itertuples():
        for row in new.itertuples():
            same_issuer = row.cusip[:6] == old.cusip[:6] or row.issuer.upper() == old.issuer.upper()
            if not same_issuer or row.cusip in renamed.values() or not (old.prior_shares and old.prior_value_usd):
                continue
            shares = row.shares / old.prior_shares
            price = (row.reported_value_usd / old.prior_value_usd) / shares if shares else math.nan
            same_count = _near(shares, 1, SHARE_TOLERANCE) and _near(price, 1, PRICE_TOLERANCE)
            if same_count or infer_split(shares, price):
                renamed[old.cusip] = row.cusip
                break
    return renamed


def _ratios(row) -> tuple[float, float]:
    """Share ratio and implied-price ratio (value / shares), current over prior."""
    if not (row.shares and row.prior_shares and row.value_usd and row.prior_value_usd):
        return math.nan, math.nan
    shares = row.shares / row.prior_shares
    return shares, (row.value_usd / row.prior_value_usd) / shares


def inferred_splits(prior: pd.DataFrame, current: pd.DataFrame) -> dict[str, float]:
    """Splits visible in one filer's two filings, by current CUSIP."""
    found = {row.cusip: infer_split(*_ratios(row)) for row in _merge(prior, current).itertuples()}
    return {cusip: ratio for cusip, ratio in found.items() if ratio}


def _pool(findings: Iterable[dict[str, float]]) -> dict[str, float]:
    """Combine splits seen in several places. A CUSIP with conflicting ratios becomes NaN."""
    pooled: dict[str, float] = {}
    for found in findings:
        for cusip, ratio in found.items():
            pooled[cusip] = ratio if pooled.get(cusip, ratio) == ratio else math.nan
    return pooled


def compare(
    prior: pd.DataFrame,
    current: pd.DataFrame,
    confirmed: dict[str, float] | None = None,
    inferred: dict[str, float] | None = None,
) -> pd.DataFrame:
    """One row per position held in either filing, with weights, split ratio and action.

    `inferred` may hold splits seen at other filers: a split applies to every holder, including
    one that also traded. If filers disagree on the ratio, the position is left for checking.
    """
    confirmed = confirmed or {}
    inferred = _pool([inferred or {}, inferred_splits(prior, current)])
    table = _merge(prior, current)

    ratios, sources, actions = [], [], []
    for row in table.itertuples():
        shares, price = _ratios(row)
        ratio, source = 1.0, ""
        if row.cusip in confirmed:
            ratio, source = confirmed[row.cusip], "confirmed"
        elif row.cusip in inferred and _near(price * inferred[row.cusip], 1, PRICE_TOLERANCE):
            ratio, source = inferred[row.cusip], "inferred"
        change = row.shares - row.prior_shares * ratio
        if not row.prior_shares:
            action = "added"
        elif not row.shares:
            action = "closed"
        elif not source and looks_like_split(shares, price):
            action = "check_split"
        elif abs(change) < 1 or (source and abs(change) <= SHARE_TOLERANCE * row.shares):
            action = "unchanged"
        else:
            action = "increased" if change > 0 else "cut"
        ratios.append(ratio)
        sources.append(source)
        actions.append(action)

    table["split_ratio"], table["split_source"], table["action"] = ratios, sources, actions
    table["prior_shares_adjusted"] = table["prior_shares"] * table["split_ratio"]
    table["share_change"] = table["shares"] - table["prior_shares_adjusted"]
    table["share_change_pct"] = 100 * table["share_change"] / table["prior_shares_adjusted"].where(
        table["prior_shares_adjusted"] > 0
    )
    table["weight_pct"] = 100 * table["value_usd"] / table["value_usd"].sum()
    table["prior_weight_pct"] = 100 * table["prior_value_usd"] / table["prior_value_usd"].sum()
    table = table.sort_values(["value_usd", "prior_value_usd"], ascending=False, ignore_index=True)
    table["rank"] = [i + 1 if value else None for i, value in enumerate(table["value_usd"])]
    table["rank"] = table["rank"].astype("Int64")
    return table


def turnover_pct(table: pd.DataFrame) -> float:
    """Estimated value traded, as a share of the value that could have been: 0 = no trades, 100 = all replaced.

    Trades are priced at the average of the two quarter-end prices, because a 13F has no trade
    prices. Unresolved `check_split` rows count as no trade.
    """
    price = table["value_usd"] / table["shares"].where(table["shares"] > 0)
    prior_price = table["prior_value_usd"] / table["prior_shares_adjusted"].where(table["prior_shares_adjusted"] > 0)
    average = pd.concat([price, prior_price], axis=1).mean(axis=1)
    traded = (table["share_change"].abs() * average)[table["action"].isin(CHANGES)].sum()
    return float(100 * traded / (table["value_usd"].sum() + table["prior_value_usd"].sum()))


def check_units(prior: pd.DataFrame, current: pd.DataFrame) -> None:
    """Stop if one filing is in dollars and the other in thousands, a known 13F mistake."""
    ratios = [_ratios(row)[1] for row in _merge(prior, current).itertuples()]
    median = pd.Series(ratios, dtype=float).median()
    if median > 100 or median < 0.01:
        raise ValueError(f"Prices differ by a factor of {median:.4g} between filings; one may be in thousands.")


def load_snapshot(filing: edgar.FilingRef, session: requests.Session) -> Snapshot:
    """Download one filing and check its table against the totals on its own cover page."""
    xml = edgar.fetch_information_table(filing, session)
    totals = edgar.table_totals(xml)
    cover = edgar.parse_cover_page(edgar.fetch_cover_page(filing, session))
    label = quarter_label(filing.report_date)
    notes = []
    if (totals["entries"], totals["value"]) != (cover["entries"], cover["value"]):
        notes.append(
            f"{label} table has {totals['entries']} rows worth ${totals['value']:,.0f}, but its cover page "
            f"says {cover['entries']} rows and ${cover['value']:,.0f}"
        )
    if cover["confidential_omitted"]:
        notes.append(f"{label} filing says some positions are withheld as confidential")
    positions, excluded = edgar.parse_information_table(xml), totals["excluded_value"]
    # The SEC has asked for whole dollars since January 2023, but some filers still use thousands.
    if (positions["reported_value_usd"] / positions["shares"]).median() < 1:
        positions["reported_value_usd"] *= 1000
        excluded *= 1000
        notes.append(f"{label} values were filed in thousands and are multiplied by 1,000 here")
    return Snapshot(filing, positions, excluded, "; ".join(notes))


def filer_rows(
    prior: Snapshot, current: Snapshot, confirmed: dict[str, float], inferred: dict[str, float], extra_note: str = ""
) -> pd.DataFrame:
    """The CSV rows for one filer and quarter."""
    table = compare(prior.positions, current.positions, confirmed, inferred)
    filing = current.filing
    facts = {
        "quarter": quarter_label(filing.report_date),
        "filer": filing.filer_name,
        "cik": filing.cik,
        "report_date": filing.report_date,
        "filing_date": filing.filing_date,
        "accession": filing.accession,
        "prior_report_date": prior.filing.report_date,
        "prior_accession": prior.filing.accession,
        "hhi": round(hhi(current.positions["reported_value_usd"]), 1),
        "prior_hhi": round(hhi(prior.positions["reported_value_usd"]), 1),
        "turnover_pct": round(turnover_pct(table), 2),
        "excluded_value_usd": round(current.excluded_value),
        "note": "; ".join(note for note in (prior.note, current.note, extra_note) if note),
    }
    columns = [
        "rank", "cusip", "prior_cusip", "issuer", "title_of_class", "action", "shares", "value_usd", "weight_pct",
        "prior_shares", "prior_value_usd", "prior_weight_pct", "split_ratio", "split_source",
        "prior_shares_adjusted", "share_change", "share_change_pct",
    ]  # fmt: skip
    rows = table[columns].copy()
    for column in (*SHARE_COLUMNS, "value_usd", "prior_value_usd"):
        rows[column] = rows[column].round().astype("int64")
    for column in ("weight_pct", "prior_weight_pct", "share_change_pct"):
        rows[column] = rows[column].round(4)
    rows["split_ratio"] = rows["split_ratio"].round(6)
    for position, (name, value) in enumerate(facts.items()):
        rows.insert(position, name, value)
    return rows


def read_quarter(path: Path) -> pd.DataFrame:
    """Read a saved quarter. CUSIPs stay text: '037833100' must keep its leading zero."""
    text = ("cik", "cusip", "prior_cusip", "note", "split_source")
    frame = pd.read_csv(path, dtype={**dict.fromkeys(text, str), "rank": "Int64"})
    return frame.fillna(dict.fromkeys(text, ""))


def save_rows(rows: pd.DataFrame, directory: Path) -> Path | None:
    """Add one filer to its quarter's files. Returns None if that filer is already there.

    The CSV is opened in append mode, so saved rows cannot change. Filers report on different
    days, so a quarter may take several runs to complete.
    """
    quarter, cik = rows["quarter"].iloc[0], rows["cik"].iloc[0]
    path = directory / f"{quarter}.csv"
    if is_saved(directory, quarter, cik):
        return None
    directory.mkdir(parents=True, exist_ok=True)
    rows.to_csv(path, mode="a", header=not path.exists(), index=False, lineterminator="\n")
    path.with_suffix(".md").write_text(render_summary(read_quarter(path)), encoding="utf-8")
    return path


def is_saved(directory: Path, quarter: str, cik: str) -> bool:
    """True if the quarter's CSV already has this filer."""
    path = directory / f"{quarter}.csv"
    return path.exists() and cik in set(read_quarter(path)["cik"])


def _name(text: str) -> str:
    return str(text).replace("|", "/").strip()


def _change_list(rows: pd.DataFrame, action: str) -> str:
    """Comma-separated positions for one action, biggest first."""
    parts = []
    for row in rows[rows["action"] == action].itertuples():
        name = f"{_name(row.issuer)} ({_name(row.title_of_class)})"
        if action == "added":
            name += f" {row.weight_pct:.1f}%"
        elif action == "closed":
            name += f" was {row.prior_weight_pct:.1f}%"
        else:
            name += f" {row.share_change_pct:+.1f}%"
        parts.append(name)
    return ", ".join(parts) or "none"


def render_summary(frame: pd.DataFrame) -> str:
    """The Markdown summary of one quarter, built only from its CSV."""
    quarter = frame["quarter"].iloc[0]
    lines = [
        f"# 13F changes, {quarter}",
        "",
        "Source: the 13F-HR filings linked below, compared with each filer's previous 13F-HR. "
        "Share positions only, ETFs and ADRs included; options and bonds are left out. Weights are shares of the reported 13F value, "
        "not of the whole fund. Method and limits: see the README.",
        "",
        "| Filer | 13F value | Positions | Top 10 | HHI (before) | Added | Increased | Cut | Closed | Unchanged | Turnover |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    filers = [rows for _, rows in frame.groupby("cik", sort=False)]
    for rows in filers:
        first, held = rows.iloc[0], rows[rows["shares"] > 0]
        counts = rows["action"].value_counts()
        cells = " | ".join(str(counts.get(action, 0)) for action in (*CHANGES, "unchanged"))
        lines.append(
            f"| {_name(first['filer'])} | ${held['value_usd'].sum() / 1e9:,.1f}bn | {len(held)} | "
            f"{held['weight_pct'].nlargest(10).sum():.1f}% | {first['hhi']:,.0f} ({first['prior_hhi']:,.0f}) | "
            f"{cells} | {first['turnover_pct']:.1f}% |"
        )
    for rows in filers:
        first = rows.iloc[0]
        current = _filing_url(first["cik"], first["accession"])
        prior = _filing_url(first["cik"], first["prior_accession"])
        top = ", ".join(
            f"{_name(row.issuer)} ({_name(row.title_of_class)}) {row.weight_pct:.1f}%"
            for row in rows[rows["rank"] <= 10].itertuples()
        )
        lines += [
            "",
            f"## {_name(first['filer'])}",
            "",
            f"[{first['report_date']} filing]({current}), filed {first['filing_date']}, "
            f"against [{first['prior_report_date']}]({prior}).",
            "",
            f"- **Top 10:** {top}",
        ]
        lines += [f"- **{action.capitalize()}:** {_change_list(rows, action)}" for action in CHANGES]
        for row in rows[rows["split_source"] != ""].itertuples():
            if row.split_ratio != 1:
                lines.append(f"- **Split adjusted ({row.split_source}):** {_name(row.issuer)}, ratio {row.split_ratio:g}")
        if (rows["action"] == "check_split").any():
            lines.append(f"- **Possible split, not counted as a trade:** {_change_list(rows, 'check_split')}")
        renamed = rows[(rows["prior_cusip"] != "") & (rows["prior_cusip"] != rows["cusip"])]
        for row in renamed.itertuples():
            lines.append(f"- **CUSIP changed:** {_name(row.issuer)}, {row.prior_cusip} to {row.cusip}")
        if first["excluded_value_usd"] > 0:
            lines.append(f"- **Left out:** options and bonds with a reported value of ${first['excluded_value_usd'] / 1e9:,.2f}bn")
        if first["note"]:
            lines.append(f"- **Note:** {first['note']}")
    return "\n".join(lines) + "\n"


def _filing_url(cik: str, accession: str) -> str:
    return edgar.FilingRef(cik, "", accession, "", "").url


def latest_pair(cik: str, expected_name: str, session: requests.Session) -> tuple[edgar.FilingRef, edgar.FilingRef, str]:
    """The two latest 13F-HR filings for different quarters (prior, current), and any warning."""
    filings = edgar.list_13f(cik, session)
    if filings and filings[0].filer_name != expected_name:
        raise ValueError(f"CIK {cik} is {filings[0].filer_name!r} on EDGAR, expected {expected_name!r}.")
    by_quarter: dict[str, edgar.FilingRef] = {}
    for filing in filings:
        by_quarter.setdefault(filing.report_date, filing)
    if len(by_quarter) < 2:
        raise LookupError(f"CIK {cik} has fewer than two 13F-HR filings.")
    current, prior = list(by_quarter.values())[:2]

    notes = []
    gap = pd.Timestamp(current.report_date).to_period("Q") - pd.Timestamp(prior.report_date).to_period("Q")
    if gap.n != 1:
        notes.append(f"the two filings are {gap.n} quarters apart")
    dates = {current.report_date, prior.report_date}
    amended = sorted({f.report_date for f in edgar.list_13f(cik, session, "13F-HR/A")} & dates)
    if amended:
        notes.append(f"an amendment (13F-HR/A) exists for {', '.join(amended)} and is not included")
    return prior, current, "; ".join(notes)


def update(
    directory: Path,
    session: requests.Session,
    filers: dict[str, str] | None = None,
    splits_path: Path = CONFIRMED_SPLITS_PATH,
) -> tuple[list[Path], list[str]]:
    """Save every filer whose latest filing is new. Returns the files written and the errors.

    One filer's failure does not stop the others.
    """
    pending, errors = [], []
    for cik, name in (filers or FILERS).items():
        try:
            prior, current, note = latest_pair(cik, name, session)
            if is_saved(directory, quarter_label(current.report_date), cik):
                logger.info("%s: %s already saved", name, current.report_date)
                continue
            snapshots = load_snapshot(prior, session), load_snapshot(current, session)
            check_units(snapshots[0].positions, snapshots[1].positions)
            pending.append((*snapshots, note))
        except (LookupError, ValueError, SyntaxError, requests.RequestException) as error:
            errors.append(f"{name}: {error}")

    # A split seen at one filer applies to every filer comparing the same two quarters.
    shared: dict[tuple[str, str], dict[str, float]] = {}
    for prior, current, _ in pending:
        dates = prior.filing.report_date, current.filing.report_date
        shared[dates] = _pool([shared.get(dates, {}), inferred_splits(prior.positions, current.positions)])

    written = []
    for prior, current, note in pending:
        dates = prior.filing.report_date, current.filing.report_date
        rows = filer_rows(prior, current, load_confirmed_splits(splits_path, *dates), shared[dates], note)
        path = save_rows(rows, directory)
        if path:
            written.append(path)
            logger.info("%s: saved %s", current.filing.filer_name, path)
    return written, errors
