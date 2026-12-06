"""Admin authentication utilities for Morning Drive."""

import secrets
from typing import Optional

from fastapi import Request

from src.config import get_settings


settings = get_settings()

# Simple session storage (in production, use proper session management)
_admin_sessions: set[str] = set()


def verify_admin_password(password: str) -> bool:
    """Verify the admin password."""
    return password == settings.admin_password


def generate_session_token() -> str:
    """Generate a simple session token."""
    return secrets.token_urlsafe(32)


def get_session_token(request: Request) -> Optional[str]:
    """Get session token from cookie."""
    return request.cookies.get("admin_session")


def is_authenticated(request: Request) -> bool:
    """Check if the request is authenticated."""
    token = get_session_token(request)
    return token is not None and token in _admin_sessions


def add_session(token: str) -> None:
    """Add a session token."""
    _admin_sessions.add(token)


def remove_session(token: str) -> None:
    """Remove a session token."""
    _admin_sessions.discard(token)

