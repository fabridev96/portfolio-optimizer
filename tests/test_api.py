from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import MAX_FILE_BYTES, app
from tests.conftest import to_csv_bytes

client = TestClient(app)


def post(content: bytes, risk_level="1.0", max_weight="0.15"):
    return client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", content, "text/csv")},
        data={"risk_level": risk_level, "max_weight": max_weight},
    )


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_root_redirects_to_the_docs():
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


def test_returns_the_optimal_portfolio(csv_bytes, returns):
    response = post(csv_bytes)

    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["optimal_portfolio"]
    portfolio = body["optimal_portfolio"]
    assert list(portfolio) == list(returns.columns)
    assert sum(portfolio.values()) == pytest.approx(1.0, abs=1e-5)
    assert max(portfolio.values()) <= 0.15 + 1e-5


def test_accepts_semicolon_separated_files(returns):
    response = post(to_csv_bytes(returns, sep=";"))
    assert response.status_code == 200


def test_rows_with_missing_values_are_ignored(returns):
    with_gap = returns.copy()
    with_gap.iloc[3, 2] = float("nan")
    response = post(to_csv_bytes(with_gap))
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("risk_level", "max_weight"),
    [("0", "0.15"), ("-1", "0.15"), ("abc", "0.15"), ("1.0", "0"), ("1.0", "1.5")],
)
def test_rejects_invalid_parameters(csv_bytes, risk_level, max_weight):
    assert post(csv_bytes, risk_level, max_weight).status_code == 422


def test_requires_the_file():
    response = client.post(
        "/optimize-portfolio", data={"risk_level": "1.0", "max_weight": "0.15"}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"just some text without any table",
        b",AAA,BBB\n2024-01-02,0.01,x\n2024-01-03,0.02,y\n",
        b",AAA,AAA\n2024-01-02,0.01,0.02\n2024-01-03,0.02,0.01\n",
        b",AAA,BBB\n2024-01-02,0.01,0.02\n",
    ],
    ids=["empty", "not-a-table", "text-column", "duplicated-ticker", "one-row"],
)
def test_rejects_files_that_are_not_returns(content):
    response = post(content, max_weight="1.0")
    assert response.status_code == 422
    assert "detail" in response.json()


def test_explains_an_impossible_risk_level(csv_bytes):
    response = post(csv_bytes, risk_level="0.01")
    assert response.status_code == 422
    assert "lowest daily volatility" in response.json()["detail"]


def test_explains_an_impossible_max_weight(csv_bytes):
    response = post(csv_bytes, max_weight="0.05")
    assert response.status_code == 422
    assert "max_weight" in response.json()["detail"]


def test_rejects_files_over_the_size_limit():
    response = post(b"0" * (MAX_FILE_BYTES + 1))
    assert response.status_code == 413
