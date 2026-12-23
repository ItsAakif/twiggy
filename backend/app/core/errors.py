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
    # Registered in phase 2: signup and the public eval token endpoint need codes
    # for a taken address and for the per client rate limit.
    "email_taken": 409,
    "rate_limited": 429,
    # Added deliberately in phase 1 review: a malformed or unknown request field is a
    # client error, never a 500, so request validation and filter guards share one code.
    "validation_error": 422,
    # Internal anomalies that used to fall through to the default status. The active
    # cart is a write path guarantee, so failing to create it is a server fault.
    "cart_unavailable": 500,
    # Reference data missing means the service cannot answer yet, not that a client erred.
    "cities_unavailable": 503,
    "internal_error": 500,
    # Registered in phase 5 for the chat stream: one turn per session at a time, and an
    # instance whose assistant did not start answers 503 rather than hanging a stream.
    "turn_in_flight": 409,
    "chat_unavailable": 503,
    # A session id belongs to the caller who created it; another caller gets 404, which
    # neither confirms nor denies that the session exists.
    "session_not_found": 404,
}

DEFAULT_ERROR_HTTP_STATUS = 500


def validation_details(exc: Exception) -> dict[str, Any]:
    """Reduce a validation error to JSON safe fields.

    Why: pydantic puts arbitrary objects (a ValueError, for example) in the error
    context, which cannot be serialized and would turn a 422 into a 500.
    """
    raw = getattr(exc, "errors", lambda: [])()
    errors = [
        {
            "loc": [str(part) for part in item.get("loc", ())],
            "msg": str(item.get("msg", "")),
            "type": str(item.get("type", "")),
        }
        for item in raw
        if isinstance(item, dict)
    ]
    return {"errors": errors}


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


async def request_validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render FastAPI request validation failures in the frozen envelope.

    Why: clients and evals parse one shape only, and a bare {"detail": [...]} body
    would be the single place in the API that breaks that contract.
    """
    return JSONResponse(
        status_code=ERROR_HTTP_STATUS["validation_error"],
        content={
            "error": {
                "code": "validation_error",
                "message": "the request did not match the expected schema",
                "details": validation_details(exc),
            }
        },
    )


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
