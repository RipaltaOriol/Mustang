import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.backtest.config import Basis, BacktestConfig
from src.backtest.inputs import BacktestInputError, build_market_grid, check_inputs
from src.backtest.metrics import BASES, summarize
from src.backtest.portfolios import plan_rebalances
from src.backtest.simulate import PortfolioRun, simulate

DAILY_COLUMNS = (
    "portfolio",
    "date",
    "value_gross",
    "value_net",
    "gross_return",
    "net_return",
    "holdings_value",
    "cash",
    "holdings_count",
    "turnover",
    "trading_cost",
    "borrow_fee",
)
TABLES = ("daily", "holdings", "trades", "events", "summary")
TOLERANCE = 1e-6


class BacktestCheckError(Exception):
    """
    A Backtest result broke a rule that makes it wrong rather than merely worth reviewing.
    """


@dataclass(frozen=True)
class BacktestResult:
    """
    Every Portfolio's daily values, holdings, trades and events over a Backtest, and their summary.
    """

    config: BacktestConfig
    daily: pd.DataFrame
    holdings: pd.DataFrame
    trades: pd.DataFrame
    events: pd.DataFrame
    summary: pd.DataFrame

    def values(self, basis: Basis = "net") -> pd.DataFrame:
        table = self.daily.pivot(index="date", columns="portfolio", values=f"value_{basis}")
        return table[list(self.config.portfolio_names)]

    def drawdowns(self, basis: Basis = "net") -> pd.DataFrame:
        values = self.values(basis)
        peaks = values.cummax().clip(lower=self.config.initial_capital)
        return values / peaks - 1


def run_backtest(
    scores: pd.DataFrame,
    market: pd.DataFrame,
    config: BacktestConfig,
    benchmark: pd.Series | None = None,
    risk_free_rate: pd.Series | None = None,
) -> BacktestResult:
    """
    Run the Quantile Portfolios and the Long-Short Portfolio of a set of Scores, gross and net of costs.

    Raises:
        BacktestInputError: the inputs would corrupt the result, or no Rebalance Date has a Trade Date.

    See: docs/adr/0004-the-backtest-reads-only-scores-and-market-data.md
    """
    check_inputs(scores, market, config)
    market_grid = build_market_grid(market)
    rebalances = plan_rebalances(scores, market, market_grid, config)
    if not rebalances:
        raise BacktestInputError("No Rebalance Date has a Trade Date inside the market data.")
    daily_risk_free = np.zeros(len(market_grid.days))
    if risk_free_rate is not None:
        daily_risk_free = risk_free_rate.reindex(market_grid.days).fillna(0.0).to_numpy()

    gross_config = config.without_costs()
    daily, holdings, trades, events = [], [], [], []
    for name in config.portfolio_names:
        gross = simulate(name, rebalances, market_grid, gross_config, daily_risk_free)
        net = simulate(name, rebalances, market_grid, config, daily_risk_free)
        daily.append(_daily(gross, net, config.initial_capital))
        holdings.append(net.holdings)
        trades.append(net.trades)
        events.append(net.events)

    daily_table = pd.concat(daily, ignore_index=True)
    return BacktestResult(
        config=config,
        daily=daily_table,
        holdings=_stack(holdings),
        trades=_stack(trades),
        events=_stack(events),
        summary=summarize(daily_table, config, benchmark, pd.Series(daily_risk_free, index=market_grid.days)),
    )


def lag_sensitivity(
    scores: pd.DataFrame,
    market: pd.DataFrame,
    config: BacktestConfig,
    lags: Iterable[int],
    benchmark: pd.Series | None = None,
    risk_free_rate: pd.Series | None = None,
) -> pd.DataFrame:
    """
    Run the Backtest once per Execution Lag and return the summaries stacked, one row per lag,
    Portfolio and basis.

    See: docs/adr/0006-every-backtest-states-its-execution-lag.md
    """
    summaries = [
        run_backtest(scores, market, replace(config, execution_lag_days=lag), benchmark, risk_free_rate).summary
        for lag in lags
    ]
    return pd.concat(summaries, ignore_index=True)


def check_backtest(result: BacktestResult) -> None:
    """
    Enforce the rules every Backtest result must meet.

    Raises:
        BacktestCheckError: weights, values, costs or net against gross value break a Backtest rule.
    """
    daily = result.daily
    if daily.duplicated(["portfolio", "date"]).any():
        raise BacktestCheckError("A Portfolio has two daily rows on one date.")

    weights = result.holdings
    sides = weights.assign(side=np.sign(weights["target_weight"]))
    sums = sides[sides["side"] != 0].groupby(["portfolio", "trade_date", "side"])["target_weight"].sum()
    unbalanced = (sums - sums.index.get_level_values("side")).abs() > TOLERANCE
    if unbalanced.any():
        raise BacktestCheckError(
            f"{unbalanced.sum()} Trade Dates have target weights that do not sum to 1 long or -1 short."
        )

    scale = daily["value_net"].abs().clip(lower=1.0)
    if ((daily["value_net"] - daily["holdings_value"] - daily["cash"]).abs() > TOLERANCE * scale).any():
        raise BacktestCheckError("A daily value is not its holdings plus cash.")

    costs = pd.concat([result.trades["cost"], daily["trading_cost"], daily["borrow_fee"]])
    if (costs < 0).any():
        raise BacktestCheckError("A trading cost or borrow fee is negative.")

    # With a minimum trade, gross and net skip different trades, so their holdings can differ.
    if result.config.min_trade_usd == 0:
        solvent = daily["value_gross"] > 0
        above = daily["value_net"] > daily["value_gross"] + TOLERANCE * scale
        if (solvent & above).any():
            raise BacktestCheckError("A net value exceeds its gross value.")


def write_backtest(result: BacktestResult, directory: Path | str, name: str, as_of: date | str) -> Path:
    """
    Write a Backtest's tables and config to their own folder, named for the Signal and the Panel's date.

    Raises:
        FileExistsError: an output for this Signal and date exists, and outputs are never overwritten.
    """
    folder = Path(directory) / f"backtest_{name}_{as_of}"
    if folder.exists():
        raise FileExistsError(f"Refusing to overwrite {folder.name}.")
    folder.mkdir(parents=True)
    for table in TABLES:
        getattr(result, table).to_parquet(folder / f"{table}.parquet", index=False)
    (folder / "config.json").write_text(json.dumps(asdict(result.config), indent=2))
    return folder


def _daily(gross: PortfolioRun, net: PortfolioRun, initial_capital: float) -> pd.DataFrame:
    table = net.daily.rename(columns={"value": "value_net"})
    table["value_gross"] = gross.daily["value"].to_numpy()
    for basis in BASES:
        values = table[f"value_{basis}"]
        table[f"{basis}_return"] = values / values.shift(1, fill_value=initial_capital) - 1
    return table[list(DAILY_COLUMNS)]


def _stack(frames: list[pd.DataFrame]) -> pd.DataFrame:
    filled = [frame for frame in frames if not frame.empty]
    return pd.concat(filled, ignore_index=True) if filled else frames[0]
