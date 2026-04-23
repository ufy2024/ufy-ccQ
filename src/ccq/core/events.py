"""Internal event definitions for the EventBus."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ccq.core.models import Candle, Fill, Order, Position, Signal, Tick


@dataclass(frozen=True, slots=True)
class Event:
    """Base event class."""

    ts: int  # unix ms


@dataclass(frozen=True, slots=True)
class CandleEvent(Event):
    candle: Candle = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class TickEvent(Event):
    tick: Tick = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class SignalEvent(Event):
    signal: Signal = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class OrderEvent(Event):
    order: Order = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class FillEvent(Event):
    fill: Fill = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class PositionEvent(Event):
    position: Position = field(default=None)  # type: ignore[assignment]


@dataclass(frozen=True, slots=True)
class CircuitBreakerEvent(Event):
    reason: str = ""
    action: str = ""  # "triggered" or "reset"


@dataclass(frozen=True, slots=True)
class ErrorEvent(Event):
    source: str = ""
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)
