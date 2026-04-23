"""Notification dispatcher — routes events to configured notifiers."""

from __future__ import annotations

import logging

from ccq.core.events import CircuitBreakerEvent, ErrorEvent, FillEvent
from ccq.notify.base import Notifier

logger = logging.getLogger(__name__)


class NotificationDispatcher:
    """Subscribes to EventBus events and routes to appropriate notifiers."""

    def __init__(self) -> None:
        self._notifiers: list[tuple[Notifier, set[str]]] = []

    def add_notifier(self, notifier: Notifier, on_events: list[str]) -> None:
        """Register a notifier for specific event types."""
        self._notifiers.append((notifier, set(on_events)))
        logger.info("Registered notifier '%s' for events: %s", notifier.name, on_events)

    async def on_fill(self, event: FillEvent) -> None:
        fill = event.fill
        title = "Order Filled"
        body = (
            f"Pair: {fill.pair}\n"
            f"Side: {fill.side.upper()}\n"
            f"Price: {fill.price}\n"
            f"Qty: {fill.qty}\n"
            f"Fee: {fill.fee} {fill.fee_asset}"
        )
        await self._dispatch("fill", title, body, "info")

    async def on_circuit_breaker(self, event: CircuitBreakerEvent) -> None:
        title = f"Circuit Breaker {event.action.upper()}"
        body = f"Reason: {event.reason}"
        await self._dispatch("circuit_breaker", title, body, "critical")

    async def on_error(self, event: ErrorEvent) -> None:
        title = f"Error: {event.source}"
        body = event.message
        await self._dispatch("error", title, body, "warning")

    async def _dispatch(self, event_type: str, title: str, body: str, severity: str) -> None:
        for notifier, events in self._notifiers:
            if event_type in events:
                try:
                    await notifier.send(title, body, severity)
                except Exception:
                    logger.exception("Failed to send notification via %s", notifier.name)
