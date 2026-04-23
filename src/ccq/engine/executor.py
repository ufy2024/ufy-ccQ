"""Order executor — translates signals to exchange API calls."""

from __future__ import annotations

import logging

from ccq.core.enums import OrderStatus
from ccq.core.events import OrderEvent, SignalEvent
from ccq.core.models import Order
from ccq.exchange.base import ExchangeClient
from ccq.utils.time_utils import now_ms

logger = logging.getLogger(__name__)


class OrderExecutor:
    """Receives Signals via EventBus and places orders through ExchangeClient.

    Pre-trade risk check is done via a callback before order placement.
    """

    def __init__(
        self,
        exchange: ExchangeClient,
        risk_check: callable | None = None,  # type: ignore[type-arg]
        publish: callable | None = None,  # type: ignore[type-arg]
    ) -> None:
        self._exchange = exchange
        self._risk_check = risk_check
        self._publish = publish
        self._pending_orders: dict[str, Order] = {}

    def set_publisher(self, publish: callable) -> None:  # type: ignore[type-arg]
        self._publish = publish

    def set_risk_check(self, risk_check: callable) -> None:  # type: ignore[type-arg]
        self._risk_check = risk_check

    async def on_signal(self, event: SignalEvent) -> None:
        """Handle a signal event from a strategy."""
        signal = event.signal

        # Pre-trade risk check
        if self._risk_check:
            approved = await self._risk_check(signal)
            if not approved:
                logger.info("Signal rejected by risk manager: %s", signal.reason)
                return

        try:
            order = await self._exchange.place_order(
                pair=signal.pair,
                market=signal.market,
                side=signal.side,
                order_type=signal.order_type,
                qty=signal.qty,
                price=signal.price,
            )
            # Tag with strategy name
            order = Order(
                id=order.id,
                exchange_id=order.exchange_id,
                pair=order.pair,
                market=order.market,
                side=order.side,
                order_type=order.order_type,
                price=order.price,
                qty=order.qty,
                status=order.status,
                strategy=signal.strategy,
                created_at=order.created_at,
                updated_at=order.updated_at,
            )
            self._pending_orders[order.exchange_id] = order

            logger.info(
                "Order placed: %s %s %s qty=%s price=%s [%s]",
                order.side,
                order.pair,
                order.order_type,
                order.qty,
                order.price,
                order.exchange_id,
            )

            if self._publish:
                await self._publish(OrderEvent(ts=now_ms(), order=order))

        except Exception:
            logger.exception("Failed to place order for signal %s", signal.id)

    async def on_order_update(self, order_data: dict) -> None:  # type: ignore[type-arg]
        """Handle order status update from WebSocket."""
        exchange_id = order_data.get("ordId", "")
        state = order_data.get("state", "")

        if exchange_id in self._pending_orders:
            old_order = self._pending_orders[exchange_id]
            status_map = {
                "live": OrderStatus.PENDING,
                "partially_filled": OrderStatus.PARTIALLY_FILLED,
                "filled": OrderStatus.FILLED,
                "canceled": OrderStatus.CANCELLED,
                "cancelled": OrderStatus.CANCELLED,
            }
            new_status = status_map.get(state, old_order.status)
            updated = Order(
                id=old_order.id,
                exchange_id=old_order.exchange_id,
                pair=old_order.pair,
                market=old_order.market,
                side=old_order.side,
                order_type=old_order.order_type,
                price=old_order.price,
                qty=old_order.qty,
                status=new_status,
                strategy=old_order.strategy,
                created_at=old_order.created_at,
                updated_at=now_ms(),
            )

            if new_status in (OrderStatus.FILLED, OrderStatus.CANCELLED):
                del self._pending_orders[exchange_id]
            else:
                self._pending_orders[exchange_id] = updated

            if self._publish:
                await self._publish(OrderEvent(ts=now_ms(), order=updated))

    async def cancel_all(self, pair: str | None = None) -> int:
        """Cancel all pending orders. Returns count of cancellation requests sent."""
        count = 0
        for eid, order in list(self._pending_orders.items()):
            if pair and order.pair != pair:
                continue
            success = await self._exchange.cancel_order(eid, order.pair, order.market)
            if success:
                del self._pending_orders[eid]
                count += 1
        return count
