"""Mean Reversion Strategy using Bollinger Bands.

Enters when price touches the outer Bollinger Band, exits at the mean.
RSI confirmation filter prevents entering during strong trends.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from ccq.core.enums import Market, OrderType, Side
from ccq.core.models import Candle, Signal
from ccq.strategy.base import Strategy
from ccq.strategy.registry import register_strategy


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Relative Strength Index."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta).where(delta < 0, 0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


@register_strategy
class MeanRevBBStrategy(Strategy):
    _registry_name = "mean_rev_bb"

    def __init__(
        self,
        pairs: list[str] | None = None,
        market: Market = Market.SPOT,
        params: dict[str, Any] | None = None,
    ) -> None:
        self._pairs = pairs or ["ETH-BTC"]
        self._market = market
        p = params or self.default_params()
        self._bb_period: int = int(p.get("bb_period", 20))
        self._bb_std: float = float(p.get("bb_std", 2.0))
        self._rsi_period: int = int(p.get("rsi_period", 14))
        self._rsi_oversold: float = float(p.get("rsi_threshold", 30))
        self._rsi_overbought: float = 100 - self._rsi_oversold
        self._position_pct: Decimal = Decimal(str(p.get("position_pct", "0.1")))

    @property
    def name(self) -> str:
        return "mean_rev_bb"

    @property
    def pairs(self) -> list[str]:
        return self._pairs

    @property
    def market(self) -> Market:
        return self._market

    @classmethod
    def default_params(cls) -> dict[str, Any]:
        return {
            "bb_period": 20,
            "bb_std": 2.0,
            "rsi_period": 14,
            "rsi_threshold": 30,
            "position_pct": "0.1",
        }

    async def on_candle(self, ctx: Any, candle: Candle) -> list[Signal]:
        if candle.pair not in self._pairs:
            return []

        df = ctx.candles_df(candle.pair)
        min_bars = max(self._bb_period, self._rsi_period) + 5
        if len(df) < min_bars:
            return []

        # Calculate Bollinger Bands
        close = df["close"]
        sma = close.rolling(window=self._bb_period).mean()
        std = close.rolling(window=self._bb_period).std()
        upper_band = sma + self._bb_std * std
        lower_band = sma - self._bb_std * std

        # Calculate RSI
        rsi = _rsi(close, self._rsi_period)

        current_close = close.iloc[-1]
        current_upper = upper_band.iloc[-1]
        current_lower = lower_band.iloc[-1]
        current_sma = sma.iloc[-1]
        current_rsi = rsi.iloc[-1]

        if pd.isna(current_upper) or pd.isna(current_rsi):
            return []

        signals: list[Signal] = []
        position = ctx.position(candle.pair, self._market)
        has_position = position is not None and position.qty > 0

        # Buy signal: price touches lower band + RSI oversold
        if (
            current_close <= current_lower
            and current_rsi <= self._rsi_oversold
            and not has_position
        ):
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
                        reason=f"bb_lower_rsi_{current_rsi:.1f}",
                        metadata={
                            "bb_lower": current_lower,
                            "bb_sma": current_sma,
                            "rsi": current_rsi,
                        },
                    )
                )

        # Sell signal: price touches upper band + RSI overbought (for swap)
        elif (
            current_close >= current_upper
            and current_rsi >= self._rsi_overbought
            and self._market == Market.SWAP
            and not has_position
        ):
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
                        reason=f"bb_upper_rsi_{current_rsi:.1f}",
                        metadata={
                            "bb_upper": current_upper,
                            "bb_sma": current_sma,
                            "rsi": current_rsi,
                        },
                    )
                )

        # Exit at mean (SMA): close long position when price reaches SMA
        elif has_position and position.side == Side.BUY and current_close >= current_sma:
            signals.append(
                Signal(
                    pair=candle.pair,
                    market=self._market,
                    side=Side.SELL,
                    qty=position.qty,
                    order_type=OrderType.MARKET,
                    strategy=self.name,
                    reason="mean_reversion_exit_long",
                )
            )

        # Exit at mean: close short position when price reaches SMA
        elif has_position and position.side == Side.SELL and current_close <= current_sma:
            signals.append(
                Signal(
                    pair=candle.pair,
                    market=self._market,
                    side=Side.BUY,
                    qty=position.qty,
                    order_type=OrderType.MARKET,
                    strategy=self.name,
                    reason="mean_reversion_exit_short",
                )
            )

        return signals
