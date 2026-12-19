"""Domain exceptions and FastAPI exception handlers."""

from __future__ import annotations

from typing import Dict, Optional

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger("fintrix.exceptions")


class FintrixError(Exception):
    """Base domain exception for the FINTRIX backend."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "bad_request",
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.headers = headers


class AuthenticationError(FintrixError):
    """Raised when login credentials or bearer tokens are invalid."""

    def __init__(self, message: str = "Authentication required.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )


class AuthorizationError(FintrixError):
    """Raised when an authenticated agent lacks role permission for an operation."""

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="forbidden",
        )


class ResourceNotFoundError(FintrixError):
    """Raised when a resource does not exist or is not owned by the authenticated agent."""

    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="not_found",
        )


class IdempotencyConflictError(FintrixError):
    """Raised when a request_id is reused with conflicting payload values."""

    def __init__(
        self,
        message: str = "The request_id was already used with different task parameters.",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            code="idempotency_conflict",
        )


class ValidationDomainError(FintrixError):
    """Raised for domain validation errors such as invalid dates, request IDs, or audio."""

    def __init__(self, message: str, code: str = "validation_error") -> None:
        super().__init__(message=message, status_code=422, code=code)


class VoiceConsentError(FintrixError):
    """Raised when required server-side voice recording or third-party ASR consent is missing."""

    def __init__(
        self,
        message: str = "Voice recording and third-party speech recognition consent could not be verified.",
        code: str = "voice_consent_required",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code=code,
        )


class PayloadTooLargeError(FintrixError):
    """Raised when an upload or payload exceeds the configured size boundary."""

    def __init__(self, message: str = "Request payload exceeds maximum allowed size.") -> None:
        super().__init__(
            message=message,
            status_code=413,
            code="payload_too_large",
        )


class UnsupportedMediaError(FintrixError):
    """Raised when uploaded audio uses an unsupported format or MIME type."""

    def __init__(
        self,
        message: str = "Unsupported audio format.",
        code: str = "unsupported_audio_format",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            code=code,
        )


class BadGatewayError(FintrixError):
    """Raised when an upstream provider fails authentication or returns malformed data."""

    def __init__(self, message: str, code: str = "bad_gateway") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            code=code,
        )


class ServiceUnavailableError(FintrixError):
    """Raised when a required external service is disabled, rate-limited, or unavailable."""

    def __init__(
        self,
        message: str,
        code: str = "service_unavailable",
        retry_after: Optional[int] = None,
    ) -> None:
        headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
            headers=headers,
        )


class GatewayTimeoutError(FintrixError):
    """Raised when an upstream provider call times out."""

    def __init__(
        self,
        message: str = "Upstream provider request timed out.",
        code: str = "provider_timeout",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            code=code,
        )


class RateLimitError(FintrixError):
    """Raised when a caller exceeds endpoint rate limits."""

    def __init__(self, retry_after: int = 60) -> None:
        super().__init__(
            message="Too many requests. Please retry shortly.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="rate_limit_exceeded",
            headers={"Retry-After": str(retry_after)},
        )


class M4IntegrationError(FintrixError):
    """Raised when M4 database module violates the required integration contract."""

    def __init__(
        self,
        message: str = "Database integration contract error.",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="database_integration_error",
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Register clean JSON error handlers that never leak stack traces or secrets."""

    @app.exception_handler(FintrixError)
    async def handle_fintrix_error(_request: Request, exc: FintrixError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []))
            errors.append({"field": loc, "message": err.get("msg", "Invalid value")})
        return JSONResponse(
            status_code=422,
            content={"detail": "Request validation failed.", "code": "validation_error", "errors": errors},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": "http_error"},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled backend error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred.", "code": "internal_error"},
        )
