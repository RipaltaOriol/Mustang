# Every Backtest states its Execution Lag

A Score must be public before the close of its Rebalance Date, and some Signals already wait longer to meet that rule. Percentage Shares Issued uses a Share Count only from its Effective Date, the trading day after the Filing Date. If the Backtest added its own delay as well, a Signal like that would be delayed twice, and nobody would see it. So `BacktestConfig.execution_lag_days` has no default, and each research script states the Execution Lag it uses: 0 for a Signal that enforces its own delay, and 1 or more for one that does not.

## Considered Options

- **A default of one trading day.** It is safe for a Signal that does not wait, but a script never has to choose, so a Signal that already waits is delayed twice without anyone seeing it.
- **The Backtest reads a lag that the Signal declares.** The choice would then follow the Signal automatically. But the engine would have to know about Signals, which ADR 0004 rules out.

## Consequences

- Each summary row records its Execution Lag, so a number copied out of a result keeps it.
- `lag_sensitivity` runs one Backtest per Execution Lag. A Signal whose return falls fast as the lag grows loses its value within days, so the chosen lag matters to it.
