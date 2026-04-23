"""Real-time DataFeed — consumes WebSocket data and publishes events."""

from __future__ import annotations

import logging
from collections import defaultdict, deque

from ccq.core.events import CandleEvent, TickEvent
from ccq.core.models import Candle, Tick
from ccq.data.store import DataStore

logger = logging.getLogger(__name__)


class DataFeed:
    """Manages live market data from WebSocket and maintains a rolling window.

    After start(), the DataFeed:
    - Receives ticks and candles from the WS client callbacks
    - Maintains a rolling deque of recent candles per pair/interval
    - Persists candles to the DataStore
    - Publishes CandleEvent/TickEvent via provided publish callback
    """

    def __init__(
        self,
        store: DataStore,
        lookback_bars: int = 500,
    ) -> None:
        self._store = store
        self._lookback = lookback_bars
        self._publish: callable | None = None  # type: ignore[type-arg]

        # Rolling windows: (pair, interval) -> deque of Candle
        self._candle_windows: dict[tuple[str, str], deque[Candle]] = defaultdict(
            lambda: deque(maxlen=self._lookback)
        )
        # Latest tick per pair
        self._latest_ticks: dict[str, Tick] = {}

    def set_publisher(self, publish: callable) -> None:  # type: ignore[type-arg]
        """Set the EventBus publish function."""
        self._publish = publish

    async def on_candle(self, candle: Candle) -> None:
        """Called by WS client when a new candle arrives."""
        key = (candle.pair, candle.interval)
        window = self._candle_windows[key]

        # Update or append
        if window and window[-1].ts == candle.ts:
            window[-1] = candle  # Update current bar
        else:
            window.append(candle)

        # Persist
        await self._store.save_candle(candle)

        # Publish event
        if self._publish:
            await self._publish(CandleEvent(ts=candle.ts, candle=candle))

    async def on_tick(self, tick: Tick) -> None:
        """Called by WS client when a new tick arrives."""
        self._latest_ticks[tick.pair] = tick
        if self._publish:
            await self._publish(TickEvent(ts=tick.ts, tick=tick))

    def get_candles(self, pair: str, interval: str) -> list[Candle]:
        """Get the rolling candle window for a pair/interval."""
        key = (pair, interval)
        return list(self._candle_windows.get(key, []))

    def get_latest_tick(self, pair: str) -> Tick | None:
        """Get the latest tick for a pair."""
        return self._latest_ticks.get(pair)

    async def preload(self, pair: str, interval: str) -> None:
        """Load recent candles from DB into the rolling window."""
        candles = await self._store.get_candles(pair, interval, limit=self._lookback)
        key = (pair, interval)
        window = self._candle_windows[key]
        for c in candles:
            window.append(c)
        logger.info("Preloaded %d candles for %s %s", len(candles), pair, interval)
