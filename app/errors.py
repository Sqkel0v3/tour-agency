"""Ошибки приложения и единый формат ответа {"error": ..., "detail": ...}."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    status_code = 400
    error = "error"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFound(AppError):
    status_code = 404
    error = "not_found"


class Forbidden(AppError):
    status_code = 403
    error = "forbidden"


class InvalidTransition(AppError):
    status_code = 409
    error = "invalid_transition"


class ConditionFailed(AppError):
    status_code = 422
    error = "condition_failed"


class InvalidData(AppError):
    status_code = 422
    error = "validation_error"


def error_body(error: str, detail: str) -> dict:
    return {"error": error, "detail": detail}


def _format_validation(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()) if p != "body")
        parts.append(f"{loc}: {err.get('msg')}" if loc else err.get("msg", ""))
    return "; ".join(parts)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(error_body(exc.error, exc.detail), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        return JSONResponse(
            error_body("validation_error", _format_validation(exc)), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        codes = {404: "not_found", 405: "method_not_allowed"}
        error = codes.get(exc.status_code, "http_error")
        return JSONResponse(error_body(error, str(exc.detail)), status_code=exc.status_code)
