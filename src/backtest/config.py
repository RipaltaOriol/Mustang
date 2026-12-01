from dataclasses import dataclass, replace
from typing import Literal

Weighting = Literal["equal", "market_cap"]
WEIGHTINGS: tuple[Weighting, ...] = ("equal", "market_cap")
Basis = Literal["gross", "net"]


@dataclass(frozen=True, kw_only=True)
class BacktestConfig:
    """
    The parameters of a Backtest: how Portfolios are formed, when they trade and what trading costs.

    Raises:
        ValueError: a parameter is outside the range it can take.

    See: docs/adr/0005-a-bankrupt-exit-loses-half-its-last-price.md
    """

    execution_lag_days: int
    quantiles: int = 5
    weighting: Weighting = "equal"
    cost_bps: float = 5.0
    min_cost_usd: float = 1.0
    min_trade_usd: float = 0.0
    borrow_bps: float = 25.0
    bankruptcy_haircut: float = 0.5
    initial_capital: float = 10_000.0

    def __post_init__(self) -> None:
        if self.quantiles < 2:
            raise ValueError("quantiles must be at least 2, so a Long-Short Portfolio exists.")
        if self.weighting not in WEIGHTINGS:
            raise ValueError(f"weighting must be one of {WEIGHTINGS}, not {self.weighting!r}.")
        if self.execution_lag_days < 0:
            raise ValueError("execution_lag_days cannot be negative.")
        if min(self.cost_bps, self.min_cost_usd, self.min_trade_usd, self.borrow_bps) < 0:
            raise ValueError("Costs and the minimum trade cannot be negative.")
        if not 0 <= self.bankruptcy_haircut <= 1:
            raise ValueError("bankruptcy_haircut must be between 0 and 1.")
        if self.initial_capital <= 0:
            raise ValueError("initial_capital must be positive.")

    def without_costs(self) -> "BacktestConfig":
        return replace(self, cost_bps=0.0, min_cost_usd=0.0, borrow_bps=0.0)

    @property
    def long_short_name(self) -> str:
        return f"Q{self.quantiles}-Q1"

    @property
    def quantile_names(self) -> tuple[str, ...]:
        return tuple(f"Q{k}" for k in range(1, self.quantiles + 1))

    @property
    def portfolio_names(self) -> tuple[str, ...]:
        return (*self.quantile_names, self.long_short_name)
