"""Portfolio state tracker — single source of truth for account state."""

from __future__ import annotations

import logging
from decimal import Decimal

from ccq.core.enums import Side
from ccq.core.events import FillEvent
from ccq.core.models import EquitySnapshot, Fill, Position
from ccq.utils.time_utils import now_ms

logger = logging.getLogger(__name__)


class Portfolio:
    """Tracks positions, balances, and P&L.

    Updated by consuming FillEvents from the EventBus.
    Periodically reconciled with exchange balances.
    """

    def __init__(self, initial_balances: dict[str, Decimal] | None = None) -> None:
        self._balances: dict[str, Decimal] = dict(initial_balances or {})
        self._positions: dict[str, Position] = {}  # key: "pair:market"
        self._peak_equity: Decimal = Decimal("0")
        self._realized_pnl_day: Decimal = Decimal("0")
        self._equity_history: list[EquitySnapshot] = []

    @property
    def balances(self) -> dict[str, Decimal]:
        return dict(self._balances)

    @property
    def positions(self) -> list[Position]:
        return list(self._positions.values())

    def get_position(self, pair: str, market: str) -> Position | None:
        return self._positions.get(f"{pair}:{market}")

    def total_equity(self, prices: dict[str, Decimal] | None = None) -> Decimal:
        """Calculate total equity (balances + unrealized PnL)."""
        total = sum(self._balances.values(), Decimal("0"))
        for pos in self._positions.values():
            total += pos.unrealized_pnl
        return total

    def current_drawdown(self) -> Decimal:
        """Current drawdown from peak equity."""
        equity = self.total_equity()
        if equity >= self._peak_equity:
            self._peak_equity = equity
            return Decimal("0")
        if self._peak_equity == 0:
            return Decimal("0")
        return (self._peak_equity - equity) / self._peak_equity

    def total_exposure(self) -> Decimal:
        """Total notional exposure across all positions."""
        return sum((p.notional for p in self._positions.values()), Decimal("0"))

    async def on_fill(self, event: FillEvent) -> None:
        """Process a fill event to update positions and balances."""
        fill = event.fill
        key = f"{fill.pair}:{self._guess_market(fill)}"

        existing = self._positions.get(key)
        if existing is None:
            # Open new position
            self._positions[key] = Position(
                pair=fill.pair,
                market=self._guess_market(fill),
                side=fill.side,
                avg_entry=fill.price,
                qty=fill.qty,
            )
        elif existing.side == fill.side:
            # Add to position
            total_qty = existing.qty + fill.qty
            avg = (existing.avg_entry * existing.qty + fill.price * fill.qty) / total_qty
            self._positions[key] = Position(
                pair=existing.pair,
                market=existing.market,
                side=existing.side,
                avg_entry=avg,
                qty=total_qty,
                leverage=existing.leverage,
            )
        else:
            # Reduce/close position
            remaining = existing.qty - fill.qty
            if remaining > 0:
                self._positions[key] = Position(
                    pair=existing.pair,
                    market=existing.market,
                    side=existing.side,
                    avg_entry=existing.avg_entry,
                    qty=remaining,
                    leverage=existing.leverage,
                )
            else:
                del self._positions[key]
                # Calculate realized PnL
                if existing.side == Side.BUY:
                    pnl = (fill.price - existing.avg_entry) * existing.qty
                else:
                    pnl = (existing.avg_entry - fill.price) * existing.qty
                self._realized_pnl_day += pnl

        # Deduct fees
        if fill.fee_asset in self._balances:
            self._balances[fill.fee_asset] -= abs(fill.fee)

        logger.info(
            "Fill processed: %s %s %s @ %s qty=%s fee=%s",
            fill.side,
            fill.pair,
            "open" if existing is None or existing.side == fill.side else "close",
            fill.price,
            fill.qty,
            fill.fee,
        )

    def sync_balances(self, balances: dict[str, Decimal]) -> None:
        """Reconcile with exchange balances."""
        self._balances = dict(balances)

    def sync_positions(self, positions: list[Position]) -> None:
        """Reconcile with exchange positions."""
        self._positions.clear()
        for p in positions:
            key = f"{p.pair}:{p.market}"
            self._positions[key] = p

    def snapshot(self) -> EquitySnapshot:
        """Take a snapshot of current portfolio state."""
        equity = self.total_equity()
        if equity > self._peak_equity:
            self._peak_equity = equity
        snap = EquitySnapshot(
            ts=now_ms(),
            total_equity=equity,
            unrealized_pnl=sum((p.unrealized_pnl for p in self._positions.values()), Decimal("0")),
            realized_pnl_day=self._realized_pnl_day,
            drawdown_pct=self.current_drawdown(),
            num_open_positions=len(self._positions),
        )
        self._equity_history.append(snap)
        return snap

    def reset_daily_pnl(self) -> None:
        """Reset daily realized PnL (call at start of each trading day)."""
        self._realized_pnl_day = Decimal("0")

    @staticmethod
    def _guess_market(fill: Fill) -> str:
        """Guess market type from fill data."""
        return "swap" if "-SWAP" in fill.pair else "spot"
