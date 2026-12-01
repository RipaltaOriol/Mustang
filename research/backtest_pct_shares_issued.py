# %% [markdown]
# # Backtest of Percentage Shares Issued
#
# Sorts the ranked Constituents on each Rebalance Date into Quantile Portfolios by Score, where a
# bigger net buyback scores higher, and holds them to the next Trade Date. The Long-Short Portfolio
# is long the top quantile (buybacks) and short the bottom one (issuers). Results are gross and net
# of trading costs and borrow fees.
#
# When you read the results:
# - The Backtest trades at the close of the Rebalance Date, with no execution lag. The Signal already
#   waits: a Share Count is used only from its Effective Date, the trading day after its Filing Date,
#   so every Score was public before the close it trades at. The last section measures what a lag costs.
# - Cash earns nothing, so Sharpe ratios are measured against a zero risk-free rate.
# - A bankrupt Exit loses the Bankruptcy Haircut; the events table lists each one a Portfolio held.
# - There is no Benchmark yet; pass one to `run_backtest` to add excess return and tracking error.

# %%
import logging
from dataclasses import replace

import pandas as pd

from src.adapters import panel_market_data, pct_shares_issued_scores
from src.backtest import NOT_BOUGHT, BacktestConfig, check_backtest, run_backtest, write_backtest
from src.panel import PROCESSED_DIR
from src.signals import check_signal, constituents_on, filing_history, pct_shares_issued, rebalance_dates
from src.utils.charts import bar_chart, line_chart

logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("src.signals").setLevel(logging.ERROR)

# %%
PANEL_AS_OF = "2026-11-06"
FREQUENCY = "Q"
CONFIG = BacktestConfig(
    quantiles=5,
    weighting="equal",
    execution_lag_days=0,
    cost_bps=5.0,
    min_cost_usd=1.0,
    min_trade_usd=0.0,
    borrow_bps=25.0,
    bankruptcy_haircut=0.5,
    initial_capital=10_000.0,
)
EXECUTION_LAGS = (0, 1, 2, 5, 21)
SAVE = False

# %% [markdown]
# ## Inputs

# %%
panel = pd.read_parquet(PROCESSED_DIR / f"sp500_panel_{PANEL_AS_OF}.parquet")
events = pd.read_parquet(PROCESSED_DIR / f"sp500_events_{PANEL_AS_OF}.parquet")
panel[["date", "permaticker", "ticker", "in_sp500", "close_with_dividends", "market_cap_usd", "exit_reason"]]

# %% [markdown]
# ## Signal and Scores

# %%
dates = rebalance_dates(panel["date"], FREQUENCY)
signal = pct_shares_issued(constituents_on(panel, dates), filing_history(panel), events)
check_signal(signal)
scores = pct_shares_issued_scores(signal)
scores.groupby("date")["score"].agg(["size", "count"]).rename(columns={"size": "constituents", "count": "scored"})

# %% [markdown]
# ## Market data

# %%
market = panel_market_data(panel)
market

# %% [markdown]
# ## Backtest

# %%
result = run_backtest(scores, market, CONFIG)
check_backtest(result)
result.summary

# %% [markdown]
# ## Value of each Quantile Portfolio, net

# %%
line_chart(result.values("net")[list(CONFIG.quantile_names)], "Quantile Portfolios, net value", "USD", log=True)

# %% [markdown]
# ## Long-Short Portfolio, gross and net

# %%
long_short = pd.DataFrame(
    {
        "gross": result.values("gross")[CONFIG.long_short_name],
        "net": result.values("net")[CONFIG.long_short_name],
    }
)
line_chart(long_short, f"Long-Short Portfolio ({CONFIG.long_short_name})", "USD")

# %% [markdown]
# ## Drawdown of the Long-Short Portfolio, net

# %%
line_chart(
    result.drawdowns("net")[[CONFIG.long_short_name]], "Long-Short Portfolio, net drawdown", "Drawdown", percent=True
)

# %% [markdown]
# ## Net CAGR per quantile
#
# The Signal predicts returns if CAGR rises from Q1 (issuers) to the top quantile (buybacks).

# %%
net = result.summary[result.summary["basis"] == "net"].set_index("portfolio")
bar_chart(net.loc[list(CONFIG.quantile_names), "cagr"], "Net CAGR per Quantile Portfolio", "CAGR", percent=True)

# %% [markdown]
# ## Turnover per Trade Date

# %%
result.daily.dropna(subset=["turnover"]).pivot(index="date", columns="portfolio", values="turnover")

# %% [markdown]
# ## Exits and missing returns the Portfolios held

# %%
held = result.events[result.events["event"] != NOT_BOUGHT]
held.merge(panel[["permaticker", "ticker"]].drop_duplicates("permaticker"), on="permaticker")

# %% [markdown]
# ## Sensitivity to the execution lag
#
# Each row trades the same Scores a set number of trading days after the Rebalance Date. A Signal whose
# CAGR falls fast as the lag grows decays fast, so a lag of one day matters to it.

# %%
lagged = []
for lag in EXECUTION_LAGS:
    summary = run_backtest(scores, market, replace(CONFIG, execution_lag_days=lag)).summary
    long_short_rows = summary[summary["portfolio"] == CONFIG.long_short_name].set_index("basis")
    lagged.append({"execution_lag_days": lag, **long_short_rows["cagr"].add_suffix("_cagr").to_dict()})
pd.DataFrame(lagged).set_index("execution_lag_days")

# %% [markdown]
# ## Save
#
# Set `SAVE = True` and run `.venv/bin/python research/backtest_pct_shares_issued.py`. Outputs for a
# date that already has them are never overwritten.

# %%
if SAVE:
    print(write_backtest(result, PROCESSED_DIR, "pct_shares_issued", PANEL_AS_OF))
