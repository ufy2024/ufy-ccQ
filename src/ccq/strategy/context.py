"""StrategyContext — the sandboxed environment strategies operate within."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

import pandas as pd

from ccq.core.models import Candle, Position, Tick
from ccq.data.feed import DataFeed
from ccq.engine.portfolio import Portfolio
from ccq.persistence.repositories import StrategyStateRepository

logger = logging.getLogger(__name__)


class StrategyContext:
    """Read-only window into the trading system for a specific strategy.

    Provides:
    - Recent candle data (lookback window)
    - Current price/tick data
    - Portfolio state (positions, balances)
    - Persistent key-value store for strategy state
    - Strategy parameters from configuration
    """

    def __init__(
        self,
        strategy_name: str,
        params: dict[str, Any],
        data_feed: DataFeed,
        portfolio: Portfolio,
        state_repo: StrategyStateRepository | None = None,
    ) -> None:
        self._name = strategy_name
        self._params = dict(params)
        self._feed = data_feed
        self._portfolio = portfolio
        self._state_repo = state_repo
        self._state_cache: dict[str, str] = {}
        self.log = logging.getLogger(f"ccq.strategy.{strategy_name}")

    @property
    def params(self) -> dict[str, Any]:
        return self._params

    def candles(self, pair: str, interval: str = "1m") -> list[Candle]:
        """Get the rolling candle window (most recent N bars)."""
        return self._feed.get_candles(pair, interval)

    def candles_df(self, pair: str, interval: str = "1m") -> pd.DataFrame:
        """Get candles as a pandas DataFrame with float columns."""
        candles = self.candles(pair, interval)
        if not candles:
            return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
        return pd.DataFrame(
            [
                {
                    "ts": c.ts,
                    "open": float(c.open),
                    "high": float(c.high),
                    "low": float(c.low),
                    "close": float(c.close),
                    "volume": float(c.volume),
                }
                for c in candles
            ]
        )

    def current_price(self, pair: str) -> Decimal | None:
        """Get the latest mid-price for a pair."""
        tick = self._feed.get_latest_tick(pair)
        if tick:
            return tick.mid
        # Fallback to last candle close
        candles = self.candles(pair)
        if candles:
            return candles[-1].close
        return None

    def current_tick(self, pair: str) -> Tick | None:
        """Get the latest tick."""
        return self._feed.get_latest_tick(pair)

    def position(self, pair: str, market: str = "spot") -> Position | None:
        """Get current position for a pair."""
        return self._portfolio.get_position(pair, market)

    def balance(self, asset: str) -> Decimal:
        """Get available balance for an asset."""
        return self._portfolio.balances.get(asset, Decimal("0"))

    def equity(self) -> Decimal:
        """Get total portfolio equity."""
        return self._portfolio.total_equity()

    def positions(self) -> list[Position]:
        """Get all open positions."""
        return self._portfolio.positions

    # --- Persistent state ---

    async def get_state(self, key: str) -> str | None:
        """Get a persistent state value."""
        if key in self._state_cache:
            return self._state_cache[key]
        if self._state_repo:
            val = await self._state_repo.get(self._name, key)
            if val is not None:
                self._state_cache[key] = val
            return val
        return None

    async def set_state(self, key: str, value: str) -> None:
        """Set a persistent state value."""
        self._state_cache[key] = value
        if self._state_repo:
            await self._state_repo.set(self._name, key, value)

    async def load_state(self) -> None:
        """Load all state for this strategy from DB."""
        if self._state_repo:
            self._state_cache = await self._state_repo.get_all(self._name)
