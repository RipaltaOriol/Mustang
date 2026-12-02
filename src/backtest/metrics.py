import numpy as np
import pandas as pd

from src.backtest.config import Basis, BacktestConfig

TRADING_DAYS_PER_YEAR = 252
DAYS_PER_YEAR = 365.25
BASES: tuple[Basis, ...] = ("gross", "net")
BENCHMARK_COLUMNS = ("excess_return", "tracking_error", "information_ratio")


def max_drawdown(values: pd.Series, initial_capital: float) -> float:
    path = pd.concat([pd.Series([initial_capital]), values.reset_index(drop=True)])
    return float((path / path.cummax() - 1).min())


def cagr(values: pd.Series, dates: pd.Series, initial_capital: float) -> float:
    years = (dates.iloc[-1] - dates.iloc[0]).days / DAYS_PER_YEAR
    if years <= 0 or values.iloc[-1] <= 0:
        return np.nan
    return float((values.iloc[-1] / initial_capital) ** (1 / years) - 1)


def t_stat(returns: pd.Series) -> float:
    spread = returns.std(ddof=1)
    return float(returns.mean() / (spread / np.sqrt(len(returns)))) if spread > 0 else np.nan


def sharpe(excess_returns: pd.Series) -> float:
    spread = excess_returns.std(ddof=1)
    return float(excess_returns.mean() / spread * np.sqrt(TRADING_DAYS_PER_YEAR)) if spread > 0 else np.nan


def summarize(
    daily: pd.DataFrame, config: BacktestConfig, benchmark: pd.Series | None, risk_free_rate: pd.Series
) -> pd.DataFrame:
    """
    Return one row per Portfolio and basis, gross or net, with its performance over the Backtest,
    the Sharpe ratio and t-statistic measured over the Risk-Free Rate.
    """
    rows = []
    for name, portfolio in daily.groupby("portfolio", sort=False):
        growth = {basis: cagr(portfolio[f"value_{basis}"], portfolio["date"], config.initial_capital) for basis in BASES}
        for basis in BASES:
            returns = portfolio[f"{basis}_return"]
            excess = returns - risk_free_rate.reindex(portfolio["date"]).to_numpy()
            volatility = returns.std(ddof=1) * np.sqrt(TRADING_DAYS_PER_YEAR)
            row = {
                "portfolio": name,
                "basis": basis,
                "execution_lag_days": config.execution_lag_days,
                "cagr": growth[basis],
                "volatility": volatility,
                "sharpe": sharpe(excess),
                "max_drawdown": max_drawdown(portfolio[f"value_{basis}"], config.initial_capital),
                "t_stat": t_stat(excess) if name == config.long_short_name else np.nan,
                "average_turnover": portfolio["turnover"].iloc[1:].mean(),
                "annual_cost_drag": growth["gross"] - growth["net"],
                "average_holdings": portfolio["holdings_count"].mean(),
            }
            if benchmark is not None:
                row |= _against_benchmark(returns.set_axis(portfolio["date"]), benchmark)
            rows.append(row)
    return pd.DataFrame(rows)


def _against_benchmark(returns: pd.Series, benchmark: pd.Series) -> dict[str, float]:
    excess = (returns - benchmark.reindex(returns.index)).dropna()
    excess_return = excess.mean() * TRADING_DAYS_PER_YEAR
    tracking_error = excess.std(ddof=1) * np.sqrt(TRADING_DAYS_PER_YEAR)
    return {
        "excess_return": excess_return,
        "tracking_error": tracking_error,
        "information_ratio": excess_return / tracking_error if tracking_error else np.nan,
    }
