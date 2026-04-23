"""OKX WebSocket v5 client for real-time data and order updates."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from decimal import Decimal
from typing import Any

import orjson
import websockets
from websockets.asyncio.client import ClientConnection

from ccq.core.models import Candle, Fill, Tick
from ccq.exchange.okx_auth import OKXAuth

logger = logging.getLogger(__name__)

Callback = Callable[[Any], Coroutine[Any, Any, None]]


class OKXWebSocketClient:
    """Async WebSocket client for OKX v5 public and private channels."""

    def __init__(
        self,
        public_url: str,
        private_url: str,
        auth: OKXAuth,
        simulated: bool = False,
    ) -> None:
        self._public_url = public_url
        self._private_url = private_url
        self._auth = auth
        self._simulated = simulated

        self._public_ws: ClientConnection | None = None
        self._private_ws: ClientConnection | None = None
        self._running = False

        # Channel -> list of callbacks
        self._callbacks: dict[str, list[Callback]] = {}
        self._subscriptions: list[dict[str, Any]] = []
        self._private_subscriptions: list[dict[str, Any]] = []

    async def start(self) -> None:
        """Start WebSocket connections and message loops."""
        self._running = True
        # Launch connection tasks
        asyncio.create_task(self._run_public())
        asyncio.create_task(self._run_private())

    async def stop(self) -> None:
        """Gracefully stop WebSocket connections."""
        self._running = False
        for ws in (self._public_ws, self._private_ws):
            if ws:
                await ws.close()

    def on_ticker(self, callback: Callback) -> None:
        self._callbacks.setdefault("ticker", []).append(callback)

    def on_candle(self, callback: Callback) -> None:
        self._callbacks.setdefault("candle", []).append(callback)

    def on_order(self, callback: Callback) -> None:
        self._callbacks.setdefault("orders", []).append(callback)

    def on_fill(self, callback: Callback) -> None:
        self._callbacks.setdefault("fills", []).append(callback)

    async def subscribe_tickers(self, pairs: list[str], market: str) -> None:
        for pair in pairs:
            inst_id = f"{pair}-SWAP" if market == "swap" and not pair.endswith("-SWAP") else pair
            sub = {"channel": "tickers", "instId": inst_id}
            self._subscriptions.append(sub)
        if self._public_ws:
            await self._send_subscribe(self._public_ws, self._subscriptions[-len(pairs):])

    async def subscribe_candles(
        self, pairs: list[str], interval: str, market: str
    ) -> None:
        channel = f"candle{interval}"
        for pair in pairs:
            inst_id = f"{pair}-SWAP" if market == "swap" and not pair.endswith("-SWAP") else pair
            sub = {"channel": channel, "instId": inst_id}
            self._subscriptions.append(sub)
        if self._public_ws:
            await self._send_subscribe(self._public_ws, self._subscriptions[-len(pairs):])

    async def subscribe_orders(self, market: str) -> None:
        inst_type = "SWAP" if market == "swap" else "SPOT"
        sub = {"channel": "orders", "instType": inst_type}
        self._private_subscriptions.append(sub)
        if self._private_ws:
            await self._send_subscribe(self._private_ws, [sub])

    # --- Internal methods ---

    async def _run_public(self) -> None:
        backoff = 1.0
        while self._running:
            try:
                extra_headers = {}
                if self._simulated:
                    extra_headers["x-simulated-trading"] = "1"
                async with websockets.connect(
                    self._public_url,
                    additional_headers=extra_headers,
                    ping_interval=20,
                    ping_timeout=10,
                ) as ws:
                    self._public_ws = ws
                    backoff = 1.0
                    logger.info("Public WebSocket connected")

                    # Re-subscribe on reconnect
                    if self._subscriptions:
                        await self._send_subscribe(ws, self._subscriptions)

                    async for raw_msg in ws:
                        await self._handle_message(raw_msg)

            except (websockets.ConnectionClosed, OSError) as e:
                logger.warning("Public WS disconnected: %s, reconnecting in %.0fs", e, backoff)
            except Exception:
                logger.exception("Public WS unexpected error")

            if self._running:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
        self._public_ws = None

    async def _run_private(self) -> None:
        backoff = 1.0
        while self._running:
            try:
                extra_headers = {}
                if self._simulated:
                    extra_headers["x-simulated-trading"] = "1"
                async with websockets.connect(
                    self._private_url,
                    additional_headers=extra_headers,
                    ping_interval=20,
                    ping_timeout=10,
                ) as ws:
                    self._private_ws = ws
                    backoff = 1.0

                    # Authenticate
                    await self._login(ws)
                    logger.info("Private WebSocket connected and authenticated")

                    # Re-subscribe on reconnect
                    if self._private_subscriptions:
                        await self._send_subscribe(ws, self._private_subscriptions)

                    async for raw_msg in ws:
                        await self._handle_message(raw_msg)

            except (websockets.ConnectionClosed, OSError) as e:
                logger.warning("Private WS disconnected: %s, reconnecting in %.0fs", e, backoff)
            except Exception:
                logger.exception("Private WS unexpected error")

            if self._running:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)
        self._private_ws = None

    async def _login(self, ws: ClientConnection) -> None:
        params = self._auth.ws_login_params()
        msg = {
            "op": "login",
            "args": [params],
        }
        await ws.send(orjson.dumps(msg))
        # Wait for login response
        raw = await asyncio.wait_for(ws.recv(), timeout=10)
        resp = orjson.loads(raw)
        if resp.get("event") != "login" or resp.get("code") != "0":
            raise ConnectionError(f"WS login failed: {resp}")

    async def _send_subscribe(
        self, ws: ClientConnection, args: list[dict[str, Any]]
    ) -> None:
        msg = {"op": "subscribe", "args": args}
        await ws.send(orjson.dumps(msg))

    async def _handle_message(self, raw: str | bytes) -> None:
        try:
            data = orjson.loads(raw)
        except Exception:
            return

        # Skip event responses (subscribe, login, etc.)
        if "event" in data:
            return

        arg = data.get("arg", {})
        channel: str = arg.get("channel", "")
        inst_id: str = arg.get("instId", "")
        items: list[Any] = data.get("data", [])

        if not items:
            return

        # Dispatch based on channel
        if channel == "tickers":
            await self._dispatch_tickers(inst_id, items)
        elif channel.startswith("candle"):
            interval = channel.replace("candle", "")
            await self._dispatch_candles(inst_id, interval, items)
        elif channel == "orders":
            await self._dispatch_orders(items)

    async def _dispatch_tickers(self, inst_id: str, items: list[dict[str, Any]]) -> None:
        pair = inst_id.replace("-SWAP", "") if inst_id.endswith("-SWAP") else inst_id
        for t in items:
            tick = Tick(
                pair=pair,
                ts=int(t["ts"]),
                bid=Decimal(t["bidPx"]) if t.get("bidPx") else Decimal("0"),
                ask=Decimal(t["askPx"]) if t.get("askPx") else Decimal("0"),
                last=Decimal(t["last"]),
                bid_sz=Decimal(t["bidSz"]) if t.get("bidSz") else Decimal("0"),
                ask_sz=Decimal(t["askSz"]) if t.get("askSz") else Decimal("0"),
            )
            for cb in self._callbacks.get("ticker", []):
                await cb(tick)

    async def _dispatch_candles(
        self, inst_id: str, interval: str, items: list[list[str]]
    ) -> None:
        pair = inst_id.replace("-SWAP", "") if inst_id.endswith("-SWAP") else inst_id
        for row in items:
            candle = Candle(
                pair=pair,
                interval=interval,
                ts=int(row[0]),
                open=Decimal(row[1]),
                high=Decimal(row[2]),
                low=Decimal(row[3]),
                close=Decimal(row[4]),
                volume=Decimal(row[5]),
            )
            for cb in self._callbacks.get("candle", []):
                await cb(candle)

    async def _dispatch_orders(self, items: list[dict[str, Any]]) -> None:
        for o in items:
            # Dispatch fill if filled
            fill_px = o.get("fillPx", "")
            fill_sz = o.get("fillSz", "")
            if fill_px and fill_sz and Decimal(fill_sz) > 0:
                inst_id = o.get("instId", "")
                pair = inst_id.replace("-SWAP", "") if inst_id.endswith("-SWAP") else inst_id
                fill = Fill(
                    id=o.get("tradeId", ""),
                    order_id=o.get("ordId", ""),
                    exchange_fill_id=o.get("tradeId", ""),
                    pair=pair,
                    side=o.get("side", "buy"),
                    price=Decimal(fill_px),
                    qty=Decimal(fill_sz),
                    fee=Decimal(o.get("fillFee", "0") or "0"),
                    fee_asset=o.get("fillFeeCcy", ""),
                    timestamp=int(o.get("fillTime", "0") or "0"),
                )
                for cb in self._callbacks.get("fills", []):
                    await cb(fill)

            # Always dispatch order update
            for cb in self._callbacks.get("orders", []):
                await cb(o)
