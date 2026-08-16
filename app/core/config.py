from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./data/trading.db"

    DEFAULT_INITIAL_CASH: Decimal = Decimal("100000.0")

    MAX_POSITION_PCT: float = 0.10
    MAX_GROSS_EXPOSURE_PCT: float = 0.50
    MAX_DAILY_LOSS_PCT: float = 0.02
    MAX_ORDERS_PER_DAY: int = 20

    TRADING_ENABLED: bool = True
    LIVE_TRADING_ENABLED: bool = False

    MARKET_DATA_PROVIDER: str = "synthetic"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
