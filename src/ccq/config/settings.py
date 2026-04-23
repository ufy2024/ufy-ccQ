"""Type-safe configuration with Pydantic Settings + TOML loader."""

from __future__ import annotations

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseModel):
    name: str = "ccq-trader"
    mode: str = "paper"
    log_level: str = "INFO"
    timezone: str = "UTC"


class ExchangeConfig(BaseModel):
    name: str = "okx"
    base_url: str = "https://www.okx.com"
    ws_url_public: str = "wss://ws.okx.com:8443/ws/v5/public"
    ws_url_private: str = "wss://ws.okx.com:8443/ws/v5/private"
    simulated: bool = False
    rate_limit_rps: int = 10


class DatabaseConfig(BaseModel):
    path: str = "data/ccq.db"
    candle_retention_days: int = 365


class DataConfig(BaseModel):
    default_interval: str = "1m"
    lookback_bars: int = 500
    pairs: list[str] = Field(default_factory=lambda: ["ETH-BTC"])


class CircuitBreakerConfig(BaseModel):
    cooldown_minutes: int = 60
    auto_flatten: bool = True


class RiskConfig(BaseModel):
    max_position_pct: Decimal = Decimal("0.25")
    max_exposure_pct: Decimal = Decimal("0.80")
    max_drawdown_pct: Decimal = Decimal("0.10")
    daily_loss_limit_pct: Decimal = Decimal("0.05")
    max_orders_per_minute: int = 30
    default_stop_loss_pct: Decimal = Decimal("0.03")
    default_take_profit_pct: Decimal = Decimal("0.06")
    circuit_breaker: CircuitBreakerConfig = Field(default_factory=CircuitBreakerConfig)


class StrategyConfig(BaseModel):
    name: str
    enabled: bool = False
    pairs: list[str] = Field(default_factory=list)
    market: str = "spot"
    params: dict[str, Any] = Field(default_factory=dict)


class DashboardConfig(BaseModel):
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 9876


class TelegramConfig(BaseModel):
    enabled: bool = False
    chat_id: str = ""
    on_events: list[str] = Field(default_factory=list)


class WebhookConfig(BaseModel):
    enabled: bool = False
    url: str = ""
    on_events: list[str] = Field(default_factory=list)


class NotificationsConfig(BaseModel):
    enabled: bool = True
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    webhook: WebhookConfig = Field(default_factory=WebhookConfig)


class BacktestConfig(BaseModel):
    start_date: str = "2025-01-01"
    end_date: str = "2026-01-01"
    initial_capital: Decimal = Decimal("1.0")
    fee_rate_maker: Decimal = Decimal("0.001")
    fee_rate_taker: Decimal = Decimal("0.0015")
    slippage_bps: int = 5


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CCQ_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
    )

    app: AppConfig = Field(default_factory=AppConfig)
    exchange: ExchangeConfig = Field(default_factory=ExchangeConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    data: DataConfig = Field(default_factory=DataConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    strategies: list[StrategyConfig] = Field(default_factory=list)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)

    # Secrets from env vars
    okx_api_key: str = ""
    okx_secret_key: str = ""
    okx_passphrase: str = ""
    telegram_bot_token: str = ""
    jwt_secret: str = "ccq-default-secret-change-me"


def load_settings(config_path: str | Path = "config/settings.toml") -> Settings:
    """Load settings from TOML file, with env var overrides."""
    path = Path(config_path)
    data: dict[str, Any] = {}
    if path.exists():
        with open(path, "rb") as f:
            data = tomllib.load(f)

    # Also try loading local overrides
    local_path = path.with_suffix(".local.toml")
    if local_path.exists():
        with open(local_path, "rb") as f:
            local_data = tomllib.load(f)
        _deep_merge(data, local_data)

    return Settings(**data)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> None:
    """Recursively merge override into base dict."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
