"""OKX REST API v5 async client."""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Any

import aiohttp

from ccq.core.enums import Market, OrderStatus, OrderType, Side
from ccq.core.errors import (
    AuthenticationError,
    ExchangeError,
    InsufficientBalanceError,
    OrderError,
    RateLimitError,
)
from ccq.core.models import Candle, Order, Position, Tick
from ccq.exchange.base import ExchangeClient
from ccq.exchange.okx_auth import OKXAuth
from ccq.utils.retry import async_retry
from ccq.utils.time_utils import now_ms

logger = logging.getLogger(__name__)


def _inst_id(pair: str, market: str) -> str:
    """Convert pair+market to OKX instId (e.g. ETH-BTC-SWAP for swap)."""
    if market == Market.SWAP and not pair.endswith("-SWAP"):
        return f"{pair}-SWAP"
    return pair


_INST_TYPE_MAP = {"spot": "SPOT", "swap": "SWAP", "margin": "MARGIN", "futures": "FUTURES"}


def _inst_type(market: str) -> str:
    """Map market to OKX instType."""
    return _INST_TYPE_MAP.get(market, market.upper())


def _td_mode(market: str) -> str:
    """Map market to OKX tdMode for order placement."""
    return "cross" if market == Market.SWAP else "cash"


def _okx_side(side: str) -> str:
    return "buy" if side == Side.BUY else "sell"


def _okx_order_type(order_type: str) -> str:
    if order_type == OrderType.MARKET:
        return "market"
    if order_type == OrderType.POST_ONLY:
        return "post_only"
    return "limit"


class OKXRestClient(ExchangeClient):
    """Async OKX REST API v5 client."""

    def __init__(
        self,
        base_url: str,
        auth: OKXAuth,
        simulated: bool = False,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._auth = auth
        self._simulated = simulated
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make an authenticated request to OKX API."""
        import orjson

        url = self._base_url + path
        body_str = orjson.decode(orjson.encode(body)).strip() if body else ""
        # Build query string for GET requests
        if method == "GET" and params:
            qs = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
            sign_path = f"{path}?{qs}" if qs else path
            url = f"{url}?{qs}" if qs else url
        else:
            sign_path = path

        body_str = orjson.dumps(body).decode("utf-8") if body else ""

        headers = self._auth.headers(method, sign_path, body_str, self._simulated)
        session = await self._get_session()

        async with session.request(method, url, headers=headers, data=body_str if body_str else None) as resp:
            data: dict[str, Any] = await resp.json()

        code = data.get("code", "0")
        if code == "50111":
            raise AuthenticationError(data.get("msg", "Authentication failed"))
        if code in ("50011", "50013"):
            raise RateLimitError(retry_after=1.0)
        if code == "51008":
            raise InsufficientBalanceError(data.get("msg", "Insufficient balance"), code)
        if code != "0":
            msg = data.get("msg", "Unknown error")
            sdata = data.get("data", [{}])
            if sdata and isinstance(sdata, list) and sdata[0].get("sMsg"):
                msg = sdata[0]["sMsg"]
            raise ExchangeError(f"OKX API error [{code}]: {msg}")

        return data

    # --- Public endpoints ---

    @async_retry(max_retries=3, exceptions=(ExchangeError, aiohttp.ClientError))
    async def get_ticker(self, pair: str, market: str) -> Tick:
        inst_id = _inst_id(pair, market)
        data = await self._request("GET", "/api/v5/market/ticker", {"instId": inst_id})
        t = data["data"][0]
        return Tick(
            pair=pair,
            ts=int(t["ts"]),
            bid=Decimal(t["bidPx"]) if t["bidPx"] else Decimal("0"),
            ask=Decimal(t["askPx"]) if t["askPx"] else Decimal("0"),
            last=Decimal(t["last"]),
            bid_sz=Decimal(t["bidSz"]) if t.get("bidSz") else Decimal("0"),
            ask_sz=Decimal(t["askSz"]) if t.get("askSz") else Decimal("0"),
        )

    @async_retry(max_retries=3, exceptions=(ExchangeError, aiohttp.ClientError))
    async def get_candles(self, pair: str, interval: str, market: str, limit: int = 100) -> list[Candle]:
        inst_id = _inst_id(pair, market)
        data = await self._request(
            "GET",
            "/api/v5/market/candles",
            {"instId": inst_id, "bar": interval, "limit": str(limit)},
        )
        candles: list[Candle] = []
        for row in data.get("data", []):
            candles.append(
                Candle(
                    pair=pair,
                    interval=interval,
                    ts=int(row[0]),
                    open=Decimal(row[1]),
                    high=Decimal(row[2]),
                    low=Decimal(row[3]),
                    close=Decimal(row[4]),
                    volume=Decimal(row[5]),
                )
            )
        candles.sort(key=lambda c: c.ts)
        return candles

    async def get_history_candles(
        self,
        pair: str,
        interval: str,
        market: str,
        after: int | None = None,
        before: int | None = None,
        limit: int = 100,
    ) -> list[Candle]:
        """Get historical candles with pagination support."""
        inst_id = _inst_id(pair, market)
        params: dict[str, Any] = {"instId": inst_id, "bar": interval, "limit": str(limit)}
        if after is not None:
            params["after"] = str(after)
        if before is not None:
            params["before"] = str(before)

        data = await self._request("GET", "/api/v5/market/history-candles", params)
        candles: list[Candle] = []
        for row in data.get("data", []):
            candles.append(
                Candle(
                    pair=pair,
                    interval=interval,
                    ts=int(row[0]),
                    open=Decimal(row[1]),
                    high=Decimal(row[2]),
                    low=Decimal(row[3]),
                    close=Decimal(row[4]),
                    volume=Decimal(row[5]),
                )
            )
        candles.sort(key=lambda c: c.ts)
        return candles

    # --- Private endpoints ---

    @async_retry(max_retries=2, exceptions=(ExchangeError, aiohttp.ClientError))
    async def place_order(
        self,
        pair: str,
        market: str,
        side: str,
        order_type: str,
        qty: Decimal,
        price: Decimal | None = None,
    ) -> Order:
        inst_id = _inst_id(pair, market)
        internal_id = uuid.uuid4().hex[:16]

        body: dict[str, Any] = {
            "instId": inst_id,
            "tdMode": _td_mode(market),
            "side": _okx_side(side),
            "ordType": _okx_order_type(order_type),
            "sz": str(qty),
            "clOrdId": internal_id,
        }
        if price is not None and order_type != OrderType.MARKET:
            body["px"] = str(price)

        data = await self._request("POST", "/api/v5/trade/order", body=body)
        result = data["data"][0]
        exchange_id = result.get("ordId", "")

        if result.get("sCode", "0") != "0":
            raise OrderError(
                result.get("sMsg", "Order failed"),
                result.get("sCode", ""),
            )

        ts = now_ms()
        return Order(
            id=internal_id,
            exchange_id=exchange_id,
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

    @async_retry(max_retries=2, exceptions=(ExchangeError, aiohttp.ClientError))
    async def cancel_order(self, order_id: str, pair: str, market: str) -> bool:
        inst_id = _inst_id(pair, market)
        try:
            await self._request(
                "POST",
                "/api/v5/trade/cancel-order",
                body={"instId": inst_id, "ordId": order_id},
            )
            return True
        except ExchangeError:
            logger.warning("Failed to cancel order %s", order_id)
            return False

    @async_retry(max_retries=3, exceptions=(ExchangeError, aiohttp.ClientError))
    async def get_balances(self) -> dict[str, Decimal]:
        data = await self._request("GET", "/api/v5/account/balance")
        balances: dict[str, Decimal] = {}
        for detail in data.get("data", [{}])[0].get("details", []):
            ccy = detail["ccy"]
            avail = Decimal(detail.get("availBal", "0"))
            if avail > 0:
                balances[ccy] = avail
        return balances

    @async_retry(max_retries=3, exceptions=(ExchangeError, aiohttp.ClientError))
    async def get_positions(self, market: str | None = None) -> list[Position]:
        params = {"instType": _inst_type(market)} if market else {}
        data = await self._request("GET", "/api/v5/account/positions", params or None)
        positions: list[Position] = []
        for p in data.get("data", []):
            pos_qty = Decimal(p.get("pos", "0"))
            if pos_qty == 0:
                continue
            inst_id: str = p["instId"]
            pair = inst_id.replace("-SWAP", "") if inst_id.endswith("-SWAP") else inst_id
            mkt = market if market else p.get("instType", "").lower()

            positions.append(
                Position(
                    pair=pair,
                    market=mkt,
                    side=Side.BUY if p.get("posSide", "long") == "long" else Side.SELL,
                    avg_entry=Decimal(p.get("avgPx", "0")),
                    qty=abs(pos_qty),
                    unrealized_pnl=Decimal(p.get("upl", "0")),
                    leverage=Decimal(p.get("lever", "1")),
                )
            )
        return positions

    @async_retry(max_retries=2, exceptions=(ExchangeError, aiohttp.ClientError))
    async def get_order(self, order_id: str, pair: str, market: str) -> Order | None:
        inst_id = _inst_id(pair, market)
        try:
            data = await self._request(
                "GET",
                "/api/v5/trade/order",
                {"instId": inst_id, "ordId": order_id},
            )
        except ExchangeError:
            return None

        if not data.get("data"):
            return None

        o = data["data"][0]
        status_map = {
            "live": OrderStatus.PENDING,
            "partially_filled": OrderStatus.PARTIALLY_FILLED,
            "filled": OrderStatus.FILLED,
            "canceled": OrderStatus.CANCELLED,
            "cancelled": OrderStatus.CANCELLED,
        }
        return Order(
            id=o.get("clOrdId", ""),
            exchange_id=o["ordId"],
            pair=pair,
            market=market,
            side=Side.BUY if o["side"] == "buy" else Side.SELL,
            order_type=o.get("ordType", "limit"),
            price=Decimal(o["px"]) if o.get("px") and o["px"] != "" else None,
            qty=Decimal(o["sz"]),
            status=status_map.get(o.get("state", ""), OrderStatus.PENDING),
            strategy="",
            created_at=int(o.get("cTime", "0")),
            updated_at=int(o.get("uTime", "0")),
        )
