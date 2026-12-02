from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.backtest import (
    BacktestCheckError,
    BacktestConfig,
    BacktestInputError,
    check_backtest,
    lag_sensitivity,
    run_backtest,
    write_backtest,
)
from src.backtest.metrics import cagr, max_drawdown
from src.backtest.portfolios import quantile_of

DAYS = pd.bdate_range("2021-01-04", periods=6)
D0, D1, D2, D3, D4, D5 = DAYS
FREE = BacktestConfig(execution_lag_days=1, quantiles=2, cost_bps=0, min_cost_usd=0, borrow_bps=0)

RETURNS = {
    1: [np.nan, 0, 0, 0, 0, 0.2],
    2: [np.nan, 0, 0, -0.1, 0, 0],
    3: [np.nan, 0, 0.1],
    4: [np.nan, 0, 0, 0.1, 0, -0.1],
}


def market(returns=None, exits=None, caps=None, missing=()):
    """
    Build market data from each Company's daily returns, starting on D0; a list ends at the Company's last row.
    """
    returns = RETURNS if returns is None else returns
    exits = {3: "acquired"} if exits is None else exits
    rows = []
    for company, series in returns.items():
        for day, value in zip(DAYS, series):
            if (company, day) in missing:
                continue
            rows.append(
                {
                    "date": day,
                    "permaticker": company,
                    "total_return": value,
                    "market_cap": (caps or {}).get(company, 100.0),
                    "exit_reason": exits.get(company) if day == DAYS[len(series) - 1] else None,
                }
            )
    return pd.DataFrame(rows)


def scores(*by_date):
    return pd.DataFrame(
        [{"date": day, "permaticker": company, "score": score} for day, ranked in by_date for company, score in ranked.items()]
    )


SCORES = scores((D0, {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}), (D3, {1: 4.0, 2: 3.0, 4: 2.0}))


def value_on(result, portfolio, day, basis="gross"):
    daily = result.daily
    return daily.loc[(daily["portfolio"] == portfolio) & (daily["date"] == day), f"value_{basis}"].item()


def test_values_match_a_hand_computed_backtest():
    result = run_backtest(SCORES, market(), FREE)

    assert value_on(result, "Q2", D2) == pytest.approx(5000 * 1.1 + 5000)
    assert value_on(result, "Q2", D5) == pytest.approx(5500 * 1.2 + 5500)
    assert value_on(result, "Q1", D5) == pytest.approx((5000 + 4500) * 0.9)
    assert value_on(result, "Q2-Q1", D3) == pytest.approx(15500 + 5500 - 5000 - 4500)
    assert value_on(result, "Q2-Q1", D5) == pytest.approx(11500 + 5750 * 1.2 + 5750 - 11500 * 0.9)
    check_backtest(result)


def test_a_portfolio_trades_on_the_day_after_the_rebalance_date():
    result = run_backtest(SCORES, market(), FREE)

    assert result.daily["date"].min() == D1
    assert set(result.trades["trade_date"]) == {D1, D4}


def test_the_backtest_starts_at_the_first_rebalance_date_with_a_score():
    unscored_first = scores((D0, {1: np.nan, 2: np.nan}), (D3, {1: 4.0, 2: 3.0, 4: 2.0}))
    result = run_backtest(unscored_first, market(), FREE)

    assert result.daily["date"].min() == D4


def test_execution_lag_moves_the_trade_date():
    result = run_backtest(SCORES, market(), replace(FREE, execution_lag_days=2))

    assert set(result.trades["trade_date"]) == {D2, D5}


def test_an_acquired_exit_moves_the_last_value_to_cash():
    result = run_backtest(SCORES, market(), FREE)
    q2 = result.daily[(result.daily["portfolio"] == "Q2") & (result.daily["date"] == D2)]

    assert q2["cash"].item() == pytest.approx(5500)
    assert q2["holdings_count"].item() == 1
    exit_event = result.events[(result.events["event"] == "exit") & (result.events["portfolio"] == "Q2")]
    assert exit_event[["permaticker", "exit_reason", "value_after"]].values.tolist() == [[3, "acquired", pytest.approx(5500)]]


def test_a_bankrupt_exit_loses_the_haircut_and_a_short_gains_it():
    result = run_backtest(SCORES, market(exits={3: "bankrupt"}), FREE)

    assert value_on(result, "Q2", D2) == pytest.approx(5500 * 0.5 + 5000)

    short = scores((D0, {1: 1.0, 3: 2.0}))
    long_short = run_backtest(short, market(exits={1: "bankrupt"}, returns={1: [np.nan, 0, 0], 3: RETURNS[3]}), FREE)
    assert value_on(long_short, "Q2-Q1", D2) == pytest.approx(10000 + 10000 * 1.1 - 10000 * 0.5)


def test_a_company_that_exits_before_its_trade_date_is_not_bought():
    early = {**RETURNS, 3: [np.nan]}
    result = run_backtest(scores((D0, {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0})), market(returns=early), FREE)

    first = result.holdings[(result.holdings["portfolio"] == "Q2") & (result.holdings["trade_date"] == D1)]
    assert first.set_index("permaticker")["target_weight"].to_dict() == {4: 1.0}
    not_bought = result.events[result.events["event"] == "not_bought"]
    assert set(zip(not_bought["portfolio"], not_bought["permaticker"])) == {("Q2", 3), ("Q2-Q1", 3)}


@pytest.mark.parametrize("reason, cash", [("acquired", 5000), ("bankrupt", 2500)])
def test_a_company_bought_on_its_exit_day_exits_at_that_close(reason, cash):
    last_on_trade_date = {**RETURNS, 3: [np.nan, 0]}
    result = run_backtest(
        scores((D0, {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0})), market(returns=last_on_trade_date, exits={3: reason}), FREE
    )

    first = result.holdings[(result.holdings["portfolio"] == "Q2") & (result.holdings["trade_date"] == D1)]
    assert first.set_index("permaticker")["target_weight"].to_dict() == {3: 0.5, 4: 0.5}
    q2 = result.daily[(result.daily["portfolio"] == "Q2") & (result.daily["date"] == D1)]
    assert q2["cash"].item() == pytest.approx(cash)
    assert q2["holdings_count"].item() == 1
    exits = result.events[(result.events["event"] == "exit") & (result.events["portfolio"] == "Q2")]
    assert exits[["date", "permaticker"]].values.tolist() == [[D1, 3]]
    check_backtest(result)


@pytest.mark.parametrize("reason, cash", [("acquired", 5250), ("bankrupt", 2625)])
def test_a_held_company_kept_on_its_exit_day_trades_only_its_drift_and_exits_once(reason, cash):
    flat = [np.nan, 0, 0, 0, 0, 0]
    returns = {1: flat, 2: flat, 3: [np.nan, 0, 0.1, 0, 0], 4: flat}
    same = {1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}
    result = run_backtest(scores((D0, same), (D3, same)), market(returns=returns, exits={3: reason}), FREE)

    trades = result.trades[(result.trades["portfolio"] == "Q2") & (result.trades["trade_date"] == D4)]
    assert trades.set_index("permaticker")["notional"].to_dict() == pytest.approx({3: -250, 4: 250})
    exits = result.events[(result.events["event"] == "exit") & (result.events["portfolio"] == "Q2")]
    assert exits[["date", "permaticker", "value_before"]].values.tolist() == [[D4, 3, pytest.approx(5250)]]
    q2 = result.daily[(result.daily["portfolio"] == "Q2") & (result.daily["date"] == D4)]
    assert q2["cash"].item() == pytest.approx(cash)
    check_backtest(result)


def test_a_missing_return_holds_the_value_and_is_listed():
    result = run_backtest(SCORES, market(missing={(4, D2)}), FREE)

    assert value_on(result, "Q2", D2) == pytest.approx(5500 + 5000)
    missing = result.events[result.events["event"] == "missing_return"]
    assert set(zip(missing["portfolio"], missing["date"], missing["permaticker"])) == {("Q2", D2, 4), ("Q2-Q1", D2, 4)}


def test_an_unscored_company_holds_no_position():
    unscored = scores((D0, {1: 1.0, 2: 2.0, 3: np.nan, 4: 4.0}))
    result = run_backtest(unscored, market(), FREE)

    assert 3 not in set(result.holdings["permaticker"])


def test_market_cap_weights_use_the_rebalance_date_cap():
    config = replace(FREE, weighting="market_cap")
    result = run_backtest(SCORES, market(caps={3: 300.0, 4: 100.0}), config)

    first = result.holdings[(result.holdings["portfolio"] == "Q2") & (result.holdings["trade_date"] == D1)]
    assert first.set_index("permaticker")["target_weight"].to_dict() == {3: 0.75, 4: 0.25}


def test_trading_costs_take_the_larger_of_the_bps_charge_and_the_minimum():
    result = run_backtest(SCORES, market(), BacktestConfig(execution_lag_days=1, quantiles=2, borrow_bps=0))
    first = result.trades[(result.trades["portfolio"] == "Q2") & (result.trades["trade_date"] == D1)]

    assert first["cost"].tolist() == [pytest.approx(2.5), pytest.approx(2.5)]
    assert value_on(result, "Q2", D1, "net") == pytest.approx(10000 - 5)

    tiny = run_backtest(SCORES, market(), replace(FREE, cost_bps=5.0, min_cost_usd=1.0, initial_capital=100))
    assert tiny.trades.loc[tiny.trades["portfolio"] == "Q2", "cost"].iloc[0] == 1.0


def test_the_borrow_fee_accrues_daily_on_the_short_side():
    result = run_backtest(SCORES, market(), replace(FREE, borrow_bps=25.0))
    fee = result.daily.loc[(result.daily["portfolio"] == "Q2-Q1") & (result.daily["date"] == D2), "borrow_fee"]

    assert fee.item() == pytest.approx(10000 * 0.0025 / 365)


def test_trades_below_the_minimum_trade_are_skipped():
    result = run_backtest(SCORES, market(), replace(FREE, min_trade_usd=6000))

    assert result.trades[result.trades["trade_date"] == D1].empty
    assert value_on(result, "Q2", D3) == 10000


def test_gross_and_net_values_split_by_the_costs():
    result = run_backtest(SCORES, market(), BacktestConfig(execution_lag_days=1, quantiles=2))

    assert (result.daily["value_net"] < result.daily["value_gross"]).all()
    check_backtest(result)


def test_quantiles_split_ranked_scores_evenly_and_keep_ties_together():
    assert quantile_of(pd.Series(np.arange(10.0)), 5).tolist() == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]
    assert quantile_of(pd.Series([1.0, 1.0, 1.0, 2.0]), 2).tolist() == [1, 1, 1, 2]


def test_a_config_must_state_its_execution_lag():
    with pytest.raises(TypeError, match="execution_lag_days"):
        BacktestConfig(quantiles=2)


def test_the_summary_records_the_execution_lag():
    summary = run_backtest(SCORES, market(), replace(FREE, execution_lag_days=2)).summary

    assert (summary["execution_lag_days"] == 2).all()


def test_lag_sensitivity_stacks_one_summary_per_execution_lag():
    stacked = lag_sensitivity(SCORES, market(), FREE, lags=(0, 1, 2))
    one_day = run_backtest(SCORES, market(), FREE).summary

    assert stacked.groupby("execution_lag_days").size().to_dict() == {0: 6, 1: 6, 2: 6}
    pd.testing.assert_frame_equal(stacked[stacked["execution_lag_days"] == 1].reset_index(drop=True), one_day)


def test_the_summary_has_a_gross_and_a_net_row_per_portfolio():
    summary = run_backtest(SCORES, market(), BacktestConfig(execution_lag_days=1, quantiles=2)).summary

    assert list(zip(summary["portfolio"], summary["basis"])) == [
        (name, basis) for name in ("Q1", "Q2", "Q2-Q1") for basis in ("gross", "net")
    ]
    assert summary.loc[summary["portfolio"] != "Q2-Q1", "t_stat"].isna().all()
    assert "excess_return" not in summary.columns


def test_a_benchmark_adds_relative_columns():
    benchmark = pd.Series(0.0, index=DAYS)
    summary = run_backtest(SCORES, market(), FREE, benchmark=benchmark).summary

    assert {"excess_return", "tracking_error", "information_ratio"} <= set(summary.columns)


def test_cash_earns_the_risk_free_rate_when_given():
    risk_free_rate = pd.Series(0.01, index=DAYS)
    result = run_backtest(SCORES, market(), FREE, risk_free_rate=risk_free_rate)

    assert value_on(result, "Q2", D3) == pytest.approx(5500 * 1.01 + 5000 * 1.1)


def test_the_sharpe_ratio_and_t_stat_are_measured_over_the_risk_free_rate():
    risk_free_rate = pd.Series(0.01, index=DAYS)
    result = run_backtest(SCORES, market(), FREE, risk_free_rate=risk_free_rate)
    row = result.summary.query("portfolio == 'Q2-Q1' and basis == 'net'").iloc[0]
    excess = result.daily.query("portfolio == 'Q2-Q1'")["net_return"] - 0.01

    assert row["sharpe"] == pytest.approx(excess.mean() / excess.std(ddof=1) * np.sqrt(252))
    assert row["t_stat"] == pytest.approx(excess.mean() / (excess.std(ddof=1) / np.sqrt(len(excess))))


def test_max_drawdown_and_cagr():
    values = pd.Series([110.0, 88.0, 121.0])
    assert max_drawdown(values, 100.0) == pytest.approx(-0.2)
    dates = pd.Series(pd.to_datetime(["2020-01-01", "2020-07-01", "2022-01-01"]))
    assert cagr(values, dates, 100.0) == pytest.approx(1.21 ** (365.25 / 731) - 1)


@pytest.mark.parametrize(
    ("bad_scores", "bad_market", "config", "message"),
    [
        (pd.concat([SCORES, SCORES.head(1)]), None, FREE, "duplicate"),
        (scores((pd.Timestamp("2021-01-09"), {1: 1.0, 2: 2.0})), None, FREE, "not trading days"),
        (scores((D0, {1: 1.0, 99: 2.0})), None, FREE, "no market data"),
        (SCORES, market(caps={1: np.nan}), replace(FREE, weighting="market_cap"), "no market cap"),
        (SCORES.drop(columns="score"), None, FREE, "lack the columns"),
        (SCORES.assign(score=np.nan), None, FREE, "No row has a Score"),
    ],
)
def test_inputs_that_would_corrupt_a_backtest_are_refused(bad_scores, bad_market, config, message):
    with pytest.raises(BacktestInputError, match=message):
        run_backtest(bad_scores, market() if bad_market is None else bad_market, config)


def test_an_exit_before_a_company_s_last_row_is_refused():
    data = market()
    data.loc[(data["permaticker"] == 1) & (data["date"] == D1), "exit_reason"] = "acquired"

    with pytest.raises(BacktestInputError, match="last row"):
        run_backtest(SCORES, data, FREE)


def test_check_backtest_catches_a_value_that_is_not_holdings_plus_cash():
    result = run_backtest(SCORES, market(), FREE)
    result.daily.loc[0, "cash"] += 1

    with pytest.raises(BacktestCheckError, match="holdings plus cash"):
        check_backtest(result)


def test_check_backtest_catches_target_weights_that_do_not_sum_to_one():
    result = run_backtest(SCORES, market(), FREE)
    result.holdings.loc[0, "target_weight"] *= 2

    with pytest.raises(BacktestCheckError, match="sum to 1"):
        check_backtest(result)


def test_config_rejects_impossible_parameters():
    with pytest.raises(ValueError):
        BacktestConfig(execution_lag_days=1, quantiles=1)
    with pytest.raises(ValueError):
        BacktestConfig(execution_lag_days=1, bankruptcy_haircut=1.5)


def test_write_backtest_never_overwrites(tmp_path):
    result = run_backtest(SCORES, market(), FREE)
    folder = write_backtest(result, tmp_path, "test", "2021-01-11")

    assert sorted(path.name for path in folder.iterdir()) == [
        "config.json",
        "daily.parquet",
        "events.parquet",
        "holdings.parquet",
        "summary.parquet",
        "trades.parquet",
    ]
    with pytest.raises(FileExistsError):
        write_backtest(result, tmp_path, "test", "2021-01-11")
