# Outstanding Shares Cross-Section

Research into whether changes in a company's outstanding shares explain differences in returns across S&P 500 companies.

## Language

### Universe

**Constituent**:
A company in the S&P 500 on a given date, judged by what the index held on that date and not by what it holds today.
_Avoid_: Member, current constituent

**Ever-member**:
A company that was a Constituent on at least one date in the research window, whether or not it still exists.
_Avoid_: Survivor, universe

**Company**:
The issuer as a single economic unit, however many Share Classes it lists.
_Avoid_: Security, stock, ticker

**Share Class**:
One listed type of a Company's stock, such as GOOGL or GOOG.
_Avoid_: Security

**Primary Class**:
The one Share Class that carries a Company's filing data and represents the Company in the Panel.
_Avoid_: Main ticker

**Secondary Class**:
Any Share Class of a Company other than its Primary Class.

### Data

**Panel**:
The dataset with one row per Company per trading day, holding the inputs from which Signals are derived.
_Avoid_: Signal, dataset, data points

**Signal**:
A value derived from the Panel to rank Companies against each other. It is defined separately from the Panel.
_Avoid_: Factor, feature

**Share Count**:
The number of shares outstanding reported on a filing's cover page, adjusted for later stock splits.
_Avoid_: Float, weighted average shares

**Company Share Count**:
The Share Count times its share factor: the Company's shares across all Share Classes, in units of its Primary Class. Signals use it in place of the Share Count.
_Avoid_: Total shares, economic shares

**Filing Date**:
The date a Company's report reached the SEC.
_Avoid_: Report date, period end

**Effective Date**:
The first trading day after the Filing Date, from which a Share Count may be used.
_Avoid_: Available date

**Restatement**:
A later correction to a number in an earlier filing. The Panel uses numbers as first reported, without Restatements.

**Re-filing**:
A later `ARQ` filing for a quarter the Company has already filed, often an amendment. By default the Panel keeps the first filing's Share Count and drops the Re-filing.
_Avoid_: Amendment, restatement

**Exit**:
The end of a Company's listing, by acquisition, bankruptcy or another cause. It is recorded on the Company's last row only.
_Avoid_: Delisting return, removal

**Corporate Event**:
An acquisition, merger, spin-off or stock split that can change a Share Count or a price without routine issuance or buybacks.
_Avoid_: Action

### Signals

**Rebalance Date**:
A date on which Signals are measured and Companies are ranked.
_Avoid_: Formation date, observation date

**Lookback**:
The span between the two filings a change-based Signal compares, measured between their period ends.
_Avoid_: Window, horizon

**Net Shares Issued**:
The change in the Company Share Count over the Lookback, counted in shares. It cannot be compared across Companies, so it is never ranked.
_Avoid_: Net Issuance

**Percentage Shares Issued**:
The change in the Company Share Count over the Lookback as a fraction of the earlier Company Share Count. It is a Signal, and a negative value means a net buyback.
_Avoid_: Net Issuance, dilution, share change

### Backtest

**Backtest**:
A simulation of how Portfolios built from a Signal would have performed, trading on the dates and at the prices that were really available.
_Avoid_: Simulation run, strategy test

**Score**:
A Signal's value turned so that a higher Score means the Signal expects a higher return, public before the close of the Rebalance Date it is dated. A Backtest reads Scores, never the Signal itself.
_Avoid_: Alpha, forecast, rank

**Portfolio**:
A set of holdings in Companies, set on each Trade Date from Scores and left to drift with returns until the next.
_Avoid_: Strategy, book

**Quantile Portfolio**:
A Portfolio of the Constituents whose Score falls in one quantile on a Rebalance Date.
_Avoid_: Bucket, decile portfolio, tranche

**Long-Short Portfolio**:
A Portfolio that is long one Quantile Portfolio and short another.
_Avoid_: Spread portfolio, hedge portfolio

**Trade Date**:
The trading day on which a Portfolio trades to its new holdings, at that day's close: one Execution Lag after the Rebalance Date.
_Avoid_: Execution date, fill date

**Execution Lag**:
The number of trading days from a Rebalance Date to its Trade Date, chosen for each Backtest.
_Avoid_: Delay, trading lag, signal lag

**Holding Period**:
The span from one Trade Date to the next, over which a Portfolio's holdings drift with returns.
_Avoid_: Rebalance period, horizon

**Turnover**:
The value traded on a Trade Date to move from the drifted holdings to the new ones, as a fraction of the Portfolio's value.

**Bankruptcy Haircut**:
The fraction of a bankrupt Company's last price that a holder is assumed to lose at its Exit, because that price is often above what holders really received.
_Avoid_: Delisting return

**Gross Return**:
A Portfolio's return before trading costs and borrow fees.

**Net Return**:
A Portfolio's return after trading costs and borrow fees.

**Benchmark**:
A risky return series that a Portfolio's returns are compared against, such as a peer fund or the average Constituent. The Risk-Free Rate is not a Benchmark.
_Avoid_: Index, market

**Risk-Free Rate**:
The daily return a Portfolio's cash earns, including the proceeds of its shorts, and the return its Sharpe ratio is measured over.
_Avoid_: Cash return, T-bill rate

### Performance

**Long Leg**:
The Quantile Portfolio that a Long-Short Portfolio holds long.

**Short Leg**:
The Quantile Portfolio that a Long-Short Portfolio holds short.

**Risk Factor**:
The return of a long-short portfolio, published or built here, that a Portfolio's returns are regressed on to explain where they come from. It is a return series, not a ranking, even when it is built from a Signal.
_Avoid_: Factor (alone), Signal

**Factor Model**:
A named set of Risk Factors that a Portfolio's returns are regressed on together, such as the Fama-French three factors.
_Avoid_: Risk model

**Alpha**:
The part of a Portfolio's return over the Risk-Free Rate that a Factor Model's Risk Factors do not explain: the intercept of the regression.
_Avoid_: Excess return, outperformance
