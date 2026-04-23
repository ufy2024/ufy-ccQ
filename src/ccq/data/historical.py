"""Historical data fetcher with pagination and caching."""

from __future__ import annotations

import asyncio
import logging

from ccq.data.store import DataStore
from ccq.exchange.okx_rest import OKXRestClient

logger = logging.getLogger(__name__)


class HistoricalDataFetcher:
    """Fetch historical candles from OKX and store locally."""

    def __init__(
        self,
        client: OKXRestClient,
        store: DataStore,
        rate_limit_rps: int = 10,
    ) -> None:
        self._client = client
        self._store = store
        self._delay = 1.0 / rate_limit_rps

    async def fetch_and_store(
        self,
        pair: str,
        interval: str,
        market: str,
        start_ts: int,
        end_ts: int,
    ) -> int:
        """Fetch candles in [start_ts, end_ts] range and store them.

        Uses backward pagination (OKX returns newest first with 'after' param).
        Returns total number of candles stored.
        """
        total_stored = 0
        current_after = end_ts + 1  # OKX 'after' is exclusive upper bound

        while True:
            try:
                candles = await self._client.get_history_candles(
                    pair=pair,
                    interval=interval,
                    market=market,
                    after=current_after,
                    limit=100,
                )
            except Exception:
                logger.exception("Error fetching candles at after=%d", current_after)
                break

            if not candles:
                break

            # Filter to our range
            in_range = [c for c in candles if start_ts <= c.ts <= end_ts]
            if in_range:
                await self._store.save_candles(in_range)
                total_stored += len(in_range)

            # Move cursor backward
            oldest_ts = min(c.ts for c in candles)
            if oldest_ts <= start_ts:
                break
            current_after = oldest_ts

            if total_stored % 500 == 0 and total_stored > 0:
                logger.info("Fetched %d candles for %s %s", total_stored, pair, interval)

            await asyncio.sleep(self._delay)

        logger.info(
            "Historical fetch complete: %d candles for %s %s [%d -> %d]",
            total_stored,
            pair,
            interval,
            start_ts,
            end_ts,
        )
        return total_stored

    async def ensure_data(
        self,
        pair: str,
        interval: str,
        market: str,
        start_ts: int,
        end_ts: int,
    ) -> int:
        """Fetch missing candles only (incremental update)."""
        latest = await self._store.get_latest_ts(pair, interval)
        actual_start = latest + 1 if latest and latest >= start_ts else start_ts
        if actual_start >= end_ts:
            logger.info("Data already up to date for %s %s", pair, interval)
            return 0
        return await self.fetch_and_store(pair, interval, market, actual_start, end_ts)
