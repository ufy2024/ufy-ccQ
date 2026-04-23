"""Event-driven backtest engine.

Replays historical candles through strategies using a SimulatedExchange,
producing an equity curve and performance report.
"""

from __future__ import annotations

import logging
from collections import deque
from decimal import Decimal
from typing import Any

from ccq.backtest.report import BacktestReport, generate_report
from ccq.backtest.sim_exchange import SimulatedExchange
from ccq.core.events import FillEvent
from ccq.core.models import Candle
from ccq.engine.portfolio import Portfolio
from ccq.strategy.base import Strategy
from ccq.strategy.context import StrategyContext

logger = logging.getLogger(__name__)


class BacktestEngine:
    """Replays historical data through strategies for backtesting.

    Uses the same Strategy + StrategyContext interface as live trading,
    with a SimulatedExchange instead of the real OKX client.
    """

    def __init__(
        self,
        initial_capital: Decimal = Decimal("1.0"),
        fee_rate_maker: Decimal = Decimal("0.001"),
        fee_rate_taker: Decimal = Decimal("0.0015"),
        slippage_bps: int = 5,
        lookback_bars: int = 500,
    ) -> None:
        self._initial_capital = initial_capital
        self._fee_maker = fee_rate_maker
        self._fee_taker = fee_rate_taker
        self._slippage_bps = slippage_bps
        self._lookback = lookback_bars

    async def run(
        self,
        strategy: Strategy,
        candles: list[Candle],
        pair: str = "ETH-BTC",
        market: str = "spot",
    ) -> BacktestReport:
        """Run a backtest with the given strategy and candle data.

        Args:
            strategy: Strategy instance to test
            candles: Historical candle data, sorted by timestamp ascending
            pair: Trading pair
            market: Market type

        Returns:
            BacktestReport with performance metrics
        """
        if not candles:
            logger.warning("No candle data provided for backtest")
            return BacktestReport(strategy_name=strategy.name, pair=pair)

        # Determine base/quote from pair
        parts = pair.split("-")
        quote = parts[1] if len(parts) > 1 else "USDT"

        # Initialize simulated exchange
        sim_exchange = SimulatedExchange(
            initial_balances={quote: self._initial_capital},
            fee_rate_maker=self._fee_maker,
            fee_rate_taker=self._fee_taker,
            slippage_bps=self._slippage_bps,
        )

        # Set up data feed with in-memory rolling window
        # We don't need a real DataStore for backtesting
        data_feed = _InMemoryDataFeed(lookback=self._lookback)

        # Set up portfolio
        portfolio = Portfolio(initial_balances={quote: self._initial_capital})

        # Create strategy context
        ctx = StrategyContext(
            strategy_name=strategy.name,
            params=strategy.default_params(),
            data_feed=data_feed,
            portfolio=portfolio,
        )

        # Initialize strategy
        await strategy.on_init(ctx)

        # Track equity curve
        equity_curve: list[dict[str, Any]] = []

        logger.info(
            "Starting backtest: %s on %s, %d candles, capital=%s %s",
            strategy.name,
            pair,
            len(candles),
            self._initial_capital,
            quote,
        )

        # Replay candles
        for i, candle in enumerate(candles):
            # Update simulated exchange
            sim_exchange.set_candle(candle)

            # Process pending limit orders
            limit_fills = sim_exchange.process_pending_orders(candle)
            for fill in limit_fills:
                await portfolio.on_fill(FillEvent(ts=fill.timestamp, fill=fill))
                await strategy.on_fill(ctx, fill)

            # Feed candle to data feed
            data_feed.append_candle(candle)

            # Run strategy
            signals = await strategy.on_candle(ctx, candle)

            # Execute signals
            for signal in signals:
                try:
                    order = await sim_exchange.place_order(
                        pair=signal.pair,
                        market=signal.market,
                        side=signal.side,
                        order_type=signal.order_type,
                        qty=signal.qty,
                        price=signal.price,
                    )
                    # If market order, it's already filled
                    if order.status == "filled":
                        fills = sim_exchange.all_fills
                        if fills:
                            latest_fill = fills[-1]
                            await portfolio.on_fill(
                                FillEvent(ts=latest_fill.timestamp, fill=latest_fill)
                            )
                            await strategy.on_fill(ctx, latest_fill)
                except Exception as e:
                    logger.debug("Backtest order failed: %s", e)

            # Record equity
            balances = await sim_exchange.get_balances()
            # Calculate total equity in quote currency
            total_equity = balances.get(quote, Decimal("0"))
            # Add value of open positions
            for pos in sim_exchange.all_positions:
                if pos.side == "buy":
                    total_equity += pos.qty * candle.close
                else:
                    total_equity += pos.qty * (2 * pos.avg_entry - candle.close)

            # Also add base asset value for spot
            base = parts[0] if len(parts) > 0 else ""
            if base in balances:
                total_equity += balances[base] * candle.close

            equity_curve.append({
                "ts": candle.ts,
                "equity": float(total_equity),
                "price": float(candle.close),
            })

            if (i + 1) % 10000 == 0:
                logger.info("Backtest progress: %d/%d bars", i + 1, len(candles))

        # Stop strategy
        await strategy.on_stop(ctx)

        # Generate report
        report = generate_report(
            strategy_name=strategy.name,
            pair=pair,
            initial_capital=self._initial_capital,
            equity_curve=equity_curve,
            fills=sim_exchange.all_fills,
            start_ts=candles[0].ts,
            end_ts=candles[-1].ts,
        )

        logger.info("Backtest complete:\n%s", report.summary())
        return report


class _InMemoryDataFeed:
    """Minimal DataFeed implementation for backtesting (no DB needed)."""

    def __init__(self, lookback: int = 500) -> None:
        self._lookback = lookback
        self._windows: dict[tuple[str, str], deque[Candle]] = {}

    def append_candle(self, candle: Candle) -> None:
        key = (candle.pair, candle.interval)
        if key not in self._windows:
            self._windows[key] = deque(maxlen=self._lookback)
        self._windows[key].append(candle)

    def get_candles(self, pair: str, interval: str = "1m") -> list[Candle]:
        key = (pair, interval)
        return list(self._windows.get(key, []))

    def get_latest_tick(self, pair: str) -> None:
        return None
