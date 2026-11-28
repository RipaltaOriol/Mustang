import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from src.utils.charts import SERIES_COLORS, bar_chart, line_chart  # noqa: E402

DAYS = pd.bdate_range("2021-01-04", periods=3)


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


def test_each_column_is_one_line_with_its_own_label_and_values_in_column_order():
    frame = pd.DataFrame({"net": [1.0, 2.0, 3.0], "gross": [1.0, 2.5, 4.0]}, index=DAYS)
    lines = line_chart(frame, "Value", "USD").axes[0].get_lines()

    assert [line.get_label() for line in lines] == ["net", "gross"]
    assert [list(line.get_ydata()) for line in lines] == [[1.0, 2.0, 3.0], [1.0, 2.5, 4.0]]
    assert [line.get_color() for line in lines] == list(SERIES_COLORS[:2])


def test_a_single_line_has_no_legend():
    frame = pd.DataFrame({"net": [1.0, 2.0, 3.0]}, index=DAYS)

    assert line_chart(frame, "Value", "USD").axes[0].get_legend() is None


def test_too_many_series_are_refused():
    frame = pd.DataFrame({f"S{k}": [1.0, 2.0, 3.0] for k in range(len(SERIES_COLORS) + 1)}, index=DAYS)

    with pytest.raises(ValueError):
        line_chart(frame, "Value", "USD")


def test_bars_keep_the_series_order():
    series = pd.Series([0.1, -0.02, 0.05], index=["Q1", "Q10", "Q2"])
    ax = bar_chart(series, "Return", "CAGR", percent=True).axes[0]

    assert [tick.get_text() for tick in ax.get_xticklabels()] == ["Q1", "Q10", "Q2"]
    assert [bar.get_height() for bar in ax.patches] == [0.1, -0.02, 0.05]
