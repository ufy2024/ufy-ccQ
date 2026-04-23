"""Async in-process event bus (pub/sub) with per-subscriber queues."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from ccq.core.events import Event

logger = logging.getLogger(__name__)

Handler = Callable[[Event], Coroutine[Any, Any, None]]


class EventBus:
    """Lightweight async event bus.

    - subscribe(event_type, handler) registers an async callback
    - publish(event) fans out to all handlers for that event type
    - Each subscriber gets its own asyncio.Queue to prevent slow consumers
      from blocking fast producers
    """

    def __init__(self, max_queue_size: int = 1000) -> None:
        self._handlers: dict[type[Event], list[Handler]] = {}
        self._queues: dict[type[Event], list[asyncio.Queue[Event]]] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._max_queue = max_queue_size
        self._running = False

    def subscribe(self, event_type: type[Event], handler: Handler) -> None:
        """Register an async handler for an event type."""
        self._handlers.setdefault(event_type, []).append(handler)
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._max_queue)
        self._queues.setdefault(event_type, []).append(queue)
        # Start consumer task if running
        if self._running:
            task = asyncio.create_task(self._consumer(handler, queue))
            self._tasks.append(task)

    async def publish(self, event: Event) -> None:
        """Publish an event to all subscribers of its type."""
        event_type = type(event)
        queues = self._queues.get(event_type, [])
        for q in queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning(
                    "Event queue full for %s, dropping event", event_type.__name__
                )

    def start(self) -> None:
        """Start all consumer tasks."""
        self._running = True
        for event_type, handlers in self._handlers.items():
            queues = self._queues.get(event_type, [])
            for handler, queue in zip(handlers, queues, strict=False):
                task = asyncio.create_task(self._consumer(handler, queue))
                self._tasks.append(task)

    async def stop(self) -> None:
        """Stop all consumer tasks."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    @staticmethod
    async def _consumer(handler: Handler, queue: asyncio.Queue[Event]) -> None:
        """Process events from a queue with a handler."""
        while True:
            try:
                event = await queue.get()
                await handler(event)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error in event handler %s", handler.__name__)
