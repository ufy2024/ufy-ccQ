"""Grid Trading Strategy.

Places a grid of limit orders at fixed price intervals within a range.
When an order fills, a corresponding reverse order is placed at the next grid level.
Works best in ranging/sideways markets.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ccq.core.enums import Market, OrderType, Side
from ccq.core.models import Candle, Fill, Signal
from ccq.strategy.base import Strategy
from ccq.strategy.registry import register_strategy


@register_strategy
class GridStrategy(Strategy):
    _registry_name = "grid"

    def __init__(
        self,
        pairs: list[str] | None = None,
        market: Market = Market.SPOT,
        params: dict[str, Any] | None = None,
    ) -> None:
        self._pairs = pairs or ["ETH-BTC"]
        self._market = market
        p = params or self.default_params()
        self._grid_count: int = int(p.get("grid_count", 20))
        self._upper: Decimal = Decimal(str(p.get("upper_price", "0.055")))
        self._lower: Decimal = Decimal(str(p.get("lower_price", "0.045")))
        self._qty: Decimal = Decimal(str(p.get("qty_per_grid", "0.1")))
        self._grid_levels: list[Decimal] = []
        self._initialized = False

    @property
    def name(self) -> str:
        return "grid"

    @property
    def pairs(self) -> list[str]:
        return self._pairs

    @property
    def market(self) -> Market:
        return self._market

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {
            "grid_count": 20,
            "upper_price": "0.055",
            "lower_price": "0.045",
            "qty_per_grid": "0.1",
        }

    async def on_init(self, ctx: Any) -> None:
        """Calculate grid levels."""
        step = (self._upper - self._lower) / self._grid_count
        self._grid_levels = [self._lower + step * i for i in range(self._grid_count + 1)]
        ctx.log.info(
            "Grid initialized: %d levels from %s to %s, step=%s",
            len(self._grid_levels),
            self._lower,
            self._upper,
            step,
        )
        self._initialized = True

    async def on_candle(self, ctx: Any, candle: Candle) -> list[Signal]:
        if not self._initialized or candle.pair not in self._pairs:
            return []

        signals: list[Signal] = []
        price = candle.close

        # Check if price is within our grid range
        if price < self._lower or price > self._upper:
            return []

        # Find the nearest grid levels above and below current price
        below_levels = [lv for lv in self._grid_levels if lv < price]
        above_levels = [lv for lv in self._grid_levels if lv > price]

        position = ctx.position(candle.pair, self._market)
        has_position = position is not None and position.qty > 0

        # Place buy orders at grid levels below current price
        if below_levels:
            nearest_below = max(below_levels)
            signals.append(
                Signal(
                    pair=candle.pair,
                    market=self._market,
                    side=Side.BUY,
                    qty=self._qty,
                    price=nearest_below,
                    order_type=OrderType.LIMIT,
                    strategy=self.name,
                    reason=f"grid_buy@{nearest_below}",
                )
            )

        # Place sell orders at grid levels above current price (if we have position)
        if above_levels and has_position:
            nearest_above = min(above_levels)
            sell_qty = min(self._qty, position.qty) if position else self._qty
            signals.append(
                Signal(
                    pair=candle.pair,
                    market=self._market,
                    side=Side.SELL,
                    qty=sell_qty,
                    price=nearest_above,
                    order_type=OrderType.LIMIT,
                    strategy=self.name,
                    reason=f"grid_sell@{nearest_above}",
                )
            )

        return signals

    async def on_fill(self, ctx: Any, fill: Fill) -> None:
        ctx.log.info("Grid fill: %s %s @ %s qty=%s", fill.side, fill.pair, fill.price, fill.qty)
