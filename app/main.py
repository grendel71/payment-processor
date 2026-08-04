"""FastAPI application factory and lifespan."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.budgets import router as budgets_router
from app.api.close import router as close_router
from app.api.forecasts import router as forecasts_router
from app.api.health import router as health_router
from app.api.payments import router as payments_router
from app.api.reconcile import router as reconcile_router
from app.api.transactions import router as transactions_router
from app.api.variance import router as variance_router
from app.logging import configure_logging, RequestIDMiddleware

DEFAULT_MAX_BODY_BYTES = 1_048_576  # 1 MB


def _max_body_bytes() -> int | None:
    """Return max request body size in bytes, or None if unset/disabled."""
    val = os.getenv("MAX_REQUEST_BODY_SIZE")
    if val is None:
        return DEFAULT_MAX_BODY_BYTES
    try:
        parsed = int(val)
    except ValueError:
        return DEFAULT_MAX_BODY_BYTES
    if parsed <= 0:
        return None
    return parsed


class MaxBodySizeMiddleware(BaseHTTPMiddleware):
    """Reject requests whose Content-Length exceeds a configurable limit."""

    def __init__(self, app, max_bytes: int | None = None) -> None:
        super().__init__(app)
        self._max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        if self._max_bytes is not None:
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    length = int(content_length)
                except ValueError:
                    length = 0
                if length > self._max_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request body too large"},
                    )
        return await call_next(request)
from app.services.exceptions import (
    AccountNotFoundError,
    BudgetNotFoundError,
    BudgetPeriodInvalidError,
    CloseRunNotFoundError,
    DuplicateBudgetError,
    ForecastNotFoundError,
    IdempotencyConflictError,
    InsufficientHistoryError,
    InvalidStateTransitionError,
    PaymentNotFoundError,
    ReconcileToleranceError,
    TransactionNotFoundError,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema is owned by Alembic. Production runs `alembic upgrade head`
    # out-of-band (init container / deploy step). Tests do the same in the
    # session-scoped `engine` fixture in tests/conftest.py.
    yield


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="Payment Processor",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(MaxBodySizeMiddleware, max_bytes=_max_body_bytes())
    app.add_middleware(RequestIDMiddleware)
    app.include_router(health_router)
    app.include_router(payments_router)
    app.include_router(reconcile_router)
    app.include_router(transactions_router)
    app.include_router(budgets_router)
    app.include_router(variance_router)
    app.include_router(close_router)
    app.include_router(forecasts_router)
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")

    @app.exception_handler(PaymentNotFoundError)
    async def _not_found(_: Request, exc: PaymentNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(IdempotencyConflictError)
    async def _conflict(_: Request, exc: IdempotencyConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(InvalidStateTransitionError)
    async def _invalid_transition(
        _: Request, exc: InvalidStateTransitionError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(TransactionNotFoundError)
    async def _transaction_not_found(
        _: Request, exc: TransactionNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(AccountNotFoundError)
    async def _account_not_found(_: Request, exc: AccountNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(BudgetNotFoundError)
    async def _budget_not_found(_: Request, exc: BudgetNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(BudgetPeriodInvalidError)
    async def _budget_period_invalid(
        _: Request, exc: BudgetPeriodInvalidError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(DuplicateBudgetError)
    async def _duplicate_budget(_: Request, exc: DuplicateBudgetError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ReconcileToleranceError)
    async def _reconcile_tolerance(
        _: Request, exc: ReconcileToleranceError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(CloseRunNotFoundError)
    async def _close_run_not_found(
        _: Request, exc: CloseRunNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InsufficientHistoryError)
    async def _insufficient_history(
        _: Request, exc: InsufficientHistoryError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(ForecastNotFoundError)
    async def _forecast_not_found(
        _: Request, exc: ForecastNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    return app


app = create_app()
