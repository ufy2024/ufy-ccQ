"""Portfolio API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ccq.dashboard.auth import get_current_user

router = APIRouter(tags=["portfolio"])


@router.get("/portfolio")
async def get_portfolio(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> dict:
    """Get portfolio overview: balances, equity, P&L."""
    portfolio = request.app.state.portfolio
    if portfolio is None:
        return {"error": "Portfolio not initialized"}

    snap = portfolio.snapshot()
    return {
        "total_equity": str(snap.total_equity),
        "unrealized_pnl": str(snap.unrealized_pnl),
        "realized_pnl_day": str(snap.realized_pnl_day),
        "drawdown_pct": str(snap.drawdown_pct),
        "num_open_positions": snap.num_open_positions,
        "balances": {k: str(v) for k, v in portfolio.balances.items()},
    }


@router.get("/positions")
async def get_positions(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> list[dict]:
    """Get all open positions."""
    portfolio = request.app.state.portfolio
    if portfolio is None:
        return []

    return [
        {
            "pair": p.pair,
            "market": p.market,
            "side": p.side,
            "avg_entry": str(p.avg_entry),
            "qty": str(p.qty),
            "unrealized_pnl": str(p.unrealized_pnl),
            "leverage": str(p.leverage),
            "notional": str(p.notional),
        }
        for p in portfolio.positions
    ]


@router.get("/equity-curve")
async def get_equity_curve(request: Request, user: dict[str, Any] = Depends(get_current_user)) -> list[dict]:
    """Get equity curve data for charting."""
    portfolio = request.app.state.portfolio
    if portfolio is None:
        return []

    return [
        {
            "ts": snap.ts,
            "equity": str(snap.total_equity),
            "drawdown": str(snap.drawdown_pct),
        }
        for snap in portfolio._equity_history[-1000:]
    ]
