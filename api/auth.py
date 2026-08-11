"""Authentication middleware and route dependencies."""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from open_notebook.auth_service import AuthUser, auth_enabled, authenticate_token


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def current_user(request: Request) -> AuthUser:
    user = getattr(request.state, "current_user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def optional_current_user(request: Request) -> AuthUser | None:
    return getattr(request.state, "current_user", None)


def require_record_owner(record: object, user: AuthUser | None) -> None:
    """Return not-found across tenant boundaries to avoid ID disclosure."""
    if user is None:
        return
    owner = getattr(record, "owner", None)
    if str(owner) != user.id:
        raise HTTPException(status_code=404, detail="Record not found")


def admin_user(request: Request) -> AuthUser:
    user = current_user(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


class AccountAuthMiddleware(BaseHTTPMiddleware):
    """Validate revocable user sessions while preserving no-auth local mode."""

    def __init__(
        self, app: ASGIApp, excluded_paths: Optional[list[str]] = None
    ) -> None:
        super().__init__(app)
        self.excluded_paths = excluded_paths or []

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method == "OPTIONS" or request.url.path in self.excluded_paths:
            return await call_next(request)
        if not await auth_enabled():
            request.state.current_user = None
            return await call_next(request)
        token = bearer_token(request)
        user = await authenticate_token(token) if token else None
        if not user:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or expired session"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        request.state.current_user = user
        return await call_next(request)
