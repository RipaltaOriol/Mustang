"""
Reader for the Risk-Free Rate in Kenneth French's Data Library: the daily 1-month T-bill return.
"""

import io
import zipfile
from pathlib import Path

import pandas as pd
import requests

from .base import DataProviderError

FACTORS_DAILY_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"
)
CACHE_FILE = "F-F_Research_Data_Factors_daily.csv"
_TIMEOUT_SECONDS = 60


def risk_free_rate(cache_dir: Path | str, refresh: bool = False, session: requests.Session | None = None) -> pd.Series:
    """
    Return the daily Risk-Free Rate as a decimal return per trading day, indexed by date, downloading
    the factors file only when it is not cached or `refresh` is set.

    Raises:
        DataProviderError: the download failed or the file holds no RF column.
    """
    path = Path(cache_dir) / CACHE_FILE
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_download(session or requests.Session()))
    return parse_risk_free_rate(path.read_text())


def parse_risk_free_rate(text: str) -> pd.Series:
    """
    Return the RF column of a daily Fama-French factors file as decimal returns, indexed by date.

    Raises:
        DataProviderError: the file holds no daily table with an RF column.
    """
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if line.replace(" ", "").startswith(",Mkt-RF")), None)
    if header is None:
        raise DataProviderError("The Fama-French file holds no factors table.")
    columns = [column.strip() for column in lines[header].split(",")]
    if "RF" not in columns:
        raise DataProviderError("The Fama-French factors table holds no RF column.")
    rf = columns.index("RF")
    dates, rates = [], []
    # The daily table ends at the first row whose first field is not a YYYYMMDD date.
    for line in lines[header + 1 :]:
        fields = [field.strip() for field in line.split(",")]
        if len(fields[0]) != 8 or not fields[0].isdigit():
            break
        dates.append(fields[0])
        rates.append(float(fields[rf]) / 100)
    index = pd.DatetimeIndex(pd.to_datetime(dates, format="%Y%m%d"), name="date")
    return pd.Series(rates, index=index, name="risk_free_rate")


def _download(session: requests.Session) -> str:
    try:
        response = session.get(FACTORS_DAILY_URL, timeout=_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as error:
        raise DataProviderError(f"Downloading the Fama-French factors failed: {error}") from error
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return archive.read(archive.namelist()[0]).decode("utf-8", "replace")
