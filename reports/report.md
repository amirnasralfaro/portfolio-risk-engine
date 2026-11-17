# Portfolio risk report

Source: [BERKSHIRE HATHAWAY INC 13F-HR for period 2026-09-30 (filed 2026-11-16)](https://www.sec.gov/Archives/edgar/data/1067983/000119312526463399/0001193125-26-463399-index.htm)  
Prices as of: 2026-11-17


| Headline | Value |
| --- | ---: |
| Portfolio value | $299.01bn |
| Annualized volatility / beta | 15.47% / 0.78 |
| 1-day 99% VaR (Monte Carlo) | $6.54bn (2.19%) |
| 1-day 99% expected shortfall | $7.51bn |
| Worst stress: 2008 financial crisis | -$140.90bn |

## Holdings

28 positions modeled, total market value **$299.01bn** at closing prices on 2026-11-17. Top 20:

| Ticker | Issuer | Shares | Price | Market value | Weight |
| --- | --- | ---: | ---: | ---: | ---: |
| AAPL | APPLE INC | 227,917,808 | $351.91 | $80.21bn | 26.82% |
| AXP | AMERICAN EXPRESS CO | 151,610,700 | $315.78 | $47.88bn | 16.01% |
| KO | COCA COLA CO | 400,000,000 | $98.79 | $39.52bn | 13.22% |
| BAC | BANK OF AMER CORP | 455,860,908 | $49.44 | $22.54bn | 7.54% |
| GOOGL | ALPHABET INC | 78,791,167 | $280.20 | $22.08bn | 7.38% |
| CVX | CHEVRON CORPORATION | 84,375,856 | $216.13 | $18.24bn | 6.10% |
| OXY | OCCIDENTAL PETE CORP | 264,941,431 | $56.52 | $14.97bn | 5.01% |
| MCO | MOODYS CORP | 24,669,778 | $484.41 | $11.95bn | 4.00% |
| KHC | KRAFT HEINZ CO | 325,634,818 | $25.11 | $8.18bn | 2.73% |
| GOOG | ALPHABET INC | 27,188,433 | $277.60 | $7.55bn | 2.52% |
| DAL | DELTA AIR LINES INC | 64,450,000 | $84.30 | $5.43bn | 1.82% |
| DVA | DAVITA INC | 28,697,229 | $173.00 | $4.96bn | 1.66% |
| SIRI | SIRIUSXM HOLDINGS INC | 124,807,117 | $31.73 | $3.96bn | 1.32% |
| KR | KROGER CO | 35,000,000 | $70.88 | $2.48bn | 0.83% |
| LEN | LENNAR CORP | 26,034,436 | $82.34 | $2.14bn | 0.72% |
| VRSN | VERISIGN INC | 5,922,136 | $305.70 | $1.81bn | 0.61% |
| NYT | NEW YORK TIMES CO MTN BE | 15,700,000 | $73.82 | $1.16bn | 0.39% |
| LLYVK | LIBERTY LIVE HOLDINGS INC | 10,587,143 | $104.93 | $1.11bn | 0.37% |
| ALLY | ALLY FINL INC | 27,000,000 | $37.46 | $1.01bn | 0.34% |
| LLYVA | LIBERTY LIVE HOLDINGS INC | 4,986,588 | $101.44 | $505.8m | 0.17% |

## Portfolio risk

| Measure | Value |
| --- | ---: |
| Annualized volatility | 15.47% |
| SPY annualized volatility | 15.50% |
| Beta to SPY | 0.78 |
| Correlation to SPY | 0.78 |
| Annualized return (constant weights) | 23.55% |

### Top risk contributors

Share of portfolio variance from each holding (`w_i * (Σw)_i / σ²`). A ratio above 1x means the position adds more risk than its weight alone suggests.

| Ticker | Weight | Standalone vol | Share of risk | Risk / weight |
| --- | ---: | ---: | ---: | ---: |
| AAPL | 26.82% | 27.0% | 37.6% | 1.40x |
| AXP | 16.01% | 27.3% | 20.8% | 1.30x |
| BAC | 7.54% | 24.4% | 7.7% | 1.02x |
| GOOGL | 7.38% | 31.2% | 7.6% | 1.03x |
| MCO | 4.00% | 25.5% | 3.9% | 0.98x |
| KO | 13.22% | 16.5% | 3.8% | 0.28x |
| OXY | 5.01% | 31.9% | 3.6% | 0.72x |
| CVX | 6.10% | 22.8% | 3.4% | 0.55x |
| DAL | 1.82% | 41.4% | 2.7% | 1.51x |
| GOOG | 2.52% | 30.8% | 2.6% | 1.02x |

![Weight vs risk](charts/weights_vs_risk.png)

![Correlation matrix](charts/correlation.png)

## One-day Value at Risk and expected shortfall

Estimated from 751 daily returns (2023-11-20 to 2026-11-17); Monte Carlo uses 100,000 correlated normal draws of all holdings.

| Method | Confidence | VaR | VaR % value | Expected shortfall | ES % value |
| --- | --- | ---: | ---: | ---: | ---: |
| Historical | 95% | $4.05bn | 1.36% | $6.48bn | 2.17% |
| Historical | 99% | $6.86bn | 2.29% | $11.32bn | 3.79% |
| Parametric | 95% | $4.53bn | 1.51% | $5.75bn | 1.92% |
| Parametric | 99% | $6.51bn | 2.18% | $7.50bn | 2.51% |
| Monte Carlo | 95% | $4.52bn | 1.51% | $5.75bn | 1.92% |
| Monte Carlo | 99% | $6.54bn | 2.19% | $7.51bn | 2.51% |

![P&L distribution](charts/pnl_distribution.png)

## VaR backtest (Kupiec test)

Each day's VaR is forecast from the previous 250 trading days only, then compared with that day's actual return. Kupiec's test asks whether the number of exceptions (losses larger than VaR) is consistent with the confidence level; it rejects at p < 0.05.

| Method | Level | Days | Expected | Exceptions | Rate | LR stat | p-value | Result |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Historical | 95% | 501 | 25.1 | 28 | 5.59% | 0.35 | 0.553 | Pass |
| Parametric | 95% | 501 | 25.1 | 21 | 4.19% | 0.73 | 0.394 | Pass |
| Monte Carlo | 95% | 501 | 25.1 | 22 | 4.39% | 0.41 | 0.524 | Pass |
| Historical | 99% | 501 | 5.0 | 6 | 1.20% | 0.19 | 0.666 | Pass |
| Parametric | 99% | 501 | 5.0 | 10 | 2.00% | 3.89 | 0.048 | **Reject** |
| Monte Carlo | 99% | 501 | 5.0 | 11 | 2.20% | 5.39 | 0.020 | **Reject** |

![VaR backtest](charts/var_backtest.png)

## Stress tests

Each window's actual moves are applied to today's holdings as an instantaneous shock. Holdings that weren't trading at the start of a window are shocked by beta × the SPY move (count in the last column).

| Scenario | Window | SPY | VIX | Portfolio P&L | % value | Proxied |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2008 financial crisis | 2008-09-12 to 2009-03-09 | -45.2% | 26 → 50 | -$140.90bn | -47.1% | 4 |
| COVID crash (Feb-Mar 2020) | 2020-02-19 to 2020-03-23 | -33.7% | 14 → 62 | -$120.07bn | -40.2% | 2 |
| 2022 rate shock | 2022-01-03 to 2022-10-12 | -24.5% | 17 → 34 | -$33.49bn | -11.2% | 2 |

## Hedging

Both hedges are sized to the beta-adjusted exposure: 0.78 × $299.01bn = **$233.41bn** of SPY-equivalent risk. SPY at $732.44, VIX 25.46.

|  | SPY put hedge | ES futures hedge |
| --- | --- | --- |
| Position | Long 3,186,743 × SPY 696 put, 30d | Short 634,223 × ES @ 7,360.50 |
| Hedged notional | $233.41bn | $233.41bn |
| Pricing | Black-Scholes, σ = VIX 25.46%, r = 4.14%, q = 1.3% | Linear, $50 × index |
| Premium per share / delta | $7.04 / -0.22 | n/a / -1.00 |
| Upfront cost | $2.24bn (0.75%) | $0 |
| Margin posted | n/a (premium paid in full) | $15.86bn (5.30%) |
| Annual cost if maintained | $27.31bn (9.13%) rolling monthly | $11.67bn (3.90%) forgone equity premium at 5% |

### VaR and expected shortfall, before vs. after

Puts are fully revalued with Black-Scholes in every historical day and Monte Carlo path (SPY move, VIX move, one day of time decay). The parametric row is delta-normal, so it ignores the put's convexity and understates its benefit.

| Method | Measure | Unhedged | SPY put hedge | ES futures hedge |
| --- | --- | ---: | ---: | ---: |
| Historical | VaR 95% | $4.05bn | $3.00bn (-26%) | $2.72bn (-33%) |
| Historical | ES 95% | $6.48bn | $4.60bn (-29%) | $3.59bn (-45%) |
| Historical | VaR 99% | $6.86bn | $5.08bn (-26%) | $4.01bn (-42%) |
| Historical | ES 99% | $11.32bn | $7.33bn (-35%) | $5.18bn (-54%) |
| Parametric | VaR 95% | $4.53bn | $3.95bn (-13%) | $2.89bn (-36%) |
| Parametric | ES 95% | $5.75bn | $5.01bn (-13%) | $3.65bn (-36%) |
| Parametric | VaR 99% | $6.51bn | $5.68bn (-13%) | $4.13bn (-37%) |
| Parametric | ES 99% | $7.50bn | $6.54bn (-13%) | $4.75bn (-37%) |
| Monte Carlo | VaR 95% | $4.52bn | $3.53bn (-22%) | $2.89bn (-36%) |
| Monte Carlo | ES 95% | $5.75bn | $4.45bn (-23%) | $3.64bn (-37%) |
| Monte Carlo | VaR 99% | $6.54bn | $5.05bn (-23%) | $4.11bn (-37%) |
| Monte Carlo | ES 99% | $7.51bn | $5.78bn (-23%) | $4.73bn (-37%) |

![Hedge VaR comparison](charts/hedge_var.png)

### Stress losses, before vs. after

Puts are revalued after the full scenario move with VIX at its level at the end of the window.

| Scenario | Unhedged | SPY put hedge | ES futures hedge |
| --- | ---: | ---: | ---: |
| 2008 financial crisis | -$140.90bn | -$49.78bn (65% smaller loss) | -$35.33bn (75% smaller loss) |
| COVID crash (Feb-Mar 2020) | -$120.07bn | -$55.57bn (54% smaller loss) | -$41.37bn (66% smaller loss) |
| 2022 rate shock | -$33.49bn | $9.34bn (128% smaller loss) | $23.69bn (171% smaller loss) |

![Stress comparison](charts/stress_tests.png)

## Assumptions

- Prices: Yahoo Finance adjusted closes (dividends reinvested); 3-year window.
- Weights: today's market values held constant over the whole window.
- Monte Carlo: multivariate normal, 100,000 paths, seed 42; backtest uses 10,000 paths per day.
- Puts: 95% moneyness, 30 calendar days, VIX as flat implied vol.
- ES futures: $50 multiplier, $25,000 assumed initial margin per contract.
- Hedge ratio: 100% of beta-adjusted exposure, contracts rounded to the nearest whole number.
