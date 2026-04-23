"""WebSocket endpoint for real-time dashboard updates."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ccq.dashboard.auth import get_current_user_ws

router = APIRouter()
logger = logging.getLogger(__name__)

# Connected dashboard clients
_clients: set[WebSocket] = set()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """WebSocket endpoint for live dashboard updates."""
    # Authenticate via query param
    token = websocket.query_params.get("token", "")
    settings = websocket.app.state.settings
    secret = settings.jwt_secret if settings else "ccq-default-secret-change-me"

    if token:
        user = get_current_user_ws(token, secret)
        if not user:
            await websocket.close(code=4001, reason="Invalid token")
            return
    else:
        await websocket.close(code=4001, reason="Token required")
        return

    await websocket.accept()
    _clients.add(websocket)
    try:
        # Send initial state
        portfolio = websocket.app.state.portfolio
        if portfolio:
            snap = portfolio.snapshot()
            await websocket.send_json(
                {
                    "type": "portfolio",
                    "data": {
                        "equity": str(snap.total_equity),
                        "drawdown": str(snap.drawdown_pct),
                        "positions": snap.num_open_positions,
                    },
                }
            )

        # Keep alive and push periodic updates
        while True:
            try:
                # Wait for client messages (pings) or timeout for periodic update
                await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            except TimeoutError:
                # Send periodic portfolio update
                if portfolio:
                    snap = portfolio.snapshot()
                    await websocket.send_json(
                        {
                            "type": "portfolio",
                            "data": {
                                "equity": str(snap.total_equity),
                                "drawdown": str(snap.drawdown_pct),
                                "positions": snap.num_open_positions,
                            },
                        }
                    )
    except WebSocketDisconnect:
        pass
    finally:
        _clients.discard(websocket)


async def broadcast(message: dict) -> None:  # type: ignore[type-arg]
    """Broadcast a message to all connected dashboard clients."""
    dead: set[WebSocket] = set()
    for client in list(_clients):
        try:
            await client.send_json(message)
        except Exception:
            dead.add(client)
    _clients.difference_update(dead)
