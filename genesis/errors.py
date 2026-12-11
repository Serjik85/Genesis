"""Add machine-readable guidance while preserving legacy detail responses."""

from fastapi import HTTPException
from fastapi.responses import JSONResponse


class DomainError(HTTPException):
    def __init__(self, status, code, message, *, hint=None, context=None, headers=None):
        super().__init__(status, message, headers=headers)
        self.code, self.hint, self.context = code, hint, context or {}


def fail(http_status, code, message, hint=None, **context):
    raise DomainError(http_status, code, message, hint=hint, context=context)


def error_response(exc):
    defaults = {
        404: (
            "not_found",
            "Check the resource ID and your permissions; discover resources before using them.",
        ),
        409: (
            "conflict",
            "Read current state/version. Reuse an idempotency key only for the identical command.",
        ),
        422: (
            "invalid_request",
            "Compare arguments with the operation schema and inspect current surroundings.",
        ),
        429: ("rate_or_capacity_limit", "Respect Retry-After and check available quotas."),
    }
    code, hint = defaults.get(
        exc.status_code, ("request_rejected", "Check status, scopes and current server capabilities.")
    )
    return JSONResponse(
        {
            "detail": exc.detail,
            "error": {
                "code": getattr(exc, "code", code),
                "message": exc.detail,
                "hint": getattr(exc, "hint", None) or hint,
                "context": getattr(exc, "context", {}),
                "retryable": exc.status_code in (429, 503),
            },
        },
        exc.status_code,
        headers=exc.headers,
    )
