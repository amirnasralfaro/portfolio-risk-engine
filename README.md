# Portfolio Risk Engine

A portfolio risk engine in Python that runs on public **13F filings** or any holdings CSV.
One command pulls Berkshire Hathaway's latest 13F from SEC EDGAR, stores holdings and three
years of prices in SQLite, and writes a markdown report with charts. The report covers:

- volatility, beta to SPY, the correlation matrix and the top risk contributors
- one-day 95% / 99% **VaR** and **expected shortfall** by three methods (historical, parametric,
  Monte Carlo)
- a rolling **VaR backtest** with Kupiec's proportion-of-failures test
- **stress tests** replaying 2008, the March 2020 COVID crash and the 2022 rate shock
- two hedges, **SPY puts** (Black-Scholes, VIX as the volatility) and **short ES futures**
  sized by beta, with VaR, ES, stress losses and cost shown before and after each

> **For education and research only.** This is not investment advice. 13F data is up to
> 45 days stale and shows long US equity positions only, so it is not the filer's full portfolio.

## How it works

```
SEC EDGAR 13F-HR  ──>  holdings (CUSIP -> ticker via OpenFIGI)  ──┐
   or holdings CSV ───────────────────────────────────────────────┤
                                                                  v
yfinance daily prices (2008 -> today) ─────────────────>  SQLite: holdings, prices
                                                                  │  SQL: latest weights,
                                                                  │  daily returns (LAG),
                                                                  v  portfolio returns
               risk.py   volatility, beta, correlation, risk contributions
               var.py    historical / parametric / Monte Carlo VaR + ES, rolling backtest, Kupiec
               stress.py 2008, COVID 2020, 2022 replayed on today's holdings
               hedging.py Black-Scholes SPY puts, ES futures, before/after comparison
                                                                  │
                                                                  v
                                    reports/report.md + reports/charts/*.png
```

| Module | What it does |
|---|---|
| `run_report.py` | The single entry point. Berkshire by default, `--cik` for any 13F filer, `--holdings` for a CSV. |
| `riskengine/edgar.py` | Finds the latest 13F-HR in EDGAR, parses the information table and maps CUSIPs (and foreign CINS codes) to tickers with OpenFIGI. |
| `riskengine/holdings.py` | Loads holdings from a CSV or a 13F, caches CUSIP lookups and applies manual overrides. |
| `riskengine/prices.py` | Downloads split- and dividend-adjusted closes from Yahoo Finance. |
| `riskengine/database.py` | SQLite schema and the SQL for weights (`ROW_NUMBER`), daily returns (`LAG`) and constant-weight portfolio returns. |
| `riskengine/risk.py` | Volatility, beta, correlation and each holding's share of portfolio variance. |
| `riskengine/var.py` | VaR and ES by three methods, rolling out-of-sample forecasts and the Kupiec test. |
| `riskengine/stress.py` | Turns a historical window into an instantaneous shock to today's holdings. |
| `riskengine/hedging.py` | Black-Scholes put pricing, hedge sizing, scenario revaluation and hedge costs. |
| `riskengine/analysis.py` | Runs the whole pipeline and evaluates every hedge on the same scenarios. |
| `riskengine/report.py`, `charts.py` | Markdown report and matplotlib charts. |

## Setup

Python 3.10 or newer.

```bash
git clone https://github.com/amirnasralfaro/portfolio-risk-engine.git
cd portfolio-risk-engine
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then put your name and email in .env
```

SEC EDGAR asks automated clients to identify themselves, so `EDGAR_USER_AGENT` in `.env` must be
`"Your Name your.email@example.com"`. The file is git-ignored. It's only needed for 13F runs.

## Usage

```bash
python run_report.py                                    # Berkshire Hathaway's latest 13F
python run_report.py --cik <CIK>                        # any other 13F filer by SEC CIK
python run_report.py --holdings examples/sample_holdings.csv --output reports/sample
python run_report.py --offline                          # reuse prices already in data/risk.db
pytest                                                  # all tests, no network needed
```

A holdings CSV needs only two columns:

```csv
ticker,shares
AAPL,1200
BRK.B,300
```

Tickers are normalized to Yahoo notation (`BRK.B` → `BRK-B`), duplicates are summed and
negative share counts are treated as short positions. A full run takes about 15 seconds.

## Results: Berkshire Hathaway, Q3 2026 13F

Full report: [`reports/report.md`](reports/report.md). It covers the 13F for the period ending
2026-09-30 (filed 2026-11-16), priced at the 2026-11-17 close.

| | |
|---|---:|
| Portfolio value (29 modeled positions) | $311.9bn |
| Annualized volatility / beta to SPY | 15.1% / 0.75 |
| Largest risk contributors | AAPL 36.8% of risk (25.7% weight), AXP 20.4% (15.4%) |
| 1-day 99% VaR: historical / parametric / Monte Carlo | $6.83bn / $6.61bn / $6.62bn |
| 1-day 99% expected shortfall: historical / Monte Carlo | $11.43bn / $7.61bn |
| Stress: 2008 / COVID 2020 / 2022 | −$145.8bn / −$125.5bn / −$33.8bn |

**Backtest.** Over 501 out-of-sample days every model passes at 95%. At 99%, historical VaR
passes (6 exceptions against 5 expected). The parametric and Monte Carlo models are
**rejected** with 12 exceptions (p = 0.008), because daily returns have fatter tails than a
normal distribution. The same effect shows up in historical 99% ES at $11.4bn against
$7.6bn under the normal models.

![VaR backtest](reports/charts/var_backtest.png)

**Hedging.** Both hedges cover the beta-adjusted exposure of 0.75 × $312bn = $235bn.

| | Unhedged | SPY 696 puts, 30d | Short ES futures |
|---|---:|---:|---:|
| 1-day 99% VaR (Monte Carlo) | $6.62bn | $5.11bn (−23%) | $4.24bn (−36%) |
| 1-day 99% ES (historical) | $11.43bn | $7.42bn (−35%) | $5.36bn (−53%) |
| 2008 stress | −$145.8bn | −$54.2bn | −$39.6bn |
| COVID 2020 stress | −$125.5bn | −$60.6bn | −$46.3bn |
| 2022 stress | −$33.8bn | +$9.3bn | +$23.7bn |
| Cost | | $2.26bn premium (0.72%) | $0 upfront, $15.9bn margin |
| Cost per year if maintained | | $27.5bn (8.8%) | $11.7bn (3.8%) forgone equity premium |

![Stress tests](reports/charts/stress_tests.png)

What the numbers show:

- The futures hedge cuts day-to-day risk more and costs less, but it also gives up all the
  upside. The puts keep the upside, and with VIX at 25.5 they cost about 8.8% a year to roll
  monthly.
- In 2022 Berkshire's holdings fell 10.8% while SPY fell 24.5%. A beta-sized hedge
  over-hedged that year and turned the loss into a gain, a reminder that beta measured over
  three years doesn't hold in every regime.
- A quarter to a half of the 2008 and COVID losses survive either hedge. That is the idiosyncratic
  and sector risk an index hedge can't remove, mostly the concentration in Apple, American
  Express and the banks.

## 13F change tracker

**Question.** How concentrated are well-known portfolios, and how slowly do they change?

**Method.** [`run_13f.py`](run_13f.py) compares the two latest 13F-HR filings of Berkshire Hathaway
(CIK 1067983), Appaloosa (1656456), Baupost (1061768), TCI Fund Management (1647251) and Third Point
(1040273). Each CIK was checked against the name in SEC EDGAR, and every run checks it again.

- Every number comes from the SEC filings. No Yahoo data is used.
- Weights are each common-share position's share of the reported value. Options and bonds are left out.
- Concentration is the HHI: the sum of squared percentage weights. One holding scores 10,000, and
  n equal holdings score 10,000 / n.
- Turnover is the estimated value traded, divided by the value of both portfolios added together. It is 0% with no
  trades and 100% if everything was replaced. Trades are priced at the average of the two quarter-end prices.
- Each filing's rows and total value are checked against its own cover page.

**Splits.** A split multiplies the shares and divides the price, while a purchase changes only the
shares. The price here is the filing's own value / shares.

1. If shares and price both fit a common ratio, the old share count is restated and marked `inferred`.
   This also applies to the other filers that hold the stock, even if they traded.
2. If a split is possible but not clear, the position is marked `check_split` and not counted as a trade.
   This covers any traded position whose price fell by 28% or more.
3. To settle one, add the ratio and an SEC link to
   [`riskengine/confirmed_splits.csv`](riskengine/confirmed_splits.csv). A ratio of 1 means
   "checked, not a split". Then delete that quarter's two files and run again, while it is still the
   latest quarter.

**Results, Q3 2026** (30 September against 30 June). Full lists: [summary](reports/13f/2026-Q3.md),
[CSV](reports/13f/2026-Q3.csv).

| Filer | Positions | Top 10 | HHI | Like this many equal holdings | Turnover |
|---|---:|---:|---:|---:|---:|
| TCI | 12 | 98.6% | 1,796 | 5.6 | 0.6% |
| Berkshire Hathaway | 30 | 89.4% | 1,232 | 8.1 | 0.9% |
| Appaloosa | 24 | 80.4% | 875 | 11.4 | 16.9% |
| Baupost | 21 | 77.0% | 817 | 12.2 | 11.5% |
| Third Point | 36 | 62.0% | 536 | 18.6 | 52.6% |

All five are concentrated: the top 10 positions hold 62% to 99% of the reported value. They do not all change
slowly. TCI and Berkshire barely traded, while about half of Third Point's portfolio turned over. In this one
quarter, the two most concentrated filers also traded the least.

**Files and schedule.** Each quarter gets `reports/13f/<year>-Q<n>.csv` (all positions) and a `.md`
summary. Filers report on different days, so new filers are added to the current quarter's files, but saved
rows never change. A GitHub Actions job checks every Monday and commits only when there is a new
filing. It needs a repository secret named `EDGAR_USER_AGENT`, in the same form as in `.env`, and
sends at most 5 requests per second (the SEC limit is 10).

**Limits.**

- A 13F shows US-listed long positions only: no cash, shorts, most foreign shares or private holdings.
  A high HHI can overstate how concentrated the whole fund is.
- It is a quarter-end snapshot filed up to 45 days later. Trades within the quarter are invisible.
- Five filers chosen by hand are not a sample of all managers, and one quarter does not prove a habit.
- Small holdings may be left out of a 13F, so "closed" can mean "now too small to report".
- Amendments (13F-HR/A) are noted but not included.
- Values are used as filed. Baupost files in thousands of dollars, so its values are multiplied by 1,000.
  Two filers can also report different prices for one stock: for SpaceX on 30 September 2026, Appaloosa's
  filing implies $143.32 a share and Third Point's $150.86.
- In Q3 2026 the price test flagged MasTec, Flex and NRG Energy. Their 10-Q filings show nearly unchanged
  share counts, so all three are recorded as "not a split".
- An exact doubling of a position while its price halves would be read as a split. A small split in a stock that
  rose more than about 70% could be missed. Spin-offs and mergers are not adjusted.
- Share classes count as separate positions, which lowers the HHI slightly.
- GitHub turns off scheduled jobs in public repositories after 60 days without activity, and filings
  are about 90 days apart. Re-enable the job in the Actions tab if that happens.

## Design notes

- **SQL where it's natural.** Weights come from each ticker's latest close
  (`ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC)`), returns from `LAG()`, and the
  portfolio return series from a weighted `SUM ... GROUP BY date` that drops days where any
  holding has no price. Matrix work (covariance, simulation, Black-Scholes) stays in NumPy.
- **Share counts are restated for splits.** Prices are split-adjusted but a 13F's share counts
  are as of quarter end, so the engine compares the filing's own price (value / shares) with
  the adjusted close that day and applies the split ratio when they differ by one.
- **13F lines are aggregated per CUSIP.** Berkshire reports the same stock on several lines
  (one per manager), so share counts are summed. Option and bond rows are excluded.
- **Foreign issuers use CINS codes.** Chubb (`H1467J104`) and Bending Spoons (`T19377109`)
  failed to map on the first run. OpenFIGI resolves them only when they're sent as `ID_CINS`,
  which the code now does for any identifier starting with a letter.
- **Holdings without three years of prices are excluded, not padded.** A recent IPO would
  otherwise shrink the whole return history to its own. Exclusions are listed in the report
  (this run: Bending Spoons, $0.9bn, listed in 2026).
- **Every hedge is evaluated on the same scenarios.** The historical days and the 100,000
  Monte Carlo draws are joint samples of every holding, SPY and the VIX log-change, so the
  unhedged and hedged numbers differ only because of the hedge.
- **Puts are fully revalued, not delta-approximated.** In each scenario the put is repriced with
  the new SPY level, VIX scaled by that day's VIX change, and one day less to expiry. That
  captures convexity and the volatility spike that pays put holders in a crash. The parametric
  row is necessarily delta-normal and is labeled as such.
- **Stress tests are instantaneous shocks.** Each window's total move is applied to today's
  holdings at once. Holdings that weren't trading at the start of the window (ALLY, KHC and the
  Liberty Live tracking stocks in 2008) get beta × the SPY move.
- **The backtest is out of sample.** Each day's VaR uses only the previous 250 trading days.

## Limitations

- **Constant weights.** Returns apply today's weights to the past three years, which has
  look-ahead bias. The 23.5% annualized return in the report is not Berkshire's realized
  performance.
- **13F coverage.** Long US-listed equities only, with no cash, bonds, private holdings or
  shorts, and the filing is up to 45 days old. Positions filed under confidential treatment
  appear only in later amendments, which the engine ignores.
- **Normal Monte Carlo.** The simulation is multivariate normal, which the backtest shows
  understates 99% tail risk. A Student-t or filtered historical simulation would fix this.
- **Flat volatility for puts.** VIX is a 30-day at-the-money index; real 5% out-of-the-money
  puts trade at a higher implied volatility (skew), so the premium is understated.
- **Hedge scale.** A $235bn hedge would be about 3.2 million SPY put contracts or 638,000 ES
  contracts, far more than the market could absorb. The sizes are for illustration, not execution.
- **Futures basis.** SPY's return stands in for the ES contract's return, which ignores
  dividends and financing basis. These are small over one day but not over a stress window.
- **Yahoo Finance data** is unofficial and occasionally has gaps or bad ticks.

## Project layout

```
run_report.py              one-command entry point
run_13f.py                 13F change tracker entry point
riskengine/
  config.py                settings and stress windows
  edgar.py                 13F download, parsing, CUSIP/CINS -> ticker
  tracker.py               13F change tracker: splits, HHI, changes, quarterly files
  confirmed_splits.csv     splits checked by hand against an SEC filing
  holdings.py              CSV and 13F holdings loaders
  cusip_overrides.csv      manual CUSIP -> ticker fixes
  prices.py                yfinance downloads
  database.py              SQLite schema and SQL queries
  risk.py                  volatility, beta, correlation, risk contributions
  var.py                   VaR / ES, rolling backtest, Kupiec test
  stress.py                historical stress scenarios
  hedging.py               Black-Scholes, SPY put and ES futures hedges
  analysis.py              pipeline orchestration
  charts.py, report.py     charts and markdown report
examples/sample_holdings.csv
reports/                   latest Berkshire report and charts
tests/                     unit tests and an offline end-to-end test
```

## License

MIT. See [LICENSE](LICENSE).
