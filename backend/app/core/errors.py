"""Application errors with a stable machine readable code and HTTP status.

Why: guardrail refusals must be predictable for the MCP client and the frontend,
so each documented code maps to one status and one JSON envelope.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

# Canonical error codes and their HTTP statuses (architecture plan section 3.4).
ERROR_HTTP_STATUS: dict[str, int] = {
    "allergen_violation": 422,
    "diet_violation": 422,
    "restaurant_closed": 409,
    "cart_restaurant_conflict": 409,
    "cart_empty": 409,
    "confirmation_required": 422,
    "confirmation_not_found": 404,
    "confirmation_expired": 410,
    "confirmation_consumed": 409,
    "confirmation_cart_mismatch": 409,
    "budget_confirmation_required": 409,
    "unknown_dish": 404,
    "unknown_restaurant": 404,
    "order_not_found": 404,
    "order_not_cancellable": 409,
    "invalid_quantity": 422,
    "identity_invalid": 401,
}

DEFAULT_ERROR_HTTP_STATUS = 500


class AppError(Exception):
    """Base application error. Prefer the canonical code over a custom status."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        http_status: int | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details: dict[str, Any] = dict(details or {})
        self.http_status = (
            http_status
            if http_status is not None
            else ERROR_HTTP_STATUS.get(code, DEFAULT_ERROR_HTTP_STATUS)
        )
        super().__init__(message)


class GuardrailViolation(AppError):
    """A hard constraint refused the write; always raised from guardrail code."""


async def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render an AppError as the frozen error envelope."""
    error = exc if isinstance(exc, AppError) else AppError("internal_error", "Unexpected error")
    return JSONResponse(
        status_code=error.http_status,
        content={
            "error": {
                "code": error.code,
                "message": error.message,
                "details": error.details,
            }
        },
    )
