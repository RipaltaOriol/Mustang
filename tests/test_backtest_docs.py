from dataclasses import MISSING, fields

import pandas as pd
import pytest

from src.backtest import EXIT, MISSING_RETURN, NOT_BOUGHT, BacktestConfig, run_backtest
from src.backtest.inputs import MARKET_COLUMNS, SCORE_COLUMNS
from tests.doc_reading import ROOT, build_errors, drift_message, latex_available, macro_calls, misquoted_glossary_terms

DOC = ROOT / "docs" / "backtest" / "backtest.tex"
DRIFT = drift_message(DOC)
NO_ROW = "---"


def calls(name, arity):
    return macro_calls(DOC, name, arity)


def example_parameter(text):
    for parse in (int, float):
        try:
            return parse(text)
        except ValueError:
            pass
    return text


def example_inputs():
    parameters = {name: example_parameter(value) for name, value in calls("exparam", 2)}
    scores = pd.DataFrame(
        [{"date": None, "permaticker": company, "score": float(score)} for company, score in calls("exscore", 2)]
    )
    exits = dict(calls("exexit", 2))
    grid = calls("exreturn", 5)
    companies = ["A", "B", "C", "D"]
    rows = []
    for company, column in zip(companies, range(1, 5)):
        listed = [(pd.Timestamp(day[0]), day[column]) for day in grid if day[column] != NO_ROW]
        for day, value in listed:
            rows.append(
                {
                    "date": day,
                    "permaticker": company,
                    "total_return": float(value),
                    "market_cap": 100.0,
                    "exit_reason": exits.get(company) if day == listed[-1][0] else None,
                }
            )
    market = pd.DataFrame(rows)
    scores["date"] = market["date"].min()
    return scores, market, BacktestConfig(**parameters)


def test_the_parameter_table_lists_each_config_field_and_its_default():
    documented = {field: default for _, field, default, _ in calls("param", 4)}
    defaults = {field.name: field.default for field in fields(BacktestConfig)}

    assert documented.keys() == defaults.keys(), DRIFT
    for field, default in defaults.items():
        if documented[field] == "none":
            assert default is MISSING, f"{field} default. {DRIFT}"
        else:
            assert example_parameter(documented[field]) == default, f"{field} default. {DRIFT}"


def test_the_terms_quote_the_glossary():
    assert misquoted_glossary_terms(DOC) == [], f"These terms no longer quote GLOSSARY.md: update {DOC.relative_to(ROOT)}."


def test_the_input_columns_are_listed_in_order():
    documented = calls("inputcolumn", 2)

    assert tuple(column for table, column in documented if table == "scores") == SCORE_COLUMNS, DRIFT
    assert tuple(column for table, column in documented if table == "market") == MARKET_COLUMNS, DRIFT


def test_the_output_columns_are_listed_in_order():
    scores, market, config = example_inputs()
    result = run_backtest(scores, market, config)
    documented = calls("outputcolumn", 2)

    for table in ("daily", "holdings", "trades", "events"):
        actual = tuple(getattr(result, table).columns)
        assert tuple(column for name, column in documented if name == table) == actual, f"{table} columns. {DRIFT}"


def test_the_summary_columns_are_listed_in_order():
    scores, market, config = example_inputs()
    benchmark = pd.Series(0.0, index=market["date"].unique())
    summary = run_backtest(scores, market, config, benchmark=benchmark).summary

    assert tuple(column for column, in calls("metric", 1)) == tuple(summary.columns), DRIFT


def test_the_event_kinds_are_listed():
    assert {kind for kind, in calls("eventkind", 1)} == {EXIT, MISSING_RETURN, NOT_BOUGHT}, DRIFT


def test_the_illustrative_example_matches_the_code():
    scores, market, config = example_inputs()
    result = run_backtest(scores, market, config)
    daily = result.daily.set_index(["portfolio", "date"])
    expected = calls("exvalue", 4)

    assert len(daily) == len(expected), f"Example daily rows. {DRIFT}"
    for portfolio, day, gross, net in expected:
        row = daily.loc[(portfolio, pd.Timestamp(day))]
        assert row["value_gross"] == pytest.approx(float(gross), abs=0.005), f"{portfolio} {day} gross. {DRIFT}"
        assert row["value_net"] == pytest.approx(float(net), abs=0.005), f"{portfolio} {day} net. {DRIFT}"

    events = [(e.portfolio, str(e.date.date()), e.permaticker, e.event) for e in result.events.itertuples()]
    expected_events = calls("exevent", 6)
    assert events == [event[:4] for event in expected_events], f"Example events. {DRIFT}"
    for e, (*_, before, after) in zip(result.events.itertuples(), expected_events):
        assert (e.value_before, e.value_after) == pytest.approx((float(before), float(after))), f"Example events. {DRIFT}"


@pytest.mark.skipif(not latex_available(), reason="TeX is not installed")
def test_the_document_builds(tmp_path):
    assert build_errors(DOC, tmp_path) is None
