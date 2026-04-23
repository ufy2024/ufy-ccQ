"""CLI entrypoint: python -m ccq"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="CCQ - Crypto-Coin Quant Trading System")
    sub = parser.add_subparsers(dest="command")

    # Run command
    run_parser = sub.add_parser("run", help="Start the live trading system")
    cfg_help = "Config file path"
    cfg_default = "config/settings.toml"
    run_parser.add_argument("-c", "--config", default=cfg_default, help=cfg_help)

    # Backtest command
    bt_parser = sub.add_parser("backtest", help="Run a backtest")
    bt_parser.add_argument("-c", "--config", default=cfg_default, help=cfg_help)
    bt_parser.add_argument("-s", "--strategy", required=True, help="Strategy name")
    bt_parser.add_argument("-p", "--pair", default="ETH-BTC", help="Trading pair")
    bt_parser.add_argument("-m", "--market", default="spot", help="Market type")

    # Fetch data command
    fetch_parser = sub.add_parser("fetch", help="Fetch historical data")
    fetch_parser.add_argument("-c", "--config", default=cfg_default, help=cfg_help)
    fetch_parser.add_argument("-p", "--pair", default="ETH-BTC", help="Trading pair")
    fetch_parser.add_argument("--start", required=True, help="Start date (YYYY-MM-DD)")
    fetch_parser.add_argument("--end", required=True, help="End date (YYYY-MM-DD)")
    fetch_parser.add_argument("-i", "--interval", default="1m", help="Candle interval")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if args.command == "run":
        asyncio.run(_cmd_run(args))
    elif args.command == "backtest":
        asyncio.run(_cmd_backtest(args))
    elif args.command == "fetch":
        asyncio.run(_cmd_fetch(args))


async def _cmd_run(args: argparse.Namespace) -> None:
    from ccq.app import App
    from ccq.config.settings import load_settings

    settings = load_settings(args.config)
    app = App(settings)
    await app.run_forever()


async def _cmd_backtest(args: argparse.Namespace) -> None:

    from ccq.backtest.engine import BacktestEngine
    from ccq.config.settings import load_settings
    from ccq.core.enums import Market
    from ccq.data.store import DataStore
    from ccq.persistence.database import Database
    from ccq.persistence.repositories import CandleRepository
    from ccq.strategy.registry import discover_builtin_strategies, get_strategy_class
    from ccq.utils.time_utils import date_str_to_ms

    settings = load_settings(args.config)

    # Discover strategies
    discover_builtin_strategies()
    cls = get_strategy_class(args.strategy)
    if cls is None:
        print(f"Strategy '{args.strategy}' not found. Available: ", end="")
        from ccq.strategy.registry import list_strategies

        print(", ".join(list_strategies().keys()))
        sys.exit(1)

    # Find strategy config
    strat_params: dict = {}
    for sc in settings.strategies:
        if sc.name == args.strategy:
            strat_params = sc.params
            break

    strategy = cls(
        pairs=[args.pair],
        market=Market(args.market),
        params=strat_params,
    )

    # Load candle data from DB
    db = Database(settings.database.path)
    await db.connect()
    candle_repo = CandleRepository(db)
    store = DataStore(candle_repo)

    start_ts = date_str_to_ms(settings.backtest.start_date)
    end_ts = date_str_to_ms(settings.backtest.end_date)

    candles = await store.get_candles(
        args.pair,
        settings.data.default_interval,
        start_ts,
        end_ts,
        limit=1_000_000,
    )
    await db.close()

    if not candles:
        print(f"No candle data found for {args.pair}. Run 'ccq fetch' first.")
        sys.exit(1)

    print(f"Loaded {len(candles)} candles for backtest")

    # Run backtest
    engine = BacktestEngine(
        initial_capital=settings.backtest.initial_capital,
        fee_rate_maker=settings.backtest.fee_rate_maker,
        fee_rate_taker=settings.backtest.fee_rate_taker,
        slippage_bps=settings.backtest.slippage_bps,
    )
    report = await engine.run(strategy, candles, args.pair, args.market)
    print(report.summary())


async def _cmd_fetch(args: argparse.Namespace) -> None:
    from ccq.config.settings import load_settings
    from ccq.data.historical import HistoricalDataFetcher
    from ccq.data.store import DataStore
    from ccq.exchange.okx_auth import OKXAuth
    from ccq.exchange.okx_rest import OKXRestClient
    from ccq.persistence.database import Database
    from ccq.persistence.repositories import CandleRepository
    from ccq.utils.time_utils import date_str_to_ms

    settings = load_settings(args.config)

    # Database
    db = Database(settings.database.path)
    await db.connect()
    candle_repo = CandleRepository(db)
    store = DataStore(candle_repo)

    # Exchange client
    auth = OKXAuth(
        settings.okx_api_key,
        settings.okx_secret_key,
        settings.okx_passphrase,
    )
    client = OKXRestClient(
        base_url=settings.exchange.base_url,
        auth=auth,
        simulated=settings.exchange.simulated,
    )

    # Fetch
    fetcher = HistoricalDataFetcher(
        client=client,
        store=store,
        rate_limit_rps=settings.exchange.rate_limit_rps,
    )

    start_ts = date_str_to_ms(args.start)
    end_ts = date_str_to_ms(args.end)

    print(f"Fetching {args.pair} {args.interval} candles from {args.start} to {args.end}...")
    count = await fetcher.fetch_and_store(
        pair=args.pair,
        interval=args.interval,
        market="spot",
        start_ts=start_ts,
        end_ts=end_ts,
    )
    print(f"Fetched and stored {count} candles")

    await client.close()
    await db.close()


if __name__ == "__main__":
    main()
