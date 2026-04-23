"""Strategy API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ccq.dashboard.auth import get_current_user

router = APIRouter(tags=["strategy"])


@router.get("/strategies")
async def get_strategies(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> list[dict]:
    """Get list of active strategies and their status."""
    strategies = request.app.state.strategies or []
    return [
        {
            "name": name,
            "version": getattr(s, "version", "1.0.0"),
            "pairs": list(s.pairs),
            "market": str(s.market),
        }
        for name, s in strategies
    ]


@router.get("/system/status")
async def get_system_status(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> dict:
    """Get overall system status."""
    settings = request.app.state.settings
    portfolio = request.app.state.portfolio
    strategies = request.app.state.strategies or []

    return {
        "mode": settings.app.mode if settings else "unknown",
        "active_strategies": len(strategies),
        "portfolio_initialized": portfolio is not None,
        "num_positions": len(portfolio.positions) if portfolio else 0,
    }
