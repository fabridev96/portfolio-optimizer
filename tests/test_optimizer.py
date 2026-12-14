from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.optimizer import OptimizationError, estimate_inputs, optimize_portfolio

TOLERANCE = 1e-5


def portfolio_stats(returns: pd.DataFrame, portfolio: dict[str, float]):
    """Expected return and volatility (in %) with the same estimates as the app."""
    expected_returns, covariance = estimate_inputs(returns)
    weights = np.array([portfolio[ticker] for ticker in returns.columns])
    volatility = float(np.sqrt(weights @ covariance @ weights)) * 100
    return float(expected_returns @ weights), volatility


def test_weights_respect_every_constraint(returns):
    portfolio = optimize_portfolio(returns, risk_level=0.3, max_weight=0.15)

    assert list(portfolio) == list(returns.columns)
    assert sum(portfolio.values()) == pytest.approx(1.0, abs=TOLERANCE)
    assert all(0.0 <= weight <= 0.15 + TOLERANCE for weight in portfolio.values())

    _, volatility = portfolio_stats(returns, portfolio)
    assert volatility <= 0.3 + 1e-3


def test_more_risk_budget_never_lowers_expected_return(returns):
    previous = -np.inf
    for risk_level in (0.27, 0.3, 0.32, 0.5, 5.0):
        portfolio = optimize_portfolio(returns, risk_level, max_weight=0.15)
        expected_return, _ = portfolio_stats(returns, portfolio)
        assert expected_return >= previous - 1e-7
        previous = expected_return


def test_binding_budget_uses_all_the_risk_allowed(returns):
    # Without a budget the best portfolio has 0.33 % of volatility, so a
    # budget of 0.3 % must be used up completely.
    portfolio = optimize_portfolio(returns, risk_level=0.3, max_weight=0.15)
    _, volatility = portfolio_stats(returns, portfolio)
    assert volatility == pytest.approx(0.3, abs=1e-3)


def test_loose_budget_picks_the_assets_with_highest_return(returns):
    portfolio = optimize_portfolio(returns, risk_level=50.0, max_weight=0.25)

    best_four = returns.mean().sort_values(ascending=False).index[:4]
    for ticker in best_four:
        assert portfolio[ticker] == pytest.approx(0.25, abs=1e-4)


def test_single_asset_gets_the_whole_portfolio(returns):
    one_asset = returns[["SPY US Equity"]]
    portfolio = optimize_portfolio(one_asset, risk_level=5.0, max_weight=1.0)
    assert portfolio == {"SPY US Equity": 1.0}


def test_max_weight_too_low_to_be_fully_invested(returns):
    with pytest.raises(OptimizationError, match="max_weight"):
        optimize_portfolio(returns, risk_level=1.0, max_weight=0.05)


def test_risk_level_below_the_minimum_reports_that_minimum(returns):
    with pytest.raises(OptimizationError, match="lowest daily volatility"):
        optimize_portfolio(returns, risk_level=0.01, max_weight=0.15)


def test_constant_series_do_not_break_the_solver(returns):
    flat = returns.copy()
    flat["CASH"] = 0.0
    portfolio = optimize_portfolio(flat, risk_level=0.5, max_weight=0.2)
    assert sum(portfolio.values()) == pytest.approx(1.0, abs=TOLERANCE)
