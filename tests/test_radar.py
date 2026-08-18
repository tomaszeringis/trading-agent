from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.data.synthetic import SyntheticMarketDataProvider
from app.db.session import Base
from app.models.domain import Bar, Side
from app.services.radar import RadarService


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def radar_service():
    provider = SyntheticMarketDataProvider()
    return RadarService(provider)


def test_radar_rules_logic(radar_service, db_session):
    # Create artificial data to trigger rules
    # SMA 20 vs 50 cross
    import pandas as pd

    dates = [datetime.now(timezone.utc) - timedelta(minutes=5 * i) for i in range(100)]
    dates.reverse()

    # Generate a trend
    prices = [100.0 + i * 0.1 for i in range(100)]  # Uptrend

    bars = []
    for i in range(100):
        bars.append(
            Bar(
                symbol="AAPL",
                timestamp=dates[i],
                open=Decimal(str(prices[i])),
                high=Decimal(str(prices[i] + 0.5)),
                low=Decimal(str(prices[i] - 0.5)),
                close=Decimal(str(prices[i])),
                volume=Decimal("1000"),
                provider="synthetic",
            )
        )

    df = pd.DataFrame([b.model_dump() for b in bars])
    from app.strategies import indicators

    df["sma_fast"] = indicators.calculate_sma(df, 20)
    df["sma_slow"] = indicators.calculate_sma(df, 50)
    df["rsi"] = indicators.calculate_rsi(df, 14)
    df["atr"] = indicators.calculate_atr(df, 14)
    bb = indicators.calculate_bollinger_bands(df, 20)
    df["bb_upper"] = bb["upper"]
    df["bb_lower"] = bb["lower"]
    df["vwap"] = indicators.calculate_vwap(df)
    df["vol_zscore"] = indicators.calculate_volume_zscore(df, 20)
    df["rolling_high"] = indicators.calculate_rolling_high(df, 20)
    df["rolling_low"] = indicators.calculate_rolling_low(df, 20)

    signals = radar_service._evaluate_rules("AAPL", df)

    # With uptrend, we expect at least bullish_ma_alignment or breakout
    signal_types = [s["signal_type"] for s in signals]
    assert "bullish_ma_alignment" in signal_types or "bullish_breakout" in signal_types


def test_cooldown_logic(radar_service, db_session):
    symbol = "TSLA"
    signal_type = "bullish_breakout"

    # 1. First event
    sig = {
        "event_id": "event_1",
        "symbol": symbol,
        "signal_type": signal_type,
        "direction": Side.BUY,
        "severity": 80,
        "event_time": datetime.now(timezone.utc),
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=15),
        "features": {},
        "conditions": [],
        "provider": "test",
        "strategy_id": "test",
    }

    radar_service._persist_event(db_session, sig)

    # 2. Check cooldown - should be True
    assert radar_service._is_in_cooldown(db_session, symbol, signal_type) is True

    # 3. Opposite signal should NOT be in cooldown if we only check by type
    # (Actually the requirement said "deduplication key could use symbol + signal_type")
    assert radar_service._is_in_cooldown(db_session, symbol, "bearish_breakdown") is False


@pytest.mark.asyncio
async def test_scan_symbol(radar_service, db_session):
    # Mock data provider to return controlled bars
    radar_service.data_provider.get_bars = MagicMock(
        return_value=[
            Bar(
                symbol="MSFT",
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=5 * i),
                open=Decimal("200"),
                high=Decimal("205"),
                low=Decimal("195"),
                close=Decimal("200"),
                volume=Decimal("1000"),
            )
            for i in range(100)
        ]
    )

    snapshot = await radar_service.scan_symbol("MSFT", db_session)
    assert snapshot is not None
    assert snapshot.symbol == "MSFT"
    assert snapshot.last_price == Decimal("200")
