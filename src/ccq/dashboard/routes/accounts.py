"""API account CRUD routes."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ccq.dashboard.auth import get_current_user
from ccq.persistence.repositories import ApiAccountRepository

router = APIRouter(prefix="/accounts", tags=["accounts"])
logger = logging.getLogger(__name__)


class AccountCreate(BaseModel):
    account_name: str = Field(min_length=1, max_length=64)
    api_key: str = Field(min_length=1)
    secret_key: str = Field(min_length=1)
    passphrase: str = Field(min_length=1)


class AccountUpdate(BaseModel):
    account_name: str = Field(min_length=1, max_length=64)
    api_key: str = Field(min_length=1)
    secret_key: str = Field(min_length=1)
    passphrase: str = Field(min_length=1)


def _get_repo(request: Request) -> ApiAccountRepository:
    db = request.app.state.db
    if db is None:
        raise HTTPException(status_code=503, detail="Database not available")
    return ApiAccountRepository(db)


@router.get("")
async def list_accounts(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    """List all API accounts for the current user."""
    repo = _get_repo(request)
    accounts = await repo.list_by_user(user["id"])
    return [
        {
            "id": a["id"],
            "account_name": a["account_name"],
            "api_key": a["api_key"],
            "secret_key": a["secret_key"],
            "passphrase": a["passphrase"],
            "is_active": bool(a["is_active"]),
            "created_at": a["created_at"],
        }
        for a in accounts
    ]


@router.post("")
async def create_account(
    body: AccountCreate, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Add a new API account."""
    repo = _get_repo(request)
    try:
        account_id = await repo.create(user["id"], body.account_name, body.api_key, body.secret_key, body.passphrase)
    except Exception as exc:
        if "UNIQUE" in str(exc):
            raise HTTPException(status_code=409, detail="Account name already exists") from None
        raise
    return {"id": account_id, "account_name": body.account_name}


@router.put("/{account_id}")
async def update_account(
    account_id: int, body: AccountUpdate, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Update an existing API account."""
    repo = _get_repo(request)
    ok = await repo.update(account_id, user["id"], body.account_name, body.api_key, body.secret_key, body.passphrase)
    if not ok:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"id": account_id, "account_name": body.account_name}


@router.delete("/{account_id}")
async def delete_account(
    account_id: int, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, str]:
    """Delete an API account."""
    repo = _get_repo(request)
    ok = await repo.delete(account_id, user["id"])
    if not ok:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"status": "deleted"}


@router.post("/{account_id}/activate")
async def activate_account(
    account_id: int, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Set an account as the active one."""
    repo = _get_repo(request)
    ok = await repo.set_active(account_id, user["id"])
    if not ok:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"id": account_id, "is_active": True}


async def _make_client(account: dict, request: Request) -> Any:
    """Create a temporary OKXRestClient with short timeout for dashboard queries."""
    from ccq.exchange.okx_auth import OKXAuth
    from ccq.exchange.okx_rest import OKXRestClient

    settings = request.app.state.settings
    base_url = settings.exchange.base_url if settings else "https://www.okx.com"
    simulated = settings.exchange.simulated if settings else False
    auth = OKXAuth(account["api_key"], account["secret_key"], account["passphrase"])
    client = OKXRestClient(base_url=base_url, auth=auth, simulated=simulated)
    # Pre-init session with short timeout for ad-hoc dashboard queries
    client._session = aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=10),
    )
    return client


@router.get("/{account_id}/balance")
async def get_account_balance(
    account_id: int, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Fetch live balances from OKX using the account credentials."""
    repo = _get_repo(request)
    account = await repo.get_by_id(account_id, user["id"])
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    client = await _make_client(account, request)
    try:
        balances = await asyncio.wait_for(client.get_balances(), timeout=15)
        return {
            "account_id": account_id,
            "account_name": account["account_name"],
            "balances": {k: str(v) for k, v in balances.items()},
        }
    except Exception as exc:
        msg = "Connection timeout" if isinstance(exc, TimeoutError) else str(exc)
        logger.warning("Failed to fetch balance for account %d: %s", account_id, msg)
        return {
            "account_id": account_id,
            "account_name": account["account_name"],
            "balances": {},
            "error": msg,
        }
    finally:
        await client.close()


@router.get("/{account_id}/positions")
async def get_account_positions(
    account_id: int, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Fetch live positions from OKX using the account credentials."""
    repo = _get_repo(request)
    account = await repo.get_by_id(account_id, user["id"])
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    client = await _make_client(account, request)
    try:
        all_pos = await asyncio.wait_for(client.get_positions(), timeout=15)
        return {
            "account_id": account_id,
            "account_name": account["account_name"],
            "positions": [
                {
                    "pair": p.pair,
                    "market": p.market,
                    "side": p.side,
                    "avg_entry": str(p.avg_entry),
                    "qty": str(p.qty),
                    "unrealized_pnl": str(p.unrealized_pnl),
                    "leverage": str(p.leverage),
                }
                for p in all_pos
            ],
        }
    except Exception as exc:
        msg = "Connection timeout" if isinstance(exc, TimeoutError) else str(exc)
        logger.warning("Failed to fetch positions for account %d: %s", account_id, msg)
        return {
            "account_id": account_id,
            "account_name": account["account_name"],
            "positions": [],
            "error": msg,
        }
    finally:
        await client.close()


@router.get("/{account_id}/info")
async def get_account_info(
    account_id: int, request: Request, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Fetch balances and positions in one call."""
    repo = _get_repo(request)
    account = await repo.get_by_id(account_id, user["id"])
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    client = await _make_client(account, request)
    result: dict[str, Any] = {
        "account_id": account_id,
        "account_name": account["account_name"],
        "balances": {},
        "positions": [],
    }
    try:
        balances = await asyncio.wait_for(client.get_balances(), timeout=15)
        result["balances"] = {k: str(v) for k, v in balances.items()}
    except Exception as exc:
        result["balance_error"] = "Connection timeout" if isinstance(exc, TimeoutError) else str(exc)

    try:
        all_pos = await asyncio.wait_for(client.get_positions(), timeout=15)
        result["positions"] = [
            {
                "pair": p.pair,
                "market": p.market,
                "side": p.side,
                "avg_entry": str(p.avg_entry),
                "qty": str(p.qty),
                "unrealized_pnl": str(p.unrealized_pnl),
                "leverage": str(p.leverage),
            }
            for p in all_pos
        ]
    except Exception as exc:
        result["position_error"] = "Connection timeout" if isinstance(exc, TimeoutError) else str(exc)

    await client.close()
    return result
