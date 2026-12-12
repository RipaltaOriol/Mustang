# No look-ahead

Every Percentage Shares Issued value on a Rebalance Date uses only filings that were effective by that date, Corporate Events dated by then, and the index membership on that date. Nothing about a Company's later prices or fate enters the value or the rank.

## Sub-features

- `L1-panel-effective-dates`: `check_panel` passes. No Panel row carries a Share Count before its Effective Date, and every Effective Date falls after its Filing Date.
- `L2-filings-known-on-rebalance-date`: for every Signal row, the latest and comparison filings, as recovered by the independent reimplementation, have `effective_date <= date` and `filed_date < effective_date`. It inspects the reimplementation's choice of filings, not the library's, so it covers the library only together with `M3` (library equals reimplementation) or `L3`.
- `L3-truncation-replay`: for each Rebalance Date, the Signal is rebuilt from the Panel and events cut at that date and must equal the full-history row for row. This is the strongest check. It catches any future row that reaches a past value through the filing history, a tie-break or the rank.
- `L4-no-outcome-fields-in-signal`: `src/signals.py` never mentions Exit, price or market-value columns.

## How to get to it (user POV)

- `research/pct_issuance.py`, cells "Filing history" and "Percentage Shares Issued".
- `src.signals.pct_shares_issued` called from any script.

## Driving it with audit.py

Preconditions:

- Doctor is healthy.

- **Run.** `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks lookahead`. All four checks print `[PASS]`.
- **Replay proof.** `L3-truncation-replay` reports `0 rows differ` over all Rebalance Dates. On a difference, `L3-truncation-replay.csv` lists each row's `_full` and `_replay` values.
- **Timing proof.** `L2` reports the minimum number of days from Filing Date to Rebalance Date, which must be `>= 1`. Its CSV lists violations.

## Gotchas

- `L3` and `M3` were shown to have teeth. A temporary monkeypatch made `_with_latest_filing` use `direction="nearest"`, which can pick a future filing. `L3` then failed on 18,102 rows and `M3` on 18,843, while `L2` still passed (see above). To test a new check the same way, patch `src.signals` in a scratch driver under `/tmp` that `runpy`s `audit.py` with `--run-id mutation-scratch`. Then delete that run directory. Never edit `src/` to do it.

- The replay cuts the Panel by date, so it cannot catch look-ahead inside the vendor data:
  - Sharadar's Filing Date (`datekey`) is trusted as the SEC filing date.
  - The Share Count is split-adjusted with splits known today. Percentage Shares Issued is a ratio of two counts in the same units, so this cancels. Net Shares Issued is in today's units, but it is never ranked.
  - `ARQ` excludes Restatements (ADR 0001).
  - Confirming Filing Dates against EDGAR needs network access and an SEC User-Agent. The audit does not do it.
- `rebalance_dates` decides that a quarter is complete from the last trading day in the data. On a cut Panel, a quarter ending on a weekend looks incomplete, so the replay passes dates explicitly. This is not a bias, because the trading calendar is known in advance.
- A Re-filing applied from its own Effective Date is not look-ahead (ADR 0001). See `M2` in [math.md](./math.md).
