"""Simulated exchange for backtesting — implements ExchangeClient interface."""

from __future__ import annotations

import uuid
from decimal import Decimal

from ccq.core.enums import Market, OrderStatus, OrderType, Side
from ccq.core.models import Candle, Fill, Order, Position, Tick
from ccq.exchange.base import ExchangeClient
from ccq.utils.math_utils import bps_to_decimal


class SimulatedExchange(ExchangeClient):
    """In-memory exchange simulator for backtesting.

    Matches orders against candle data, applies slippage and fees.
    """

    def __init__(
        self,
        initial_balances: dict[str, Decimal],
        fee_rate_maker: Decimal = Decimal("0.001"),
        fee_rate_taker: Decimal = Decimal("0.0015"),
        slippage_bps: int = 5,
    ) -> None:
        self._balances: dict[str, Decimal] = dict(initial_balances)
        self._fee_maker = fee_rate_maker
        self._fee_taker = fee_rate_taker
        self._slippage = bps_to_decimal(slippage_bps)
        self._positions: dict[str, Position] = {}  # key: pair:market
        self._pending_orders: list[Order] = []
        self._fills: list[Fill] = []
        self._current_candle: Candle | None = None
        self._current_ts: int = 0

    def set_candle(self, candle: Candle) -> None:
        """Set the current candle (called by BacktestEngine each bar)."""
        self._current_candle = candle
        self._current_ts = candle.ts

    def process_pending_orders(self, candle: Candle) -> list[Fill]:
        """Check pending limit orders against candle high/low."""
        new_fills: list[Fill] = []
        remaining: list[Order] = []

        for order in self._pending_orders:
            if order.pair != candle.pair:
                remaining.append(order)
                continue

            filled = False
            fill_price = Decimal("0")

            if order.order_type == OrderType.LIMIT and order.price is not None:
                if (
                    order.side == Side.BUY
                    and candle.low <= order.price
                    or order.side == Side.SELL
                    and candle.high >= order.price
                ):
                    filled = True
                    fill_price = order.price

            if filled:
                fee = order.qty * fill_price * self._fee_maker
                fill = Fill(
                    id=uuid.uuid4().hex[:12],
                    order_id=order.id,
                    exchange_fill_id=uuid.uuid4().hex[:12],
                    pair=order.pair,
                    side=order.side,
                    price=fill_price,
                    qty=order.qty,
                    fee=fee,
                    fee_asset=self._quote_asset(order.pair),
                    timestamp=candle.ts,
                )
                new_fills.append(fill)
                self._fills.append(fill)
                self._apply_fill(fill, order.market)
            else:
                remaining.append(order)

        self._pending_orders = remaining
        return new_fills

    async def get_ticker(self, pair: str, market: str) -> Tick:
        if self._current_candle and self._current_candle.pair == pair:
            c = self._current_candle
            spread = c.close * Decimal("0.0001")
            return Tick(
                pair=pair,
                ts=c.ts,
                bid=c.close - spread,
                ask=c.close + spread,
                last=c.close,
            )
        zero = Decimal("0")
        return Tick(
            pair=pair,
            ts=self._current_ts,
            bid=zero,
            ask=zero,
            last=zero,
        )

    async def get_candles(self, pair: str, interval: str, market: str, limit: int = 100) -> list[Candle]:
        return []

    async def place_order(
        self,
        pair: str,
        market: str,
        side: str,
        order_type: str,
        qty: Decimal,
        price: Decimal | None = None,
    ) -> Order:
        order_id = uuid.uuid4().hex[:16]
        ts = self._current_ts

        order = Order(
            id=order_id,
            exchange_id=order_id,
            pair=pair,
            market=market,
            side=side,
            order_type=order_type,
            price=price,
            qty=qty,
            status=OrderStatus.PENDING,
            strategy="",
            created_at=ts,
            updated_at=ts,
        )

        if order_type == OrderType.MARKET:
            # Fill immediately at current candle close with slippage
            fill_price = self._apply_slippage(
                self._current_candle.close if self._current_candle else Decimal("0"),
                side,
            )
            fee = qty * fill_price * self._fee_taker

            fill = Fill(
                id=uuid.uuid4().hex[:12],
                order_id=order_id,
                exchange_fill_id=uuid.uuid4().hex[:12],
                pair=pair,
                side=side,
                price=fill_price,
                qty=qty,
                fee=fee,
                fee_asset=self._quote_asset(pair),
                timestamp=ts,
            )
            self._fills.append(fill)
            self._apply_fill(fill, market)

            return Order(
                id=order.id,
                exchange_id=order.exchange_id,
                pair=order.pair,
                market=order.market,
                side=order.side,
                order_type=order.order_type,
                price=fill_price,
                qty=order.qty,
                status=OrderStatus.FILLED,
                strategy=order.strategy,
                created_at=order.created_at,
                updated_at=ts,
            )
        else:
            # Limit order — add to pending
            self._pending_orders.append(order)
            return order

    async def cancel_order(self, order_id: str, pair: str, market: str) -> bool:
        before = len(self._pending_orders)
        self._pending_orders = [o for o in self._pending_orders if o.exchange_id != order_id]
        return len(self._pending_orders) < before

    async def get_balances(self) -> dict[str, Decimal]:
        return dict(self._balances)

    async def get_positions(self, market: str) -> list[Position]:
        return [p for p in self._positions.values() if p.market == market]

    async def get_order(self, order_id: str, pair: str, market: str) -> Order | None:
        for o in self._pending_orders:
            if o.exchange_id == order_id:
                return o
        return None

    @property
    def all_fills(self) -> list[Fill]:
        return list(self._fills)

    @property
    def all_positions(self) -> list[Position]:
        return list(self._positions.values())

    def _apply_slippage(self, price: Decimal, side: str) -> Decimal:
        if side == Side.BUY:
            return price * (1 + self._slippage)
        return price * (1 - self._slippage)

    def _apply_fill(self, fill: Fill, market: str) -> None:
        """Update positions and balances from a fill."""
        key = f"{fill.pair}:{market}"
        base, quote = self._split_pair(fill.pair)

        existing = self._positions.get(key)

        if fill.side == Side.BUY:
            cost = fill.price * fill.qty + fill.fee
            self._balances[quote] = self._balances.get(quote, Decimal("0")) - cost

            if existing and existing.side == Side.BUY:
                total_qty = existing.qty + fill.qty
                avg = (existing.avg_entry * existing.qty + fill.price * fill.qty) / total_qty
                self._positions[key] = Position(
                    pair=fill.pair,
                    market=market,
                    side=Side.BUY,
                    avg_entry=avg,
                    qty=total_qty,
                )
            elif existing and existing.side == Side.SELL:
                remaining = existing.qty - fill.qty
                if remaining > 0:
                    self._positions[key] = Position(
                        pair=fill.pair,
                        market=market,
                        side=Side.SELL,
                        avg_entry=existing.avg_entry,
                        qty=remaining,
                    )
                elif remaining < 0:
                    self._positions[key] = Position(
                        pair=fill.pair,
                        market=market,
                        side=Side.BUY,
                        avg_entry=fill.price,
                        qty=abs(remaining),
                    )
                else:
                    del self._positions[key]
            else:
                if market == Market.SPOT:
                    self._balances[base] = self._balances.get(base, Decimal("0")) + fill.qty
                else:
                    self._positions[key] = Position(
                        pair=fill.pair,
                        market=market,
                        side=Side.BUY,
                        avg_entry=fill.price,
                        qty=fill.qty,
                    )
        else:  # SELL
            if market == Market.SPOT:
                self._balances[base] = self._balances.get(base, Decimal("0")) - fill.qty
            revenue = fill.price * fill.qty - fill.fee
            self._balances[quote] = self._balances.get(quote, Decimal("0")) + revenue

            if existing and existing.side == Side.SELL:
                total_qty = existing.qty + fill.qty
                avg = (existing.avg_entry * existing.qty + fill.price * fill.qty) / total_qty
                self._positions[key] = Position(
                    pair=fill.pair,
                    market=market,
                    side=Side.SELL,
                    avg_entry=avg,
                    qty=total_qty,
                )
            elif existing and existing.side == Side.BUY:
                remaining = existing.qty - fill.qty
                if remaining > 0:
                    self._positions[key] = Position(
                        pair=fill.pair,
                        market=market,
                        side=Side.BUY,
                        avg_entry=existing.avg_entry,
                        qty=remaining,
                    )
                elif remaining < 0:
                    self._positions[key] = Position(
                        pair=fill.pair,
                        market=market,
                        side=Side.SELL,
                        avg_entry=fill.price,
                        qty=abs(remaining),
                    )
                else:
                    del self._positions[key]
            elif market == Market.SWAP:
                self._positions[key] = Position(
                    pair=fill.pair,
                    market=market,
                    side=Side.SELL,
                    avg_entry=fill.price,
                    qty=fill.qty,
                )

    @staticmethod
    def _split_pair(pair: str) -> tuple[str, str]:
        parts = pair.split("-")
        return parts[0], parts[1] if len(parts) > 1 else "USDT"

    @staticmethod
    def _quote_asset(pair: str) -> str:
        parts = pair.split("-")
        return parts[1] if len(parts) > 1 else "USDT"
        return parts[0], parts[1] if len(parts) > 1 else "USDT"

    @staticmethod
    def _quote_asset(pair: str) -> str:
        parts = pair.split("-")
        return parts[1] if len(parts) > 1 else "USDT"
