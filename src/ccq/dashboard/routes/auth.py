"""Authentication API routes — register, login, me."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ccq.dashboard.auth import (
    create_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ccq.persistence.repositories import UserRepository

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=128)


class AuthResponse(BaseModel):
    token: str
    username: str


def _get_user_repo(request: Request) -> UserRepository:
    db = request.app.state.db
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")
    return UserRepository(db)


def _get_jwt_secret(request: Request) -> str:
    settings = request.app.state.settings
    return settings.jwt_secret if settings else "ccq-default-secret-change-me"


@router.post("/register", response_model=AuthResponse)
async def register(body: AuthRequest, request: Request) -> dict[str, Any]:
    """Register a new user."""
    repo = _get_user_repo(request)
    secret = _get_jwt_secret(request)

    existing = await repo.get_by_username(body.username)
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists")

    pw_hash = hash_password(body.password)
    user_id = await repo.create(body.username, pw_hash)
    token = create_token(user_id, body.username, secret)
    return {"token": token, "username": body.username}


@router.post("/login", response_model=AuthResponse)
async def login(body: AuthRequest, request: Request) -> dict[str, Any]:
    """Login with username and password."""
    repo = _get_user_repo(request)
    secret = _get_jwt_secret(request)

    user = await repo.get_by_username(body.username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = create_token(user["id"], user["username"], secret)
    return {"token": token, "username": user["username"]}


@router.get("/me")
async def get_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Get current user info."""
    return {"id": user["id"], "username": user["username"]}
