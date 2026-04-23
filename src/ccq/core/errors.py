"""Custom exception hierarchy."""


class CCQError(Exception):
    """Base exception for the ccq trading system."""


class ConfigError(CCQError):
    """Configuration loading or validation error."""


class ExchangeError(CCQError):
    """Error communicating with the exchange."""


class AuthenticationError(ExchangeError):
    """API authentication failure."""


class RateLimitError(ExchangeError):
    """Exchange rate limit exceeded."""

    def __init__(self, retry_after: float = 1.0):
        self.retry_after = retry_after
        super().__init__(f"Rate limited, retry after {retry_after}s")


class OrderError(ExchangeError):
    """Order placement / cancellation failure."""

    def __init__(self, message: str, code: str = ""):
        self.code = code
        super().__init__(message)


class InsufficientBalanceError(OrderError):
    """Not enough balance to place order."""


class RiskError(CCQError):
    """Risk check rejected a trade."""

    def __init__(self, rule: str, message: str):
        self.rule = rule
        super().__init__(f"[{rule}] {message}")


class CircuitBreakerError(RiskError):
    """Trading halted by circuit breaker."""

    def __init__(self, reason: str):
        super().__init__("circuit_breaker", reason)


class BacktestError(CCQError):
    """Error during backtesting."""


class DataError(CCQError):
    """Error fetching or processing market data."""
