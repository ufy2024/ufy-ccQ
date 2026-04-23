"""Circuit breaker — emergency stop mechanism."""

from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """Emergency mechanism that halts all trading.

    When triggered:
    1. All open orders are cancelled
    2. All positions are flattened (if auto_flatten=True)
    3. Trading enters a cooldown period
    """

    def __init__(
        self,
        cooldown_minutes: int = 60,
        auto_flatten: bool = True,
    ) -> None:
        self._cooldown_seconds = cooldown_minutes * 60
        self._auto_flatten = auto_flatten
        self._triggered = False
        self._triggered_at: float = 0
        self._reason: str = ""

    @property
    def is_triggered(self) -> bool:
        if not self._triggered:
            return False
        # Check if cooldown has expired
        if time.time() - self._triggered_at >= self._cooldown_seconds:
            self.reset()
            return False
        return True

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def auto_flatten(self) -> bool:
        return self._auto_flatten

    @property
    def remaining_cooldown(self) -> float:
        """Remaining cooldown time in seconds."""
        if not self._triggered:
            return 0
        elapsed = time.time() - self._triggered_at
        remaining = self._cooldown_seconds - elapsed
        return max(0, remaining)

    def trigger(self, reason: str) -> None:
        """Trigger the circuit breaker."""
        self._triggered = True
        self._triggered_at = time.time()
        self._reason = reason
        logger.critical("CIRCUIT BREAKER TRIGGERED: %s", reason)

    def reset(self) -> None:
        """Reset the circuit breaker."""
        if self._triggered:
            logger.info("Circuit breaker reset (was triggered: %s)", self._reason)
        self._triggered = False
        self._triggered_at = 0
        self._reason = ""
