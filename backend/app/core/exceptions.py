"""Application exception hierarchy and FastAPI exception handlers."""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


class AgentHubError(Exception):
    """Base exception for domain and infrastructure errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "AGENTHUB_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class AuthenticationError(AgentHubError):
    """Raised when credentials or tokens are invalid."""

    def __init__(self, message: str = "Authentication failed.") -> None:
        super().__init__(
            message,
            code="AUTHENTICATION_ERROR",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


class AuthorizationError(AgentHubError):
    """Raised when the caller lacks permission for an action."""

    def __init__(self, message: str = "Insufficient permissions.") -> None:
        super().__init__(
            message,
            code="AUTHORIZATION_ERROR",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConflictError(AgentHubError):
    """Raised on duplicate or conflicting resource state."""

    def __init__(self, message: str = "Resource conflict.") -> None:
        super().__init__(
            message,
            code="CONFLICT_ERROR",
            status_code=status.HTTP_409_CONFLICT,
        )


class ServiceUnavailableError(AgentHubError):
    """Raised when a required backing service is unavailable."""

    def __init__(self, message: str = "Backing service unavailable.") -> None:
        super().__init__(
            message,
            code="SERVICE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class AIProviderError(AgentHubError):
    """Raised when an upstream Cloud AI provider call fails."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int = status.HTTP_502_BAD_GATEWAY,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            message,
            code="AI_PROVIDER_ERROR",
            status_code=status_code,
            details={"provider": provider, "retryable": retryable},
        )


def _error_payload(request: Request, code: str, message: str, details: dict | list | None = None) -> dict:
    request_id = getattr(request.state, "request_id", None)
    payload: dict = {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        }
    }
    if details:
        payload["error"]["details"] = details
    return payload


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standardized JSON exception handlers to the FastAPI instance."""

    @app.exception_handler(AgentHubError)
    async def handle_agenthub_error(request: Request, exc: AgentHubError) -> JSONResponse:
        logger.warning("Domain error [%s]: %s", exc.code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_payload(
                request,
                "VALIDATION_ERROR",
                "Request validation failed.",
                details=exc.errors(),
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(request, "HTTP_ERROR", str(exc.detail)),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception while serving %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(request, "INTERNAL_ERROR", "An unexpected internal error occurred."),
        )
