"""Public error envelopes deliberately exclude exception/input contents.

Domain API errors use the P0-09 C1 envelope (approved 9 Nov 2026, applied in
#21): ``{"error": {"code": ..., "message": ...}}``, code and message only. The
request ID travels in the ``X-Request-ID`` response header, not in the body.
"""

from http import HTTPStatus

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

# Stable codes for plain HTTP errors; anything else is "http_error".
HTTP_CODES = {
    401: "not_authenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    503: "service_unavailable",
}


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
):
    return JSONResponse(
        status_code=status,
        headers={"Cache-Control": "no-store", **(headers or {})},
        content={"error": {"code": code, "message": message}},
    )


class AppError(Exception):
    """A domain error with a stable code and a fixed, non-sensitive message."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


async def app_error(request: Request, error: AppError):
    return error_response(error.status, error.code, error.message, error.headers)


async def http_error(request: Request, error: HTTPException):
    try:
        message = HTTPStatus(error.status_code).phrase
    except ValueError:
        message = "Request failed"
    code = HTTP_CODES.get(error.status_code, "http_error")
    # Preserve protocol headers such as Allow/WWW-Authenticate supplied by the server.
    return error_response(error.status_code, code, message, error.headers)


async def validation_error(request: Request, error: RequestValidationError):
    return error_response(422, "validation_error", "Invalid request.")
