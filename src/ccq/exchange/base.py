"""Abstract ExchangeClient interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from ccq.core.models import Candle, Order, Position, Tick


class ExchangeClient(ABC):
    """Exchange-agnostic async trading client interface.

    Both the live OKX client and the backtest simulated exchange
    implement this interface, ensuring strategy code works identically
    in both modes.
    """

    @abstractmethod
    async def get_ticker(self, pair: str, market: str) -> Tick:
        """Get current best bid/ask and last price."""

    @abstractmethod
    async def get_candles(
        self, pair: str, interval: str, market: str, limit: int = 100
    ) -> list[Candle]:
        """Get recent candles."""

    @abstractmethod
    async def place_order(
        self,
        pair: str,
        market: str,
        side: str,
        order_type: str,
        qty: Decimal,
        price: Decimal | None = None,
    ) -> Order:
        """Place a new order. Returns the created Order."""

    @abstractmethod
    async def cancel_order(self, order_id: str, pair: str, market: str) -> bool:
        """Cancel an order. Returns True if successful."""

    @abstractmethod
    async def get_balances(self) -> dict[str, Decimal]:
        """Get account balances keyed by asset symbol."""

    @abstractmethod
    async def get_positions(self, market: str) -> list[Position]:
        """Get open positions."""

    @abstractmethod
    async def get_order(self, order_id: str, pair: str, market: str) -> Order | None:
        """Get a specific order by ID."""
