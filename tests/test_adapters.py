import numpy as np
import pandas as pd
import pytest

from src.adapters import panel_market_data, pct_shares_issued_scores
from src.backtest import MARKET_COLUMNS, SCORE_COLUMNS


def test_a_net_buyback_scores_higher_than_issuance_and_unranked_rows_have_no_score():
    signal = pd.DataFrame(
        {
            "date": pd.Timestamp("2020-12-31"),
            "permaticker": [1, 2, 3],
            "pct_shares_issued": [-0.05, 0.10, np.nan],
        }
    )
    scores = pct_shares_issued_scores(signal)

    assert tuple(scores.columns) == SCORE_COLUMNS
    assert scores["score"].tolist()[:2] == [0.05, -0.10]
    assert np.isnan(scores["score"].iloc[2])


def test_total_returns_come_from_the_dividend_adjusted_close_of_each_company():
    days = pd.to_datetime(["2021-01-04", "2021-01-05", "2021-01-06"])
    panel = pd.DataFrame(
        {
            "date": list(days) * 2,
            "permaticker": [2, 2, 2, 1, 1, 1],
            "close_with_dividends": [10.0, 11.0, 9.9, 50.0, 50.0, 55.0],
            "market_cap_usd": 1e9,
            "exit_reason": [None, None, "acquired", None, None, None],
        }
    )
    market = panel_market_data(panel)

    assert tuple(market.columns) == MARKET_COLUMNS
    second = market[market["permaticker"] == 2]
    assert second["total_return"].tolist()[1:] == [pytest.approx(0.1), pytest.approx(-0.1)]
    assert np.isnan(second["total_return"].iloc[0])
    assert market.loc[market["permaticker"] == 1, "total_return"].tolist()[1:] == [0.0, pytest.approx(0.1)]
    assert second["exit_reason"].iloc[-1] == "acquired"


def test_a_day_with_no_close_has_no_return_and_the_next_is_measured_from_the_last_close():
    panel = pd.DataFrame(
        {
            "date": pd.to_datetime(["2021-01-04", "2021-01-05", "2021-01-06"]),
            "permaticker": 1,
            "close_with_dividends": [10.0, np.nan, 12.0],
            "market_cap_usd": 1e9,
            "exit_reason": None,
        }
    )
    returns = panel_market_data(panel)["total_return"]

    assert np.isnan(returns.iloc[1])
    assert returns.iloc[2] == pytest.approx(0.2)
