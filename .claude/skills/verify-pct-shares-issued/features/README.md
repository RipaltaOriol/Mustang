# Percentage Shares Issued verification map

This directory is the maintained source for verifying the Percentage Shares Issued Signal. Read this index before you run the audit, then use the matching feature file as the recipe. Each feature is a property a simulator relies on. Each check id below is printed by `scripts/audit.py run` and names its artifact.

## Baseline preconditions

- `audit.py doctor` reports `doctor: healthy`.
- The Panel, events and raw snapshots for `PANEL_AS_OF` (from `research/pct_issuance.py`) are in `data/`.
- `.venv/bin/python research/pct_issuance.py` exits `0`.
- The tree is clean in `src/` and `research/`, or the report says what is uncommitted.

## Driving conventions

- Run `.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run --checks <feature>` for one feature, or with no `--checks` for all of them.
- Run with the script's parameters first. Audit a variant with flags (`--lookback-months`, `--tolerance-days`, `--max-filing-age-days`, `--frequency`, `--include-stale`) and report each variant's run id separately.
- Treat every command as literal.

## Proof and skip reporting

- Proof is the run directory: `summary.md` plus the CSV named by each check.
- Report every FAIL and WARN with its check id and what its CSV shows. Never report a WARN as a PASS.
- A feature counts as verified only when all of its checks ran. If a check could not run, say which one and why.
- Licensed data stays in `data/`. Describe findings in issues; do not paste rows.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph on the property. It then has four H2 sections, in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with audit.py` (starting with `Preconditions:`), and `Gotchas`.

## Features

- [No look-ahead](./lookahead.md): every value uses only information public before the Rebalance Date, proved by replaying a Panel cut at each date.
- [No survivorship bias](./survivorship.md): the universe is the index as it was on each date, checked against the raw snapshots, and Companies that later exit are ranked like the rest.
- [Mathematical correctness](./math.md): the values match an independent row-by-row reimplementation of the LaTeX method, ranks behave, and the unit and doc tests pass.
- [Coherence](./coherence.md): the cross-section looks economically sane, extremes are explained, and splits and scope breaks do not leak in.
- [Simulator readiness](./simulator.md): every ranked Company is tradeable on the date and has prices or a recorded Exit through the holding period, and the gaps a simulator must fill are listed.
