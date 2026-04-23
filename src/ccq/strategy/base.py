"""Abstract Strategy base class — the plugin contract for all strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ccq.core.enums import Market
from ccq.core.models import Candle, Fill, Signal, Tick


class Strategy(ABC):
    """Base class for all trading strategies.

    Strategies operate within a sandboxed StrategyContext. They receive
    market events (candles, ticks, fills) and output Signal objects.
    They never interact with the exchange directly.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique strategy identifier."""

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    @abstractmethod
    def pairs(self) -> list[str]:
        """Trading pairs this strategy operates on."""

    @property
    @abstractmethod
    def market(self) -> Market:
        """Market type (SPOT or SWAP)."""

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        """Default parameter schema with values."""
        return {}

    async def on_init(self, ctx: Any) -> None:  # noqa: B027
        """Called once at startup. Override to load state and set up."""

    @abstractmethod
    async def on_candle(self, ctx: Any, candle: Candle) -> list[Signal]:
        """Primary handler — called on each new candle.

        Returns a list of Signal objects (may be empty).
        """

    async def on_tick(self, ctx: Any, tick: Tick) -> list[Signal]:
        """Optional handler — called on each tick update."""
        return []

    async def on_fill(self, ctx: Any, fill: Fill) -> None:  # noqa: B027
        """Called when one of this strategy's orders is filled."""

    async def on_stop(self, ctx: Any) -> None:  # noqa: B027
        """Called on shutdown. Override to persist state."""
