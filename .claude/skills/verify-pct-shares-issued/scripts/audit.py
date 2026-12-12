#!/usr/bin/env python
"""
Audit the Percentage Shares Issued Signal on the real saved Panel for correctness and bias.

Run from the repo root with the project venv:
    .venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py doctor
    .venv/bin/python .claude/skills/verify-pct-shares-issued/scripts/audit.py run [--checks ...]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import logging
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
RAW_SP500 = ROOT / "data" / "sharadar" / "sp500-10.parquet"
EVIDENCE_ROOT = ROOT / "data" / "verification" / "pct-shares-issued"
RESEARCH_SCRIPT = ROOT / "research" / "pct_issuance.py"
PARAMETER_NAMES = (
    "PANEL_AS_OF",
    "FREQUENCY",
    "LOOKBACK_MONTHS",
    "TOLERANCE_DAYS",
    "MAX_FILING_AGE_DAYS",
    "EXCLUDE_STALE",
)
FEATURES = ("lookahead", "survivorship", "math", "coherence", "simulator")

PASS, FAIL, WARN, INFO = "PASS", "FAIL", "WARN", "INFO"


@dataclass
class Check:
    feature: str
    check_id: str
    status: str
    summary: str
    metrics: dict = field(default_factory=dict)
    artifact: str | None = None


@dataclass
class Context:
    params: dict
    out: Path
    panel: pd.DataFrame
    events: pd.DataFrame
    dates: pd.DatetimeIndex
    constituents: pd.DataFrame
    filings: pd.DataFrame
    signal: pd.DataFrame
    trail: pd.DataFrame | None = None
    checks: list[Check] = field(default_factory=list)

    def add(self, check: Check, offenders: pd.DataFrame | None = None) -> None:
        if offenders is not None and len(offenders):
            path = self.out / f"{check.check_id}.csv"
            offenders.to_csv(path, index=False)
            check.artifact = path.name
        self.checks.append(check)
        print(f"[{check.status:4}] {check.check_id}: {check.summary}", flush=True)


# --------------------------------------------------------------------------- parameters


def research_parameters() -> dict:
    tree = ast.parse(RESEARCH_SCRIPT.read_text())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in PARAMETER_NAMES:
                found[name] = ast.literal_eval(node.value)
    missing = set(PARAMETER_NAMES) - set(found)
    if missing:
        raise SystemExit(f"research/pct_issuance.py no longer defines {sorted(missing)}; update audit.py.")
    return found


def resolve_parameters(args: argparse.Namespace) -> dict:
    params = research_parameters()
    overrides = {
        "PANEL_AS_OF": args.panel_as_of,
        "FREQUENCY": args.frequency,
        "LOOKBACK_MONTHS": args.lookback_months,
        "TOLERANCE_DAYS": args.tolerance_days,
        "MAX_FILING_AGE_DAYS": args.max_filing_age_days,
    }
    params.update({k: v for k, v in overrides.items() if v is not None})
    if args.include_stale:
        params["EXCLUDE_STALE"] = False
    return params


def git(*command: str) -> str:
    result = subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------- doctor


def doctor(args: argparse.Namespace) -> int:
    problems = []

    def line(ok: bool, label: str, detail: str) -> None:
        print(f"[{'ok' if ok else 'XX'}] {label}: {detail}")
        if not ok:
            problems.append(label)

    line(Path(sys.prefix).resolve() == (ROOT / ".venv").resolve(), "interpreter is the project .venv", sys.prefix)
    try:
        import src.signals  # noqa: F401

        line(True, "import src.signals", "ok")
    except Exception as error:  # pragma: no cover - diagnostic
        line(False, "import src.signals", repr(error))
    params = resolve_parameters(args)
    line(True, "parameters (research/pct_issuance.py + flags)", json.dumps(params))
    for name in (f"sp500_panel_{params['PANEL_AS_OF']}.parquet", f"sp500_events_{params['PANEL_AS_OF']}.parquet"):
        path = PROCESSED / name
        line(path.exists(), name, str(path) if path.exists() else "missing: build it with research/sp500_panel.py")
    line(RAW_SP500.exists(), "raw index snapshots", str(RAW_SP500) if RAW_SP500.exists() else "missing")
    dirty = git("status", "--porcelain", "--", "src", "research")
    line(True, "commit", f"{git('rev-parse', '--short', 'HEAD')}{' (src/ or research/ has uncommitted changes)' if dirty else ''}")
    ignored = subprocess.run(["git", "check-ignore", "-q", str(EVIDENCE_ROOT)], cwd=ROOT).returncode == 0
    line(ignored, "evidence dir is git-ignored", str(EVIDENCE_ROOT))
    print("doctor: " + ("healthy" if not problems else f"NOT healthy ({', '.join(problems)})"))
    return 1 if problems else 0


# --------------------------------------------------------------------------- build


def build_context(params: dict, out: Path) -> Context:
    from src.signals import constituents_on, filing_history, pct_shares_issued, rebalance_dates

    as_of = params["PANEL_AS_OF"]
    panel = pd.read_parquet(PROCESSED / f"sp500_panel_{as_of}.parquet")
    events = pd.read_parquet(PROCESSED / f"sp500_events_{as_of}.parquet")
    dates = rebalance_dates(panel["date"], params["FREQUENCY"])
    constituents = constituents_on(panel, dates)
    filings = filing_history(panel)
    signal = pct_shares_issued(constituents, filings, events, **signal_kwargs(params))
    signal.to_parquet(out / "signal.parquet", index=False)
    return Context(params, out, panel, events, dates, constituents, filings, signal)


def signal_kwargs(params: dict) -> dict:
    return {
        "lookback_months": params["LOOKBACK_MONTHS"],
        "tolerance_days": params["TOLERANCE_DAYS"],
        "max_filing_age_days": params["MAX_FILING_AGE_DAYS"],
        "exclude_stale": params["EXCLUDE_STALE"],
    }


# --------------------------------------------------------------------------- independent re-implementation


def independent_trail(ctx: Context) -> pd.DataFrame:
    """
    Recompute every Signal row from the methodology in docs/signals/pct-shares-issued.tex,
    row by row, without the vectorised joins in src/signals.py, and keep the filings used.
    """
    from src.share_classes import SCOPE_BREAKS
    from src.signals import LOOKBACK_EVENT_ACTIONS, LOOKBACK_EVENT_PREFIX

    p = ctx.params
    filings = ctx.filings.assign(S=ctx.filings["share_count"] * ctx.filings["share_factor"])
    by_ticker = {ticker: group for ticker, group in filings.groupby("ticker")}
    wanted = ctx.events["action"].isin(LOOKBACK_EVENT_ACTIONS) | ctx.events["action"].str.startswith(
        LOOKBACK_EVENT_PREFIX
    )
    deal_dates = {t: g["date"].to_numpy() for t, g in ctx.events[wanted].groupby("ticker")}
    tolerance = pd.Timedelta(days=p["TOLERANCE_DAYS"])
    offset = pd.DateOffset(months=p["LOOKBACK_MONTHS"])

    rows = []
    for c in ctx.constituents.itertuples(index=False):
        record = {"date": c.date, "permaticker": c.permaticker, "ticker": c.ticker}
        group = by_ticker.get(c.ticker)
        known = group[group["effective_date"] <= c.date] if group is not None else None
        latest = known.loc[known["effective_date"].idxmax()] if known is not None and len(known) else None
        earlier = None
        if latest is not None:
            target = latest["period_end"] - offset
            near = known.assign(distance=(known["period_end"] - target).abs())
            near = near[near["distance"] <= tolerance].sort_values(["distance", "filed_date"])
            earlier = near.iloc[0] if len(near) else None
        S_f = latest["S"] if latest is not None else np.nan
        S_g = earlier["S"] if earlier is not None else np.nan
        age = (c.date - latest["period_end"]).days if latest is not None else pd.NA
        crosses = False
        if earlier is not None and latest is not None:
            crosses = any(earlier["filed_date"] < b <= latest["filed_date"] for b in SCOPE_BREAKS.get(c.ticker, ()))
        reasons = [
            ("no_share_count", pd.isna(S_f)),
            ("stale", p["EXCLUDE_STALE"] and age is not pd.NA and age > p["MAX_FILING_AGE_DAYS"]),
            ("no_comparison", not (pd.notna(S_g) and S_g > 0)),
            ("scope_break", pd.notna(S_g) and S_g > 0 and crosses),
        ]
        reason = next((name for name, applies in reasons if applies), None)
        flag = False
        if earlier is not None and latest is not None:
            days = deal_dates.get(c.ticker, np.array([], dtype="datetime64[ns]"))
            flag = bool(((days > earlier["filed_date"].to_datetime64()) & (days <= latest["filed_date"].to_datetime64())).any())
        record.update(
            net=np.nan if reason else S_f - S_g,
            pct=np.nan if reason else (S_f - S_g) / S_g,
            age=age,
            reason=reason,
            flag=flag,
            latest_filed=latest["filed_date"] if latest is not None else pd.NaT,
            latest_effective=latest["effective_date"] if latest is not None else pd.NaT,
            latest_period_end=latest["period_end"] if latest is not None else pd.NaT,
            earlier_filed=earlier["filed_date"] if earlier is not None else pd.NaT,
            earlier_effective=earlier["effective_date"] if earlier is not None else pd.NaT,
            earlier_period_end=earlier["period_end"] if earlier is not None else pd.NaT,
            latest_S=S_f,
            earlier_S=S_g,
        )
        rows.append(record)
    trail = pd.DataFrame(rows)
    ranks = trail["pct"].groupby(trail["date"]).rank(method="average")
    counts = trail["pct"].groupby(trail["date"]).transform("count")
    trail["rank"] = np.where(counts > 1, (ranks - 1) / (counts - 1), 0.5)
    trail.loc[trail["pct"].isna(), "rank"] = np.nan
    return trail


def get_trail(ctx: Context) -> pd.DataFrame:
    if ctx.trail is None:
        started = time.time()
        ctx.trail = independent_trail(ctx)
        ctx.trail.to_parquet(ctx.out / "independent_trail.parquet", index=False)
        print(f"       independent recomputation: {len(ctx.trail)} rows in {time.time() - started:.0f}s", flush=True)
    return ctx.trail


# --------------------------------------------------------------------------- lookahead


def check_lookahead(ctx: Context) -> None:
    from src.panel import PanelCheckError, check_panel
    from src.signals import constituents_on, filing_history, pct_shares_issued

    try:
        check_panel(ctx.panel)
        ctx.add(Check("lookahead", "L1-panel-effective-dates", PASS, "check_panel passes: no Share Count is used before its Effective Date."))
    except PanelCheckError as error:
        ctx.add(Check("lookahead", "L1-panel-effective-dates", FAIL, str(error)))

    trail = get_trail(ctx)
    used = trail[trail["latest_filed"].notna()]
    bad = used[
        (used["latest_effective"] > used["date"])
        | (used["latest_filed"] >= used["latest_effective"])
        | (used["earlier_effective"] > used["date"])
        | (used["earlier_filed"] >= used["earlier_effective"])
    ]
    gap = (used["date"] - used["latest_filed"]).dt.days
    ctx.add(
        Check(
            "lookahead",
            "L2-filings-known-on-rebalance-date",
            FAIL if len(bad) else PASS,
            f"{len(bad)} of {len(used)} rows use a filing not yet effective on the Rebalance Date; "
            f"min days from Filing Date to Rebalance Date = {gap.min()}.",
            {"violations": len(bad), "min_days_filed_to_rebalance": int(gap.min()), "median_days": float(gap.median())},
        ),
        bad,
    )

    mismatches, started = [], time.time()
    for day in ctx.dates:
        past = ctx.panel[ctx.panel["date"] <= day]
        replay = pct_shares_issued(
            constituents_on(past, pd.DatetimeIndex([day])),
            filing_history(past),
            ctx.events[ctx.events["date"] <= day],
            **signal_kwargs(ctx.params),
        )
        full = ctx.signal[ctx.signal["date"] == day].reset_index(drop=True)
        if not replay.reset_index(drop=True).equals(full):
            merged = full.merge(replay, on=["date", "permaticker"], how="outer", suffixes=("_full", "_replay"), indicator=True)
            differs = merged["_merge"] != "both"
            for column in ("pct_shares_issued", "pct_shares_issued_rank", "missing_reason", "corporate_event_in_lookback"):
                a, b = merged[f"{column}_full"], merged[f"{column}_replay"]
                differs |= ~((a == b) | (a.isna() & b.isna()))
            mismatches.append(merged[differs])
    offenders = pd.concat(mismatches) if mismatches else None
    ctx.add(
        Check(
            "lookahead",
            "L3-truncation-replay",
            FAIL if mismatches else PASS,
            f"Rebuilt the Signal on each of {len(ctx.dates)} Rebalance Dates from a Panel and events cut at that date; "
            f"{0 if offenders is None else len(offenders)} rows differ from the full-history run ({time.time() - started:.0f}s).",
            {"dates": len(ctx.dates), "differing_rows": 0 if offenders is None else len(offenders)},
        ),
        offenders,
    )

    source = (ROOT / "src" / "signals.py").read_text()
    leaks = [column for column in ("exit_date", "exit_reason", "close_", "market_cap") if column in source]
    ctx.add(
        Check(
            "lookahead",
            "L4-no-outcome-fields-in-signal",
            FAIL if leaks else PASS,
            "src/signals.py reads no Exit, price or market-value fields." if not leaks else f"src/signals.py mentions {leaks}.",
        )
    )


# --------------------------------------------------------------------------- survivorship


def raw_constituents(day: pd.Timestamp, sp500: pd.DataFrame) -> set[str]:
    from src.panel import SECONDARY_TO_PRIMARY

    snapshots = sp500[sp500["action"].isin(("historical", "current"))]
    snap_dates = sorted(snapshots["date"].unique())
    after = [d for d in snap_dates if d >= day]
    anchor = after[0] if after else snap_dates[-1]
    members = set(snapshots.loc[snapshots["date"] == anchor, "ticker"])
    changes = sp500[sp500["action"].isin(("added", "removed"))]
    if anchor >= day:
        between = changes[(changes["date"] > day) & (changes["date"] <= anchor)].sort_values("date", ascending=False)
        for change in between.itertuples():
            if change.action == "added":
                members.discard(change.ticker)
            else:
                members.add(change.ticker)
    else:
        between = changes[(changes["date"] > anchor) & (changes["date"] <= day)].sort_values("date")
        for change in between.itertuples():
            (members.add if change.action == "added" else members.discard)(change.ticker)
    return {SECONDARY_TO_PRIMARY.get(t, t) for t in members}


def check_survivorship(ctx: Context) -> None:
    sp500 = pd.read_parquet(RAW_SP500)
    sp500["date"] = pd.to_datetime(sp500["date"])
    current = {t for t in sp500.loc[sp500["action"] == "current", "ticker"]}

    last_rows = ctx.panel.sort_values("date").groupby("ticker").tail(1).set_index("ticker")
    differences, per_date = [], []
    for day in ctx.dates:
        ours = set(ctx.constituents.loc[ctx.constituents["date"] == day, "ticker"])
        raw = raw_constituents(day, sp500)
        for ticker in sorted(ours - raw):
            differences.append({"date": day, "ticker": ticker, "side": "in Signal, not in raw index list", "explained": ""})
        for ticker in sorted(raw - ours):
            last = last_rows.loc[ticker] if ticker in last_rows.index else None
            exited = last is not None and last["date"] < day and pd.notna(last["exit_reason"])
            why = f"stopped trading {last['date'].date()} ({last['exit_reason']}), not investable on the date" if exited else ""
            differences.append({"date": day, "ticker": ticker, "side": "in raw index list, not in Signal", "explained": why})
        per_date.append({"date": day, "constituents": len(ours), "not_in_todays_index": len(ours - current)})
    diff = pd.DataFrame(differences, columns=["date", "ticker", "side", "explained"])
    unexplained = diff[diff["explained"] == ""]
    ctx.add(
        Check(
            "survivorship",
            "S1-constituents-match-raw-index-history",
            FAIL if len(unexplained) else PASS,
            f"Constituents on {len(ctx.dates)} Rebalance Dates rebuilt from the raw S&P 500 snapshots and changes; "
            f"{len(diff)} ticker-date differences, {len(unexplained)} not explained by an Exit before the date.",
            {"differences": len(diff), "unexplained": len(unexplained)},
        ),
        diff,
    )

    counts = pd.DataFrame(per_date)
    counts.to_csv(ctx.out / "S2-constituents-per-date.csv", index=False)
    out_of_range = counts[(counts["constituents"] < 495) | (counts["constituents"] > 505)]
    early = counts[counts["date"] < counts["date"].max()]
    no_dead = early[early["not_in_todays_index"] == 0]
    ctx.add(
        Check(
            "survivorship",
            "S2-universe-is-point-in-time",
            FAIL if len(out_of_range) or len(no_dead) else PASS,
            f"Constituents per date {counts['constituents'].min()}-{counts['constituents'].max()}; on the first date "
            f"{int(counts['not_in_todays_index'].iloc[0])} are no longer in today's index; "
            f"{len(no_dead)} earlier dates hold only today's members.",
            {"min": int(counts["constituents"].min()), "max": int(counts["constituents"].max())},
            "S2-constituents-per-date.csv",
        )
    )

    joined = ctx.constituents.merge(ctx.signal, on=["date", "permaticker", "ticker"], how="outer", indicator=True)
    lost = joined[joined["_merge"] != "both"]
    ctx.add(
        Check(
            "survivorship",
            "S3-every-constituent-has-a-row",
            FAIL if len(lost) else PASS,
            f"{len(lost)} Constituent-dates have no Signal row or a row with no Constituent.",
        ),
        lost,
    )

    exited = set(ctx.panel.loc[ctx.panel["exit_reason"].notna(), "permaticker"])
    flagged = ctx.signal.assign(later_exits=ctx.signal["permaticker"].isin(exited))
    flagged = flagged[flagged["date"] >= first_full_date(ctx)]
    fraction = flagged.groupby("later_exits")["pct_shares_issued"].apply(lambda s: s.notna().mean())
    reasons = flagged.groupby("later_exits")["missing_reason"].value_counts().rename("rows").reset_index()
    reasons.to_csv(ctx.out / "S4-missingness-by-fate.csv", index=False)
    gap = float(fraction.get(False, np.nan) - fraction.get(True, np.nan))
    ctx.add(
        Check(
            "survivorship",
            "S4-exiters-ranked-like-survivors",
            WARN if gap > 0.05 else PASS,
            f"Share of Constituent-dates ranked (from {first_full_date(ctx).date()}): later-exiting Companies "
            f"{fraction.get(True, np.nan):.3f}, others {fraction.get(False, np.nan):.3f}; gap {gap:+.3f}. "
            f"{flagged.loc[flagged['later_exits'], 'permaticker'].nunique()} later-exiting Companies are in the Signal.",
            {"ranked_share_exiters": float(fraction.get(True, np.nan)), "ranked_share_others": float(fraction.get(False, np.nan))},
            "S4-missingness-by-fate.csv",
        )
    )


def first_full_date(ctx: Context) -> pd.Timestamp:
    coverage = ctx.signal.groupby("date")["pct_shares_issued"].apply(lambda s: s.notna().mean())
    full = coverage[coverage >= 0.9]
    return full.index.min() if len(full) else ctx.dates.max()


# --------------------------------------------------------------------------- math


def check_math(ctx: Context) -> None:
    from src.signals import SignalCheckError, check_signal

    try:
        check_signal(ctx.signal)
        ctx.add(Check("math", "M1-check-signal", PASS, "check_signal passes."))
    except SignalCheckError as error:
        ctx.add(Check("math", "M1-check-signal", FAIL, str(error)))

    trail = get_trail(ctx)
    filings = ctx.filings.assign(S=ctx.filings["share_count"] * ctx.filings["share_factor"])
    by_effective = filings.duplicated(["ticker", "effective_date"], keep=False)
    first = filings.sort_values("filed_date").drop_duplicates(["ticker", "period_end"])[["ticker", "period_end", "filed_date", "S"]]
    used = trail.dropna(subset=["pct"]).merge(
        first.rename(columns={"period_end": "latest_period_end", "filed_date": "first_filed", "S": "first_S"}),
        on=["ticker", "latest_period_end"],
    )
    on_refiling = used[used["latest_filed"] != used["first_filed"]]
    changed = on_refiling[(on_refiling["latest_S"] - on_refiling["first_S"]).abs() > 0]
    refiled_quarters = int(filings.duplicated(["ticker", "period_end"]).sum())
    ctx.add(
        Check(
            "math",
            "M2-first-filing-per-quarter",
            FAIL if by_effective.any() or len(changed) else (WARN if refiled_quarters else PASS),
            f"{by_effective.sum()} filings share a ticker and Effective Date. The Panel holds {refiled_quarters} "
            f"Re-filings (ADR 0001 drops them; 0 means the Panel was built with the current src/panel.py); "
            f"{len(on_refiling)} ranked rows take their latest filing from a Re-filing, {len(changed)} with a "
            "different Company Share Count from the first filing.",
            {"refilings_in_panel": refiled_quarters, "ranked_on_refiling": len(on_refiling), "value_changed": len(changed)},
        ),
        on_refiling if len(on_refiling) else filings[by_effective],
    )

    merged = ctx.signal.merge(trail, on=["date", "permaticker", "ticker"], how="outer", indicator=True)

    def close(a: pd.Series, b: pd.Series) -> pd.Series:
        a, b = a.astype(float), b.astype(float)
        return (a.isna() & b.isna()) | (np.abs(a - b) <= 1e-9 * np.maximum(1.0, np.abs(b)))

    agree = (
        (merged["_merge"] == "both")
        & close(merged["net_shares_issued"], merged["net"])
        & close(merged["pct_shares_issued"], merged["pct"])
        & close(merged["pct_shares_issued_rank"], merged["rank"])
        & close(merged["filing_age_days"].astype("Float64"), merged["age"].astype("Float64"))
        & ((merged["missing_reason"] == merged["reason"]) | (merged["missing_reason"].isna() & merged["reason"].isna()))
        & (merged["corporate_event_in_lookback"] == merged["flag"])
    )
    ctx.add(
        Check(
            "math",
            "M3-independent-recomputation",
            FAIL if (~agree).any() else PASS,
            f"Recomputed {len(trail)} rows from the LaTeX method with a row-by-row implementation; "
            f"{(~agree).sum()} disagree with src/signals.py.",
            {"rows": len(trail), "disagree": int((~agree).sum())},
        ),
        merged[~agree],
    )

    problems = []
    for day, rows in ctx.signal.dropna(subset=["pct_shares_issued"]).groupby("date"):
        ranks, values = rows["pct_shares_issued_rank"], rows["pct_shares_issued"]
        order = rows.sort_values("pct_shares_issued")["pct_shares_issued_rank"]
        if len(rows) > 1 and (abs(ranks.min()) > 1e-12 or abs(ranks.max() - 1) > 1e-12 or abs(ranks.mean() - 0.5) > 1e-9):
            problems.append({"date": day, "problem": f"min {ranks.min()}, max {ranks.max()}, mean {ranks.mean()}"})
        if not order.is_monotonic_increasing:
            problems.append({"date": day, "problem": "rank is not monotone in pct_shares_issued"})
        if (np.sign(rows["net_shares_issued"]) != np.sign(values)).any():
            problems.append({"date": day, "problem": "net_shares_issued and pct_shares_issued differ in sign"})
    ctx.add(
        Check(
            "math",
            "M4-rank-properties",
            FAIL if problems else PASS,
            "Each date's ranks span 0 to 1, average 0.5, rise with the value and share its sign with Net Shares Issued." if not problems else f"{len(problems)} problems.",
        ),
        pd.DataFrame(problems),
    )

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_signals.py", "tests/test_signal_docs.py", "tests/test_share_classes.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    (ctx.out / "M5-pytest.txt").write_text(result.stdout + result.stderr)
    tail = (result.stdout.strip().splitlines() or ["no output"])[-1]
    ctx.add(Check("math", "M5-unit-and-doc-tests", PASS if result.returncode == 0 else FAIL, tail, artifact="M5-pytest.txt"))


# --------------------------------------------------------------------------- coherence


def check_coherence(ctx: Context) -> None:
    from src.share_classes import SCOPE_BREAKS

    s = ctx.signal
    per_date = s.groupby("date").agg(
        constituents=("ticker", "size"),
        ranked=("pct_shares_issued", "count"),
        median=("pct_shares_issued", "median"),
        p05=("pct_shares_issued", lambda v: v.quantile(0.05)),
        p95=("pct_shares_issued", lambda v: v.quantile(0.95)),
        with_event=("corporate_event_in_lookback", "sum"),
    )
    per_date["coverage"] = per_date["ranked"] / per_date["constituents"]
    per_date = per_date.reset_index()
    per_date.to_csv(ctx.out / "C1-distribution-per-date.csv", index=False)
    start = first_full_date(ctx)
    later = per_date[per_date["date"] >= start]
    odd = later[(later["coverage"] < 0.9) | (later["median"].abs() > 0.05)]
    ctx.add(
        Check(
            "coherence",
            "C1-coverage-and-centre",
            WARN if len(odd) else PASS,
            f"First date with >=90% ranked: {start.date()} (earlier dates lack a filing one Lookback back). "
            f"From then, coverage {later['coverage'].min():.3f}-{later['coverage'].max():.3f}, median "
            f"{later['median'].min():+.4f} to {later['median'].max():+.4f}; {len(odd)} dates outside coverage>=0.9, |median|<=5%.",
            {"first_full_date": str(start.date()), "unranked_dates_before": int((per_date["date"] < start).sum())},
            "C1-distribution-per-date.csv",
        )
    )

    extreme = s[s["pct_shares_issued"].abs() >= 0.5].sort_values("pct_shares_issued")
    unflagged = extreme[~extreme["corporate_event_in_lookback"]]
    ctx.add(
        Check(
            "coherence",
            "C2-extremes-explained",
            WARN if len(unflagged) else PASS,
            f"{len(extreme)} rows with |Percentage Shares Issued| >= 50%; {len(unflagged)} carry no Corporate Event flag "
            "and need a human look (spin-off, emergence from bankruptcy, scope change, data error).",
            {"extreme": len(extreme), "unflagged": len(unflagged), "unflagged_companies": int(unflagged["ticker"].nunique())},
        ),
        extreme,
    )

    trail = get_trail(ctx)
    splits = ctx.events[ctx.events["action"] == "split"][["ticker", "date", "value"]]
    window = trail.dropna(subset=["pct"]).merge(splits, on="ticker", suffixes=("", "_split"))
    window = window[(window["date_split"] > window["earlier_period_end"]) & (window["date_split"] <= window["date"])]
    ratio = 1 + window["pct"]
    looks_like_split = ((ratio / window["value"] - 1).abs() < 0.02) | ((ratio * window["value"] - 1).abs() < 0.02)
    looks_like_split &= (window["value"] - 1).abs() > 0.05
    suspects = window[looks_like_split]
    ctx.add(
        Check(
            "coherence",
            "C3-splits-do-not-read-as-issuance",
            FAIL if len(suspects) else PASS,
            f"{window[['date', 'ticker']].drop_duplicates().shape[0]} ranked rows have a stock split inside the Lookback; "
            f"{len(suspects)} show a change equal to the split ratio.",
        ),
        suspects if len(suspects) else None,
    )

    ranks = s.pivot(index="date", columns="permaticker", values="pct_shares_issued_rank")
    persistence = [
        ranks.iloc[i].rank().corr(ranks.iloc[i + 1].rank()) for i in range(len(ranks) - 1)
        if ranks.iloc[i].notna().sum() > 50 and ranks.iloc[i + 1].notna().sum() > 50
    ]
    median_persistence = float(np.median(persistence)) if persistence else float("nan")
    ctx.add(
        Check(
            "coherence",
            "C4-rank-persistence",
            WARN if not persistence or median_persistence < 0.3 else INFO,
            f"Median Spearman correlation of ranks between consecutive Rebalance Dates: {median_persistence:.3f} "
            f"over {len(persistence)} pairs (overlapping Lookbacks should make this high).",
            {"median": median_persistence, "min": float(np.min(persistence)) if persistence else None},
        )
    )

    rows = trail[trail["ticker"].isin(SCOPE_BREAKS) & trail["earlier_filed"].notna()]
    crossing = rows[[any(r.earlier_filed < b <= r.latest_filed for b in SCOPE_BREAKS[r.ticker]) for r in rows.itertuples()]]
    valued = crossing.merge(s, on=["date", "permaticker"])
    leaked = valued[valued["pct_shares_issued"].notna()]
    ctx.add(
        Check(
            "coherence",
            "C5-scope-breaks-unranked",
            FAIL if len(leaked) else PASS,
            f"{len(crossing)} rows compare filings across a scope break (ADR 0002); {len(leaked)} are still ranked.",
        ),
        leaked if len(leaked) else None,
    )


# --------------------------------------------------------------------------- simulator readiness


def check_simulator(ctx: Context) -> None:
    panel = ctx.panel
    ranked = ctx.signal.dropna(subset=["pct_shares_issued"])[["date", "permaticker", "ticker"]]
    prices = panel[["date", "permaticker", "close_split_adjusted", "close_with_dividends"]]
    on_day = ranked.merge(prices, on=["date", "permaticker"], how="left")
    untradeable = on_day[on_day["close_split_adjusted"].isna() | on_day["close_with_dividends"].isna()]
    ctx.add(
        Check(
            "simulator",
            "R1-ranked-companies-have-a-price",
            FAIL if len(untradeable) else PASS,
            f"{len(untradeable)} of {len(ranked)} ranked rows have no close or total-return close on the Rebalance Date.",
        ),
        untradeable,
    )

    last_row = panel.sort_values("date").groupby("permaticker").tail(1)[["permaticker", "date", "exit_date", "exit_reason"]]
    last_row = last_row.rename(columns={"date": "last_price_date"})
    next_date = dict(zip(ctx.dates[:-1], ctx.dates[1:]))
    held = ranked[ranked["date"].isin(next_date)].assign(next_rebalance=lambda f: f["date"].map(next_date))
    held = held.merge(last_row, on="permaticker")
    ends_early = held[held["last_price_date"] < held["next_rebalance"]]
    silent = ends_early[ends_early["exit_reason"].isna()]
    ctx.add(
        Check(
            "simulator",
            "R2-holding-period-prices-or-exit",
            FAIL if len(silent) else PASS,
            f"{len(ends_early)} ranked rows stop trading before the next Rebalance Date; {len(silent)} of them have no Exit "
            "recorded, so a simulator would lose their return silently.",
            {"exits_while_held": len(ends_early), "silent": len(silent)},
        ),
        ends_early,
    )

    exit_rows = panel[panel["exit_date"].notna() | panel["exit_reason"].notna()][["permaticker", "date"]]
    not_last = exit_rows.merge(last_row, on="permaticker")
    not_last = not_last[not_last["date"] != not_last["last_price_date"]]
    ctx.add(
        Check(
            "simulator",
            "R3-exit-only-on-last-row",
            FAIL if len(not_last) else PASS,
            f"{len(exit_rows)} rows carry Exit fields; {len(not_last)} are not the Company's last row.",
        ),
        not_last,
    )

    by_reason = ends_early["exit_reason"].value_counts(dropna=False).to_dict()
    ctx.add(
        Check(
            "simulator",
            "R4-exits-need-a-delisting-return",
            WARN if len(ends_early) else PASS,
            f"Ranked Companies that exit before the next Rebalance Date, by reason: {by_reason}. Prices end at the last "
            "trade; the Panel holds no delisting return, so the simulator must book one (cash at deal terms, or a loss "
            "for bankruptcies).",
            {str(k): int(v) for k, v in by_reason.items()},
        )
    )

    in_index = panel[["date", "permaticker", "in_sp500"]]
    leavers = []
    for day, nxt in next_date.items():
        names = ranked.loc[ranked["date"] == day, "permaticker"]
        window = in_index[(in_index["date"] > day) & (in_index["date"] <= nxt) & in_index["permaticker"].isin(names)]
        gone = window.groupby("permaticker")["in_sp500"].all()
        leavers += [{"date": day, "permaticker": p} for p in gone[~gone].index]
    leavers = pd.DataFrame(leavers)
    ctx.add(
        Check(
            "simulator",
            "R5-index-leavers-mid-period",
            INFO,
            f"{len(leavers)} ranked rows leave the S&P 500 before the next Rebalance Date. Keep holding them to the next "
            "Rebalance Date (or exit); dropping them early would use the removal as information.",
        ),
        leavers,
    )

    trail = get_trail(ctx)
    lag = (trail["date"] - trail["latest_effective"]).dt.days.dropna()
    ctx.add(
        Check(
            "simulator",
            "R6-execution-timing",
            INFO,
            f"Every value uses filings effective on or before the Rebalance Date's open (min {int(lag.min())} days). "
            "Trading at that day's close or later is free of look-ahead; trading before its open is not.",
            {"min_days_effective_to_rebalance": int(lag.min())},
        )
    )


# --------------------------------------------------------------------------- run


def run(args: argparse.Namespace) -> int:
    params = resolve_parameters(args)
    sha = git("rev-parse", "--short", "HEAD")
    run_id = args.run_id or f"{datetime.now():%Y%m%d-%H%M%S}-{sha}"
    out = EVIDENCE_ROOT / run_id
    if out.exists():
        raise SystemExit(f"{out} exists; evidence is never overwritten. Pick another --run-id.")
    out.mkdir(parents=True)
    logging.basicConfig(filename=out / "run.log", level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    print(f"evidence: {out}", flush=True)

    started = time.time()
    ctx = build_context(params, out)
    print(f"       built Signal: {len(ctx.signal)} rows on {len(ctx.dates)} Rebalance Dates", flush=True)
    selected = FEATURES if args.checks == "all" else tuple(args.checks.split(","))
    for feature in selected:
        {"lookahead": check_lookahead, "survivorship": check_survivorship, "math": check_math,
         "coherence": check_coherence, "simulator": check_simulator}[feature](ctx)  # fmt: skip

    panel_path = PROCESSED / f"sp500_panel_{params['PANEL_AS_OF']}.parquet"
    manifest = {
        "run_id": run_id,
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_src_or_research": bool(git("status", "--porcelain", "--", "src", "research")),
        "panel": panel_path.name,
        "panel_sha256": sha256(panel_path),
        "parameters": params,
        "features": list(selected),
        "seconds": round(time.time() - started),
        "checks": [check.__dict__ for check in ctx.checks],
    }
    (out / "summary.json").write_text(json.dumps(manifest, indent=2, default=str))
    lines = [
        f"# Percentage Shares Issued audit {run_id}",
        "",
        f"- Commit `{manifest['commit'][:10]}`{' (uncommitted changes in src/ or research/)' if manifest['uncommitted_src_or_research'] else ''}",
        f"- Panel `{panel_path.name}` sha256 `{manifest['panel_sha256'][:16]}`",
        f"- Parameters `{json.dumps(params)}`",
        "",
        "| Status | Check | Result | Artifact |",
        "|---|---|---|---|",
    ]
    lines += [f"| {c.status} | {c.check_id} | {c.summary.replace('|', '/')} | {c.artifact or ''} |" for c in ctx.checks]
    (out / "summary.md").write_text("\n".join(lines) + "\n")

    failed = [c.check_id for c in ctx.checks if c.status == FAIL]
    warned = [c.check_id for c in ctx.checks if c.status == WARN]
    print(f"\n{len(ctx.checks)} checks, {len(failed)} FAIL, {len(warned)} WARN. Evidence: {out}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "run"):
        command = sub.add_parser(name)
        command.add_argument("--panel-as-of")
        command.add_argument("--frequency")
        command.add_argument("--lookback-months", type=int)
        command.add_argument("--tolerance-days", type=int)
        command.add_argument("--max-filing-age-days", type=int)
        command.add_argument("--include-stale", action="store_true")
        if name == "run":
            command.add_argument("--checks", default="all", help=f"'all' or a comma list of {','.join(FEATURES)}")
            command.add_argument("--run-id")
    args = parser.parse_args()
    return doctor(args) if args.command == "doctor" else run(args)


if __name__ == "__main__":
    sys.exit(main())
