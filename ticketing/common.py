"""Shared helpers for the REST services: error responses and UTC timestamps."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """An error returned as `{"error": {"code": ..., "message": ..., **extra}}`."""

    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra


def error_body(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, **extra}}


def create_service_app(title: str) -> FastAPI:
    """A FastAPI app that exposes only the routes registered on it.

    The interactive docs and OpenAPI routes are turned off so each service
    serves exactly the endpoints in the design.
    """
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=error_body(exc.code, exc.message, **exc.extra))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Handlers parse their own inputs, so this is a safety net that keeps the
        # documented error shape instead of FastAPI's default 422 body.
        return JSONResponse(status_code=400, content=error_body("BAD_REQUEST", "The request is invalid."))

    return app


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


def to_iso(dt: datetime) -> str:
    """Format a datetime as a UTC timestamp such as 2026-11-20T08:00:00Z."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)
