"""
Turn this repo's Signals and Panel into the Scores and market data a Backtest reads.

See: docs/adr/0004-the-backtest-reads-only-scores-and-market-data.md
"""

import pandas as pd


def pct_shares_issued_scores(signal: pd.DataFrame) -> pd.DataFrame:
    """
    Return Scores from a Percentage Shares Issued table: the bigger the net buyback, the higher the Score.
    """
    return signal.assign(score=-signal["pct_shares_issued"])[["date", "permaticker", "score"]].reset_index(drop=True)


def panel_market_data(panel: pd.DataFrame) -> pd.DataFrame:
    """
    Return each Company's daily total return, market cap and Exit from the Panel.
    """
    rows = panel.sort_values(["permaticker", "date"])
    close = rows["close_with_dividends"]
    # A day with no close has no return; the next close is measured from the last one known.
    carried = close.groupby(rows["permaticker"]).ffill()
    total_return = carried.groupby(rows["permaticker"]).pct_change(fill_method=None).where(close.notna())
    return pd.DataFrame(
        {
            "date": rows["date"],
            "permaticker": rows["permaticker"],
            "total_return": total_return,
            "market_cap": rows["market_cap_usd"],
            "exit_reason": rows["exit_reason"],
        }
    ).reset_index(drop=True)
