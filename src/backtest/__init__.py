"""
A Backtest of any Signal's Scores: Quantile Portfolios and a Long-Short Portfolio, gross and net of costs.

See: docs/adr/0004-the-backtest-reads-only-scores-and-market-data.md
"""

from src.backtest.config import BacktestConfig
from src.backtest.engine import (
    BacktestCheckError,
    BacktestResult,
    check_backtest,
    lag_sensitivity,
    run_backtest,
    write_backtest,
)
from src.backtest.inputs import MARKET_COLUMNS, SCORE_COLUMNS, BacktestInputError
from src.backtest.simulate import EXIT, MISSING_RETURN, NOT_BOUGHT

__all__ = [
    "EXIT",
    "MISSING_RETURN",
    "NOT_BOUGHT",
    "MARKET_COLUMNS",
    "SCORE_COLUMNS",
    "BacktestCheckError",
    "BacktestConfig",
    "BacktestInputError",
    "BacktestResult",
    "check_backtest",
    "lag_sensitivity",
    "run_backtest",
    "write_backtest",
]
