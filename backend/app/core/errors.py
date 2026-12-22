import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.envelope import error
from app.core.exceptions import ServiceError

LOCATION_PREFIXES = ("body", "query", "path", "header", "cookie")

logger = logging.getLogger(__name__)


def _respond(payload: dict, status: int) -> JSONResponse:
    return JSONResponse(status_code=status, content=payload)


def field_name(location: tuple) -> str | None:
    # Clients want "email", not pydantic's "body.email".
    parts = [str(part) for part in location]
    if parts and parts[0] in LOCATION_PREFIXES:
        parts = parts[1:]
    return ".".join(parts) or None


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(ServiceError)
    async def _on_service(request: Request, exc: ServiceError) -> JSONResponse:
        return _respond(error(exc.code, exc.message, exc.field), exc.status)

    @app.exception_handler(RequestValidationError)
    async def _on_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        return _respond(
            error(
                "VALIDATION_ERROR", "request failed validation", field_name(first.get("loc", ()))
            ),
            422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _on_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _respond(error("HTTP_ERROR", str(exc.detail), None), exc.status_code)

    @app.exception_handler(Exception)
    async def _on_unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Class name only: a traceback in the body leaks paths and internals.
        logger.error(
            "unhandled error on %s: %s", request.url.path, type(exc).__name__, exc_info=True
        )
        return _respond(error("INTERNAL_ERROR", "an unexpected error occurred", None), 500)
