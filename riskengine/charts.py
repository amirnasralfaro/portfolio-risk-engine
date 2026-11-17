"""Matplotlib charts for the risk report."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter, PercentFormatter

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
# Categorical slots in fixed order: one hue per strategy, kept identical across charts.
STRATEGY_COLORS = {"Unhedged": "#2a78d6", "SPY put hedge": "#eb6834", "ES futures hedge": "#1baf7a"}
SECONDARY_SERIES = "#eb6834"
CRITICAL = "#e34948"
DIVERGING = LinearSegmentedColormap.from_list("blue_gray_red", ["#1c5cab", "#f0efec", "#b8302f"])

plt.rcParams.update(
    {
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID,
        "axes.labelcolor": TEXT_SECONDARY,
        "axes.titlecolor": TEXT,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,
        "legend.frameon": False,
        "legend.labelcolor": TEXT,
        "font.size": 9.5,
    }
)

def _compact_dollars(value: float, _position=None) -> str:
    """Axis/bar label in thousands or millions, sign before the dollar sign."""
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e9:
        return f"{sign}${value / 1e9:,.1f}bn"
    if value >= 1e6:
        return f"{sign}${value / 1e6:,.0f}m"
    if value >= 1e3:
        return f"{sign}${value / 1e3:,.0f}k"
    return f"{sign}${value:,.0f}"


MILLIONS = FuncFormatter(_compact_dollars)


def _save(figure, path: Path) -> Path:
    """Write a figure to disk at report resolution and close it."""
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)
    return path


def weights_vs_risk(contributions, path: Path, top: int = 15) -> Path:
    """Grouped horizontal bars: each holding's weight next to its share of portfolio risk."""
    table = contributions.sort_values("weight", ascending=False).head(top).iloc[::-1]
    positions = np.arange(len(table))
    figure, axis = plt.subplots(figsize=(8, 0.38 * len(table) + 1.4))
    axis.barh(positions + 0.2, table["weight"], height=0.38, color=STRATEGY_COLORS["Unhedged"], label="Weight")
    axis.barh(positions - 0.2, table["risk_contribution"], height=0.38, color=SECONDARY_SERIES, label="Share of risk")
    axis.set_yticks(positions, table.index)
    axis.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    axis.grid(axis="y", visible=False)
    axis.set_title(f"Weight vs. contribution to portfolio volatility (top {len(table)} by weight)")
    axis.legend(loc="lower right")
    return _save(figure, path)


def correlation_heatmap(correlation, weights, path: Path, top: int = 15) -> Path:
    """Correlation matrix of the largest holdings on a diverging blue-gray-red scale."""
    names = list(weights.sort_values(ascending=False).head(top).index)
    matrix = correlation.loc[names, names]
    figure, axis = plt.subplots(figsize=(0.5 * len(names) + 2.5, 0.5 * len(names) + 1.8))
    image = axis.imshow(matrix, cmap=DIVERGING, vmin=-1, vmax=1)
    axis.set_xticks(range(len(names)), names, rotation=90)
    axis.set_yticks(range(len(names)), names)
    axis.grid(False)
    for row in range(len(names)):
        for column in range(len(names)):
            value = matrix.iat[row, column]
            axis.text(column, row, f"{value:.2f}", ha="center", va="center", fontsize=6.5,
                      color="white" if abs(value) > 0.6 else TEXT)
    figure.colorbar(image, ax=axis, fraction=0.04, pad=0.02)
    axis.set_title(f"Daily return correlation (top {len(names)} holdings)")
    return _save(figure, path)


def pnl_distribution(daily_pnl, var_levels: dict[str, float], path: Path) -> Path:
    """Histogram of historical one-day P&L with VaR thresholds marked."""
    figure, axis = plt.subplots(figsize=(8, 3.8))
    axis.hist(daily_pnl, bins=80, color=STRATEGY_COLORS["Unhedged"], edgecolor=SURFACE, linewidth=0.5)
    top = axis.get_ylim()[1]
    for (label, loss), style, height in zip(var_levels.items(), ("--", ":"), (0.92, 0.78)):
        axis.axvline(-loss, color=CRITICAL, linestyle=style, linewidth=1.6)
        axis.annotate(label, (-loss, top * height), xytext=(-4, 0), textcoords="offset points",
                      ha="right", color=TEXT, fontsize=8.5)
    axis.xaxis.set_major_formatter(MILLIONS)
    axis.set_xlabel("One-day P&L")
    axis.set_ylabel("Days")
    axis.grid(axis="x", visible=False)
    axis.set_title("Historical one-day P&L, unhedged")
    return _save(figure, path)


def var_backtest(forecasts_by_level, method: str, path: Path) -> Path:
    """Realized daily returns against the rolling VaR forecast, with exceptions highlighted."""
    levels = sorted(forecasts_by_level)
    figure, axis = plt.subplots(figsize=(9, 4))
    realized = forecasts_by_level[levels[0]]["realized"]
    axis.bar(realized.index, realized, width=1.5, color="#9ec5f4", label="Daily return")
    for level, style in zip(levels, ("-", "--")):
        forecast = forecasts_by_level[level]
        axis.plot(forecast.index, -forecast[method], color=TEXT_SECONDARY, linestyle=style, linewidth=1.2,
                  label=f"{level:.0%} VaR ({method.replace('_', ' ')})")
    marker_styles = zip(levels, (SECONDARY_SERIES, CRITICAL), ("o", "D"), (14, 22))
    for zorder, (level, color, marker, size) in enumerate(marker_styles, start=3):
        forecast = forecasts_by_level[level]
        exceptions = forecast[-forecast["realized"] > forecast[method]]
        axis.scatter(exceptions.index, exceptions["realized"], s=size, color=color, marker=marker,
                     zorder=zorder, label=f"Loss > {level:.0%} VaR")
    axis.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=1))
    axis.set_title("VaR backtest: next-day loss vs. forecast from the prior 250 days")
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=5, fontsize=8)
    return _save(figure, path)


def _strategy_bars(axis, categories, values_by_strategy):
    """Draw grouped bars, one color per strategy, with a dollar label on each bar."""
    count = len(values_by_strategy)
    width = 0.8 / count
    positions = np.arange(len(categories))
    for index, (strategy, values) in enumerate(values_by_strategy.items()):
        offset = (index - (count - 1) / 2) * width
        bars = axis.bar(positions + offset, values, width=width * 0.92, color=STRATEGY_COLORS[strategy], label=strategy)
        axis.bar_label(bars, labels=[_compact_dollars(value) for value in values], fontsize=7, color=TEXT_SECONDARY, padding=2)
    axis.set_xticks(positions, categories)
    axis.yaxis.set_major_formatter(MILLIONS)
    axis.grid(axis="x", visible=False)
    axis.set_ylim(top=axis.get_ylim()[1] * 1.08)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=count)


def hedge_risk_comparison(comparisons, method: str, path: Path) -> Path:
    """VaR and ES before and after each hedge for one estimation method."""
    categories, values = [], {c.name: [] for c in comparisons}
    for level_index, measure in enumerate(comparisons[0].measures[method]):
        categories += [f"VaR {measure.confidence:.0%}", f"ES {measure.confidence:.0%}"]
        for comparison in comparisons:
            hedged = comparison.measures[method][level_index]
            values[comparison.name] += [hedged.var, hedged.expected_shortfall]
    figure, axis = plt.subplots(figsize=(8.5, 4))
    _strategy_bars(axis, categories, values)
    axis.set_ylabel("One-day loss")
    axis.set_title(f"One-day VaR and expected shortfall by hedge ({method})")
    return _save(figure, path)


def stress_comparison(comparisons, path: Path) -> Path:
    """Loss under each historical stress scenario before and after each hedge."""
    scenarios = list(comparisons[0].stress_pnl)
    values = {c.name: [-c.stress_pnl[name] for name in scenarios] for c in comparisons}
    figure, axis = plt.subplots(figsize=(8.5, 4))
    _strategy_bars(axis, scenarios, values)
    axis.set_ylabel("Loss (below zero = gain)")
    axis.set_title("Stress-test losses by hedge")
    return _save(figure, path)
