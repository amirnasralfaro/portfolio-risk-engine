"""SQLite storage for holdings and prices, plus the SQL that derives weights and returns."""

import sqlite3
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS holdings (
    ticker  TEXT PRIMARY KEY,
    shares  REAL NOT NULL CHECK (shares <> 0),
    issuer  TEXT,
    cusip   TEXT
);

CREATE TABLE IF NOT EXISTS prices (
    ticker  TEXT NOT NULL,
    date    TEXT NOT NULL,
    close   REAL NOT NULL,
    PRIMARY KEY (ticker, date)
);

CREATE TABLE IF NOT EXISTS cusip_tickers (
    cusip   TEXT PRIMARY KEY,
    ticker  TEXT NOT NULL
);
"""

# Weights use each ticker's most recent close; the portfolio's market value is the sum.
WEIGHTS_SQL = """
WITH latest AS (
    SELECT ticker, close, date,
           ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC) AS recency
    FROM prices
)
SELECT h.ticker,
       h.issuer,
       h.shares,
       l.close                                   AS price,
       l.date                                    AS price_date,
       h.shares * l.close                        AS market_value,
       h.shares * l.close / SUM(h.shares * l.close) OVER () AS weight
FROM holdings AS h
JOIN latest   AS l ON l.ticker = h.ticker AND l.recency = 1
ORDER BY market_value DESC
"""

RETURNS_SQL = """
SELECT ticker, date,
       close / LAG(close) OVER (PARTITION BY ticker ORDER BY date) - 1 AS daily_return
FROM prices
WHERE date BETWEEN :start AND :end
"""

# Daily return of today's holdings held at constant weights. Days on which any
# holding lacks a return are dropped so every day reflects the full portfolio.
PORTFOLIO_RETURNS_SQL = f"""
WITH weights AS ({WEIGHTS_SQL}),
returns AS ({RETURNS_SQL})
SELECT r.date, SUM(w.weight * r.daily_return) AS portfolio_return
FROM returns AS r
JOIN weights AS w ON w.ticker = r.ticker
WHERE r.daily_return IS NOT NULL
GROUP BY r.date
HAVING COUNT(*) = (SELECT COUNT(*) FROM weights)
ORDER BY r.date
"""


def connect(db_path: Path | str) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite database and ensure the schema exists."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.executescript(SCHEMA)
    return connection


def replace_holdings(connection: sqlite3.Connection, holdings: pd.DataFrame) -> None:
    """Replace the stored portfolio with `holdings` (columns: ticker, shares, optional issuer/cusip)."""
    rows = [
        (row.ticker, float(row.shares), getattr(row, "issuer", None), getattr(row, "cusip", None))
        for row in holdings.itertuples(index=False)
    ]
    with connection:
        connection.execute("DELETE FROM holdings")
        connection.executemany(
            "INSERT INTO holdings (ticker, shares, issuer, cusip) VALUES (?, ?, ?, ?)", rows
        )


def upsert_prices(connection: sqlite3.Connection, closes: pd.DataFrame) -> int:
    """Insert or update closing prices from a wide frame (index = dates, columns = tickers).

    Returns the number of price rows written.
    """
    long_format = (
        closes.rename_axis(index="date", columns="ticker")
        .stack()
        .rename("close")
        .reset_index()
        .dropna()
    )
    long_format["date"] = pd.to_datetime(long_format["date"]).dt.strftime("%Y-%m-%d")
    with connection:
        connection.executemany(
            "INSERT OR REPLACE INTO prices (ticker, date, close) VALUES (?, ?, ?)",
            long_format[["ticker", "date", "close"]].itertuples(index=False, name=None),
        )
    return len(long_format)


def load_cusip_map(connection: sqlite3.Connection) -> dict[str, str]:
    """Return the cached CUSIP -> ticker mapping."""
    return dict(connection.execute("SELECT cusip, ticker FROM cusip_tickers"))


def save_cusip_map(connection: sqlite3.Connection, mapping: dict[str, str]) -> None:
    """Cache CUSIP -> ticker pairs so later runs skip the OpenFIGI lookup."""
    with connection:
        connection.executemany(
            "INSERT OR REPLACE INTO cusip_tickers (cusip, ticker) VALUES (?, ?)", mapping.items()
        )


def portfolio_weights(connection: sqlite3.Connection) -> pd.DataFrame:
    """Return each holding's latest price, market value and portfolio weight."""
    return pd.read_sql_query(WEIGHTS_SQL, connection)


def asset_returns(connection: sqlite3.Connection, start: str, end: str, tickers: list[str]) -> pd.DataFrame:
    """Return daily simple returns as a wide frame (index = date, columns = tickers).

    The first price inside the window has no prior close in the window, so the
    window's first row of returns is dropped.
    """
    long_returns = pd.read_sql_query(RETURNS_SQL, connection, params={"start": start, "end": end})
    wide = long_returns.pivot(index="date", columns="ticker", values="daily_return")
    wide.index = pd.to_datetime(wide.index)
    return wide.reindex(columns=tickers).iloc[1:]


def portfolio_returns(connection: sqlite3.Connection, start: str, end: str) -> pd.Series:
    """Return the constant-weight daily portfolio return series computed in SQL."""
    frame = pd.read_sql_query(PORTFOLIO_RETURNS_SQL, connection, params={"start": start, "end": end})
    series = frame.set_index(pd.to_datetime(frame["date"]))["portfolio_return"]
    return series.rename("portfolio")


def price_history(connection: sqlite3.Connection, tickers: list[str], start: str, end: str) -> pd.DataFrame:
    """Return closing prices as a wide frame for the given tickers and date range."""
    placeholders = ",".join("?" for _ in tickers)
    frame = pd.read_sql_query(
        f"SELECT ticker, date, close FROM prices WHERE ticker IN ({placeholders}) "
        "AND date BETWEEN ? AND ?",
        connection,
        params=[*tickers, start, end],
    )
    wide = frame.pivot(index="date", columns="ticker", values="close")
    wide.index = pd.to_datetime(wide.index)
    return wide.reindex(columns=tickers)
