"""Save the latest quarterly 13F changes for the tracked filers.

Examples:
    python run_13f.py                       # writes reports/13f/<quarter>.csv and .md
    python run_13f.py --output /tmp/13f     # another directory
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from riskengine import edgar, tracker
from riskengine.config import REPORTS_DIR


def main(argv: list[str] | None = None) -> int:
    """Entry point. Returns 1 if any filer could not be updated."""
    parser = argparse.ArgumentParser(description="13F change tracker, using SEC filings only.")
    parser.add_argument("--output", type=Path, default=REPORTS_DIR / "13f", help="directory for the quarterly files")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    load_dotenv()

    try:
        session = edgar.edgar_session(os.environ.get("EDGAR_USER_AGENT", ""))
    except ValueError as error:
        logging.error("%s", error)
        return 1
    written, errors = tracker.update(args.output, session)
    if not written:
        logging.info("No new filings.")
    for error in errors:
        logging.error("%s", error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
