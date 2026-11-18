"""Application errors. Each carries an HTTP status, a stable machine-readable code, and a safe message."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for errors that map to a JSON error response."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"


class ValidationFailed(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "PAYLOAD_TOO_LARGE"


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "UNSUPPORTED_FILE_TYPE"


class UnauthenticatedError(AppError):
    status_code = 401
    code = "UNAUTHENTICATED"


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"


class NotConfiguredError(AppError):
    status_code = 501
    code = "NOT_CONFIGURED"


class StorageError(AppError):
    status_code = 503
    code = "STORAGE_UNAVAILABLE"


def error_payload(error: AppError) -> dict[str, Any]:
    """Build the standard error envelope: {"error": {"code", "message", "details"?}}."""
    body: dict[str, Any] = {"code": error.code, "message": error.message}
    if error.details:
        body["details"] = error.details
    return {"error": body}