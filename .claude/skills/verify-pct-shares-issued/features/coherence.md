# Coherence

The cross-section of Percentage Shares Issued looks like real net issuance:

- coverage is near complete once a year of filings exists;
- the median sits close to zero and slightly negative, since S&P 500 Companies buy back on net;
- ranks persist across quarters, because the Lookbacks overlap;
- extreme values trace to deals or to real equity raises, not to splits, class changes or data errors.

## Sub-features

- `C1-coverage-and-centre`: from the first date with at least 90% ranked, coverage stays at or above 90% and the median within ±5%. `C1-distribution-per-date.csv` gives counts, median, p05, p95 and Corporate Event counts per date.
- `C2-extremes-explained`: rows with |value| >= 50%. Those with no Corporate Event flag are a WARN for human review.
- `C3-splits-do-not-read-as-issuance`: no ranked row with a stock split in the Lookback shows a change equal to the split ratio.
- `C4-rank-persistence`: the median Spearman correlation of ranks between consecutive Rebalance Dates. It is INFO, and a WARN below 0.3.
- `C5-scope-breaks-unranked`: rows whose filings straddle a `SCOPE_BREAKS` date (ARES, KKR, PCG; ADR 0002) carry no value.

## How to get to it (user POV)

- `research/pct_issuance.py`, the "Review tables" cells: ranked per date, no comparison, biggest buybacks and issuers.

## Driving it with audit.py

Preconditions:

- Doctor is healthy.

- **Run.** `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks coherence`. `C1`, `C3` and `C5` print `[PASS]`. `C2` is expected to WARN, `C4` prints INFO.
- **Extremes review.** Open `C2-extremes-explained.csv` and filter `corporate_event_in_lookback == False`. Classify each Company as a stock-funded acquisition, a primary equity raise, a spin-off or emergence, or unexplained. Report the unexplained ones.
- **Distribution proof.** Quote the first fully ranked date and the coverage and median ranges from the `C1` line.

## Gotchas

- On the 2026-11-06 Panel, `C2` lists 20 unflagged rows over 10 Companies: IFF, WAB, EVHC, FISV, FANG, AMCR, CCL, IP, AAL and MAA. They look like stock-funded acquisitions recorded only on the target's ticker, and 2020 equity raises. The issuance is real, so the values are right. But `corporate_event_in_lookback` only sees actions on the Company's own ticker and misses an acquirer's stock-funded merger. Do not treat the flag as a full deal filter.
- About a year of quarters at the start is unranked (`no_comparison`), because the data's earliest Filing Date is 2016-09-30. That is a data caveat, not a defect. Begin any backtest at the first fully ranked date `C1` prints.
- `C4` correlates the percentile ranks of Companies ranked on both dates. A sharp drop on one pair usually means many Companies changed their missing status. Check `C1` for that date.
