"""Application orchestrator — wires all components and manages lifecycle."""

from __future__ import annotations

import asyncio
import logging
import signal

from ccq.config.settings import Settings, load_settings
from ccq.core.enums import Market
from ccq.core.events import CandleEvent, FillEvent, SignalEvent
from ccq.data.feed import DataFeed
from ccq.data.store import DataStore
from ccq.engine.event_bus import EventBus
from ccq.engine.executor import OrderExecutor
from ccq.engine.portfolio import Portfolio
from ccq.exchange.okx_auth import OKXAuth
from ccq.exchange.okx_rest import OKXRestClient
from ccq.exchange.okx_ws import OKXWebSocketClient
from ccq.persistence.database import Database
from ccq.persistence.repositories import CandleRepository, StrategyStateRepository
from ccq.risk.manager import RiskManager
from ccq.strategy.base import Strategy
from ccq.strategy.context import StrategyContext
from ccq.strategy.registry import discover_builtin_strategies, get_strategy_class

logger = logging.getLogger(__name__)


class App:
    """Main application — orchestrates all components."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or load_settings()
        self._db: Database | None = None
        self._event_bus = EventBus()
        self._exchange: OKXRestClient | None = None
        self._ws: OKXWebSocketClient | None = None
        self._data_feed: DataFeed | None = None
        self._portfolio: Portfolio | None = None
        self._executor: OrderExecutor | None = None
        self._risk_manager: RiskManager | None = None
        self._strategies: list[tuple[Strategy, StrategyContext]] = []
        self._running = False

    async def start(self) -> None:
        """Start the trading system."""
        logger.info("Starting CCQ Trading System (mode=%s)", self._settings.app.mode)

        # 1. Database
        self._db = Database(self._settings.database.path)
        await self._db.connect()

        # 2. Exchange client
        auth = OKXAuth(
            self._settings.okx_api_key,
            self._settings.okx_secret_key,
            self._settings.okx_passphrase,
        )
        self._exchange = OKXRestClient(
            base_url=self._settings.exchange.base_url,
            auth=auth,
            simulated=self._settings.exchange.simulated,
        )

        # 3. Data layer
        candle_repo = CandleRepository(self._db)
        store = DataStore(candle_repo)
        self._data_feed = DataFeed(
            store=store,
            lookback_bars=self._settings.data.lookback_bars,
        )
        self._data_feed.set_publisher(self._event_bus.publish)

        # 4. Portfolio
        try:
            balances = await self._exchange.get_balances()
        except Exception:
            logger.warning("Could not fetch balances, starting with empty portfolio")
            balances = {}
        self._portfolio = Portfolio(initial_balances=balances)

        # 5. Risk manager
        self._risk_manager = RiskManager(
            portfolio=self._portfolio,
            config=self._settings.risk,
            publish=self._event_bus.publish,
        )

        # 6. Order executor
        self._executor = OrderExecutor(
            exchange=self._exchange,
            risk_check=self._risk_manager.pre_trade_check,
            publish=self._event_bus.publish,
        )

        # 7. Wire up EventBus
        self._event_bus.subscribe(FillEvent, self._portfolio.on_fill)
        self._event_bus.subscribe(SignalEvent, self._executor.on_signal)

        # 8. Discover and instantiate strategies
        discover_builtin_strategies()
        state_repo = StrategyStateRepository(self._db)

        for strat_cfg in self._settings.strategies:
            if not strat_cfg.enabled:
                continue
            cls = get_strategy_class(strat_cfg.name)
            if cls is None:
                logger.warning("Strategy '%s' not found in registry", strat_cfg.name)
                continue

            strategy = cls(
                pairs=strat_cfg.pairs,
                market=Market(strat_cfg.market),
                params=strat_cfg.params,
            )
            ctx = StrategyContext(
                strategy_name=strategy.name,
                params=strat_cfg.params,
                data_feed=self._data_feed,
                portfolio=self._portfolio,
                state_repo=state_repo,
            )
            await strategy.on_init(ctx)
            self._strategies.append((strategy, ctx))

            # Subscribe strategy to candle events
            async def _on_candle(
                event: CandleEvent,
                s: Strategy = strategy,
                c: StrategyContext = ctx,
            ) -> None:
                signals = await s.on_candle(c, event.candle)
                for sig in signals:
                    await self._event_bus.publish(SignalEvent(ts=event.ts, signal=sig))

            self._event_bus.subscribe(CandleEvent, _on_candle)
            logger.info(
                "Strategy '%s' activated on %s (%s)",
                strategy.name,
                strat_cfg.pairs,
                strat_cfg.market,
            )

        # 9. Start EventBus
        self._event_bus.start()

        # 10. Preload data
        for pair in self._settings.data.pairs:
            await self._data_feed.preload(pair, self._settings.data.default_interval)

        # 11. Start WebSocket
        self._ws = OKXWebSocketClient(
            public_url=self._settings.exchange.ws_url_public,
            private_url=self._settings.exchange.ws_url_private,
            auth=auth,
            simulated=self._settings.exchange.simulated,
        )
        self._ws.on_candle(self._data_feed.on_candle)
        self._ws.on_ticker(self._data_feed.on_tick)
        self._ws.on_order(self._executor.on_order_update)

        await self._ws.start()

        # Subscribe to market data
        for pair in self._settings.data.pairs:
            await self._ws.subscribe_candles([pair], self._settings.data.default_interval, "spot")
            await self._ws.subscribe_tickers([pair], "spot")

        # Subscribe to order updates
        await self._ws.subscribe_orders("spot")

        # 12. Start dashboard if enabled
        if self._settings.dashboard.enabled:
            await self._start_dashboard()

        self._running = True
        logger.info("CCQ Trading System started successfully")

    async def _start_dashboard(self) -> None:
        """Start the FastAPI dashboard server in the background."""
        try:
            import uvicorn

            from ccq.dashboard.server import create_app

            app = create_app(
                portfolio=self._portfolio,
                event_bus=self._event_bus,
                strategies=[(s.name, s) for s, _ in self._strategies],
                settings=self._settings,
                db=self._db,
            )
            config = uvicorn.Config(
                app=app,
                host=self._settings.dashboard.host,
                port=self._settings.dashboard.port,
                log_level="warning",
            )
            server = uvicorn.Server(config)

            async def _safe_serve() -> None:
                try:
                    await server.serve()
                except SystemExit:
                    logger.warning("Dashboard server exited (port may be in use)")
                except Exception:
                    logger.warning("Dashboard server error", exc_info=True)

            asyncio.create_task(_safe_serve())
            logger.info(
                "Dashboard started at http://%s:%d",
                self._settings.dashboard.host,
                self._settings.dashboard.port,
            )
        except Exception:
            logger.warning("Failed to start dashboard", exc_info=True)

    async def stop(self) -> None:
        """Gracefully stop the trading system."""
        logger.info("Stopping CCQ Trading System...")
        self._running = False

        # Stop strategies
        for strategy, ctx in self._strategies:
            try:
                await strategy.on_stop(ctx)
            except Exception:
                logger.exception("Error stopping strategy %s", strategy.name)

        # Cancel pending orders
        if self._executor:
            count = await self._executor.cancel_all()
            if count:
                logger.info("Cancelled %d pending orders", count)

        # Stop WebSocket
        if self._ws:
            await self._ws.stop()

        # Stop EventBus
        await self._event_bus.stop()

        # Close exchange session
        if self._exchange:
            await self._exchange.close()

        # Close database
        if self._db:
            await self._db.close()

        logger.info("CCQ Trading System stopped")

    async def run_forever(self) -> None:
        """Run until interrupted."""
        await self.start()

        # Set up signal handlers
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(self.stop()))

        # Keep running
        try:
            while self._running:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass
        finally:
            if self._running:
                await self.stop()
