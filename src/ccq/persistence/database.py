"""Async SQLite connection manager."""

from __future__ import annotations

import logging
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS candles (
    pair     TEXT NOT NULL,
    interval TEXT NOT NULL,
    ts       INTEGER NOT NULL,
    open     TEXT NOT NULL,
    high     TEXT NOT NULL,
    low      TEXT NOT NULL,
    close    TEXT NOT NULL,
    volume   TEXT NOT NULL,
    PRIMARY KEY (pair, interval, ts)
);

CREATE INDEX IF NOT EXISTS ix_candles_pair_ts ON candles (pair, ts);

CREATE TABLE IF NOT EXISTS orders (
    id          TEXT PRIMARY KEY,
    exchange_id TEXT NOT NULL DEFAULT '',
    pair        TEXT NOT NULL,
    market      TEXT NOT NULL,
    side        TEXT NOT NULL,
    order_type  TEXT NOT NULL,
    price       TEXT,
    qty         TEXT NOT NULL,
    status      TEXT NOT NULL,
    strategy    TEXT NOT NULL DEFAULT '',
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_orders_pair_status ON orders (pair, status);
CREATE INDEX IF NOT EXISTS ix_orders_strategy ON orders (strategy);

CREATE TABLE IF NOT EXISTS fills (
    id               TEXT PRIMARY KEY,
    order_id         TEXT NOT NULL,
    exchange_fill_id TEXT NOT NULL DEFAULT '',
    pair             TEXT NOT NULL,
    side             TEXT NOT NULL,
    price            TEXT NOT NULL,
    qty              TEXT NOT NULL,
    fee              TEXT NOT NULL,
    fee_asset        TEXT NOT NULL DEFAULT '',
    timestamp        INTEGER NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id)
);

CREATE INDEX IF NOT EXISTS ix_fills_order ON fills (order_id);
CREATE INDEX IF NOT EXISTS ix_fills_ts ON fills (timestamp);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    ts                  INTEGER PRIMARY KEY,
    total_equity        TEXT NOT NULL,
    unrealized_pnl      TEXT NOT NULL,
    realized_pnl_day    TEXT NOT NULL,
    drawdown_pct        TEXT NOT NULL,
    num_open_positions  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS strategy_state (
    strategy   TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (strategy, key)
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS api_accounts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    account_name TEXT NOT NULL,
    api_key      TEXT NOT NULL,
    secret_key   TEXT NOT NULL,
    passphrase   TEXT NOT NULL,
    is_active    INTEGER NOT NULL DEFAULT 0,
    created_at   INTEGER NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id),
    UNIQUE(user_id, account_name)
);

CREATE INDEX IF NOT EXISTS ix_api_accounts_user ON api_accounts (user_id);
"""


class Database:
    """Async SQLite database manager."""

    def __init__(self, db_path: str) -> None:
        self._path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Open DB connection and create schema."""
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA synchronous=NORMAL")
        await self._conn.executescript(SCHEMA_SQL)
        await self._conn.commit()
        logger.info("Database connected: %s", self._path)

    async def close(self) -> None:
        """Close DB connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None
            logger.info("Database closed")

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._conn
