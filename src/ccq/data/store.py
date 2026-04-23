"""Candle/tick data store backed by SQLite."""

from __future__ import annotations

import pandas as pd

from ccq.core.models import Candle
from ccq.persistence.repositories import CandleRepository


class DataStore:
    """High-level interface for candle data storage and retrieval."""

    def __init__(self, candle_repo: CandleRepository) -> None:
        self._repo = candle_repo

    async def save_candles(self, candles: list[Candle]) -> None:
        await self._repo.upsert_many(candles)

    async def save_candle(self, candle: Candle) -> None:
        await self._repo.upsert(candle)

    async def get_candles(
        self,
        pair: str,
        interval: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        limit: int = 500,
    ) -> list[Candle]:
        return await self._repo.get_candles(pair, interval, start_ts, end_ts, limit)

    async def get_candles_df(
        self,
        pair: str,
        interval: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        limit: int = 500,
    ) -> pd.DataFrame:
        """Get candles as a pandas DataFrame."""
        candles = await self.get_candles(pair, interval, start_ts, end_ts, limit)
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

    async def get_latest_ts(self, pair: str, interval: str) -> int | None:
        return await self._repo.get_latest_ts(pair, interval)
