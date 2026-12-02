import io
import zipfile

import pandas as pd
import pytest
import requests

from src.providers import DataProviderError, risk_free_rate
from src.providers.fama_french import CACHE_FILE, FACTORS_DAILY_URL, parse_risk_free_rate

FACTORS = """This file was created by using the 202609 CRSP database.
The Tbill return is the simple daily rate that, over the number of trading days

,Mkt-RF,SMB,HML,RF
20210104,   -1.41,    0.62,    0.36,    0.00
20210105,    0.86,    1.20,    0.37,    0.01

Copyright 2026 Eugene F. Fama and Kenneth R. French
"""


class FakeResponse:
    def __init__(self, status, content=b""):
        self.status_code = status
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.urls = []

    def get(self, url, timeout):
        self.urls.append(url)
        return self.response


def zipped(text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("F-F_Research_Data_Factors_daily.csv", text)
    return buffer.getvalue()


def test_the_rf_column_is_read_as_decimal_daily_returns():
    rates = parse_risk_free_rate(FACTORS)

    expected = pd.Series([0.0, 0.0001], index=pd.DatetimeIndex(["2021-01-04", "2021-01-05"], name="date"))
    pd.testing.assert_series_equal(rates, expected, check_names=False)
    assert rates.name == "risk_free_rate"


def test_a_file_without_a_factors_table_is_refused():
    with pytest.raises(DataProviderError, match="no factors table"):
        parse_risk_free_rate("Copyright only\n")


def test_the_file_is_downloaded_once_then_read_from_the_cache(tmp_path):
    session = FakeSession(FakeResponse(200, zipped(FACTORS)))

    first = risk_free_rate(tmp_path, session=session)
    second = risk_free_rate(tmp_path, session=session)

    assert session.urls == [FACTORS_DAILY_URL]
    assert (tmp_path / CACHE_FILE).exists()
    pd.testing.assert_series_equal(first, second)


def test_refresh_downloads_again(tmp_path):
    session = FakeSession(FakeResponse(200, zipped(FACTORS)))
    risk_free_rate(tmp_path, session=session)
    risk_free_rate(tmp_path, refresh=True, session=session)

    assert session.urls == [FACTORS_DAILY_URL, FACTORS_DAILY_URL]


def test_a_failed_download_raises_and_caches_nothing(tmp_path):
    with pytest.raises(DataProviderError, match="Fama-French"):
        risk_free_rate(tmp_path, session=FakeSession(FakeResponse(503)))

    assert not (tmp_path / CACHE_FILE).exists()
