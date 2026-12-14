"""REST API for the portfolio optimizer."""

from __future__ import annotations

from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app.optimizer import OptimizationError, optimize_portfolio
from app.parsing import InvalidReturnsError, parse_returns_csv

# AWS Lambda accepts requests of up to 6 MB, base64-encoded: 4 MB fits.
MAX_FILE_BYTES = 4 * 1024 * 1024

app = FastAPI(
    title="Portfolio Optimizer",
    version="1.0.0",
    description=(
        "Estimates the portfolio with the highest expected return for a maximum "
        "level of daily volatility (Markowitz mean-variance, long-only)."
    ),
)


class PortfolioResponse(BaseModel):
    optimal_portfolio: dict[str, float]


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """Send whoever opens the service in a browser to the interactive docs."""
    return RedirectResponse(url="/docs")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# A plain `def` endpoint runs in a worker thread, so the CPU-bound
# optimization does not block the event loop.
@app.post("/optimize-portfolio")
def optimize(
    file: Annotated[UploadFile, File(description="CSV of daily returns.")],
    risk_level: Annotated[
        float,
        Form(gt=0, allow_inf_nan=False, description="Max daily volatility, in %."),
    ],
    max_weight: Annotated[
        float,
        Form(gt=0, le=1, allow_inf_nan=False, description="Max weight per asset."),
    ],
) -> PortfolioResponse:
    content = file.file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 4 MB.")

    try:
        returns = parse_returns_csv(content)
        portfolio = optimize_portfolio(returns, risk_level, max_weight)
    except (InvalidReturnsError, OptimizationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return PortfolioResponse(optimal_portfolio=portfolio)
