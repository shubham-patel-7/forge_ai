"""One error shape for the whole API: {"error": {code, message, details, request_id}}."""

from typing import Any, NoReturn

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | list[Any] | None = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | list[Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def planned(milestone: str) -> NoReturn:
    """Raise the 501 every contract-only route returns until its milestone ships."""
    raise ApiError(
        501,
        "not_implemented",
        f"This endpoint is part of the API contract and is implemented in {milestone}.",
        {"milestone": milestone},
    )


def not_found() -> NoReturn:
    # Same response for "does not exist" and "belongs to someone else" (ADR 0002).
    raise ApiError(404, "not_found", "Resource not found.")


def _render(request: Request, status: int, code: str, message: str, details: Any) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            details=details,
            request_id=getattr(request.state, "request_id", None),
        )
    )
    return JSONResponse(status_code=status, content=body.model_dump())


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _render(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
        ]
        return _render(request, 422, "validation_error", "Request validation failed.", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {
            401: "unauthenticated",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
            429: "rate_limited",
        }
        code = codes.get(exc.status_code, "http_error")
        return _render(request, exc.status_code, code, str(exc.detail), None)


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid access token"},
    403: {"model": ErrorResponse, "description": "Not allowed, for example under 18"},
    404: {"model": ErrorResponse, "description": "Not found, or not owned by the caller"},
    409: {"model": ErrorResponse, "description": "Conflicts with the current state"},
    422: {"model": ErrorResponse, "description": "Validation error, or a safety rule refused it"},
    429: {"model": ErrorResponse, "description": "Too many attempts; see `retry_after_s`"},
    501: {"model": ErrorResponse, "description": "Contract only; implemented in a later milestone"},
}
