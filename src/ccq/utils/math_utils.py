"""Decimal precision and rounding utilities for trading."""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal


def round_price(value: Decimal, tick_size: Decimal) -> Decimal:
    """Round price to the nearest tick size."""
    return (value / tick_size).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * tick_size


def round_qty(value: Decimal, lot_size: Decimal) -> Decimal:
    """Round quantity down to the nearest lot size."""
    return (value / lot_size).quantize(Decimal("1"), rounding=ROUND_DOWN) * lot_size


def pct_change(old: Decimal, new: Decimal) -> Decimal:
    """Calculate percentage change from old to new."""
    if old == 0:
        return Decimal("0")
    return (new - old) / old


def bps_to_decimal(bps: int) -> Decimal:
    """Convert basis points to decimal (e.g. 5 bps -> 0.0005)."""
    return Decimal(bps) / Decimal("10000")
