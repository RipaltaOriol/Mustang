import inspect
from typing import Any

import pandas as pd
import pytest

from src.signals import (
    LOOKBACK_EVENT_ACTIONS,
    LOOKBACK_EVENT_PREFIX,
    MISSING_REASONS,
    SIGNAL_COLUMNS,
    pct_shares_issued,
    rebalance_dates,
)
from tests.doc_reading import ROOT, build_errors, drift_message, latex_available, misquoted_glossary_terms
from tests.doc_reading import macro_calls as read_macro_calls

DOC = ROOT / "docs" / "signals" / "pct-shares-issued.tex"
DRIFT = drift_message(DOC)
EXAMPLE_YEARS = {"Y1": "2001", "Y2": "2002"}
DATA_INPUTS = {"trading_days", "constituents", "filings", "events"}
EVENT_COLUMNS = ["date", "permaticker", "ticker", "action", "value", "contra_ticker", "contra_name"]


def macro_calls(name, arity):
    return read_macro_calls(DOC, name, arity)


def example_date(text):
    year, rest = text.split("-", 1)
    return pd.Timestamp(f"{EXAMPLE_YEARS[year]}-{rest}")


def example_value(text):
    return None if text == "---" else text


def example_parameter(text):
    return text == "true" if text in ("true", "false") else int(text)


def parameters(function):
    return set(inspect.signature(function).parameters) - DATA_INPUTS


def test_the_parameter_table_lists_each_parameter_of_the_signal():
    documented = [argument for _, argument in macro_calls("param", 2)]

    assert sorted(documented) == sorted(parameters(pct_shares_issued) | parameters(rebalance_dates)), DRIFT


def test_the_terms_quote_the_glossary():
    assert misquoted_glossary_terms(DOC) == [], f"These terms no longer quote GLOSSARY.md: update {DOC.relative_to(ROOT)}."


def test_the_missing_reasons_are_listed_in_priority_order():
    assert tuple(reason for (reason,) in macro_calls("missingreason", 1)) == MISSING_REASONS, DRIFT


def test_the_corporate_event_actions_are_listed():
    documented = {action for (action,) in macro_calls("eventaction", 1)}

    assert documented == set(LOOKBACK_EVENT_ACTIONS) | {f"{LOOKBACK_EVENT_PREFIX}*"}, DRIFT


def test_the_signal_columns_are_listed_in_order():
    assert tuple(column for (column,) in macro_calls("signalcolumn", 1)) == SIGNAL_COLUMNS, DRIFT


def test_the_illustrative_example_matches_the_code():
    (rebalance,) = [example_date(day) for (day,) in macro_calls("exrebalance", 1)]
    parameters: dict[str, Any] = {name: example_parameter(value) for name, value in macro_calls("exparam", 2)}
    filings = pd.DataFrame(
        [
            {
                "ticker": company,
                "period_end": example_date(period_end),
                "filed_date": example_date(filed),
                "effective_date": example_date(effective),
                "share_count": float(shares),
                "share_factor": float(factor),
            }
            for company, period_end, filed, effective, shares, factor in macro_calls("exfiling", 6)
        ]
    )
    events = pd.DataFrame(
        [
            {"date": example_date(day), "permaticker": 0, "ticker": company, "action": action, "value": 1.0,
             "contra_ticker": None, "contra_name": None}
            for company, day, action in macro_calls("exevent", 3)
        ],
        columns=EVENT_COLUMNS,
    )
    expected = macro_calls("exresult", 7)
    constituents = pd.DataFrame(
        {"date": rebalance, "permaticker": range(len(expected)), "ticker": [company for company, *_ in expected]}
    )

    table = pct_shares_issued(constituents, filings, events, scope_breaks={}, **parameters).set_index("ticker")

    for company, net, pct, rank, age, reason, event in expected:
        row = table.loc[company]
        for column, text in [("net_shares_issued", net), ("pct_shares_issued", pct), ("pct_shares_issued_rank", rank)]:
            value = example_value(text)
            assert (pd.isna(row[column]) if value is None else row[column] == pytest.approx(float(value))), (
                f"{company} {column}. {DRIFT}"
            )
        assert row["filing_age_days"] == int(age), f"{company} filing_age_days. {DRIFT}"
        actual_reason = None if pd.isna(row["missing_reason"]) else row["missing_reason"]
        assert actual_reason == example_value(reason), f"{company} missing_reason. {DRIFT}"
        assert bool(row["corporate_event_in_lookback"]) == (event == "yes"), f"{company} event flag. {DRIFT}"


@pytest.mark.skipif(not latex_available(), reason="TeX is not installed")
def test_the_document_builds(tmp_path):
    assert build_errors(DOC, tmp_path) is None
