"""Consistent, user-friendly error responses."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def not_found(what: str = "Item") -> AppError:
    return AppError(404, "not_found", f"{what} not found.")


def forbidden(message: str = "You don't have access to this.") -> AppError:
    return AppError(403, "forbidden", message)


def bad_request(message: str, code: str = "bad_request") -> AppError:
    return AppError(400, code, message)


def _body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"error": err}


def _friendly_validation_message(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Some details are missing or invalid."
    first = errors[0]
    loc = [str(p) for p in first.get("loc", []) if p not in ("body", "query", "path", "form")]
    msg = str(first.get("msg", "is invalid")).removeprefix("Value error, ")
    if first.get("type") == "value_error":
        # Our own validators already phrase complete, user-facing sentences.
        return msg[:1].upper() + msg[1:]
    if not loc or loc[-1].isdigit() and len(loc) == 1:
        return msg[:1].upper() + msg[1:]
    field = (loc[-2] if loc[-1].isdigit() and len(loc) > 1 else loc[-1]).replace("_", " ")
    return f"{field.capitalize()}: {msg}"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": [str(p) for p in e.get("loc", [])], "msg": e.get("msg")} for e in exc.errors()
        ]
        return JSONResponse(
            _body("invalid_input", _friendly_validation_message(exc), details), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(_body("http_error", message), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error on %s %s", request.method, getattr(request.scope.get("route"), "path", "unknown"))
        return JSONResponse(
            _body("server_error", "Something went wrong. Please try again."), status_code=500
        )
