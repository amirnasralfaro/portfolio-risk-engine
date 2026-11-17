# Portfolio risk report

Source: [BERKSHIRE HATHAWAY INC 13F-HR for period 2026-09-30 (filed 2026-11-16)](https://www.sec.gov/Archives/edgar/data/1067983/000119312526463399/0001193125-26-463399-index.htm)  
Prices as of: 2026-11-17


| Headline | Value |
| --- | ---: |
| Portfolio value | $311.88bn |
| Annualized volatility / beta | 15.07% / 0.75 |
| 1-day 99% VaR (Monte Carlo) | $6.62bn (2.12%) |
| 1-day 99% expected shortfall | $7.61bn |
| Worst stress: 2008 financial crisis | -$145.82bn |

## Holdings

29 positions modeled, total market value **$311.88bn** at closing prices on 2026-11-17. Top 20:

| Ticker | Issuer | Shares | Price | Market value | Weight |
| --- | --- | ---: | ---: | ---: | ---: |
| AAPL | APPLE INC | 227,917,808 | $351.91 | $80.21bn | 25.72% |
| AXP | AMERICAN EXPRESS CO | 151,610,700 | $315.78 | $47.88bn | 15.35% |
| KO | COCA COLA CO | 400,000,000 | $98.79 | $39.52bn | 12.67% |
| BAC | BANK OF AMER CORP | 455,860,908 | $49.44 | $22.54bn | 7.23% |
| GOOGL | ALPHABET INC | 78,791,167 | $280.20 | $22.08bn | 7.08% |
| CVX | CHEVRON CORPORATION | 84,375,856 | $216.13 | $18.24bn | 5.85% |
| OXY | OCCIDENTAL PETE CORP | 264,941,431 | $56.52 | $14.97bn | 4.80% |
| CB | CHUBB LIMITED | 34,249,183 | $375.64 | $12.87bn | 4.13% |
| MCO | MOODYS CORP | 24,669,778 | $484.41 | $11.95bn | 3.83% |
| KHC | KRAFT HEINZ CO | 325,634,818 | $25.11 | $8.18bn | 2.62% |
| GOOG | ALPHABET INC | 27,188,433 | $277.60 | $7.55bn | 2.42% |
| DAL | DELTA AIR LINES INC | 64,450,000 | $84.30 | $5.43bn | 1.74% |
| DVA | DAVITA INC | 28,697,229 | $173.00 | $4.96bn | 1.59% |
| SIRI | SIRIUSXM HOLDINGS INC | 124,807,117 | $31.73 | $3.96bn | 1.27% |
| KR | KROGER CO | 35,000,000 | $70.88 | $2.48bn | 0.80% |
| LEN | LENNAR CORP | 26,034,436 | $82.34 | $2.14bn | 0.69% |
| VRSN | VERISIGN INC | 5,922,136 | $305.70 | $1.81bn | 0.58% |
| NYT | NEW YORK TIMES CO MTN BE | 15,700,000 | $73.82 | $1.16bn | 0.37% |
| LLYVK | LIBERTY LIVE HOLDINGS INC | 10,587,143 | $104.93 | $1.11bn | 0.36% |
| ALLY | ALLY FINL INC | 27,000,000 | $37.46 | $1.01bn | 0.32% |

Excluded for lack of three years of Yahoo price history: BSP (BENDING SPOONS SPA, $875.8m).

## Portfolio risk

| Measure | Value |
| --- | ---: |
| Annualized volatility | 15.07% |
| SPY annualized volatility | 15.50% |
| Beta to SPY | 0.75 |
| Correlation to SPY | 0.77 |
| Annualized return (constant weights) | 23.53% |

### Top risk contributors

Share of portfolio variance from each holding (`w_i * (Σw)_i / σ²`). A ratio above 1x means the position adds more risk than its weight alone suggests.

| Ticker | Weight | Standalone vol | Share of risk | Risk / weight |
| --- | ---: | ---: | ---: | ---: |
| AAPL | 25.72% | 27.0% | 36.8% | 1.43x |
| AXP | 15.35% | 27.3% | 20.4% | 1.33x |
| BAC | 7.23% | 24.4% | 7.5% | 1.04x |
| GOOGL | 7.08% | 31.2% | 7.3% | 1.03x |
| KO | 12.67% | 16.5% | 3.9% | 0.31x |
| MCO | 3.83% | 25.5% | 3.9% | 1.01x |
| OXY | 4.80% | 31.9% | 3.6% | 0.74x |
| CVX | 5.85% | 22.8% | 3.4% | 0.57x |
| DAL | 1.74% | 41.4% | 2.7% | 1.54x |
| GOOG | 2.42% | 30.8% | 2.5% | 1.02x |

![Weight vs risk](charts/weights_vs_risk.png)

![Correlation matrix](charts/correlation.png)

## One-day Value at Risk and expected shortfall

Estimated from 751 daily returns (2023-11-20 to 2026-11-17); Monte Carlo uses 100,000 correlated normal draws of all holdings.

| Method | Confidence | VaR | VaR % value | Expected shortfall | ES % value |
| --- | --- | ---: | ---: | ---: | ---: |
| Historical | 95% | $4.14bn | 1.33% | $6.55bn | 2.10% |
| Historical | 99% | $6.83bn | 2.19% | $11.43bn | 3.66% |
| Parametric | 95% | $4.59bn | 1.47% | $5.83bn | 1.87% |
| Parametric | 99% | $6.61bn | 2.12% | $7.61bn | 2.44% |
| Monte Carlo | 95% | $4.58bn | 1.47% | $5.82bn | 1.87% |
| Monte Carlo | 99% | $6.62bn | 2.12% | $7.61bn | 2.44% |

![P&L distribution](charts/pnl_distribution.png)

## VaR backtest (Kupiec test)

Each day's VaR is forecast from the previous 250 trading days only, then compared with that day's actual return. Kupiec's test asks whether the number of exceptions (losses larger than VaR) is consistent with the confidence level; it rejects at p < 0.05.

| Method | Level | Days | Expected | Exceptions | Rate | LR stat | p-value | Result |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Historical | 95% | 501 | 25.1 | 28 | 5.59% | 0.35 | 0.553 | Pass |
| Parametric | 95% | 501 | 25.1 | 23 | 4.59% | 0.18 | 0.670 | Pass |
| Monte Carlo | 95% | 501 | 25.1 | 22 | 4.39% | 0.41 | 0.524 | Pass |
| Historical | 99% | 501 | 5.0 | 6 | 1.20% | 0.19 | 0.666 | Pass |
| Parametric | 99% | 501 | 5.0 | 12 | 2.40% | 7.08 | 0.008 | **Reject** |
| Monte Carlo | 99% | 501 | 5.0 | 12 | 2.40% | 7.08 | 0.008 | **Reject** |

![VaR backtest](charts/var_backtest.png)

## Stress tests

Each window's actual moves are applied to today's holdings as an instantaneous shock. Holdings that weren't trading at the start of a window are shocked by beta × the SPY move (count in the last column).

| Scenario | Window | SPY | VIX | Portfolio P&L | % value | Proxied |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2008 financial crisis | 2008-09-12 to 2009-03-09 | -45.2% | 26 → 50 | -$145.82bn | -46.8% | 4 |
| COVID crash (Feb-Mar 2020) | 2020-02-19 to 2020-03-23 | -33.7% | 14 → 62 | -$125.50bn | -40.2% | 2 |
| 2022 rate shock | 2022-01-03 to 2022-10-12 | -24.5% | 17 → 34 | -$33.77bn | -10.8% | 2 |

## Hedging

Both hedges are sized to the beta-adjusted exposure: 0.75 × $311.88bn = **$234.77bn** of SPY-equivalent risk. SPY at $732.44, VIX 25.46.

|  | SPY put hedge | ES futures hedge |
| --- | --- | --- |
| Position | Long 3,205,276 × SPY 696 put, 30d | Short 637,673 × ES @ 7,363.25 |
| Hedged notional | $234.77bn | $234.77bn |
| Pricing | Black-Scholes, σ = VIX 25.46%, r = 4.14%, q = 1.3% | Linear, $50 × index |
| Premium per share / delta | $7.04 / -0.22 | n/a / -1.00 |
| Upfront cost | $2.26bn (0.72%) | $0 |
| Margin posted | n/a (premium paid in full) | $15.94bn (5.11%) |
| Annual cost if maintained | $27.47bn (8.81%) rolling monthly | $11.74bn (3.76%) forgone equity premium at 5% |

### VaR and expected shortfall, before vs. after

Puts are fully revalued with Black-Scholes in every historical day and Monte Carlo path (SPY move, VIX move, one day of time decay). The parametric row is delta-normal, so it ignores the put's convexity and understates its benefit.

| Method | Measure | Unhedged | SPY put hedge | ES futures hedge |
| --- | --- | ---: | ---: | ---: |
| Historical | VaR 95% | $4.14bn | $3.13bn (-25%) | $2.77bn (-33%) |
| Historical | ES 95% | $6.55bn | $4.67bn (-29%) | $3.70bn (-43%) |
| Historical | VaR 99% | $6.83bn | $5.17bn (-24%) | $4.13bn (-40%) |
| Historical | ES 99% | $11.43bn | $7.42bn (-35%) | $5.36bn (-53%) |
| Parametric | VaR 95% | $4.59bn | $4.02bn (-13%) | $2.98bn (-35%) |
| Parametric | ES 95% | $5.83bn | $5.10bn (-13%) | $3.76bn (-35%) |
| Parametric | VaR 99% | $6.61bn | $5.78bn (-13%) | $4.25bn (-36%) |
| Parametric | ES 99% | $7.61bn | $6.66bn (-13%) | $4.89bn (-36%) |
| Monte Carlo | VaR 95% | $4.58bn | $3.60bn (-22%) | $2.96bn (-35%) |
| Monte Carlo | ES 95% | $5.82bn | $4.54bn (-22%) | $3.75bn (-36%) |
| Monte Carlo | VaR 99% | $6.62bn | $5.11bn (-23%) | $4.24bn (-36%) |
| Monte Carlo | ES 99% | $7.61bn | $5.91bn (-22%) | $4.89bn (-36%) |

![Hedge VaR comparison](charts/hedge_var.png)

### Stress losses, before vs. after

Puts are revalued after the full scenario move with VIX at its level at the end of the window. The bracket shows what the hedge added to the unhedged P&L.

| Scenario | Unhedged | SPY put hedge | ES futures hedge |
| --- | ---: | ---: | ---: |
| 2008 financial crisis | -$145.82bn | -$54.17bn (hedge +$91.65bn) | -$39.64bn (hedge +$106.18bn) |
| COVID crash (Feb-Mar 2020) | -$125.50bn | -$60.62bn (hedge +$64.88bn) | -$46.34bn (hedge +$79.16bn) |
| 2022 rate shock | -$33.77bn | $9.31bn (hedge +$43.07bn) | $23.74bn (hedge +$57.51bn) |

![Stress comparison](charts/stress_tests.png)

## Assumptions

- Prices: Yahoo Finance adjusted closes (dividends reinvested); 3-year window.
- Weights: today's market values held constant over the whole window.
- Monte Carlo: multivariate normal, 100,000 paths, seed 42; backtest uses 10,000 paths per day.
- Puts: 95% moneyness, 30 calendar days, VIX as flat implied vol.
- ES futures: $50 multiplier, $25,000 assumed initial margin per contract.
- Hedge ratio: 100% of beta-adjusted exposure, contracts rounded to the nearest whole number.
