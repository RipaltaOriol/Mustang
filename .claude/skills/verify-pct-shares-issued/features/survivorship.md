# No survivorship bias

On each Rebalance Date, the ranked universe is the S&P 500 as it stood on that date, including Companies later acquired, bankrupt or removed. Those Companies are ranked as often as the survivors, so dropping their values does not tilt the cross-section.

## Sub-features

- `S1-constituents-match-raw-index-history`: the Constituents on each Rebalance Date equal a separate rebuild from the raw `data/sharadar/sp500-10.parquet`. The rebuild starts from the nearest quarterly snapshot and replays the `added`/`removed` rows, with Secondary Classes folded into the Primary Class. Only a difference explained by an Exit before the date may remain.
- `S2-universe-is-point-in-time`: each date has 495 to 505 Constituents, and every date before the last includes Companies not in today's index. `S2-constituents-per-date.csv` lists the counts.
- `S3-every-constituent-has-a-row`: every Constituent-date has exactly one Signal row, ranked or carrying a `missing_reason`.
- `S4-exiters-ranked-like-survivors`: from the first fully ranked date on, the ranked share of Companies that later exit is within 5 percentage points of everyone else's. `S4-missingness-by-fate.csv` breaks the gap down by `missing_reason`.

## How to get to it (user POV)

- `research/pct_issuance.py`, cell "Rebalance Dates and Constituents", via `constituents_on(panel, dates)`.
- The Panel's `in_sp500`, built by `research/sp500_panel.py`.

## Driving it with audit.py

Preconditions:

- Doctor is healthy and `data/sharadar/sp500-10.parquet` exists.

- **Run.** `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks survivorship`. `S1` to `S3` print `[PASS]`. `S4` prints `[PASS]`, or `[WARN]` with a gap to explain.
- **Universe proof.** `S1-constituents-match-raw-index-history.csv` holds every difference with an `explained` column. Each explained row names the date the Company stopped trading and its Exit reason.
- **Fate proof.** The `S4` line gives the ranked share for later-exiting Companies and for the rest, and the number of later-exiting Companies in the Signal.

## Gotchas

- As of the 2026-11-06 Panel, BCR (2017-12-29) and CTXS (2022-09-30) were still in the index on the Rebalance Date but had stopped trading the day before. The Panel has no row for them, so they are not Constituents. They cannot be traded, so this is not survivorship bias.
- The raw snapshots fall on calendar quarter ends, which can come after the Rebalance Date. The rebuild undoes changes dated after the Rebalance Date before it compares.
- `S1` shares its data source with the Panel build. It proves that the Panel's membership replay is right and that no current-only list was used. It cannot catch an error in Sharadar's index history itself.
- ADR 0003 leaves Companies with no Share Count unranked (PEP, ADBE, ALXN, EVRG, LIN early on). That missingness is by design, and it ends before the first fully ranked date.
