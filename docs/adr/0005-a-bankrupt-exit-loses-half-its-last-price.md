# A bankrupt Exit loses half its last price

The Panel has no delisting returns. A bankrupt Company's last price is often a stale quote above what holders finally received: CHKAQ's last `close_with_dividends` is 4.90. So by default a holding loses a Bankruptcy Haircut of 50% of its value at a bankrupt Exit (`bankruptcy_haircut = 0.5`), applied after that day's return. A short position gains the same amount. Acquired and other Exits take the last price as it is, because a deal price is what holders received.

## Considered Options

- **Take the last price as it is** (`bankruptcy_haircut = 0`). This flatters any Portfolio that holds failing Companies long, such as the heavy issuers' Quantile Portfolio, and understates what a short of them earned.
- **A smaller haircut, near the −30% of the delisting-return literature.** That figure comes from CRSP delistings of smaller stocks. The seven bankrupt Exits among S&P 500 Ever-members were mostly near-total losses for holders, so 50% sits between that figure and a full write-off.

## Consequences

- Each bankrupt Exit a Portfolio held is listed in the Backtest's events, with its value before and after the haircut, so its weight in a result can be judged.
