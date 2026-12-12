# Mathematical correctness

Each value follows `docs/signals/pct-shares-issued.tex` on the real data:

- the latest filing is the last one effective on the date;
- the comparison filing is the effective filing whose period end is closest to one Lookback earlier, within the tolerance, with the earlier Filing Date winning a tie;
- `P = (S_f - S_g) / S_g` on Company Share Counts;
- missing reasons are applied in priority order;
- ranks are average-tie percentiles `(r-1)/(n-1)`.

## Sub-features

- `M1-check-signal`: `check_signal` passes. The columns are right, there is one row per Company per date, value, rank and reason agree, and ranks lie in 0 to 1.
- `M2-first-filing-per-quarter`: no two filings share a ticker and Effective Date. It counts the Re-filings left in the Panel and the ranked rows whose latest filing is one, and fails if any of them changes the Company Share Count.
- `M3-independent-recomputation`: a row-by-row Python reimplementation of the LaTeX method recomputes every row and must match `src/signals.py` to within 1e-9. It covers Net Shares Issued, Percentage Shares Issued, rank, filing age, missing reason and Corporate Event flag.
- `M4-rank-properties`: on every date, ranks span exactly 0 to 1, average 0.5, rise with the value, and share their sign with Net Shares Issued.
- `M5-unit-and-doc-tests`: `tests/test_signals.py`, `tests/test_signal_docs.py` and `tests/test_share_classes.py` pass.

## How to get to it (user POV)

- `research/pct_issuance.py`, cell "Percentage Shares Issued", which ends on `check_signal(signal)`.

## Driving it with audit.py

Preconditions:

- Doctor is healthy.

- **Run.** `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks math`. `M1`, `M3`, `M4` and `M5` print `[PASS]`. `M2` prints `[PASS]`, or `[WARN]` when the Panel still holds Re-filings that change no value.
- **Recomputation proof.** `M3` reports `0 disagree`. On a disagreement, `M3-independent-recomputation.csv` shows each row's library and independent columns side by side (`pct_shares_issued` vs `pct`, `missing_reason` vs `reason`, and so on). `independent_trail.parquet` shows which filings the reimplementation used.
- **Trace one value.** Load `independent_trail.parquet`, filter on `ticker` and `date`, and check `pct == (latest_S - earlier_S) / earlier_S` by hand.

## Gotchas

- The 2026-11-06 Panel was built before commit `872554a` (2026-11-21), which drops Re-filings in `share_counts`. So it still holds 67 Re-filings, and 31 ranked rows take their latest filing from one. None of them changes the Company Share Count, so no value differs today. A rebuilt Panel brings `M2` to PASS. If `M2` turns FAIL, rebuild the Panel. Do not patch the Signal.
- `M3` shares its inputs (`filing_history`, the Panel) with the library. It proves the vectorised joins and the rank implement the documented method. It does not prove the inputs are right; `lookahead` and `survivorship` cover those.
- `pd.DateOffset(months=12)` maps Feb 29 to Feb 28. Both implementations use it, so a leap-day period end cannot make them disagree.
