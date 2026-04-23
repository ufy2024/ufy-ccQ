"""Core domain models — frozen dataclasses with Decimal precision."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class Candle:
    pair: str
    interval: str
    ts: int  # open time, unix ms
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True)
class Tick:
    pair: str
    ts: int
    bid: Decimal
    ask: Decimal
    last: Decimal
    bid_sz: Decimal = Decimal("0")
    ask_sz: Decimal = Decimal("0")

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2


@dataclass(frozen=True, slots=True)
class Order:
    id: str
    exchange_id: str
    pair: str
    market: str
    side: str
    order_type: str
    price: Decimal | None
    qty: Decimal
    status: str
    strategy: str
    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class Fill:
    id: str
    order_id: str
    exchange_fill_id: str
    pair: str
    side: str
    price: Decimal
    qty: Decimal
    fee: Decimal
    fee_asset: str
    timestamp: int


@dataclass(frozen=True, slots=True)
class Position:
    pair: str
    market: str
    side: str
    avg_entry: Decimal
    qty: Decimal
    unrealized_pnl: Decimal = Decimal("0")
    leverage: Decimal = Decimal("1")

    @property
    def notional(self) -> Decimal:
        return self.avg_entry * self.qty


@dataclass(frozen=True, slots=True)
class Signal:
    """Output from a strategy — a desired trading action."""

    pair: str
    market: str
    side: str
    qty: Decimal
    price: Decimal | None = None  # None = market order
    order_type: str = "market"
    strategy: str = ""
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


@dataclass(frozen=True, slots=True)
class EquitySnapshot:
    ts: int
    total_equity: Decimal
    unrealized_pnl: Decimal
    realized_pnl_day: Decimal
    drawdown_pct: Decimal
    num_open_positions: int
