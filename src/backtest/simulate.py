from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.backtest.config import BacktestConfig
from src.backtest.inputs import BANKRUPT, MarketGrid
from src.backtest.portfolios import Rebalance, weight_vector

BORROW_DAYS_PER_YEAR = 365
EXIT = "exit"
MISSING_RETURN = "missing_return"
NOT_BOUGHT = "not_bought"

HOLDINGS_COLUMNS = ("portfolio", "rebalance_date", "trade_date", "permaticker", "target_weight", "drifted_weight")
TRADES_COLUMNS = ("portfolio", "trade_date", "permaticker", "notional", "cost")
EVENTS_COLUMNS = ("portfolio", "date", "permaticker", "event", "exit_reason", "value_before", "value_after")


@dataclass(frozen=True)
class PortfolioRun:
    daily: pd.DataFrame
    holdings: pd.DataFrame
    trades: pd.DataFrame
    events: pd.DataFrame


def simulate(
    name: str,
    rebalances: list[Rebalance],
    market_grid: MarketGrid,
    config: BacktestConfig,
    risk_free_rate: np.ndarray,
) -> PortfolioRun:
    """
    Hold one Portfolio day by day: trade to its target weights at each Trade Date's close, then let the
    holdings drift with total returns, Exits and borrow fees, and cash with the Risk-Free Rate, until the next.
    """
    by_trade_index = {rebalance.trade_index: rebalance for rebalance in rebalances}
    first = rebalances[0].trade_index
    companies = market_grid.companies
    positions = np.zeros(len(companies))
    no_weights = np.zeros(len(companies))
    all_companies = np.ones(len(companies), dtype=bool)
    cash = config.initial_capital
    daily: list[dict] = []
    holdings: list[dict] = []
    trades: list[dict] = []
    events: list[dict] = []

    for i in range(first, len(market_grid.days)):
        day = market_grid.days[i]
        borrow_fee = 0.0
        rebalance = by_trade_index.get(i)
        weights = weight_vector(rebalance.weights[name], companies) if rebalance is not None else no_weights
        if i > first:
            held = positions != 0
            returns = market_grid.returns[i]
            for c in np.flatnonzero(held & np.isnan(returns)):
                events.append(_event(name, day, companies[c], MISSING_RETURN, None, positions[c], positions[c]))
            positions = positions * (1 + np.nan_to_num(returns))
            cash *= 1 + risk_free_rate[i]
            # A Company kept in the new holdings is traded from its drifted holding and Exits after the trade.
            cash += _settle_exits(name, i, positions, weights == 0, market_grid, config, events)
            short_value = -positions[positions < 0].sum()
            elapsed = (day - market_grid.days[i - 1]).days
            borrow_fee = short_value * config.borrow_bps / 10_000 * elapsed / BORROW_DAYS_PER_YEAR
            cash -= borrow_fee

        trading_cost, turnover = 0.0, np.nan
        if rebalance is not None:
            value = cash + positions.sum()
            target = weights * value
            delta = target - positions
            executed = (np.abs(delta) > 1e-9) & (np.abs(delta) >= config.min_trade_usd)
            costs = np.maximum(config.min_cost_usd, config.cost_bps / 10_000 * np.abs(delta)) * executed
            for c in np.flatnonzero((positions != 0) | (weights != 0)):
                holdings.append(
                    {
                        "portfolio": name,
                        "rebalance_date": rebalance.rebalance_date,
                        "trade_date": day,
                        "permaticker": companies[c],
                        "target_weight": weights[c],
                        "drifted_weight": positions[c] / value,
                    }
                )
            for c in np.flatnonzero(executed):
                trades.append(
                    {
                        "portfolio": name,
                        "trade_date": day,
                        "permaticker": companies[c],
                        "notional": delta[c],
                        "cost": costs[c],
                    }
                )
            for company in rebalance.not_bought[name]:
                events.append(_event(name, day, company, NOT_BOUGHT, None, 0.0, 0.0))
            positions = np.where(executed, target, positions)
            trading_cost = costs.sum()
            turnover = np.abs(delta[executed]).sum() / value
            cash -= delta[executed].sum() + trading_cost
            cash += _settle_exits(name, i, positions, all_companies, market_grid, config, events)

        holdings_value = positions.sum()
        daily.append(
            {
                "portfolio": name,
                "date": day,
                "value": cash + holdings_value,
                "holdings_value": holdings_value,
                "cash": cash,
                "holdings_count": int(np.count_nonzero(positions)),
                "turnover": turnover,
                "trading_cost": trading_cost,
                "borrow_fee": borrow_fee,
            }
        )

    return PortfolioRun(
        pd.DataFrame(daily),
        pd.DataFrame(holdings, columns=list(HOLDINGS_COLUMNS)),
        pd.DataFrame(trades, columns=list(TRADES_COLUMNS)),
        pd.DataFrame(events, columns=list(EVENTS_COLUMNS)),
    )


def _settle_exits(
    name: str,
    i: int,
    positions: np.ndarray,
    eligible: np.ndarray,
    market_grid: MarketGrid,
    config: BacktestConfig,
    events: list[dict],
) -> float:
    """
    Close in place every eligible position whose Company Exits on day `i`, and return the cash they leave.
    """
    day = market_grid.days[i]
    cash = 0.0
    for c in np.flatnonzero(eligible & (positions != 0) & (market_grid.exit_day == i)):
        before = positions[c]
        if market_grid.exit_reason[c] == BANKRUPT:
            positions[c] *= 1 - config.bankruptcy_haircut
        events.append(_event(name, day, market_grid.companies[c], EXIT, market_grid.exit_reason[c], before, positions[c]))
        cash += positions[c]
        positions[c] = 0.0
    return cash


def _event(
    name: str, day: pd.Timestamp, company: int, event: str, exit_reason: str | None, before: float, after: float
) -> dict:
    return {
        "portfolio": name,
        "date": day,
        "permaticker": company,
        "event": event,
        "exit_reason": exit_reason,
        "value_before": before,
        "value_after": after,
    }
