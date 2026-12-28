"""Load portfolio holdings from a CSV file or a 13F filing."""

import logging
import sqlite3
from pathlib import Path

import pandas as pd

from riskengine import database, edgar

logger = logging.getLogger(__name__)

CUSIP_OVERRIDES_PATH = Path(__file__).with_name("cusip_overrides.csv")
# A quarter end plus the 45-day filing deadline, with a margin for late filers.
STALE_FILING_DAYS = 150
# Common split ratios; their inverses cover reverse splits.
SPLIT_RATIOS = (1.5, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50)
# Closes are dividend-adjusted too, so allow for a payment or two since the quarter end.
SPLIT_TOLERANCE = 0.04


def load_holdings_csv(path: Path | str) -> pd.DataFrame:
    """Read a holdings CSV with `ticker` and `shares` columns (case-insensitive).

    Duplicate tickers are summed, tickers are normalized to Yahoo notation, and
    zero-share rows are dropped. Negative shares are kept as short positions.
    """
    frame = pd.read_csv(path)
    frame.columns = [column.strip().lower() for column in frame.columns]
    missing = {"ticker", "shares"} - set(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing required column(s): {', '.join(sorted(missing))}")

    frame = frame.dropna(subset=["ticker", "shares"])
    frame["ticker"] = frame["ticker"].astype(str).map(edgar.normalize_ticker)
    frame["shares"] = pd.to_numeric(frame["shares"], errors="raise")
    holdings = frame.groupby("ticker", as_index=False)["shares"].sum()
    holdings = holdings[holdings["shares"] != 0].reset_index(drop=True)
    if holdings.empty:
        raise ValueError(f"{path} contains no non-zero positions.")
    holdings["issuer"] = holdings["ticker"]
    holdings["cusip"] = None
    return holdings


def _load_cusip_overrides() -> dict[str, str]:
    """Read manual CUSIP -> ticker fixes for securities OpenFIGI can't resolve."""
    if not CUSIP_OVERRIDES_PATH.exists():
        return {}
    overrides = pd.read_csv(CUSIP_OVERRIDES_PATH, dtype=str, comment="#")
    return {
        row.cusip.strip().upper(): edgar.normalize_ticker(row.ticker)
        for row in overrides.itertuples(index=False)
    }


def load_holdings_13f(
    cik: str, user_agent: str, connection: sqlite3.Connection
) -> tuple[pd.DataFrame, edgar.FilingRef]:
    """Fetch a filer's latest 13F and return holdings with tickers attached.

    CUSIP lookups are cached in the database; positions that still have no ticker
    after OpenFIGI and the manual overrides are dropped with a warning.
    """
    session = edgar.edgar_session(user_agent)
    filing = edgar.find_latest_13f(cik, session)
    logger.info("Latest 13F-HR: %s, period %s, filed %s", filing.filer_name, filing.report_date, filing.filing_date)
    age_days = (pd.Timestamp.today() - pd.Timestamp(filing.report_date)).days
    if age_days > STALE_FILING_DAYS:
        # Filers that switch to 13F-NT (holdings reported by an affiliate) leave an old 13F-HR as their latest.
        logger.warning("Latest 13F-HR is %d days old; this filer may now report under another entity", age_days)
    positions = edgar.parse_information_table(edgar.fetch_information_table(filing, session))

    cusip_map = database.load_cusip_map(connection)
    unknown = [cusip for cusip in positions["cusip"] if cusip not in cusip_map]
    if unknown:
        logger.info("Looking up %d CUSIPs on OpenFIGI", len(unknown))
        fresh = edgar.map_cusips_to_tickers(unknown)
        database.save_cusip_map(connection, fresh)
        cusip_map.update(fresh)
    cusip_map.update(_load_cusip_overrides())

    positions["ticker"] = positions["cusip"].map(cusip_map)
    unmapped = positions[positions["ticker"].isna()]
    for row in unmapped.itertuples(index=False):
        logger.warning("No ticker for CUSIP %s (%s); position dropped", row.cusip, row.issuer)

    # Different CUSIPs can resolve to one ticker (e.g. old and new share lines), so re-aggregate.
    holdings = (
        positions.dropna(subset=["ticker"])
        .groupby("ticker", as_index=False)
        .agg(
            shares=("shares", "sum"),
            issuer=("issuer", "first"),
            cusip=("cusip", "first"),
            reported_value_usd=("reported_value_usd", "sum"),
        )
    )
    return holdings, filing


def split_factor(reported_price: float, adjusted_close: float) -> float:
    """Shares held now per share reported, judged from two prices for the same day.

    A later 4-for-1 split divides the adjusted close by 4 but leaves the filing's own price
    (value / shares) alone, so their ratio is the split ratio. Returns 1.0 if no split fits.
    """
    if not (reported_price > 0 and adjusted_close > 0):
        return 1.0
    ratio = reported_price / adjusted_close
    for split in SPLIT_RATIOS:
        for candidate in (float(split), 1 / split):
            if abs(ratio / candidate - 1) <= SPLIT_TOLERANCE:
                return candidate
    return 1.0


def adjust_for_splits(
    holdings: pd.DataFrame, connection: sqlite3.Connection, report_date: str
) -> pd.DataFrame:
    """Restate 13F share counts for splits after the quarter end.

    Prices are split-adjusted through today but the filing's share counts are not, so without
    this a 4-for-1 split would shrink a position to a quarter of its value.
    """
    # A few days back, in case the quarter ended on a weekend or holiday.
    start = (pd.Timestamp(report_date) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    history = database.price_history(connection, list(holdings["ticker"]), start, report_date)
    if history.empty:
        logger.warning("No prices around %s; share counts not checked for splits", report_date)
        return holdings
    closes = holdings["ticker"].map(history.ffill().iloc[-1])
    reported = holdings["reported_value_usd"] / holdings["shares"]

    adjusted = holdings.copy()
    factors = [split_factor(price, close) for price, close in zip(reported, closes)]
    adjusted["shares"] = holdings["shares"] * factors
    for ticker, factor, price, close in zip(holdings["ticker"], factors, reported, closes):
        if factor != 1.0:
            logger.warning("%s: share count multiplied by %g for a split after %s", ticker, factor, report_date)
        elif pd.notna(close) and abs(price / close - 1) > 0.10:
            logger.warning(
                "%s: filing implies $%.2f a share on %s but the adjusted close is $%.2f; check this holding",
                ticker, price, report_date, close,
            )
    return adjusted
