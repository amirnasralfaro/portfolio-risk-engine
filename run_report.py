"""Run the full risk analysis and write the report.

Examples:
    python run_report.py                                  # Berkshire Hathaway's latest 13F
    python run_report.py --holdings examples/sample_holdings.csv
    python run_report.py --cik 1336528                    # any other 13F filer
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from riskengine import analysis, database, report
from riskengine.config import BERKSHIRE_CIK, DEFAULT_DB_PATH, REPORTS_DIR, RiskSettings
from riskengine.holdings import load_holdings_13f, load_holdings_csv


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description="Portfolio risk engine: VaR, stress tests and hedging.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--holdings", type=Path, help="CSV with ticker and shares columns")
    source.add_argument("--cik", default=BERKSHIRE_CIK, help="SEC CIK of a 13F filer (default: Berkshire Hathaway)")
    parser.add_argument("--output", type=Path, default=REPORTS_DIR, help="report directory (default: reports/)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite database path")
    parser.add_argument("--offline", action="store_true", help="reuse prices already in the database")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point: load holdings, run the analysis, write the report."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    load_dotenv()
    args = parse_args(argv)
    connection = database.connect(args.db)

    source_url = report_date = None
    if args.holdings:
        holdings = load_holdings_csv(args.holdings)
        source = f"holdings file `{args.holdings.name}`"
    else:
        filing_holdings, filing = load_holdings_13f(args.cik, os.environ.get("EDGAR_USER_AGENT", ""), connection)
        holdings = filing_holdings
        source = f"{filing.filer_name} 13F-HR for period {filing.report_date} (filed {filing.filing_date})"
        source_url = filing.url
        report_date = filing.report_date

    results = analysis.run(
        connection, holdings, source, RiskSettings(), download=not args.offline, report_date=report_date
    )
    path = report.write_report(results, args.output, source_url)
    logging.info("Report written to %s", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
