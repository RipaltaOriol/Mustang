---
name: verify-pct-shares-issued
description: Audit the Percentage Shares Issued Signal (src/signals.py, research/pct_issuance.py) on the real saved S&P 500 Panel for look-ahead bias, survivorship bias, mathematical correctness, coherence and simulator readiness. Use after changing src/signals.py, src/panel.py, src/share_classes.py or the research script's parameters, after rebuilding the Panel, or before feeding the Signal to a backtest/simulator.
---

# Verify Percentage Shares Issued

The surface is a research pipeline, not a server: a saved Panel parquet goes into `src.signals`, and a Signal table with one row per Constituent per Rebalance Date comes out. `research/pct_issuance.py` is the user path. The harness `scripts/audit.py` calls the same `src` functions in the same order and with the same parameters (it parses them from the script). It then checks the result against the raw vendor data, against a row-by-row reimplementation of `docs/signals/pct-shares-issued.tex`, and against the full Panel cut at each Rebalance Date.

Read `GLOSSARY.md` and `docs/adr/0001-*`, `0002-*` and `0003-*` before you judge a finding. Several things that look like bugs are recorded decisions.

All commands run from the repo root.

## Launch

1. Install: run `uv sync` only if `.venv/` is missing. The interpreter is always `.venv/bin/python`. Another interpreter fails with `No module named 'src'`.
2. Inputs (read-only, git-ignored, licensed):
   - `data/processed/sp500_panel_<PANEL_AS_OF>.parquet` and `sp500_events_<PANEL_AS_OF>.parquet`.
   - `data/sharadar/sp500-10.parquet`: the raw index snapshots, used as the independent survivorship reference.
   - `PANEL_AS_OF` comes from `research/pct_issuance.py`. If the Panel is missing, report it and stop. Rebuilding it (`research/sp500_panel.py` with `SAVE = True`) needs the Sharadar key in `.env` and is the user's call.
3. Smoke-test the user path: `.venv/bin/python research/pct_issuance.py`. Ready means exit code `0`. It logs `WARNING src.signals: <date>: N Constituents have no filing one Lookback back` lines, which are expected.

Nothing stays running, so there is no teardown.

## Doctor

```
.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py doctor
```

Read-only. Every line must be `[ok]` and the last line `doctor: healthy`. It checks:

- the interpreter is the project `.venv`;
- `src.signals` imports;
- the parameters it will use;
- the Panel, events and raw snapshots exist;
- the HEAD commit, flagging uncommitted changes in `src/` or `research/`;
- the evidence directory is git-ignored.

Run it first, and again whenever a result looks off.

## Drive

```
.venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run [--checks all|lookahead,survivorship,math,coherence,simulator] [--run-id ID]
    [--panel-as-of YYYY-MM-DD] [--frequency Q|M] [--lookback-months N] [--tolerance-days N] [--max-filing-age-days N] [--include-stale]
```

- Defaults are the parameters in `research/pct_issuance.py`. Flags override them to audit a variant, for example `--lookback-months 6`.
- A full run takes about 30 s and prints one line per check: `[PASS|FAIL|WARN|INFO] <check-id>: <result>`.
- Exit code `1` means at least one FAIL.
- WARN means a human has to judge it. Read the artifact before you call it fine.
- The checks per feature, with what each proves, are in [features/README.md](features/README.md). A claim like "the Signal is free of look-ahead" needs every check in that feature's file, not one convenient check.

## Evidence

Each run writes to `data/verification/pct-shares-issued/<run-id>/`. The default run id is `<YYYYmmdd-HHMMSS>-<short sha>`. An existing run id is refused, never overwritten.

- `summary.md` / `summary.json`: the commit, whether `src/` or `research/` had uncommitted changes, the Panel file and its sha256, the parameters, and every check with its status and metrics.
- `<check-id>.csv`: the offending or reviewed rows for that check.
- `signal.parquet`: the exact Signal that was audited. `independent_trail.parquet` holds the reimplementation, including the latest and comparison filing (`*_filed`, `*_effective`, `*_period_end`, `*_S`) behind every row. Use it to trace any value.
- `run.log` holds library warnings. `M5-pytest.txt` holds the test output.

Proof standards:

- Cite the run id and the check ids in your report.
- A PASS on a dirty tree proves the uncommitted code, so say so.
- A finding about a Company quotes the CSV row and, if it touches a filing, the `independent_trail.parquet` row.
- The directory holds licensed vendor data. Never commit it, and never paste its rows into a GitHub issue or PR. Describe the finding and name the run id instead.

## Cleanup

There are no processes to kill. Keep every run directory that backs a claim. Delete only run directories you created for attempts that crashed, by exact path (`rm -rf data/verification/pct-shares-issued/<your-run-id>`). Never touch `data/processed/` or `data/sharadar/`.

## Isolation

Inputs are only read, and each run writes to its own directory, so concurrent runs are safe. They need different `--run-id`s if you set them by hand. The audit never calls `write_signal` or `write_outputs`.

## Helpers

- `scripts/audit.py`: executable, `doctor` and `run` as shown above. When a check is added, add it to the matching `features/*.md` file.
