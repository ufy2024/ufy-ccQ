"""Risk manager — orchestrates pre-trade and post-trade risk checks."""

from __future__ import annotations

import logging

from ccq.config.settings import RiskConfig
from ccq.core.events import CircuitBreakerEvent
from ccq.core.models import Signal
from ccq.engine.portfolio import Portfolio
from ccq.risk.circuit_breaker import CircuitBreaker
from ccq.risk.rules import (
    DailyLossLimitRule,
    MaxDrawdownRule,
    MaxExposureRule,
    MaxOrderFrequencyRule,
    MaxPositionSizeRule,
    RiskRule,
    StopLossRule,
)

logger = logging.getLogger(__name__)


class RiskManager:
    """Orchestrates risk rules for pre-trade and post-trade checks."""

    def __init__(
        self,
        portfolio: Portfolio,
        config: RiskConfig,
        publish: callable | None = None,  # type: ignore[type-arg]
    ) -> None:
        self._portfolio = portfolio
        self._publish = publish
        self._circuit_breaker = CircuitBreaker(
            cooldown_minutes=config.circuit_breaker.cooldown_minutes,
            auto_flatten=config.circuit_breaker.auto_flatten,
        )

        # Initialize rules
        self._pre_trade_rules: list[RiskRule] = [
            MaxPositionSizeRule(config.max_position_pct),
            MaxExposureRule(config.max_exposure_pct),
            MaxOrderFrequencyRule(config.max_orders_per_minute),
            MaxDrawdownRule(config.max_drawdown_pct),
            DailyLossLimitRule(config.daily_loss_limit_pct),
        ]

        self._stop_loss = StopLossRule(config.default_stop_loss_pct)
        self._max_drawdown = MaxDrawdownRule(config.max_drawdown_pct)

    @property
    def circuit_breaker(self) -> CircuitBreaker:
        return self._circuit_breaker

    def set_publisher(self, publish: callable) -> None:  # type: ignore[type-arg]
        self._publish = publish

    async def pre_trade_check(self, signal: Signal) -> bool:
        """Run all pre-trade risk rules. Returns True if approved."""
        # Circuit breaker check first
        if self._circuit_breaker.is_triggered:
            logger.warning("Signal rejected: circuit breaker active (%s)", self._circuit_breaker.reason)
            return False

        # Run all rules
        for rule in self._pre_trade_rules:
            approved, reason = rule.check(signal, self._portfolio)
            if not approved:
                logger.warning("Signal rejected by %s: %s", rule.name, reason)

                # Check if this should trigger circuit breaker
                if isinstance(rule, MaxDrawdownRule) and rule.triggered:
                    await self._trigger_circuit_breaker(f"max_drawdown: {reason}")

                return False

        return True

    async def post_trade_check(self) -> list[Signal]:
        """Run post-trade monitoring checks. Returns exit signals if needed."""
        signals: list[Signal] = []

        # Check stop-loss for all positions
        sl_signals = self._stop_loss.check_positions(self._portfolio)
        signals.extend(sl_signals)

        # Check max drawdown
        dd = self._portfolio.current_drawdown()
        max_dd = self._max_drawdown._max_dd
        if max_dd > 0 and dd >= max_dd and not self._circuit_breaker.is_triggered:
            await self._trigger_circuit_breaker(f"Drawdown {dd:.1%} exceeded limit {max_dd:.1%}")

        return signals

    async def _trigger_circuit_breaker(self, reason: str) -> None:
        """Trigger the circuit breaker and publish event."""
        self._circuit_breaker.trigger(reason)
        if self._publish:
            from ccq.utils.time_utils import now_ms

            await self._publish(
                CircuitBreakerEvent(
                    ts=now_ms(),
                    reason=reason,
                    action="triggered",
                )
            )
