"""Read and validate the CSV of daily returns."""

from __future__ import annotations

import io

import numpy as np
import pandas as pd

MIN_OBSERVATIONS = 2


class InvalidReturnsError(ValueError):
    """The uploaded file cannot be used as a table of daily returns."""


def parse_returns_csv(content: bytes) -> pd.DataFrame:
    """Parse a CSV with dates in the first column and one ticker per column.

    Rows without any value are dropped (the first row of a returns file is
    often empty), and so are rows where some ticker is missing, so that every
    asset is measured over the same dates.
    """
    if not content.strip():
        raise InvalidReturnsError("The file is empty.")

    try:
        # sep=None detects commas, semicolons or tabs. The header is read as a
        # normal row (header=None) because pandas would silently rename
        # duplicated tickers.
        raw = pd.read_csv(
            io.BytesIO(content),
            header=None,
            index_col=0,
            sep=None,
            engine="python",
            encoding="utf-8-sig",
            dtype=str,
        )
    except Exception as exc:
        raise InvalidReturnsError("The file is not a valid CSV.") from exc

    if raw.shape[1] == 0 or len(raw) < 2:
        raise InvalidReturnsError(
            "The CSV needs a header with the tickers and a date column "
            "followed by one column of returns per ticker."
        )

    tickers = [str(ticker).strip() for ticker in raw.iloc[0]]
    duplicated = sorted({t for t in tickers if tickers.count(t) > 1})
    if duplicated:
        raise InvalidReturnsError(f"Duplicated tickers in the header: {duplicated}.")

    values = raw.iloc[1:]
    values.columns = tickers
    returns = values.apply(pd.to_numeric, errors="coerce")

    without_numbers = [c for c in returns.columns if returns[c].isna().all()]
    if without_numbers:
        raise InvalidReturnsError(
            f"These tickers have no numeric returns: {without_numbers}."
        )
    if not np.isfinite(returns.fillna(0.0).to_numpy()).all():
        raise InvalidReturnsError("The CSV contains infinite values.")

    returns = returns.dropna(axis=0, how="any")
    if len(returns) < MIN_OBSERVATIONS:
        raise InvalidReturnsError(
            f"At least {MIN_OBSERVATIONS} dates with returns for every ticker "
            "are required."
        )
    return returns
