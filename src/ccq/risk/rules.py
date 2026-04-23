"""Individual risk rule implementations."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections import deque
from decimal import Decimal

from ccq.core.models import Signal
from ccq.engine.portfolio import Portfolio


class RiskRule(ABC):
    """Base class for risk rules."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Rule identifier."""

    @abstractmethod
    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        """Check if a signal passes this rule.

        Returns (approved, reason). If not approved, reason explains why.
        """


class MaxPositionSizeRule(RiskRule):
    """Caps position size per pair as a percentage of equity."""

    def __init__(self, max_pct: Decimal = Decimal("0.25")) -> None:
        self._max_pct = max_pct

    @property
    def name(self) -> str:
        return "max_position_size"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        equity = portfolio.total_equity()
        if equity <= 0:
            return False, "Zero equity"
        price = signal.price or Decimal("0")
        if price <= 0:
            return True, ""  # Can't check without price
        notional = signal.qty * price
        position_pct = notional / equity
        if position_pct > self._max_pct:
            return False, f"Position {position_pct:.1%} exceeds max {self._max_pct:.1%}"
        return True, ""


class MaxExposureRule(RiskRule):
    """Caps total portfolio exposure."""

    def __init__(self, max_pct: Decimal = Decimal("0.80")) -> None:
        self._max_pct = max_pct

    @property
    def name(self) -> str:
        return "max_exposure"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        equity = portfolio.total_equity()
        if equity <= 0:
            return False, "Zero equity"
        current_exposure = portfolio.total_exposure()
        price = signal.price or Decimal("0")
        new_exposure = current_exposure + signal.qty * price
        exposure_pct = new_exposure / equity
        if exposure_pct > self._max_pct:
            return False, f"Exposure {exposure_pct:.1%} would exceed max {self._max_pct:.1%}"
        return True, ""


class MaxOrderFrequencyRule(RiskRule):
    """Rate-limits order placement."""

    def __init__(self, max_per_minute: int = 30) -> None:
        self._max = max_per_minute
        self._timestamps: deque[float] = deque()

    @property
    def name(self) -> str:
        return "max_order_frequency"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        now = time.time()
        # Remove timestamps older than 1 minute
        while self._timestamps and now - self._timestamps[0] > 60:
            self._timestamps.popleft()
        if len(self._timestamps) >= self._max:
            return False, f"Order frequency {len(self._timestamps)}/min exceeds max {self._max}/min"
        self._timestamps.append(now)
        return True, ""


class StopLossRule(RiskRule):
    """Triggers exit if position loss exceeds threshold."""

    def __init__(self, max_loss_pct: Decimal = Decimal("0.03")) -> None:
        self._max_loss = max_loss_pct

    @property
    def name(self) -> str:
        return "stop_loss"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        # This rule doesn't block new orders, it generates exit signals
        # Checked separately in post-trade monitoring
        return True, ""

    def check_positions(self, portfolio: Portfolio) -> list[Signal]:
        """Check all positions for stop-loss violations."""
        from ccq.core.enums import OrderType, Side

        signals: list[Signal] = []
        for pos in portfolio.positions:
            if pos.unrealized_pnl < 0:
                loss_pct = abs(pos.unrealized_pnl) / pos.notional if pos.notional > 0 else Decimal("0")
                if loss_pct >= self._max_loss:
                    close_side = Side.SELL if pos.side == Side.BUY else Side.BUY
                    signals.append(
                        Signal(
                            pair=pos.pair,
                            market=pos.market,
                            side=close_side,
                            qty=pos.qty,
                            order_type=OrderType.MARKET,
                            strategy="risk_manager",
                            reason=f"stop_loss_{loss_pct:.1%}",
                        )
                    )
        return signals


class MaxDrawdownRule(RiskRule):
    """Halts all trading if portfolio drawdown exceeds limit."""

    def __init__(self, max_drawdown_pct: Decimal = Decimal("0.10")) -> None:
        self._max_dd = max_drawdown_pct
        self.triggered = False

    @property
    def name(self) -> str:
        return "max_drawdown"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        dd = portfolio.current_drawdown()
        if dd >= self._max_dd:
            self.triggered = True
            return False, f"Drawdown {dd:.1%} exceeds max {self._max_dd:.1%}"
        return True, ""


class DailyLossLimitRule(RiskRule):
    """Stops trading for the day after exceeding daily loss limit."""

    def __init__(self, max_loss_pct: Decimal = Decimal("0.05")) -> None:
        self._max_loss = max_loss_pct
        self.triggered = False

    @property
    def name(self) -> str:
        return "daily_loss_limit"

    def check(self, signal: Signal, portfolio: Portfolio) -> tuple[bool, str]:
        equity = portfolio.total_equity()
        if equity <= 0:
            return True, ""
        # Use realized_pnl_day from portfolio
        snap = portfolio.snapshot()
        if snap.realized_pnl_day < 0:
            loss_pct = abs(snap.realized_pnl_day) / equity
            if loss_pct >= self._max_loss:
                self.triggered = True
                return False, f"Daily loss {loss_pct:.1%} exceeds limit {self._max_loss:.1%}"
        return True, ""
