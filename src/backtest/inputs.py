from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.backtest.config import BacktestConfig

SCORE_COLUMNS = ("date", "permaticker", "score")
MARKET_COLUMNS = ("date", "permaticker", "total_return", "market_cap", "exit_reason")
BANKRUPT = "bankrupt"
NO_EXIT = -1


class BacktestInputError(Exception):
    """
    The Scores or market data would corrupt a Backtest, so it does not run.
    """


@dataclass(frozen=True)
class MarketGrid:
    """
    Market data as a trading day × Company grid, where a missing return is NaN.
    """

    days: pd.DatetimeIndex
    companies: pd.Index
    returns: np.ndarray
    listed: np.ndarray
    exit_day: np.ndarray
    exit_reason: np.ndarray

    def day_index(self, day: pd.Timestamp) -> int:
        return int(self.days.get_loc(day))

    def buyable(self, day_index: int, permatickers: pd.Index) -> pd.Series:
        """
        Return whether each Company can be bought on a day: it has a row then and has not Exited before then.
        """
        columns = self.companies.get_indexer(permatickers)
        exit_day = self.exit_day[columns]
        not_exited = (exit_day == NO_EXIT) | (exit_day >= day_index)
        return pd.Series(self.listed[day_index, columns] & not_exited, index=permatickers)


def check_inputs(scores: pd.DataFrame, market: pd.DataFrame, config: BacktestConfig) -> None:
    """
    Refuse Scores and market data that would corrupt a Backtest.

    Raises:
        BacktestInputError: a column, row, trading day, market cap or Exit would corrupt a Backtest.
    """
    _require_columns(scores, SCORE_COLUMNS, "Scores")
    _require_columns(market, MARKET_COLUMNS, "market data")
    for frame, name in ((scores, "Scores"), (market, "market data")):
        duplicated = frame.duplicated(["date", "permaticker"])
        if duplicated.any():
            raise BacktestInputError(f"The {name} hold {duplicated.sum()} duplicate (date, permaticker) rows.")

    scored = scores.dropna(subset=["score"])
    if scored.empty:
        raise BacktestInputError("No row has a Score.")
    off_calendar = sorted(set(scores["date"]) - set(market["date"]))
    if off_calendar:
        raise BacktestInputError(f"Score dates that are not trading days: {[str(d.date()) for d in off_calendar]}.")

    joined = scored.merge(market, on=["date", "permaticker"], how="left", indicator=True)
    unmatched = joined[joined["_merge"] == "left_only"]
    if not unmatched.empty:
        raise BacktestInputError(f"{len(unmatched)} Scored rows have no market data on their Rebalance Date.")
    if config.weighting == "market_cap":
        no_cap = joined["market_cap"].isna() | (joined["market_cap"] <= 0)
        if no_cap.any():
            raise BacktestInputError(f"{no_cap.sum()} Scored rows have no market cap on their Rebalance Date.")

    exits = market.dropna(subset=["exit_reason"])
    if exits["permaticker"].duplicated().any():
        raise BacktestInputError("A Company has more than one Exit.")
    last_rows = market.groupby("permaticker")["date"].max()
    early = exits["date"].to_numpy() != last_rows.loc[exits["permaticker"]].to_numpy()
    if early.any():
        raise BacktestInputError(f"{early.sum()} Exits are not their Company's last row.")


def build_market_grid(market: pd.DataFrame) -> MarketGrid:
    days = pd.DatetimeIndex(sorted(market["date"].unique()))
    companies = pd.Index(sorted(market["permaticker"].unique()))
    rows = days.get_indexer(market["date"])
    columns = companies.get_indexer(market["permaticker"])

    returns = np.full((len(days), len(companies)), np.nan)
    returns[rows, columns] = market["total_return"].to_numpy(dtype=float)
    listed = np.zeros((len(days), len(companies)), dtype=bool)
    listed[rows, columns] = True

    exit_day = np.full(len(companies), NO_EXIT)
    exit_reason = np.full(len(companies), None, dtype=object)
    exits = market["exit_reason"].notna().to_numpy()
    exit_day[columns[exits]] = rows[exits]
    exit_reason[columns[exits]] = market["exit_reason"].to_numpy()[exits]
    return MarketGrid(days, companies, returns, listed, exit_day, exit_reason)


def _require_columns(frame: pd.DataFrame, columns: tuple[str, ...], name: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise BacktestInputError(f"The {name} lack the columns {missing}.")
