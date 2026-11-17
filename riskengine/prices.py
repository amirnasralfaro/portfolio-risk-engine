"""Price downloads from Yahoo Finance via yfinance."""

import logging

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)


def download_closes(tickers: list[str], start: str, end: str | None = None) -> pd.DataFrame:
    """Download dividend- and split-adjusted daily closes.

    Adjusted closes make price changes equal total returns, so a dividend payment
    isn't mistaken for a loss. Tickers Yahoo doesn't recognise come back as
    all-NaN columns and are dropped with a warning.
    """
    raw = yf.download(
        sorted(set(tickers)),
        start=start,
        end=end,
        auto_adjust=True,
        progress=False,
        threads=True,
        multi_level_index=True,
    )
    if raw.empty:
        raise RuntimeError(f"Yahoo Finance returned no data for {tickers}.")

    closes = raw["Close"].copy()
    closes.index = pd.to_datetime(closes.index).tz_localize(None)

    missing = [ticker for ticker in closes.columns if closes[ticker].isna().all()]
    if missing:
        logger.warning("No price data for: %s", ", ".join(missing))
    return closes.drop(columns=missing)


def latest_value(ticker: str, lookback_days: int = 10) -> float:
    """Return the most recent close for a single ticker, e.g. ^VIX or ES=F."""
    history = yf.Ticker(ticker).history(period=f"{lookback_days}d", auto_adjust=False)
    closes = history["Close"].dropna()
    if closes.empty:
        raise RuntimeError(f"No recent price for {ticker}.")
    return float(closes.iloc[-1])
