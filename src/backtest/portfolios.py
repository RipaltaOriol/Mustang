import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.backtest.config import BacktestConfig
from src.backtest.inputs import MarketGrid

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rebalance:
    """
    The target weights of every Portfolio for one Rebalance Date, and the Trade Date they are traded on.
    """

    rebalance_date: pd.Timestamp
    trade_index: int
    weights: dict[str, pd.Series]
    not_bought: dict[str, list[int]]


def quantile_of(scores: pd.Series, quantiles: int) -> pd.Series:
    """
    Return each Score's quantile, 1 for the lowest, with ties in the same quantile.
    """
    doubled_ranks = (2 * scores.rank(method="average")).round().astype(int)
    # Integer arithmetic, so a rank on a breakpoint is never pushed up by rounding.
    return (-((-doubled_ranks * quantiles) // (2 * len(scores)))).clip(1, quantiles)


def plan_rebalances(
    scores: pd.DataFrame, market: pd.DataFrame, market_grid: MarketGrid, config: BacktestConfig
) -> list[Rebalance]:
    caps = market.set_index(["date", "permaticker"])["market_cap"]
    first_scored = scores.loc[scores["score"].notna(), "date"].min()
    rebalances = []
    for rebalance_date, on_date in scores[scores["date"] >= first_scored].groupby("date"):
        trade_index = market_grid.day_index(rebalance_date) + config.execution_lag_days
        if trade_index >= len(market_grid.days):
            logger.warning("%s has no Trade Date in the market data, so it is not traded.", rebalance_date.date())
            continue
        ranked = on_date.dropna(subset=["score"]).set_index("permaticker")["score"]
        rebalances.append(_rebalance(rebalance_date, trade_index, ranked, caps, market_grid, config))
    return rebalances


def _rebalance(
    rebalance_date: pd.Timestamp,
    trade_index: int,
    ranked: pd.Series,
    caps: pd.Series,
    market_grid: MarketGrid,
    config: BacktestConfig,
) -> Rebalance:
    buyable = market_grid.buyable(trade_index, ranked.index)
    quantile = quantile_of(ranked, config.quantiles) if len(ranked) else pd.Series(dtype=int)

    weights: dict[str, pd.Series] = {}
    not_bought: dict[str, list[int]] = {}
    for k, name in enumerate(config.quantile_names, start=1):
        members = quantile.index[quantile == k]
        bought = buyable[members].to_numpy()
        not_bought[name] = sorted(members[~bought])
        weights[name] = _weights(members[bought], rebalance_date, caps, config)

    bottom, top = config.quantile_names[0], config.quantile_names[-1]
    weights[config.long_short_name] = pd.concat([weights[top], -weights[bottom]])
    not_bought[config.long_short_name] = sorted(not_bought[top] + not_bought[bottom])
    return Rebalance(rebalance_date, trade_index, weights, not_bought)


def _weights(members: pd.Index, rebalance_date: pd.Timestamp, caps: pd.Series, config: BacktestConfig) -> pd.Series:
    if members.empty:
        return pd.Series(dtype=float)
    if config.weighting == "equal":
        return pd.Series(1.0 / len(members), index=members)
    member_caps = pd.Series(caps.loc[rebalance_date].reindex(members).to_numpy(dtype=float), index=members)
    return member_caps / member_caps.sum()


def weight_vector(weights: pd.Series, companies: pd.Index) -> np.ndarray:
    vector = np.zeros(len(companies))
    vector[companies.get_indexer(weights.index)] = weights.to_numpy()
    return vector
