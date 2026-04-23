"""FastAPI dashboard application factory."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from ccq.config.settings import Settings
from ccq.engine.event_bus import EventBus
from ccq.engine.portfolio import Portfolio
from ccq.persistence.database import Database


def create_app(
    portfolio: Portfolio | None = None,
    event_bus: EventBus | None = None,
    strategies: list[tuple[str, Any]] | None = None,
    settings: Settings | None = None,
    db: Database | None = None,
) -> FastAPI:
    """Create the FastAPI dashboard application."""
    app = FastAPI(title="CCQ Trading Dashboard", version="0.1.0")

    # Store dependencies in app state
    app.state.portfolio = portfolio
    app.state.event_bus = event_bus
    app.state.strategies = strategies or []
    app.state.settings = settings
    app.state.db = db

    # Register routes
    from ccq.dashboard.routes.accounts import router as accounts_router
    from ccq.dashboard.routes.auth import router as auth_router
    from ccq.dashboard.routes.portfolio import router as portfolio_router
    from ccq.dashboard.routes.strategy import router as strategy_router
    from ccq.dashboard.routes.ws import router as ws_router

    app.include_router(auth_router, prefix="/api")
    app.include_router(portfolio_router, prefix="/api")
    app.include_router(strategy_router, prefix="/api")
    app.include_router(accounts_router, prefix="/api")
    app.include_router(ws_router)

    # Serve static files
    static_dir = Path(__file__).parent / "static"
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app
