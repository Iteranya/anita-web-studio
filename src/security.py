# src/security.py
"""
CSRF protection: minimal signed double-submit.

- The server stores a signed token in a readable `csrftoken` cookie.
- Mutating requests must echo that exact cookie value back in `X-CSRFToken`.
- Validation checks both header==cookie (constant-time) and signature + age.

No library needed: itsdangerous (already a dependency) does the signing.
"""

import hmac
import os
import secrets

from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

CSRF_COOKIE_NAME = "csrftoken"
CSRF_HEADER_NAME = "X-CSRFToken"
CSRF_MAX_AGE = 8 * 60 * 60  # 8 hours, in seconds

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def is_production() -> bool:
    """Whether cookies should be HTTPS-only."""
    return os.getenv("APP_ENV", "dev").lower() in ("prod", "production")


def _serializer() -> URLSafeTimedSerializer:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET environment variable not set")
    return URLSafeTimedSerializer(secret, salt="anita-csrf-token")


def _signature_valid(signed_token: str) -> bool:
    try:
        _serializer().loads(signed_token, max_age=CSRF_MAX_AGE)
        return True
    except (BadSignature, SignatureExpired):
        return False


def issue_csrf_cookie(request: Request, response: Response) -> None:
    """Set a fresh csrftoken cookie when the request lacks a valid one."""
    existing = request.cookies.get(CSRF_COOKIE_NAME)
    if existing and _signature_valid(existing):
        return

    token = secrets.token_urlsafe(32)
    signed = _serializer().dumps(token)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=signed,
        max_age=CSRF_MAX_AGE,
        path="/",
        httponly=False,  # the frontend must be able to read it to echo it in X-CSRFToken
        secure=is_production(),
        samesite="lax",
    )


async def csrf_protect_dependency(request: Request, response: Response) -> None:
    """
    Router-level dependency.

    - Safe methods: make sure the client has a csrf cookie (issues one if missing).
    - Unsafe methods: require X-CSRFToken to match the signed csrftoken cookie.
    """
    if request.method.upper() in SAFE_METHODS:
        issue_csrf_cookie(request, response)
        return

    cookie = request.cookies.get(CSRF_COOKIE_NAME)
    header = request.headers.get(CSRF_HEADER_NAME)

    if not cookie or not header:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing.",
        )

    if not hmac.compare_digest(cookie, header) or not _signature_valid(cookie):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token invalid or expired.",
        )
