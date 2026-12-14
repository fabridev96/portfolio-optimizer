"""Portfolio optimization: maximum expected return under a volatility budget.

Markowitz mean-variance model, long-only:

    maximize    mu' w                      (expected daily return)
    subject to  sqrt(w' Sigma w) <= risk   (daily volatility budget)
                sum(w) == 1                (fully invested)
                0 <= w_i <= max_weight     (no shorts, concentration cap)

The problem is convex (linear objective, second-order cone constraint), so the
solver returns the global optimum or proves that no portfolio is feasible.
"""

from __future__ import annotations

import cvxpy as cp
import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

# risk_level is a percentage: 1.0 means 1 % of daily volatility.
PERCENT = 100.0
WEIGHT_DECIMALS = 4
TOLERANCE = 1e-6
SOLVED = {cp.OPTIMAL, cp.OPTIMAL_INACCURATE}


class OptimizationError(ValueError):
    """The inputs are well formed, but no portfolio satisfies the constraints."""


def estimate_inputs(returns: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Return expected daily returns and the covariance matrix of the assets.

    Expected returns are the sample means. The covariance keeps the sample
    volatility of each asset and shrinks only the correlations (Ledoit-Wolf):
    with few dates per asset the sample correlations are noisy and the
    optimizer would exploit that noise.

    Shrinking the covariance directly would pull every variance towards the
    average one, which makes a cash-like ETF look several times riskier than
    it is when the universe mixes cash, bonds and equities.
    """
    values = returns.to_numpy()
    expected_returns = values.mean(axis=0)
    volatilities = values.std(axis=0, ddof=1)

    # A constant series has zero volatility: leave it as zeros, do not divide.
    scale = np.where(volatilities > 0, volatilities, 1.0)
    standardized = (values - expected_returns) / scale
    shrunk = LedoitWolf(assume_centered=True).fit(standardized).covariance_
    diagonal = np.sqrt(np.diag(shrunk))
    diagonal = np.where(diagonal > 0, diagonal, 1.0)
    correlation = shrunk / np.outer(diagonal, diagonal)

    covariance = correlation * np.outer(volatilities, volatilities)
    return expected_returns, covariance


def _volatility_factor(covariance: np.ndarray) -> np.ndarray:
    """Return L with covariance == L @ L.T, so that ||L.T @ w|| is the volatility."""
    try:
        return np.linalg.cholesky(covariance)
    except np.linalg.LinAlgError:
        # Constant or perfectly collinear series: add a negligible ridge.
        ridge = 1e-10 * max(float(np.trace(covariance)), 1e-12)
        return np.linalg.cholesky(covariance + ridge * np.eye(len(covariance)))


def optimize_portfolio(
    returns: pd.DataFrame, risk_level: float, max_weight: float
) -> dict[str, float]:
    """Return the weights that maximize expected return within the risk budget.

    Args:
        returns: daily returns, one column per ticker, one row per date.
        risk_level: maximum daily volatility of the portfolio, in percent.
        max_weight: maximum weight of a single asset, between 0 and 1.

    Raises:
        OptimizationError: if the constraints cannot be satisfied together.
    """
    tickers = list(returns.columns)
    n_assets = len(tickers)

    if max_weight * n_assets < 1 - TOLERANCE:
        raise OptimizationError(
            f"max_weight={max_weight} is too low for {n_assets} assets: "
            f"the weights cannot add up to 1. Use at least {1 / n_assets:.4f}."
        )

    expected_returns, covariance = estimate_inputs(returns)
    factor = _volatility_factor(covariance)
    max_volatility = risk_level / PERCENT

    weights = cp.Variable(n_assets)
    volatility = cp.norm(factor.T @ weights, 2)
    constraints = [cp.sum(weights) == 1, weights >= 0, weights <= max_weight]

    # Step 1: find the lowest volatility reachable, to give a useful error
    # when the requested risk budget is impossible.
    lowest_risk = cp.Problem(cp.Minimize(volatility), constraints)
    lowest_risk.solve()
    if lowest_risk.status not in SOLVED:
        raise OptimizationError("The optimizer could not find a feasible portfolio.")
    min_volatility = float(lowest_risk.value)
    if min_volatility > max_volatility * (1 + TOLERANCE):
        raise OptimizationError(
            f"risk_level={risk_level} is too low: with max_weight={max_weight} the "
            f"lowest daily volatility achievable is {min_volatility * PERCENT:.4f} %."
        )

    # Step 2: among the portfolios inside the budget, take the highest return.
    best_return = cp.Problem(
        cp.Maximize(expected_returns @ weights),
        [*constraints, volatility <= max_volatility],
    )
    best_return.solve()
    if best_return.status in SOLVED:
        solution = weights.value
    else:
        # The budget is so close to the minimum that the solver cannot improve
        # on it within tolerance: the minimum-volatility portfolio is the answer.
        lowest_risk.solve()
        solution = weights.value

    return _clean_weights(tickers, solution, max_weight)


def _clean_weights(
    tickers: list[str], solution: np.ndarray, max_weight: float
) -> dict[str, float]:
    """Remove solver noise (tiny negatives, 0.149999 instead of 0.15) and round."""
    cleaned = np.clip(solution, 0.0, max_weight)
    cleaned = np.round(cleaned / cleaned.sum(), WEIGHT_DECIMALS)

    # Rounding can leave the total slightly off 1. Put the difference on the
    # asset with the most room, so that every constraint still holds.
    residual = round(1.0 - float(cleaned.sum()), WEIGHT_DECIMALS)
    if residual:
        room = max_weight - cleaned if residual > 0 else cleaned
        cleaned[int(np.argmax(room))] += residual

    return {
        ticker: round(float(weight), WEIGHT_DECIMALS)
        for ticker, weight in zip(tickers, cleaned, strict=True)
    }
