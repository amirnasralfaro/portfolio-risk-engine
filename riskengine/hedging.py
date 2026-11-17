"""Black-Scholes pricing and two index hedges: SPY puts and short E-mini S&P 500 futures.

Both hedges are sized to the portfolio's beta-adjusted exposure, i.e. the dollar
amount of SPY that would move like the portfolio: beta * portfolio value.
"""

from dataclasses import dataclass

import numpy as np
from scipy import stats

from riskengine.config import RiskSettings

CALENDAR_DAYS = 365.0
SPY_CONTRACT_SIZE = 100


@dataclass(frozen=True)
class MarketSnapshot:
    """Current market inputs needed to price and size the hedges."""

    spy_price: float
    vix: float
    risk_free_rate: float
    es_price: float


def black_scholes_put(spot, strike, years, rate, dividend_yield, volatility):
    """Black-Scholes-Merton price of a European put on a dividend-paying asset.

    Accepts NumPy arrays for `spot`, `years` and `volatility` so that thousands of
    scenarios can be revalued at once. At expiry the intrinsic value is returned.
    """
    is_scalar = all(np.ndim(value) == 0 for value in (spot, years, volatility))
    spot, years, volatility = (
        np.atleast_1d(np.asarray(value, float)) for value in np.broadcast_arrays(spot, years, volatility)
    )
    price = np.maximum(strike - spot, 0.0)
    live = years > 0
    if live.any():
        s, t, v = spot[live], years[live], volatility[live]
        d1 = (np.log(s / strike) + (rate - dividend_yield + 0.5 * v**2) * t) / (v * np.sqrt(t))
        d2 = d1 - v * np.sqrt(t)
        price[live] = strike * np.exp(-rate * t) * stats.norm.cdf(-d2) - s * np.exp(
            -dividend_yield * t
        ) * stats.norm.cdf(-d1)
    return float(price[0]) if is_scalar else price


def black_scholes_put_delta(spot, strike, years, rate, dividend_yield, volatility) -> float:
    """Sensitivity of the put price to a $1 move in the underlying (negative for puts)."""
    d1 = (np.log(spot / strike) + (rate - dividend_yield + 0.5 * volatility**2) * years) / (
        volatility * np.sqrt(years)
    )
    return float(-np.exp(-dividend_yield * years) * stats.norm.cdf(-d1))


@dataclass(frozen=True)
class PutHedge:
    """A long position in SPY puts."""

    contracts: int
    strike: float
    days_to_expiry: int
    market: MarketSnapshot
    dividend_yield: float

    name = "SPY put hedge"

    @property
    def years_to_expiry(self) -> float:
        """Time to expiry in years (calendar-day convention)."""
        return self.days_to_expiry / CALENDAR_DAYS

    @property
    def price_per_share(self) -> float:
        """Black-Scholes premium per SPY share, using VIX as the implied volatility."""
        return black_scholes_put(
            self.market.spy_price,
            self.strike,
            self.years_to_expiry,
            self.market.risk_free_rate,
            self.dividend_yield,
            self.market.vix / 100,
        )

    @property
    def premium(self) -> float:
        """Total upfront cost of the puts in dollars."""
        return self.contracts * SPY_CONTRACT_SIZE * self.price_per_share

    @property
    def delta(self) -> float:
        """Put delta per share at today's inputs."""
        return black_scholes_put_delta(
            self.market.spy_price,
            self.strike,
            self.years_to_expiry,
            self.market.risk_free_rate,
            self.dividend_yield,
            self.market.vix / 100,
        )

    @property
    def spy_dollar_exposure(self) -> float:
        """Dollar-delta: the SPY position the puts behave like for small moves."""
        return self.contracts * SPY_CONTRACT_SIZE * self.delta * self.market.spy_price

    def pnl(self, spy_returns, vix_levels, days_elapsed: float = 1.0):
        """Mark-to-market P&L after SPY moves by `spy_returns` and VIX moves to `vix_levels`.

        Full Black-Scholes revaluation, so the put's convexity (gaining faster as
        the market falls) and its sensitivity to volatility are both captured.
        """
        new_spot = self.market.spy_price * (1 + np.asarray(spy_returns, float))
        remaining = max(self.years_to_expiry - days_elapsed / CALENDAR_DAYS, 0.0)
        new_price = black_scholes_put(
            new_spot,
            self.strike,
            remaining,
            self.market.risk_free_rate,
            self.dividend_yield,
            np.asarray(vix_levels, float) / 100,
        )
        return self.contracts * SPY_CONTRACT_SIZE * (new_price - self.price_per_share)

    def cost_summary(self, portfolio_value: float) -> dict[str, float]:
        """Upfront premium, and what rolling the hedge every expiry would cost per year."""
        rolls_per_year = CALENDAR_DAYS / self.days_to_expiry
        return {
            "upfront_cost": self.premium,
            "upfront_cost_pct": self.premium / portfolio_value,
            "annualized_cost": self.premium * rolls_per_year,
            "annualized_cost_pct": self.premium * rolls_per_year / portfolio_value,
        }


@dataclass(frozen=True)
class FuturesHedge:
    """A short position in E-mini S&P 500 (ES) futures."""

    contracts: int
    market: MarketSnapshot
    multiplier: float
    initial_margin_per_contract: float
    equity_risk_premium: float

    name = "ES futures hedge"

    @property
    def notional(self) -> float:
        """Dollar value of the index exposure being sold (positive number)."""
        return abs(self.contracts) * self.multiplier * self.market.es_price

    @property
    def spy_dollar_exposure(self) -> float:
        """Signed dollar exposure to the S&P 500 (negative because the hedge is short)."""
        return -self.notional

    def pnl(self, spy_returns, vix_levels=None, days_elapsed: float = 1.0):
        """P&L of the short futures for a given S&P 500 move.

        SPY's return stands in for the futures' return; the small differences
        (dividends, financing basis) are second-order over a one-day horizon.
        """
        return self.spy_dollar_exposure * np.asarray(spy_returns, float)

    def cost_summary(self, portfolio_value: float) -> dict[str, float]:
        """Futures cost nothing upfront; the costs are posted margin and forgone upside.

        Short futures plus the stock portfolio earn roughly the risk-free rate on
        the hedged slice, so the economic cost is the equity risk premium given up.
        """
        forgone = self.notional * self.equity_risk_premium
        margin = abs(self.contracts) * self.initial_margin_per_contract
        return {
            "upfront_cost": 0.0,
            "upfront_cost_pct": 0.0,
            "margin_posted": margin,
            "margin_posted_pct": margin / portfolio_value,
            "annualized_cost": forgone,
            "annualized_cost_pct": forgone / portfolio_value,
        }


def hedge_notional(portfolio_value: float, portfolio_beta: float, settings: RiskSettings) -> float:
    """SPY-equivalent dollar exposure to neutralize: beta * value * hedge ratio."""
    return portfolio_beta * portfolio_value * settings.hedge_ratio


def size_put_hedge(
    portfolio_value: float, portfolio_beta: float, market: MarketSnapshot, settings: RiskSettings
) -> PutHedge:
    """Buy one SPY put per 100 SPY shares of beta-adjusted exposure."""
    notional = hedge_notional(portfolio_value, portfolio_beta, settings)
    contracts = max(round(notional / (SPY_CONTRACT_SIZE * market.spy_price)), 0)
    return PutHedge(
        contracts=contracts,
        strike=round(market.spy_price * settings.put_moneyness),
        days_to_expiry=settings.put_days_to_expiry,
        market=market,
        dividend_yield=settings.spy_dividend_yield,
    )


def size_futures_hedge(
    portfolio_value: float, portfolio_beta: float, market: MarketSnapshot, settings: RiskSettings
) -> FuturesHedge:
    """Sell enough ES contracts that their notional matches the beta-adjusted exposure."""
    notional = hedge_notional(portfolio_value, portfolio_beta, settings)
    contracts = max(round(notional / (settings.es_multiplier * market.es_price)), 0)
    return FuturesHedge(
        contracts=-contracts,
        market=market,
        multiplier=settings.es_multiplier,
        initial_margin_per_contract=settings.es_initial_margin_per_contract,
        equity_risk_premium=settings.equity_risk_premium,
    )
