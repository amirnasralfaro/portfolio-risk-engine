"""Render a RiskReport as a markdown document with charts."""

from pathlib import Path

import pandas as pd

from riskengine import charts
from riskengine.analysis import METHODS, UNHEDGED, RiskReport

BACKTEST_METHOD_LABELS = {"historical": "Historical", "parametric": "Parametric", "monte_carlo": "Monte Carlo"}


def money(value: float) -> str:
    """Format dollars compactly: $1.23bn, $45.6m, $789k."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e9:
        return f"{sign}${value / 1e9:,.2f}bn"
    if value >= 1e6:
        return f"{sign}${value / 1e6:,.1f}m"
    if value >= 1e3:
        return f"{sign}${value / 1e3:,.0f}k"
    return f"{sign}${value:,.0f}"


def pct(value: float, decimals: int = 2) -> str:
    """Format a fraction as a percentage."""
    return f"{value:.{decimals}%}"


def table(header: list[str], rows: list[list[str]], align: str | None = None) -> str:
    """Build a GitHub markdown table; `align` is a string of l/r per column."""
    align = align or "l" + "r" * (len(header) - 1)
    divider = ["---:" if a == "r" else "---" for a in align]
    lines = [header, divider, *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _make_charts(report: RiskReport, chart_dir: Path) -> dict[str, str]:
    """Render every chart and return their paths relative to the report."""
    chart_dir.mkdir(parents=True, exist_ok=True)
    unhedged = next(c for c in report.comparisons if c.name == UNHEDGED)
    weights = report.holdings.set_index("ticker")["weight"]
    var_lines = {
        f"{m.confidence:.0%} VaR {money(m.var)}": m.var for m in unhedged.measures["Historical"]
    }
    paths = {
        "weights": charts.weights_vs_risk(report.contributions, chart_dir / "weights_vs_risk.png"),
        "correlation": charts.correlation_heatmap(report.correlation, weights, chart_dir / "correlation.png"),
        "distribution": charts.pnl_distribution(
            report.portfolio_value * report.portfolio_returns, var_lines, chart_dir / "pnl_distribution.png"
        ),
        "backtest": charts.var_backtest(report.backtest_forecasts, "historical", chart_dir / "var_backtest.png"),
        "hedge_var": charts.hedge_risk_comparison(report.comparisons, "Monte Carlo", chart_dir / "hedge_var.png"),
        "stress": charts.stress_comparison(report.comparisons, chart_dir / "stress_tests.png"),
    }
    return {name: path.relative_to(chart_dir.parent).as_posix() for name, path in paths.items()}


def _holdings_section(report: RiskReport, top: int = 20) -> str:
    """Largest positions plus anything excluded from the model."""
    rows = [
        [row.ticker, str(row.issuer)[:32], f"{row.shares:,.0f}", f"${row.price:,.2f}", money(row.market_value), pct(row.weight)]
        for row in report.holdings.head(top).itertuples(index=False)
    ]
    text = [
        f"## Holdings\n\n{len(report.holdings)} positions modeled, total market value "
        f"**{money(report.portfolio_value)}** at closing prices on {report.as_of}. "
        f"Top {min(top, len(report.holdings))}:\n",
        table(["Ticker", "Issuer", "Shares", "Price", "Market value", "Weight"], rows, "llrrrr"),
    ]
    if not report.excluded.empty:
        excluded = [
            f"{row.ticker} ({row.issuer}, {money(row.market_value)})" if pd.notna(row.market_value) else f"{row.ticker} ({row.issuer})"
            for row in report.excluded.itertuples(index=False)
        ]
        text.append(
            "\nExcluded for lack of three years of Yahoo price history: " + ", ".join(excluded) + "."
        )
    return "\n".join(text)


def _risk_section(report: RiskReport, chart_paths: dict[str, str]) -> str:
    """Volatility, beta, correlation and risk contributions."""
    s = report.summary
    top = report.contributions.head(10)
    rows = [
        [ticker, pct(row.weight), pct(row.standalone_annual_vol, 1), pct(row.risk_contribution, 1),
         f"{row.risk_contribution / row.weight:.2f}x"]
        for ticker, row in top.iterrows()
    ]
    return "\n".join(
        [
            "## Portfolio risk\n",
            table(
                ["Measure", "Value"],
                [
                    ["Annualized volatility", pct(s.annual_volatility)],
                    ["SPY annualized volatility", pct(s.benchmark_annual_volatility)],
                    ["Beta to SPY", f"{s.beta:.2f}"],
                    ["Correlation to SPY", f"{s.correlation_to_benchmark:.2f}"],
                    ["Annualized return (constant weights)", pct(s.annual_return)],
                ],
            ),
            "\n### Top risk contributors\n",
            "Share of portfolio variance from each holding (`w_i * (Σw)_i / σ²`). A ratio above 1x "
            "means the position adds more risk than its weight alone suggests.\n",
            table(["Ticker", "Weight", "Standalone vol", "Share of risk", "Risk / weight"], rows),
            f"\n![Weight vs risk]({chart_paths['weights']})\n",
            f"![Correlation matrix]({chart_paths['correlation']})",
        ]
    )


def _var_section(report: RiskReport, chart_paths: dict[str, str]) -> str:
    """Unhedged VaR/ES by method."""
    unhedged = next(c for c in report.comparisons if c.name == UNHEDGED)
    rows = []
    for method in METHODS:
        for measure in unhedged.measures[method]:
            rows.append(
                [method, f"{measure.confidence:.0%}", money(measure.var), pct(measure.var / report.portfolio_value),
                 money(measure.expected_shortfall), pct(measure.expected_shortfall / report.portfolio_value)]
            )
    return "\n".join(
        [
            "## One-day Value at Risk and expected shortfall\n",
            f"Estimated from {len(report.portfolio_returns)} daily returns ({report.window_start} to "
            f"{report.window_end}); Monte Carlo uses {report.settings.monte_carlo_paths:,} correlated "
            "normal draws of all holdings.\n",
            table(["Method", "Confidence", "VaR", "VaR % value", "Expected shortfall", "ES % value"], rows, "llrrrr"),
            f"\n![P&L distribution]({chart_paths['distribution']})",
        ]
    )


def _backtest_section(report: RiskReport, chart_paths: dict[str, str]) -> str:
    """Kupiec proportion-of-failures results."""
    rows = []
    for level, results in report.backtest_results.items():
        for result in results:
            rows.append(
                [BACKTEST_METHOD_LABELS[result.method], f"{level:.0%}", f"{result.observations}",
                 f"{result.expected_exceptions:.1f}", f"{result.exceptions}", pct(result.exception_rate),
                 f"{result.likelihood_ratio:.2f}", f"{result.p_value:.3f}", "Pass" if result.passes else "**Reject**"]
            )
    return "\n".join(
        [
            "## VaR backtest (Kupiec test)\n",
            f"Each day's VaR is forecast from the previous {report.settings.backtest_window} trading days "
            "only, then compared with that day's actual return. Kupiec's test asks whether the number of "
            "exceptions (losses larger than VaR) is consistent with the confidence level; it rejects at "
            "p < 0.05.\n",
            table(["Method", "Level", "Days", "Expected", "Exceptions", "Rate", "LR stat", "p-value", "Result"], rows, "llrrrrrrl"),
            f"\n![VaR backtest]({chart_paths['backtest']})",
        ]
    )


def _stress_section(report: RiskReport) -> str:
    """Unhedged stress losses with scenario context."""
    unhedged = next(c for c in report.comparisons if c.name == UNHEDGED)
    rows = []
    for shock in report.shocks:
        pnl = unhedged.stress_pnl[shock.scenario.name]
        rows.append(
            [shock.scenario.name, f"{shock.scenario.start} to {shock.scenario.end}", pct(shock.benchmark_return, 1),
             f"{shock.vix_start:.0f} → {shock.vix_end:.0f}", money(pnl), pct(pnl / report.portfolio_value, 1),
             f"{len(shock.proxied_assets)}"]
        )
    return "\n".join(
        [
            "## Stress tests\n",
            "Each window's actual moves are applied to today's holdings as an instantaneous shock. "
            "Holdings that weren't trading at the start of a window are shocked by beta × the SPY move "
            "(count in the last column).\n",
            table(["Scenario", "Window", "SPY", "VIX", "Portfolio P&L", "% value", "Proxied"], rows, "llrrrrr"),
        ]
    )


def _hedging_section(report: RiskReport, chart_paths: dict[str, str]) -> str:
    """Hedge details, costs, and before/after risk."""
    put, futures, market = report.put_hedge, report.futures_hedge, report.market
    s = report.settings
    hedged_exposure = report.summary.beta * report.portfolio_value * s.hedge_ratio
    put_cost = next(c for c in report.comparisons if c.name == put.name).cost
    futures_cost = next(c for c in report.comparisons if c.name == futures.name).cost

    details = table(
        ["", "SPY put hedge", "ES futures hedge"],
        [
            ["Position", f"Long {put.contracts:,} × SPY {put.strike:.0f} put, {put.days_to_expiry}d",
             f"Short {abs(futures.contracts):,} × ES @ {market.es_price:,.2f}"],
            ["Hedged notional", money(put.contracts * 100 * market.spy_price), money(futures.notional)],
            ["Pricing", f"Black-Scholes, σ = VIX {market.vix:.2f}%, r = {market.risk_free_rate:.2%}, q = {s.spy_dividend_yield:.1%}", "Linear, $50 × index"],
            ["Premium per share / delta", f"${put.price_per_share:,.2f} / {put.delta:.2f}", "n/a / -1.00"],
            ["Upfront cost", f"{money(put_cost['upfront_cost'])} ({pct(put_cost['upfront_cost_pct'])})", "$0"],
            ["Margin posted", "n/a (premium paid in full)",
             f"{money(futures_cost['margin_posted'])} ({pct(futures_cost['margin_posted_pct'])})"],
            ["Annual cost if maintained", f"{money(put_cost['annualized_cost'])} ({pct(put_cost['annualized_cost_pct'])}) rolling monthly",
             f"{money(futures_cost['annualized_cost'])} ({pct(futures_cost['annualized_cost_pct'])}) forgone equity premium at {s.equity_risk_premium:.0%}"],
        ],
        "lll",
    )

    names = [c.name for c in report.comparisons]
    var_rows = []
    for method in METHODS:
        for level_index, level in enumerate(s.confidence_levels):
            for metric in ("var", "expected_shortfall"):
                label = "VaR" if metric == "var" else "ES"
                values = [getattr(c.measures[method][level_index], metric) for c in report.comparisons]
                base = values[0]
                var_rows.append(
                    [method, f"{label} {level:.0%}"]
                    + [money(values[0])]
                    + [f"{money(v)} ({(v - base) / base:+.0%})" for v in values[1:]]
                )
    stress_rows = []
    for shock in report.shocks:
        values = [c.stress_pnl[shock.scenario.name] for c in report.comparisons]
        stress_rows.append(
            [shock.scenario.name, money(values[0])]
            + [f"{money(v)} (hedge {'+' if v >= values[0] else ''}{money(v - values[0])})" for v in values[1:]]
        )

    return "\n".join(
        [
            "## Hedging\n",
            f"Both hedges are sized to the beta-adjusted exposure: {report.summary.beta:.2f} × "
            f"{money(report.portfolio_value)} = **{money(hedged_exposure)}** of SPY-equivalent risk. "
            f"SPY at ${market.spy_price:,.2f}, VIX {market.vix:.2f}.\n",
            details,
            "\n### VaR and expected shortfall, before vs. after\n",
            "Puts are fully revalued with Black-Scholes in every historical day and Monte Carlo path "
            "(SPY move, VIX move, one day of time decay). The parametric row is delta-normal, so it "
            "ignores the put's convexity and understates its benefit.\n",
            table(["Method", "Measure", *names], var_rows, "llrrr"),
            f"\n![Hedge VaR comparison]({chart_paths['hedge_var']})\n",
            "### Stress losses, before vs. after\n",
            "Puts are revalued after the full scenario move with VIX at its level at the end of the window. "
            "The bracket shows what the hedge added to the unhedged P&L.\n",
            table(["Scenario", *names], stress_rows, "lrrr"),
            f"\n![Stress comparison]({chart_paths['stress']})",
        ]
    )


def _assumptions_section(report: RiskReport) -> str:
    """Model assumptions, so the numbers can be reproduced."""
    s = report.settings
    return "\n".join(
        [
            "## Assumptions\n",
            f"- Prices: Yahoo Finance adjusted closes (dividends reinvested); {s.history_years}-year window.",
            "- Weights: today's market values held constant over the whole window.",
            f"- Monte Carlo: multivariate normal, {s.monte_carlo_paths:,} paths, seed {s.random_seed}; "
            "backtest uses 10,000 paths per day.",
            f"- Puts: {s.put_moneyness:.0%} moneyness, {s.put_days_to_expiry} calendar days, VIX as flat implied vol.",
            f"- ES futures: ${s.es_multiplier:.0f} multiplier, ${s.es_initial_margin_per_contract:,.0f} assumed initial margin per contract.",
            f"- Hedge ratio: {s.hedge_ratio:.0%} of beta-adjusted exposure, contracts rounded to the nearest whole number.",
        ]
    )


def write_report(report: RiskReport, output_dir: Path, source_url: str | None = None) -> Path:
    """Write report.md and its charts into `output_dir` and return the markdown path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    chart_paths = _make_charts(report, output_dir / "charts")
    unhedged = next(c for c in report.comparisons if c.name == UNHEDGED)
    mc_99 = unhedged.measures["Monte Carlo"][-1]
    worst = min(report.shocks, key=lambda shock: unhedged.stress_pnl[shock.scenario.name])

    source_line = f"[{report.source}]({source_url})" if source_url else report.source
    headline = table(
        ["Headline", "Value"],
        [
            ["Portfolio value", money(report.portfolio_value)],
            ["Annualized volatility / beta", f"{pct(report.summary.annual_volatility)} / {report.summary.beta:.2f}"],
            [f"1-day {mc_99.confidence:.0%} VaR (Monte Carlo)", f"{money(mc_99.var)} ({pct(mc_99.var / report.portfolio_value)})"],
            [f"1-day {mc_99.confidence:.0%} expected shortfall", money(mc_99.expected_shortfall)],
            [f"Worst stress: {worst.scenario.name}", money(unhedged.stress_pnl[worst.scenario.name])],
        ],
    )
    sections = [
        f"# Portfolio risk report\n\nSource: {source_line}  \nPrices as of: {report.as_of}\n",
        headline,
        _holdings_section(report),
        _risk_section(report, chart_paths),
        _var_section(report, chart_paths),
        _backtest_section(report, chart_paths),
        _stress_section(report),
        _hedging_section(report, chart_paths),
        _assumptions_section(report),
    ]
    path = output_dir / "report.md"
    path.write_text("\n\n".join(sections) + "\n")
    return path
