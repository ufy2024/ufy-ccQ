"""Core enumerations for the trading system."""

from enum import StrEnum, auto


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    POST_ONLY = "post_only"


class OrderStatus(StrEnum):
    PENDING = "pending"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class Market(StrEnum):
    SPOT = "spot"
    SWAP = "swap"


class TimeInForce(StrEnum):
    GTC = "GTC"  # Good Till Cancel
    IOC = "IOC"  # Immediate Or Cancel
    FOK = "FOK"  # Fill Or Kill


class Interval(StrEnum):
    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    M30 = "30m"
    H1 = "1H"
    H4 = "4H"
    D1 = "1D"
    W1 = "1W"


class AppMode(StrEnum):
    LIVE = auto()
    PAPER = auto()
    BACKTEST = auto()


class EventSeverity(StrEnum):
    INFO = auto()
    WARNING = auto()
    CRITICAL = auto()
