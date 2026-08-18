from decimal import Decimal
from typing import Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./data/trading.db"

    DEFAULT_INITIAL_CASH: Decimal = Decimal("100000.0")

    MAX_POSITION_PCT: float = 0.10
    MAX_POSITION_NOTIONAL: Decimal = Decimal("50000.0")
    MAX_GROSS_EXPOSURE_PCT: float = 0.50
    MAX_NET_EXPOSURE_PCT: float = 0.50
    MAX_DAILY_LOSS_PCT: float = 0.02
    MAX_DRAWDOWN_PCT: float = 0.05
    MAX_ORDERS_PER_DAY: int = 100
    MAX_DAILY_TURNOVER_PCT: float = 1.0

    ALLOWED_SYMBOLS: list[str] = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "META", "NVDA"]

    STALE_DATA_TIMEOUT_SECONDS: int = 300
    MAX_SPREAD_PCT: float = 0.01
    MIN_LIQUIDITY_NOTIONAL: Decimal = Decimal("10000.0")

    TRADING_ENABLED: bool = True
    LIVE_TRADING_ENABLED: bool = False

    MARKET_DATA_PROVIDER: str = "synthetic"

    MODEL_PROVIDER: str = "none"
    MODEL_BASE_URL: str = ""
    MODEL_API_KEY: str = ""
    MODEL_NAME: str = "gpt-3.5-turbo"
    MODEL_TIMEOUT_SECONDS: int = 30

    BROKER_PROVIDER: str = "synthetic"
    ALPACA_API_KEY: str = ""
    ALPACA_SECRET_KEY: str = ""
    ALPACA_PAPER: bool = True
    ALPACA_DATA_FEED: str = "iex"

    RADAR_SYMBOLS: list[str] = [
        "SPY",
        "QQQ",
        "AAPL",
        "MSFT",
        "NVDA",
        "AMZN",
        "META",
        "GOOGL",
        "TSLA",
    ]
    RADAR_TIMEFRAME: str = "5Min"
    RADAR_LOOKBACK_BARS: int = 200
    RADAR_REFRESH_SECONDS: int = 60
    RADAR_ENABLED: bool = True
    RADAR_SIGNAL_COOLDOWN_SECONDS: int = 900
    RADAR_AI_ENABLED: bool = False
    RADAR_AI_MIN_SCORE: int = 75
    RADAR_AI_COOLDOWN_SECONDS: int = 3600

    DEFAULT_POSITION_SIZE_PCT: float = 0.02
    MAX_SINGLE_TRADE_NOTIONAL: Decimal = Decimal("1000")
    MIN_ORDER_NOTIONAL: Decimal = Decimal("5")
    TRADE_INTENT_TTL_SECONDS: int = 300
    SHADOW_TRADING_ENABLED: bool = True
    SHADOW_HORIZONS: list[int] = [5, 15, 60, 390]

    @model_validator(mode="after")
    def validate_safety(self) -> Self:
        if self.BROKER_PROVIDER == "alpaca":
            if not self.ALPACA_API_KEY or not self.ALPACA_SECRET_KEY:
                # We don't fail here to allow synthetic mode if keys are missing,
                # but we will fail in the adapter if it's actually chosen.
                pass
            if not self.ALPACA_PAPER:
                raise ValueError("ALPACA_PAPER must be True in this MVP")
        if self.LIVE_TRADING_ENABLED:
            raise ValueError("LIVE_TRADING_ENABLED must be False in this MVP")
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
