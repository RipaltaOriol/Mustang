# The Backtest reads only Scores and market data

The Backtest must run any Signal, not only Percentage Shares Issued. `src/backtest/` therefore imports nothing from `src/`. It takes a table of Scores (date, permaticker, score) and a table of market data (date, permaticker, total_return, market_cap, exit_reason), and checks the columns it needs. `src/adapters.py` turns a Signal table and the Panel into those two tables. `src/utils/` also imports nothing from `src/`, and research scripts wire the three together. `tests/test_import_boundaries.py` enforces both rules.

## Considered Options

- **The Backtest builds the Signal itself** (`run_backtest("pct_shares_issued", panel, config)`). It runs in one call and cannot receive a Signal built with mismatched parameters. But the engine would have to know every Signal's function, columns and parameters, so each new Signal would mean editing the engine, and its tests would need Panel-shaped data.
- **The Backtest imports `src/panel.py` for prices.** It saves one adapter, but ties the engine to this repo's Panel columns and to its one data vendor.

## Consequences

- A new Signal adds one adapter function and changes nothing in `src/backtest/`.
- The engine's tests use small hand-made Scores and returns, so a wrong number can be traced to the engine alone.
