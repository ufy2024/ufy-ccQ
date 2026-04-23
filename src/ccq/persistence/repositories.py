"""Repository classes for CRUD operations."""

from __future__ import annotations

from decimal import Decimal

from ccq.core.models import Candle, EquitySnapshot, Fill, Order
from ccq.persistence.database import Database
from ccq.utils.time_utils import now_ms


class CandleRepository:
    """CRUD for candle data."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(self, candle: Candle) -> None:
        await self._db.conn.execute(
            """INSERT OR REPLACE INTO candles (pair, interval, ts, open, high, low, close, volume)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                candle.pair,
                candle.interval,
                candle.ts,
                str(candle.open),
                str(candle.high),
                str(candle.low),
                str(candle.close),
                str(candle.volume),
            ),
        )
        await self._db.conn.commit()

    async def upsert_many(self, candles: list[Candle]) -> None:
        if not candles:
            return
        await self._db.conn.executemany(
            """INSERT OR REPLACE INTO candles (pair, interval, ts, open, high, low, close, volume)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (c.pair, c.interval, c.ts, str(c.open), str(c.high), str(c.low), str(c.close), str(c.volume))
                for c in candles
            ],
        )
        await self._db.conn.commit()

    async def get_candles(
        self,
        pair: str,
        interval: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        limit: int = 500,
    ) -> list[Candle]:
        query = "SELECT * FROM candles WHERE pair = ? AND interval = ?"
        params: list[object] = [pair, interval]

        if start_ts is not None:
            query += " AND ts >= ?"
            params.append(start_ts)
        if end_ts is not None:
            query += " AND ts <= ?"
            params.append(end_ts)

        query += " ORDER BY ts ASC LIMIT ?"
        params.append(limit)

        cursor = await self._db.conn.execute(query, params)
        rows = await cursor.fetchall()
        return [
            Candle(
                pair=row["pair"],
                interval=row["interval"],
                ts=row["ts"],
                open=Decimal(row["open"]),
                high=Decimal(row["high"]),
                low=Decimal(row["low"]),
                close=Decimal(row["close"]),
                volume=Decimal(row["volume"]),
            )
            for row in rows
        ]

    async def get_latest_ts(self, pair: str, interval: str) -> int | None:
        cursor = await self._db.conn.execute(
            "SELECT MAX(ts) as max_ts FROM candles WHERE pair = ? AND interval = ?",
            (pair, interval),
        )
        row = await cursor.fetchone()
        return row["max_ts"] if row and row["max_ts"] else None


class OrderRepository:
    """CRUD for order records."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(self, order: Order) -> None:
        await self._db.conn.execute(
            """INSERT INTO orders (id, exchange_id, pair, market, side, order_type, price, qty,
               status, strategy, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order.id,
                order.exchange_id,
                order.pair,
                order.market,
                order.side,
                order.order_type,
                str(order.price) if order.price else None,
                str(order.qty),
                order.status,
                order.strategy,
                order.created_at,
                order.updated_at,
            ),
        )
        await self._db.conn.commit()

    async def update_status(self, order_id: str, status: str) -> None:
        await self._db.conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
            (status, now_ms(), order_id),
        )
        await self._db.conn.commit()

    async def get_open_orders(self, pair: str | None = None) -> list[Order]:
        if pair:
            cursor = await self._db.conn.execute(
                "SELECT * FROM orders WHERE status IN ('pending', 'partially_filled')"
                " AND pair = ? ORDER BY created_at DESC",
                (pair,),
            )
        else:
            cursor = await self._db.conn.execute(
                "SELECT * FROM orders WHERE status IN ('pending', 'partially_filled') ORDER BY created_at DESC"
            )
        rows = await cursor.fetchall()
        return [self._row_to_order(row) for row in rows]

    async def get_recent(self, limit: int = 50) -> list[Order]:
        cursor = await self._db.conn.execute(
            "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._row_to_order(row) for row in rows]

    @staticmethod
    def _row_to_order(row: object) -> Order:
        r: dict[str, object] = dict(row)  # type: ignore[arg-type]
        return Order(
            id=str(r["id"]),
            exchange_id=str(r["exchange_id"]),
            pair=str(r["pair"]),
            market=str(r["market"]),
            side=str(r["side"]),
            order_type=str(r["order_type"]),
            price=Decimal(str(r["price"])) if r["price"] else None,
            qty=Decimal(str(r["qty"])),
            status=str(r["status"]),
            strategy=str(r["strategy"]),
            created_at=int(r["created_at"]),  # type: ignore[arg-type]
            updated_at=int(r["updated_at"]),  # type: ignore[arg-type]
        )


class FillRepository:
    """CRUD for fill records."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(self, fill: Fill) -> None:
        await self._db.conn.execute(
            """INSERT INTO fills (id, order_id, exchange_fill_id, pair, side, price, qty,
               fee, fee_asset, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fill.id,
                fill.order_id,
                fill.exchange_fill_id,
                fill.pair,
                fill.side,
                str(fill.price),
                str(fill.qty),
                str(fill.fee),
                fill.fee_asset,
                fill.timestamp,
            ),
        )
        await self._db.conn.commit()

    async def get_by_order(self, order_id: str) -> list[Fill]:
        cursor = await self._db.conn.execute(
            "SELECT * FROM fills WHERE order_id = ? ORDER BY timestamp ASC",
            (order_id,),
        )
        rows = await cursor.fetchall()
        return [self._row_to_fill(row) for row in rows]

    async def get_recent(self, limit: int = 100) -> list[Fill]:
        cursor = await self._db.conn.execute(
            "SELECT * FROM fills ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._row_to_fill(row) for row in rows]

    @staticmethod
    def _row_to_fill(row: object) -> Fill:
        r: dict[str, object] = dict(row)  # type: ignore[arg-type]
        return Fill(
            id=str(r["id"]),
            order_id=str(r["order_id"]),
            exchange_fill_id=str(r["exchange_fill_id"]),
            pair=str(r["pair"]),
            side=str(r["side"]),
            price=Decimal(str(r["price"])),
            qty=Decimal(str(r["qty"])),
            fee=Decimal(str(r["fee"])),
            fee_asset=str(r["fee_asset"]),
            timestamp=int(r["timestamp"]),  # type: ignore[arg-type]
        )


class EquityRepository:
    """CRUD for equity snapshots."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(self, snap: EquitySnapshot) -> None:
        await self._db.conn.execute(
            """INSERT OR REPLACE INTO equity_snapshots
               (ts, total_equity, unrealized_pnl,
                realized_pnl_day, drawdown_pct, num_open_positions)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                snap.ts,
                str(snap.total_equity),
                str(snap.unrealized_pnl),
                str(snap.realized_pnl_day),
                str(snap.drawdown_pct),
                snap.num_open_positions,
            ),
        )
        await self._db.conn.commit()

    async def get_equity_curve(
        self, start_ts: int | None = None, end_ts: int | None = None, limit: int = 10000
    ) -> list[EquitySnapshot]:
        query = "SELECT * FROM equity_snapshots WHERE 1=1"
        params: list[object] = []
        if start_ts is not None:
            query += " AND ts >= ?"
            params.append(start_ts)
        if end_ts is not None:
            query += " AND ts <= ?"
            params.append(end_ts)
        query += " ORDER BY ts ASC LIMIT ?"
        params.append(limit)

        cursor = await self._db.conn.execute(query, params)
        rows = await cursor.fetchall()
        return [
            EquitySnapshot(
                ts=row["ts"],
                total_equity=Decimal(row["total_equity"]),
                unrealized_pnl=Decimal(row["unrealized_pnl"]),
                realized_pnl_day=Decimal(row["realized_pnl_day"]),
                drawdown_pct=Decimal(row["drawdown_pct"]),
                num_open_positions=row["num_open_positions"],
            )
            for row in rows
        ]


class StrategyStateRepository:
    """Persistent key-value store for strategy state."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, strategy: str, key: str) -> str | None:
        cursor = await self._db.conn.execute(
            "SELECT value FROM strategy_state WHERE strategy = ? AND key = ?",
            (strategy, key),
        )
        row = await cursor.fetchone()
        return row["value"] if row else None

    async def set(self, strategy: str, key: str, value: str) -> None:
        await self._db.conn.execute(
            """INSERT OR REPLACE INTO strategy_state (strategy, key, value, updated_at)
               VALUES (?, ?, ?, ?)""",
            (strategy, key, value, now_ms()),
        )
        await self._db.conn.commit()

    async def get_all(self, strategy: str) -> dict[str, str]:
        cursor = await self._db.conn.execute(
            "SELECT key, value FROM strategy_state WHERE strategy = ?",
            (strategy,),
        )
        rows = await cursor.fetchall()
        return {row["key"]: row["value"] for row in rows}

    async def delete(self, strategy: str, key: str) -> None:
        await self._db.conn.execute(
            "DELETE FROM strategy_state WHERE strategy = ? AND key = ?",
            (strategy, key),
        )
        await self._db.conn.commit()


class UserRepository:
    """CRUD for user accounts."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, username: str, password_hash: str) -> int:
        cursor = await self._db.conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, now_ms()),
        )
        await self._db.conn.commit()
        return cursor.lastrowid  # type: ignore[return-value]

    async def get_by_username(self, username: str) -> dict | None:
        cursor = await self._db.conn.execute(
            "SELECT id, username, password_hash, created_at FROM users WHERE username = ?",
            (username,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {"id": row["id"], "username": row["username"], "password_hash": row["password_hash"]}

    async def get_by_id(self, user_id: int) -> dict | None:
        cursor = await self._db.conn.execute(
            "SELECT id, username, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {"id": row["id"], "username": row["username"], "created_at": row["created_at"]}


class ApiAccountRepository:
    """CRUD for OKX API account credentials."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, user_id: int, account_name: str, api_key: str, secret_key: str, passphrase: str) -> int:
        cursor = await self._db.conn.execute(
            """INSERT INTO api_accounts (user_id, account_name, api_key, secret_key, passphrase, is_active, created_at)
               VALUES (?, ?, ?, ?, ?, 0, ?)""",
            (user_id, account_name, api_key, secret_key, passphrase, now_ms()),
        )
        await self._db.conn.commit()
        return cursor.lastrowid  # type: ignore[return-value]

    async def list_by_user(self, user_id: int) -> list[dict]:
        cursor = await self._db.conn.execute(
            "SELECT id, account_name, api_key, secret_key, passphrase, is_active, created_at"
            " FROM api_accounts WHERE user_id = ? ORDER BY created_at",
            (user_id,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]  # type: ignore[arg-type]

    async def get_by_id(self, account_id: int, user_id: int) -> dict | None:
        cursor = await self._db.conn.execute(
            "SELECT id, account_name, api_key, secret_key, passphrase, is_active, created_at"
            " FROM api_accounts WHERE id = ? AND user_id = ?",
            (account_id, user_id),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None  # type: ignore[arg-type]

    async def update(
        self, account_id: int, user_id: int, account_name: str, api_key: str, secret_key: str, passphrase: str
    ) -> bool:
        cursor = await self._db.conn.execute(
            "UPDATE api_accounts SET account_name=?, api_key=?, secret_key=?, passphrase=? WHERE id=? AND user_id=?",
            (account_name, api_key, secret_key, passphrase, account_id, user_id),
        )
        await self._db.conn.commit()
        return cursor.rowcount > 0

    async def delete(self, account_id: int, user_id: int) -> bool:
        cursor = await self._db.conn.execute(
            "DELETE FROM api_accounts WHERE id = ? AND user_id = ?",
            (account_id, user_id),
        )
        await self._db.conn.commit()
        return cursor.rowcount > 0

    async def set_active(self, account_id: int, user_id: int) -> bool:
        # Deactivate all, then activate the target
        await self._db.conn.execute(
            "UPDATE api_accounts SET is_active = 0 WHERE user_id = ?",
            (user_id,),
        )
        cursor = await self._db.conn.execute(
            "UPDATE api_accounts SET is_active = 1 WHERE id = ? AND user_id = ?",
            (account_id, user_id),
        )
        await self._db.conn.commit()
        return cursor.rowcount > 0
