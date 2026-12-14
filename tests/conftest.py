"""Shared fixtures: synthetic daily returns shaped like a real returns file."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

# (ticker, mean daily return, daily volatility): equities, bonds, gold and cash.
ASSETS = [
    ("SPY US Equity", 0.0006, 0.008),
    ("QQQ US Equity", 0.0009, 0.012),
    ("SOXX US Equity", 0.0012, 0.020),
    ("VUG US Equity", 0.0008, 0.011),
    ("XLY US Equity", 0.0007, 0.012),
    ("EEM US Equity", 0.0003, 0.011),
    ("FLIN US Equity", 0.0005, 0.007),
    ("IAU US Equity", 0.0002, 0.008),
    ("LQD US Equity", 0.0002, 0.004),
    ("CEMB US Equity", 0.0002, 0.003),
    ("SHY US Equity", 0.0001, 0.001),
    ("BIL US Equity", 0.0002, 0.0002),
]


def build_returns(n_days: int = 120, seed: int = 7) -> pd.DataFrame:
    """Correlated returns: a common market factor plus noise per asset."""
    rng = np.random.default_rng(seed)
    market = rng.normal(0.0, 1.0, n_days)
    columns = {}
    for ticker, mean, volatility in ASSETS:
        own = rng.normal(0.0, 1.0, n_days)
        columns[ticker] = mean + volatility * (0.6 * market + 0.8 * own)
    dates = pd.bdate_range("2023-05-16", periods=n_days)
    return pd.DataFrame(columns, index=dates)


def to_csv_bytes(returns: pd.DataFrame, sep: str = ",") -> bytes:
    """Serialize like the reference file: empty first header and empty first row."""
    first_row = pd.DataFrame(
        [[np.nan] * returns.shape[1]],
        columns=returns.columns,
        index=[returns.index[0] - pd.offsets.BDay(1)],
    )
    frame = pd.concat([first_row, returns])
    frame.index = frame.index.strftime("%Y-%m-%d")
    return frame.to_csv(sep=sep, index_label="").encode("utf-8")


@pytest.fixture
def returns() -> pd.DataFrame:
    return build_returns()


@pytest.fixture
def csv_bytes(returns: pd.DataFrame) -> bytes:
    return to_csv_bytes(returns)
