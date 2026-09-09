from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from payflux.analytics import router as analytics_router
from payflux.api_keys import router as api_key_router
from payflux.auth import router as auth_router
from payflux.body_limit import BodyLimit
from payflux.checkout import router as checkout_router
from payflux.config import settings
from payflux.consumption import router as consumption_router
from payflux.dashboard import router as dashboard_router
from payflux.db import engine
from payflux.developer import router as developer_router
from payflux.devices import router as device_router
from payflux.matching import router as matching_router
from payflux.orders import router as order_router
from payflux.organizations import router as organization_router
from payflux.payments import router as payment_router
from payflux.receivers import router as receiver_router
from payflux.recovery import router as recovery_router
from payflux.transactions import router as transaction_router
from payflux.webhooks import router as webhook_router

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(title="Trinol Payment", version="0.1.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(analytics_router)
app.include_router(dashboard_router)
app.include_router(api_key_router)
app.include_router(recovery_router)
app.include_router(organization_router)
app.include_router(receiver_router)
app.include_router(order_router)
app.include_router(payment_router)
app.include_router(checkout_router)
app.include_router(device_router)
app.include_router(transaction_router)
app.include_router(consumption_router)
app.include_router(developer_router)
app.include_router(matching_router)
app.include_router(webhook_router)
app.add_middleware(BodyLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


def error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request.state.request_id,
                "details": {},
            }
        },
    )


@app.middleware("http")
async def request_context(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
    except Exception:
        # Do not log exception text: driver exceptions can include SQL parameters and secrets.
        log.error("request_failed", request_id=request.state.request_id)
        response = error(request, 500, "INTERNAL_ERROR", "An unexpected error occurred")
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return error(request, exc.status_code, str(exc.detail), "Request could not be completed")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Pydantic errors contain the original input; never echo passwords or raw messages.
    return error(request, 422, "VALIDATION_ERROR", "Invalid request input")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(request: Request) -> Response:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return error(request, 503, "NOT_READY", "Database unavailable")
    return JSONResponse({"status": "ready"})
