"""Authentication utilities — password hashing, JWT tokens, FastAPI dependencies."""

from __future__ import annotations

import time
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request

from ccq.persistence.repositories import UserRepository


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against a bcrypt hash."""
    return bcrypt.checkpw(password.encode(), hashed.encode())


def create_token(user_id: int, username: str, secret: str, expires_hours: int = 24) -> str:
    """Create a JWT token."""
    payload = {
        "sub": str(user_id),
        "username": username,
        "exp": int(time.time()) + expires_hours * 3600,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_token(token: str, secret: str) -> dict[str, Any]:
    """Decode and validate a JWT token."""
    try:
        return jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token") from None


async def get_current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency — extract and validate user from Authorization header."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = auth_header[7:]
    settings = request.app.state.settings
    secret = settings.jwt_secret if settings else "ccq-default-secret-change-me"
    payload = decode_token(token, secret)
    user_id = int(payload["sub"])

    # Verify user still exists
    db = request.app.state.db
    if db:
        user_repo = UserRepository(db)
        user = await user_repo.get_by_id(user_id)
        if not user:
            raise HTTPException(status_code=401, detail="User not found")

    return {"id": user_id, "username": payload["username"]}


def get_current_user_ws(token_str: str, secret: str) -> dict[str, Any] | None:
    """Validate a JWT token for WebSocket connections (from query param)."""
    try:
        payload = jwt.decode(token_str, secret, algorithms=["HS256"])
        return {"id": int(payload["sub"]), "username": payload["username"]}
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


# Re-export for convenient Depends usage
CurrentUser = Depends(get_current_user)
