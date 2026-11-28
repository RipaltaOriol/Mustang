"""
Shared chart styling and the standard line and bar charts, drawn from plain frames and series.
"""

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

SERIES_COLORS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
SURFACE = "#fcfcfb"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
DIRECT_LABEL_LIMIT = 4


def style_axes(ax: Axes, title: str, ylabel: str, percent: bool = False) -> None:
    ax.set_facecolor(SURFACE)
    ax.figure.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=12)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    if percent:
        ax.yaxis.set_major_formatter(PercentFormatter(1.0))


def line_chart(
    frame: pd.DataFrame,
    title: str,
    ylabel: str,
    percent: bool = False,
    log: bool = False,
    ax: Axes | None = None,
) -> Figure:
    """
    Draw one line per column, in column order, against the frame's date index.

    Raises:
        ValueError: the frame has more columns than there are series colors.
    """
    if len(frame.columns) > len(SERIES_COLORS):
        raise ValueError(f"At most {len(SERIES_COLORS)} series fit one chart; facet the rest.")
    ax = ax or plt.subplots(figsize=(10, 5))[1]
    for column, color in zip(frame.columns, SERIES_COLORS):
        series = frame[column].dropna()
        ax.plot(series.index, series.to_numpy(), color=color, linewidth=2, label=str(column))
        if 1 < len(frame.columns) <= DIRECT_LABEL_LIMIT and not series.empty:
            ax.annotate(
                str(column),
                (series.index[-1], series.iloc[-1]),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                color=TEXT_PRIMARY,
                fontsize=9,
            )
    if log:
        ax.set_yscale("log")
    style_axes(ax, title, ylabel, percent)
    if len(frame.columns) > 1:
        ax.legend(frameon=False, labelcolor=TEXT_SECONDARY, ncols=min(len(frame.columns), 6), loc="upper left")
    return ax.figure


def bar_chart(series: pd.Series, title: str, ylabel: str, percent: bool = False, ax: Axes | None = None) -> Figure:
    """
    Draw one bar per value, in the series' order, which is never re-sorted.
    """
    ax = ax or plt.subplots(figsize=(8, 4.5))[1]
    labels = [str(label) for label in series.index]
    ax.bar(labels, series.to_numpy(), color=SERIES_COLORS[0], width=0.6, edgecolor=SURFACE, linewidth=2)
    ax.axhline(0, color=TEXT_SECONDARY, linewidth=0.8)
    style_axes(ax, title, ylabel, percent)
    return ax.figure
