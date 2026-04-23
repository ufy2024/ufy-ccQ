"""Trend-Following MA Crossover Strategy.

Uses fast/slow EMA crossover to identify trend direction.
- Golden cross (fast > slow): go long
- Death cross (fast < slow): close long / go short (swap only)
- ATR-based trailing stop for risk management
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from ccq.core.enums import Market, OrderType, Side
from ccq.core.models import Candle, Signal
from ccq.strategy.base import Strategy
from ccq.strategy.registry import register_strategy


def _ema(series: pd.Series, period: int) -> pd.Series:
    """Calculate Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range."""
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.rolling(window=period).mean()


@register_strategy
class TrendMAStrategy(Strategy):
    _registry_name = "trend_ma"

    def __init__(
        self,
        pairs: list[str] | None = None,
        market: Market = Market.SWAP,
        params: dict[str, Any] | None = None,
    ) -> None:
        self._pairs = pairs or ["ETH-BTC"]
        self._market = market
        p = params or self.default_params()
        self._fast_period: int = int(p.get("fast_period", 12))
        self._slow_period: int = int(p.get("slow_period", 26))
        self._atr_multiplier: Decimal = Decimal(str(p.get("atr_stop_multiplier", 2.0)))
        self._position_pct: Decimal = Decimal(str(p.get("position_pct", "0.1")))
        self._prev_signal: str = ""  # "long" or "short" or ""

    @property
    def name(self) -> str:
        return "trend_ma"

    @property
    def pairs(self) -> list[str]:
        return self._pairs

    @property
    def market(self) -> Market:
        return self._market

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {
            "fast_period": 12,
            "slow_period": 26,
            "atr_stop_multiplier": 2.0,
            "position_pct": "0.1",
        }

    async def on_candle(self, ctx: Any, candle: Candle) -> list[Signal]:
        if candle.pair not in self._pairs:
            return []

        df = ctx.candles_df(candle.pair)
        if len(df) < self._slow_period + 5:
            return []

        # Calculate indicators
        df["ema_fast"] = _ema(df["close"], self._fast_period)
        df["ema_slow"] = _ema(df["close"], self._slow_period)
        df["atr"] = _atr(df)

        current = df.iloc[-1]
        prev = df.iloc[-2]

        fast_now = current["ema_fast"]
        slow_now = current["ema_slow"]
        fast_prev = prev["ema_fast"]
        slow_prev = prev["ema_slow"]
        atr_val = current["atr"]

        signals: list[Signal] = []
        position = ctx.position(candle.pair, self._market)

        # Golden cross: fast crosses above slow
        if fast_prev <= slow_prev and fast_now > slow_now:
            # Close short if exists
            if position and position.side == Side.SELL:
                signals.append(
                    Signal(
                        pair=candle.pair,
                        market=self._market,
                        side=Side.BUY,
                        qty=position.qty,
                        order_type=OrderType.MARKET,
                        strategy=self.name,
                        reason="close_short_golden_cross",
                    )
                )

            # Open long
            equity = ctx.equity()
            qty = (equity * self._position_pct) / candle.close if candle.close > 0 else Decimal("0")
            if qty > 0:
                signals.append(
                    Signal(
                        pair=candle.pair,
                        market=self._market,
                        side=Side.BUY,
                        qty=qty,
                        order_type=OrderType.MARKET,
                        strategy=self.name,
                        reason="golden_cross",
                        metadata={"atr_stop": float(candle.close) - float(atr_val) * float(self._atr_multiplier)},
                    )
                )
            self._prev_signal = "long"

        # Death cross: fast crosses below slow
        elif fast_prev >= slow_prev and fast_now < slow_now:
            # Close long if exists
            if position and position.side == Side.BUY:
                signals.append(
                    Signal(
                        pair=candle.pair,
                        market=self._market,
                        side=Side.SELL,
                        qty=position.qty,
                        order_type=OrderType.MARKET,
                        strategy=self.name,
                        reason="close_long_death_cross",
                    )
                )

            # Open short (only for swap/futures)
            if self._market == Market.SWAP:
                equity = ctx.equity()
                qty = (equity * self._position_pct) / candle.close if candle.close > 0 else Decimal("0")
                if qty > 0:
                    signals.append(
                        Signal(
                            pair=candle.pair,
                            market=self._market,
                            side=Side.SELL,
                            qty=qty,
                            order_type=OrderType.MARKET,
                            strategy=self.name,
                            reason="death_cross",
                            metadata={"atr_stop": float(candle.close) + float(atr_val) * float(self._atr_multiplier)},
                        )
                    )
            self._prev_signal = "short"

        # ATR trailing stop check
        elif position and atr_val and atr_val > 0:
            stop_distance = float(atr_val) * float(self._atr_multiplier)
            if position.side == Side.BUY:
                stop_price = float(candle.close) - stop_distance
                if float(candle.low) <= stop_price:
                    signals.append(
                        Signal(
                            pair=candle.pair,
                            market=self._market,
                            side=Side.SELL,
                            qty=position.qty,
                            order_type=OrderType.MARKET,
                            strategy=self.name,
                            reason="atr_trailing_stop_long",
                        )
                    )
            elif position.side == Side.SELL:
                stop_price = float(candle.close) + stop_distance
                if float(candle.high) >= stop_price:
                    signals.append(
                        Signal(
                            pair=candle.pair,
                            market=self._market,
                            side=Side.BUY,
                            qty=position.qty,
                            order_type=OrderType.MARKET,
                            strategy=self.name,
                            reason="atr_trailing_stop_short",
                        )
                    )

        return signals
